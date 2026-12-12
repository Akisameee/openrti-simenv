"""RFC 5444 address compression, prefixes and indexed address TLVs."""
from collections.abc import Iterable, Iterator, Mapping
from ipaddress import ip_address, ip_network
from os.path import commonprefix

from scapy.fields import ByteField, ConditionalField, Field, FieldListField, PacketField
from scapy.packet import Packet

from ..common import IPAddress, NetworkAddress
from .tlv import AddressTLVBlock, TLV, _CheckedBytesField


class OriginatorField(_CheckedBytesField):
    """Expose IP originators as addresses, retaining other MANET widths as bytes."""

    def any2i(self, pkt: Packet, value: IPAddress | bytes | str | None) -> bytes | None:
        if value is None or isinstance(value, bytes):
            return value
        return ip_address(value).packed

    def i2h(self, pkt: Packet, value: bytes | None) -> IPAddress | bytes | None:
        return ip_address(value) if value and len(value) in (4, 16) else value


class AddressField(Field[IPAddress | bytes, bytes]):
    """The bytes of one address between its block's shared head and tail."""

    def __init__(self, name: str) -> None:
        super().__init__(name, None)

    def i2len(self, pkt: 'AddressBlock', value: IPAddress | bytes) -> int:
        return pkt.mid_size

    def addfield(
        self,
        pkt: 'AddressBlock',
        data: bytes,
        value: IPAddress | bytes,
    ) -> bytes:
        raw = value if isinstance(value, bytes) else value.packed
        if len(raw) != pkt.address_size:
            raise ValueError('address size differs from its block')
        start = pkt.head_length or 0
        return data + raw[start:start + pkt.mid_size]

    def getfield(
        self,
        pkt: 'AddressBlock',
        data: bytes,
    ) -> tuple[bytes, IPAddress | bytes]:
        width = pkt.mid_size
        if not 0 <= width <= len(data):
            raise ValueError('invalid address length')
        head = pkt.head or b''
        tail = b'\0' * pkt.tail_length if pkt.flags & 0x20 else pkt.tail or b''
        raw = head + data[:width] + tail
        value = ip_address(raw) if len(raw) in (4, 16) else raw
        return data[width:], value


class AddressBlock(Packet):
    """An address list with shared head, tail and address TLVs."""
    fields_desc = [
        ByteField('num_addr', 0),
        ByteField('flags', 0),
        ConditionalField(ByteField('head_length', 0), lambda p: p.flags & 0x80),
        ConditionalField(
            _CheckedBytesField('head', b'', length_from=lambda p: p.head_length),
            lambda p: p.flags & 0x80,
        ),
        ConditionalField(ByteField('tail_length', 0), lambda p: p.flags & 0x60),
        ConditionalField(
            _CheckedBytesField('tail', b'', length_from=lambda p: p.tail_length),
            lambda p: p.flags & 0x40,
        ),
        FieldListField('addresses', [], AddressField('address'), count_from=lambda p: p.num_addr, max_count=255),
        FieldListField(
            'prefixes',
            [],
            ByteField('prefix', 0),
            count_from=lambda p: 1 if p.flags & 0x10 else p.num_addr if p.flags & 0x08 else 0,
            max_count=255,
        ),
        PacketField('tlv_block', AddressTLVBlock(), AddressTLVBlock),
    ]

    @classmethod
    def from_entries(cls, entries: Mapping[NetworkAddress, Iterable[TLV]]) -> 'AddressBlock':
        """Build one block from ordered networks and their unindexed TLVs."""
        count = len(entries)
        if not 1 <= count <= 255:
            raise ValueError('address block requires 1 to 255 addresses')
        addresses = [network.network_address for network in entries]
        max_prefixlen = addresses[0].max_prefixlen
        if any(address.max_prefixlen != max_prefixlen for address in addresses):
            raise ValueError('mixed address families in address block')

        head = commonprefix([address.packed for address in addresses]) if count > 1 else b''
        prefixes = [network.prefixlen for network in entries]
        flags = 0x80 if head else 0
        if all(prefix == max_prefixlen for prefix in prefixes):
            prefixes = []
        elif min(prefixes) == max(prefixes):
            flags |= 0x10
            prefixes = prefixes[:1]
        else:
            flags |= 0x08

        tlvs = []
        for index, address_tlvs in enumerate(entries.values()):
            for tlv in address_tlvs:
                if tlv.flags & 0x64:
                    raise ValueError('address entries require unindexed, single-value TLVs')
                indexed = tlv.copy()
                if count > 1:
                    indexed.flags |= 0x40
                    indexed.index_start = index
                tlvs.append(indexed)

        return cls(
            num_addr=count,
            flags=flags,
            head_length=len(head),
            head=head,
            addresses=addresses,
            prefixes=prefixes,
            tlv_block=AddressTLVBlock(tlvs=tlvs),
        )

    @property
    def address_size(self) -> int:
        if self.parent is not None:
            return self.parent.address_size
        if self.addresses:
            first = self.addresses[0]
            return len(first) if isinstance(first, bytes) else first.max_prefixlen // 8
        return 4

    @property
    def mid_size(self) -> int:
        return self.address_size - (self.head_length or 0) - (self.tail_length or 0)

    @property
    def prefix_lengths(self) -> tuple[int, ...]:
        if self.flags & 0x10:
            return (self.prefixes[0],) * self.num_addr
        if self.flags & 0x08:
            return tuple(self.prefixes)
        return (8 * self.address_size,) * self.num_addr

    @property
    def networks(self) -> list[NetworkAddress]:
        """Expand all addresses, including those without any associated TLV."""
        if self.flags & 0x60 == 0x60 or self.flags & 0x18 == 0x18:
            raise ValueError('invalid address block flags')
        return [
            ip_network((address, prefix), strict=False)
            for address, prefix in zip(self.addresses, self.prefix_lengths, strict=True)
        ]

    def iter_tlvs(
        self,
        networks: list[NetworkAddress] | None = None,
    ) -> Iterator[tuple[NetworkAddress, TLV, int | Packet | bytes]]:
        """Yield each addressed network, its TLV and the value for that address."""
        addresses = self.networks if networks is None else networks
        for tlv in self.tlv_block.tlvs:
            if tlv.flags & 0x60 == 0x60 or tlv.flags & 0x18 == 0x08:
                raise ValueError('invalid address TLV flags')
            start, stop = 0, len(addresses) - 1
            if tlv.flags & 0x60:
                start = tlv.index_start
                stop = tlv.index_stop if tlv.flags & 0x20 else start
            if not 0 <= start <= stop < len(addresses):
                raise ValueError('TLV index outside address block')
            selected = addresses[start:stop + 1]
            value = tlv.value if tlv.flags & 0x10 else b''
            if tlv.flags & 0x04:
                if tlv.flags & 0x50 != 0x10 or len(value) % len(selected):
                    raise ValueError('invalid multivalue address TLV')
                width = len(value) // len(selected)
                for offset, address in enumerate(selected):
                    yield address, tlv, tlv._decode_value(value[offset * width:(offset + 1) * width])
            else:
                decoded = tlv._decode_value(value)
                for address in selected:
                    yield address, tlv, decoded

    def post_dissect(self, data: bytes) -> bytes:
        if not self.num_addr or len(self.addresses) != self.num_addr or not self.tlv_block.original:
            raise ValueError('incomplete address block')
        return data

    def extract_padding(self, data: bytes) -> tuple[bytes, bytes]:
        return b'', data
