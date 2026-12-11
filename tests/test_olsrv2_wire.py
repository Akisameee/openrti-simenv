"""Independent RFC 5444 wire vectors and malformed input cases."""
import unittest
from unittest.mock import patch

from scapy.packet import Packet

from sim_env.protocols.olsrv2.message import (
    AddressBlock, ManetMessage, ManetPacket, TLV, TLVBlock, TimeCodeField,
    decode_time_value,
)


class WireTests(unittest.TestCase):
    def test_empty_packet_and_minimal_hello(self):
        self.assertEqual(bytes(ManetPacket().for_transmission()), b'\x00')
        raw = bytes.fromhex('00 00 03 0006 0000')
        packet = ManetPacket.from_bytes(raw)
        self.assertIsInstance(packet, Packet)
        self.assertEqual(packet.messages[0].message_type, 0)
        self.assertEqual(packet.messages[0].address_size, 4)
        self.assertEqual(bytes(packet.for_transmission()), raw)

    def test_optional_headers_packet_tlvs_and_two_messages(self):
        first = ManetMessage(message_type=0, originator=b'\x0a\0\0\1',
                             hop_limit=1, hop_count=0, seq_num=65535)
        packet = ManetPacket(seq_num=2, tlv_block=TLVBlock(tlvs=[TLV(type=250)]),
                             messages=[first, ManetMessage(message_type=201)])
        raw = bytes(packet.for_transmission())
        self.assertEqual(raw[:7], bytes.fromhex('0c 0002 0002 fa00'))
        decoded = ManetPacket.from_bytes(raw)
        self.assertEqual(len(decoded.messages), 2)
        self.assertEqual(decoded.messages[0].seq_num, 65535)
        self.assertEqual(decoded.messages[0].originator, b'\x0a\0\0\1')
        self.assertEqual(decoded.messages[0].hop_count, 0)
        self.assertEqual(bytes(decoded.for_transmission()), raw)

    def test_rfc5444_appendix_e_corrected_size_55(self):
        # RFC erratum 1790: the message is 55, not 54, octets.
        raw = bytes.fromhex('08 0001 01 f3 0037 0a000001 01 00 0002 '
                            '0009 01 10 06 010203040506 '
                            '02 30 02 0a01 0a02 10 0000 '
                            '03 80 02 0a00 0001 0002 0003 '
                            '0009 02 10 02 aabb 03 20 01 02')
        packet = ManetPacket.from_bytes(raw)
        blocks = packet.messages[0].address_blocks
        self.assertEqual(blocks[0].addresses, (bytes.fromhex('0a010000'), bytes.fromhex('0a020000')))
        self.assertEqual(blocks[0].prefix_lengths, (16, 16))
        self.assertEqual(blocks[1].addresses[-1], bytes.fromhex('0a000003'))
        self.assertEqual(list(blocks[1].tlv_block.tlvs[1].iter_values(3)), [(1, b''), (2, b'')])

    def test_ipv6_full_tail_and_multiple_prefixes(self):
        # Two 16-octet addresses: 2-byte head, 12-byte mids, 2-byte full tail.
        block = bytes.fromhex('02 c8 02 2001 02 abcd') + b'\x00' * 12 + b'\x01' * 12 + bytes([64, 128]) + b'\x00\x00'
        raw = b'\x00\x00\x0f' + (6 + len(block)).to_bytes(2, 'big') + b'\x00\x00' + block
        decoded = ManetPacket.from_bytes(raw).messages[0].address_blocks[0]
        self.assertEqual(decoded.addresses[0], bytes.fromhex('2001') + b'\x00' * 12 + bytes.fromhex('abcd'))
        self.assertEqual(decoded.prefix_lengths, (64, 128))
        self.assertEqual(bytes(ManetPacket.from_bytes(raw).for_transmission()), raw)

    def test_canonical_address_builder_and_multivalue_unknown_tlv(self):
        addresses = [bytes.fromhex('0a000001'), bytes.fromhex('0a000002')]
        tlv = TLV(type=249, type_ext=7, index_start=0, index_stop=1,
                  multivalue=True, value=b'abcd')
        block = AddressBlock.from_addresses(addresses, prefix_lengths=[24, 32], tlvs=[tlv])
        packet = ManetPacket(messages=[ManetMessage(address_blocks=[block])])
        decoded = ManetPacket.from_bytes(bytes(packet.for_transmission())).messages[0].address_blocks[0]
        self.assertEqual(decoded.addresses, tuple(addresses))
        self.assertEqual(decoded.prefix_lengths, (24, 32))
        self.assertEqual(decoded.tlv_block.tlvs[0].type_ext, 7)
        self.assertEqual(list(decoded.tlv_block.tlvs[0].iter_values(2)), [(0, b'ab'), (1, b'cd')])

    def test_implicit_whole_block_multivalue(self):
        raw = bytes.fromhex('00 0000 0011 0000 0200 4142 0005 f914026162')
        block = ManetPacket.from_bytes(raw).messages[0].address_blocks[0]
        self.assertEqual(block.addresses, (b'A', b'B'))
        self.assertEqual(list(block.tlv_block.tlvs[0].iter_values(2)), [(0, b'a'), (1, b'b')])
        self.assertEqual(bytes(ManetPacket.from_bytes(raw).for_transmission()), raw)
        with self.assertRaises(ValueError):
            TLV(type=249, flags=0x54, index_start=0, value=b'a').validate()

    def test_nested_edit_invalidates_native_serialization_caches(self):
        raw = bytes.fromhex('00 0003 000a 0004 fa10 01 61')
        packet = ManetPacket.from_bytes(raw)
        packet.messages[0].tlv_block.tlvs[0].value = b'b'
        expected = bytes.fromhex('00 0003 000a 0004 fa10 01 62')
        self.assertEqual(bytes(packet), expected)
        self.assertEqual(bytes(packet.for_transmission()), expected)

    def test_unstructured_scapy_payload_cannot_bypass_wire_validation(self):
        packets = [
            ManetPacket() / b'\xff',
            ManetPacket(messages=[ManetMessage() / b'\xff']),
            ManetPacket(messages=[ManetMessage(tlv_block=TLVBlock(tlvs=[TLV(type=250) / b'\xff']))]),
        ]
        for packet in packets:
            with self.assertRaises(ValueError):
                bytes(packet.for_transmission())

    def test_long_tlv_uses_16_bit_length(self):
        tlv = TLV(type=241, value=b'x' * 300)
        raw = bytes(ManetPacket(messages=[ManetMessage(tlv_block=TLVBlock(tlvs=[tlv]))]).for_transmission())
        self.assertIn(bytes.fromhex('f1 18 012c'), raw)
        self.assertEqual(ManetPacket.from_bytes(raw).messages[0].tlv_block.tlvs[0].value, b'x' * 300)

    def test_omitted_and_explicit_zero_type_extensions_are_aliases(self):
        raw = bytes.fromhex('00 0003 000b 0005 fa00 fa8000')
        tlvs = ManetPacket.from_bytes(raw).messages[0].tlv_block.tlvs
        self.assertIsNone(tlvs[0].type_ext)
        self.assertEqual(tlvs[1].type_ext, 0)
        self.assertEqual(tlvs[0].full_type, tlvs[1].full_type)

    def test_long_length_for_short_value_and_full_head_are_legal(self):
        raw = bytes.fromhex('00 0000 0011 0005 fa18 0001 61 0180 01 42 0000')
        message = ManetPacket.from_bytes(raw).messages[0]
        self.assertEqual(message.tlv_block.tlvs[0].value, b'a')
        self.assertEqual(message.address_blocks[0].addresses, (b'B',))

    def test_all_truncations_rejected(self):
        raw = bytes(ManetPacket(messages=[ManetMessage(originator=b'abcd',
            address_blocks=[AddressBlock.from_addresses([b'abcd'], tlvs=[TLV(type=9, value=b'xyz')])])]).for_transmission())
        for length in range(2, len(raw)):
            with self.subTest(length=length), self.assertRaises(ValueError):
                ManetPacket.from_bytes(raw[:length])

    def test_invalid_flags_lengths_and_indices(self):
        for value in ('', '10', '00 0003 0005 0000', '00 0083 0006 0000'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                ManetPacket.from_bytes(bytes.fromhex(value))
        malformed_bodies = [
            '00 0003 0008 0002 0160',  # incompatible TLV index flags
            '00 0003 0008 0002 0108',  # extended length without value
            '00 0003 0008 0002 0104',  # multivalue without index/value
            '00 0003 000a 0000 0060 0000',  # zero addresses
            '00 0003 000b 0000 0160 01 0000',  # incompatible tail flags
            '00 0003 000f 0000 0110 01020304 21 0000',  # excessive prefix
            '00 0003 0015 0000 0200 01020304 05060708 0003 0140 02',  # index beyond block
            '00 0003 0018 0000 0200 01020304 05060708 0006 0134 00 01 01 61',  # uneven values
        ]
        for value in malformed_bodies:
            with self.subTest(value=value):
                self.assertEqual(ManetPacket.from_bytes(bytes.fromhex(value)).messages, [])
        with self.assertRaises(ValueError):
            bytes(ManetPacket(messages=[ManetMessage(tlv_block=TLVBlock(tlvs=[TLV(type=1, index_start=0)]))]).for_transmission())
        with self.assertRaises(ValueError):
            list(TLV(type=1, index_start=0, index_stop=2, value=b'ab', multivalue=True).iter_values(3))
        with self.assertRaises(ValueError):
            AddressBlock(num_addr=1, head_length=1, head=b'a', mids=b'bcd').validate()

    def test_bad_body_isolated_between_valid_unknown_messages(self):
        raw = bytes.fromhex('00 fe03 0006 0000 0003 0008 0002 0160 ff03 0006 0000')
        for packet in (ManetPacket.from_bytes(raw), ManetPacket(raw)):
            self.assertEqual([m.message_type for m in packet.messages], [254, 255])
            self.assertEqual(bytes(packet.for_transmission()), bytes.fromhex('00 fe03 0006 0000 ff03 0006 0000'))
        # A TLV's claimed value cannot consume the following framed message.
        raw = bytes.fromhex('00 fe03 0006 0000 0003 000a 0004 fa10ff61 ff03 0006 0000')
        self.assertEqual([m.message_type for m in ManetPacket.from_bytes(raw).messages], [254, 255])
        for bad in ('00 0003 0000', '00 0003 0007 0000', '00 00f3 0006 0000',
                    '04 0002 0160 0003 0006 0000',
                    '00 fe03 0006 0000 0003 0005 00 ff03 0006 0000'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ManetPacket.from_bytes(bytes.fromhex(bad))

    def test_decode_does_not_serialize_for_lengths_or_validation(self):
        raw = bytes.fromhex('00 0000 0011 0000 0200 4142 0005 f914026162')
        with patch('sim_env.protocols.olsrv2.message._Element.self_build', side_effect=AssertionError('unexpected build')):
            packet = ManetPacket.from_bytes(raw)
            packet.validate()
            self.assertEqual(packet.wire_size, len(raw))
            self.assertEqual(packet.messages[0].computed_size, len(raw) - 1)

    def test_disabled_fields_cannot_be_hidden_by_conditional_accessors(self):
        elements = [
            *(TLV(flags=0, **{name: value}) for name, value in (
                ('type_ext', 0), ('index_start', 0), ('index_stop', 0), ('length8', 0), ('length16', 0))),
            TLV(flags=0x10, value=b'a', length16=1),
            *(ManetMessage(flags=0, **{name: value}) for name, value in (
                ('originator', b'abcd'), ('hop_limit', 0), ('hop_count', 0), ('seq_num', 0))),
            ManetPacket(flags=0, seq_num=0), ManetPacket(flags=0, tlv_block=TLVBlock()),
            AddressBlock(num_addr=1, head=b'a', mids=b'abcd'),
            AddressBlock(num_addr=1, tail_length=1, mids=b'abcd'),
            AddressBlock(num_addr=1, flags=0x20, tail_length=1, tail=b'a', mids=b'abc'),
        ]
        for element in elements:
            with self.subTest(element=element.__class__.__name__, fields=element.fields), self.assertRaises(ValueError):
                element.validate()

    def test_code_widths_and_length_bounds(self):
        elements = [TLV(type=256), TLV(type_ext=256), TLV(index_start=256),
                    TLV(value=b'a' * 65536), TLV(flags=0x10, length8=-1),
                    TLVBlock(length=-1), ManetMessage(message_type=256),
                    ManetMessage(address_length=16), ManetMessage(flags=16),
                    ManetMessage(size=-1), ManetMessage(seq_num=65536),
                    AddressBlock(num_addr=0), AddressBlock(num_addr=256),
                    ManetPacket(seq_num=65536)]
        for element in elements:
            with self.subTest(element=element.__class__.__name__, fields=element.fields), self.assertRaises(ValueError):
                element.validate()

    def test_encode_clears_reserved_bits_without_mutating_received_packet(self):
        raw = bytes.fromhex('07 0002 fa03 0000 000f 0002 fa03 0107 41 0002 f903')
        packet = ManetPacket.from_bytes(raw)
        expected = bytes.fromhex('04 0002 fa00 0000 000f 0002 fa00 0100 41 0002 f900')
        self.assertEqual(bytes(packet.for_transmission()), expected)
        self.assertEqual(packet.flags, 7)
        self.assertEqual(packet.messages[0].address_blocks[0].flags, 7)
        self.assertEqual(packet.tlv_block.tlvs[0].flags, 3)
        self.assertEqual(packet.messages[0].tlv_block.tlvs[0].flags, 3)
        self.assertEqual(packet.messages[0].address_blocks[0].tlv_block.tlvs[0].flags, 3)
        self.assertEqual(packet.original, raw)
        self.assertEqual(bytes(packet), raw)

    def test_canonical_encoding_does_not_copy_the_packet_tree(self):
        packet = ManetPacket(messages=[ManetMessage()])
        with patch.object(ManetPacket, 'copy', side_effect=AssertionError('unnecessary copy')):
            self.assertEqual(bytes(packet.for_transmission()), bytes.fromhex('00 0003 0006 0000'))

    def test_reserved_flags_ignored_and_zero_length_forms_accepted(self):
        # Reserved low packet and TLV bits are ignored on reception.
        packet = ManetPacket.from_bytes(bytes.fromhex('03 00 03 0009 0003 fa13 00'))
        self.assertEqual(packet.messages[0].tlv_block.tlvs[0].value, b'')
        # Explicit zero-sized head and tail are legal, as is an empty mid.
        raw = bytes.fromhex('00 0000 000d 0000 01c0 00 00 01 0000')
        self.assertEqual(ManetPacket.from_bytes(raw).messages[0].address_blocks[0].addresses, (b'\x01',))


class TimeTests(unittest.TestCase):
    def test_rfc5497_mantissa_exponent_and_round_up(self):
        self.assertEqual(TimeCodeField.decode(0), 1 / 1024)
        self.assertEqual(TimeCodeField.decode(8), 2 / 1024)
        self.assertEqual(TimeCodeField.decode(80), 1)
        self.assertEqual(TimeCodeField.encode(1), 80)
        self.assertEqual(TimeCodeField.encode(1.01), 81)
        self.assertTrue(TimeCodeField.is_representable(6.0))
        self.assertFalse(TimeCodeField.is_representable(6.1))
        for code in range(256):
            self.assertEqual(TimeCodeField.encode(TimeCodeField.decode(code)), code)

    def test_hop_dependent_time_and_bad_values(self):
        value = bytes([80, 2, 88, 4, 96])
        self.assertEqual(decode_time_value(value, 2), 1)
        self.assertEqual(decode_time_value(value, 3), 2)
        self.assertEqual(decode_time_value(value), 4)
        for bad in (b'', b'\x01\x02', bytes([80, 255, 96]), bytes([80, 3, 88, 2, 96])):
            with self.assertRaises(ValueError):
                decode_time_value(bad)
        for bad in (-1, float('nan'), float('inf'), TimeCodeField.decode(255) * 2):
            with self.assertRaises(ValueError):
                TimeCodeField.encode(bad)
