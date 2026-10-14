import unittest
from unittest.mock import patch

from scapy.fields import (
    BitEnumField, BitField, ByteField, LEIntField, LEShortField, ScalingField,
    SignedShortField, StrLenField, PacketField, PacketListField,
)
from scapy.packet import Packet

from sim_env.protocols import FastPacket as ExportedFastPacket
from sim_env.protocols.common import FastPacket


class SmallPacket(FastPacket):
    fields_desc = [BitField('kind', 0, 3), BitField('flags', 0, 5), BitField('value', 0, 16)]


class WidePacket(FastPacket):
    fields_desc = [
        BitField('padding', 0, 5, tot_size=-10),
        BitField('parity', 0, 5),
        BitField('information', 0, 68),
        BitEnumField('word_format', 2, 2, {0: 'initial', 1: 'continuation', 2: 'extension'},
                     end_tot_size=-10),
    ]


class WideSignedPacket(FastPacket):
    fields_desc = [BitField('information', 0, 68), BitField('padding', 0, 4),
                   SignedShortField('delta', 0)]


class LittleEndianPacket(FastPacket):
    fields_desc = [LEShortField('first', 0), LEIntField('second', 0)]


class TaggedPacket(FastPacket):
    fields_desc = [BitEnumField('label', 0, 3, {0: 'zero', 2: 'two'}), BitField('padding', 0, 5)]


class ChildTaggedPacket(TaggedPacket):
    label = 2


def reference_packet(packet_type, payload=b'', **fields):
    class _ReferencePacket(Packet):
        fields_desc = packet_type.fields_desc
    return _ReferencePacket(payload, **fields)


class FastPacketTests(unittest.TestCase):
    def test_export_and_fixed_vector(self):
        self.assertIs(ExportedFastPacket, FastPacket)
        expected = bytes.fromhex('7103e8')
        self.assertEqual(SmallPacket.pack_fields(3, 17, 1000), expected)
        self.assertEqual(SmallPacket.unpack_fields(expected), (3, 17, 1000))
        packet = SmallPacket(kind=3, flags=17, value=1000)
        self.assertIsInstance(packet, Packet)
        self.assertEqual(packet.self_build(), expected)
        self.assertEqual(bytes(packet), bytes(reference_packet(SmallPacket, kind=3, flags=17, value=1000)))
        self.assertEqual(SmallPacket(expected).value, 1000)
        self.assertIn('value', packet.show(dump=True))

    def test_wide_field_and_little_endian_group(self):
        expected = bytes.fromhex('feffffffffffffffff07')
        values = (0, 31, (1 << 68) - 1, 2)
        self.assertEqual(WidePacket.pack_fields(*values), expected)
        self.assertEqual(WidePacket.unpack_fields(expected), values)
        packet = WidePacket(parity=31, information=values[2])
        self.assertEqual(bytes(packet), expected)
        self.assertEqual(bytes(reference_packet(WidePacket, parity=31, information=values[2])), expected)
        self.assertEqual(WidePacket(expected).information, values[2])

    def test_wide_field_does_not_corrupt_signed_neighbors(self):
        values = ((1 << 67) + 3, 0, -9)
        expected = bytes.fromhex('800000000000000030fff7')
        self.assertEqual(WideSignedPacket.pack_fields(*values), expected)
        self.assertEqual(WideSignedPacket.unpack_fields(expected), values)
        packet = WideSignedPacket(information=values[0], delta=-9)
        self.assertEqual(bytes(packet), expected)
        self.assertEqual(bytes(reference_packet(WideSignedPacket, information=values[0], delta=-9)), expected)
        self.assertEqual(WideSignedPacket(expected).delta, -9)

    def test_little_endian_integer_fields(self):
        values = (0x1234, 0x12345678)
        expected = bytes.fromhex('341278563412')
        self.assertEqual(LittleEndianPacket.pack_fields(*values), expected)
        self.assertEqual(LittleEndianPacket.unpack_fields(expected), values)
        self.assertEqual(bytes(reference_packet(LittleEndianPacket, first=values[0], second=values[1])), expected)

    def test_inherited_defaults_and_independent_layouts(self):
        self.assertEqual(bytes(TaggedPacket()), b'\x00')
        self.assertEqual(bytes(ChildTaggedPacket()), b'\x40')
        self.assertEqual(bytes(ChildTaggedPacket(label='two')), b'\x40')
        self.assertEqual(ChildTaggedPacket.unpack_fields(b'\x40'), (2, 0))
        self.assertEqual(bytes(TaggedPacket()), b'\x00')
        self.assertEqual(SmallPacket.pack_fields(3, 17, 1000), bytes.fromhex('7103e8'))

    def test_parsed_edits_and_keyword_overrides_are_rebuilt(self):
        original = bytes.fromhex('7103e8')
        changed = bytes.fromhex('7103e9')
        packet = SmallPacket(original)
        packet.value = 1001
        self.assertEqual(bytes(packet), changed)
        overridden = SmallPacket(original, value=1001)
        self.assertEqual(bytes(overridden), changed)
        # Direct field updates also cannot return stale parsed bytes.
        packet = SmallPacket(original)
        packet.fields['value'] = 1001
        self.assertEqual(bytes(packet), changed)

    def test_instance_hooks_and_payload_are_preserved(self):
        class HookPacket(FastPacket):
            fields_desc = [ByteField('value', 0)]

            def pre_dissect(self, payload):
                return payload[1:]

            def post_dissect(self, payload):
                self.value += 1
                return payload

            def post_build(self, packet, payload):
                return b'\xaa' + packet + payload

        packet = HookPacket(b'\xaa\x04tail')
        self.assertEqual(packet.value, 5)
        self.assertEqual(bytes(packet.payload), b'tail')
        self.assertEqual(bytes(packet), b'\xaa\x05tail')
        # The class API operates on raw fields, outside instance hooks.
        self.assertEqual(HookPacket.unpack_fields(b'\x04'), (4,))

    def test_parsed_layers_keep_their_original_post_build_behavior(self):
        class SuffixPacket(FastPacket):
            fields_desc = [ByteField('value', 0)]

            def post_build(self, packet, payload):
                return packet + b'!' + payload

        self.assertEqual(bytes(SuffixPacket(value=7)), b'\x07!')
        parsed = SuffixPacket(b'\x07!')
        self.assertEqual(bytes(parsed), b'\x07!')
        self.assertEqual(bytes(parsed), b'\x07!')

        class PayloadPacket(Packet):
            fields_desc = [ByteField('value', 0)]

            def post_build(self, packet, payload):
                return packet + b'!' + payload

        packet = SmallPacket(kind=3, flags=17, value=1000) / PayloadPacket(b'\x09')
        self.assertEqual(bytes(packet), bytes.fromhex('7103e8') + b'\x09')
        self.assertEqual(bytes(packet.payload), b'\x09')

    def test_custom_field_value_conversions_are_preserved(self):
        class ScaledByteField(ByteField):
            def m2i(self, packet, value):
                return value * 10

            def i2m(self, packet, value):
                return value // 10

        class ScaledPacket(FastPacket):
            fields_desc = [ScaledByteField('value', 20)]

        self.assertEqual(bytes(ScaledPacket()), b'\x02')
        self.assertEqual(ScaledPacket(b'\x02').value, 20)
        self.assertEqual(bytes(ScaledPacket(value=40)), b'\x04')
        self.assertEqual(ScaledPacket.unpack_fields(b'\x02'), (2,))
        self.assertEqual(ScaledPacket.pack_fields(2), b'\x02')

    def test_lossy_value_conversion_preserves_unmodified_wire_bytes(self):
        class RoundedPacket(FastPacket):
            fields_desc = [ScalingField('value', 0, scaling=0.0001, fmt='B')]

        parsed = RoundedPacket(b'\x01')
        self.assertEqual(parsed.value, 0.0)
        self.assertEqual(bytes(parsed), b'\x01')
        self.assertEqual(bytes(parsed), bytes(reference_packet(RoundedPacket, b'\x01')))
        self.assertEqual(bytes(parsed.copy()), b'\x01')
        self.assertEqual(RoundedPacket.unpack_fields(b'\x01'), (1,))
        overridden = RoundedPacket(b'\x01', value=0.001)
        self.assertEqual(bytes(overridden), b'\x0a')
        parsed.fields['value'] = 0.001
        self.assertEqual(bytes(parsed), b'\x0a')

    def test_invalid_values_and_lengths_are_rejected(self):
        for values in ((8, 0, 0), (-1, 0, 0), (0, 32, 0), (0, 0, 1 << 16), (0, 0, 1.5)):
            with self.subTest(values=values), self.assertRaises(ValueError):
                SmallPacket.pack_fields(*values)
        with self.assertRaises(ValueError):
            WidePacket.pack_fields(0, 0, 1 << 68, 2)
        with self.assertRaises(ValueError):
            WideSignedPacket.pack_fields(0, 0, -(1 << 15) - 1)
        with self.assertRaises(ValueError):
            SmallPacket.pack_fields(0, 0)
        for payload in (b'', b'\x00' * 2, b'\x00' * 4):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                SmallPacket.unpack_fields(payload)
        with self.assertRaises(ValueError):
            SmallPacket(b'\x00' * 2)

    def test_unsupported_layouts_are_explicitly_rejected(self):
        class DynamicPacket(FastPacket):
            fields_desc = [StrLenField('text', b'')]

        class UnalignedPacket(FastPacket):
            fields_desc = [BitField('value', 0, 3)]

        class CustomReadField(ByteField):
            def getfield(self, packet, payload):
                return super().getfield(packet, payload)

        class CustomReadPacket(FastPacket):
            fields_desc = [CustomReadField('value', 0)]

        for packet_type in (DynamicPacket, CustomReadPacket):
            with self.subTest(packet_type=packet_type), self.assertRaises(TypeError):
                packet_type.pack_fields(0)
        with self.assertRaises(ValueError):
            UnalignedPacket.pack_fields(0)


class NestedFastPacketTests(unittest.TestCase):
    def make_packet_type(self):
        class NestedPacket(FastPacket):
            fields_desc = [
                ByteField('prefix', 0xaa),
                PacketField('small', SmallPacket(kind=3, flags=17, value=1000), SmallPacket),
                PacketField('wide', WidePacket(parity=31, information=(1 << 68) - 1), WidePacket),
                PacketField('little', LittleEndianPacket(first=0x1234, second=0x12345678), LittleEndianPacket),
                SignedShortField('delta', -9),
            ]
        return NestedPacket

    def test_nested_layout_preserves_each_child_byte_order_and_defaults(self):
        packet_type = self.make_packet_type()
        expected = bytes.fromhex('aa7103e8feffffffffffffffff07341278563412fff7')
        self.assertEqual(packet_type.encode_fields(), expected)
        self.assertEqual(bytes(packet_type()), expected)
        self.assertEqual(packet_type.pack_fields(*packet_type.unpack_fields(expected)), expected)
        fields = packet_type.decode_fields(expected)
        self.assertEqual(fields['small'], {'kind': 3, 'flags': 17, 'value': 1000})
        self.assertEqual(fields['wide']['information'], (1 << 68) - 1)
        self.assertEqual(fields['little'], {'first': 0x1234, 'second': 0x12345678})
        self.assertEqual(fields['delta'], -9)
        self.assertEqual(packet_type(expected).wide.information, (1 << 68) - 1)

    def test_nested_class_interfaces_do_not_construct_packets(self):
        packet_type = self.make_packet_type()
        # Definitions hold default packets; encoding/decoding must not create new ones.
        with patch.object(Packet, '__init__', side_effect=AssertionError('Packet constructed')):
            payload = packet_type.encode_fields(small={'value': 1001})
            values = packet_type.decode_fields(payload)
        self.assertEqual(values['small']['value'], 1001)
        self.assertEqual(values['small']['kind'], 3)

    def test_nested_edits_and_copy_invalidate_only_changed_fields(self):
        packet_type = self.make_packet_type()
        original = packet_type.encode_fields()
        parsed = packet_type(original)
        parsed.small.fields['value'] = 1001
        expected = packet_type.encode_fields(small={'value': 1001})
        self.assertEqual(bytes(parsed), expected)
        copied = parsed.copy()
        copied.little.first = 0x1235
        self.assertEqual(bytes(copied), packet_type.encode_fields(
            small={'value': 1001}, little={'first': 0x1235}))
        self.assertEqual(bytes(parsed), expected)

    def test_nested_lossy_conversion_keeps_unmodified_child_bytes(self):
        class RoundedChild(FastPacket):
            fields_desc = [ScalingField('value', 0, scaling=0.0001, fmt='B')]

        class RoundedParent(FastPacket):
            fields_desc = [PacketField('child', RoundedChild(), RoundedChild), ByteField('suffix', 0)]

        parsed = RoundedParent(b'\x01\xaa')
        self.assertEqual(parsed.child.value, 0.0)
        self.assertEqual(bytes(parsed), b'\x01\xaa')
        parsed.suffix = 0xbb
        self.assertEqual(bytes(parsed), b'\x01\xbb')

    def test_nested_constants_are_checked_on_both_class_paths(self):
        class TaggedChild(FastPacket):
            constant_fields = ('tag',)
            fields_desc = [ByteField('tag', 2), ByteField('value', 0)]

        class TaggedParent(FastPacket):
            fields_desc = [PacketField('child', TaggedChild(), TaggedChild)]

        self.assertEqual(TaggedParent.encode_fields(child={'value': 7}), b'\x02\x07')
        with self.assertRaises(ValueError):
            TaggedParent.encode_fields(child={'tag': 3})
        with self.assertRaises(ValueError):
            TaggedParent.decode_fields(b'\x03\x07')

    def test_parent_byte_order_group_can_span_a_nested_packet(self):
        class LittleChild(FastPacket):
            fields_desc = [LEShortField('value', 0x1234)]

        class ReversedParent(FastPacket):
            fields_desc = [
                BitField('prefix', 0xaa, 8, tot_size=-4),
                PacketField('child', LittleChild(), LittleChild),
                BitField('suffix', 0xbb, 8, end_tot_size=-4),
            ]

        expected = bytes.fromhex('bb1234aa')
        self.assertEqual(ReversedParent.encode_fields(), expected)
        self.assertEqual(bytes(ReversedParent()), expected)
        parsed = ReversedParent(expected)
        self.assertEqual(parsed.child.value, 0x1234)
        parsed.child.value = 0x1235
        self.assertEqual(bytes(parsed), bytes.fromhex('bb1235aa'))

    def test_default_conversions_and_constants_use_machine_values(self):
        class ScaledByte(ByteField):
            def i2m(self, packet, value):
                return value // 10

            def m2i(self, packet, value):
                return value * 10

        class ScaledChild(FastPacket):
            constant_fields = ('tag',)
            fields_desc = [ScaledByte('tag', 20), ByteField('value', None)]

        class ScaledParent(FastPacket):
            fields_desc = [PacketField('child', ScaledChild(), ScaledChild)]

        self.assertEqual(ScaledChild.encode_fields(), b'\x02\x00')
        self.assertEqual(ScaledParent.encode_fields(), b'\x02\x00')
        self.assertEqual(bytes(ScaledParent()), b'\x02\x00')
        self.assertEqual(ScaledParent.decode_fields(b'\x02\x07')['child'], {'tag': 2, 'value': 7})
        with self.assertRaises(ValueError):
            ScaledParent.encode_fields(child={'tag': 20})

    def test_default_parsed_child_preserves_original_wire_value(self):
        class RoundedChild(FastPacket):
            fields_desc = [ScalingField('value', 0, scaling=0.0001, fmt='B')]

        class RoundedParent(FastPacket):
            fields_desc = [PacketField('child', RoundedChild(b'\x01'), RoundedChild)]

        self.assertEqual(RoundedParent.encode_fields(), b'\x01')
        self.assertEqual(bytes(RoundedParent()), b'\x01')
        parsed = RoundedParent(b'\x01')
        parsed.child.value = 0.0
        self.assertEqual(bytes(parsed.child), b'\x00')
        self.assertEqual(bytes(parsed), b'\x00')

    def test_unknown_nested_names_and_dynamic_children_are_rejected(self):
        packet_type = self.make_packet_type()
        with self.assertRaises(ValueError):
            packet_type.encode_fields(small={'typo': 1})
        with self.assertRaises(TypeError):
            packet_type.encode_fields(small=SmallPacket())

        class DynamicChildren(FastPacket):
            fields_desc = [PacketListField('children', [], SmallPacket)]

        class UnalignedChild(FastPacket):
            fields_desc = [BitField('prefix', 0, 3), PacketField('child', SmallPacket(), SmallPacket)]

        with self.assertRaises(TypeError):
            DynamicChildren.encode_fields()
        with self.assertRaises(ValueError):
            UnalignedChild.encode_fields()


if __name__ == '__main__':
    unittest.main()
