from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scapy.packet import Packet

from sim_env.protocols.xml_loader import load_packet_definitions


def record(name, size, layout, **attributes):
    attrs = ' '.join(f'{key}="{value}"' for key, value in attributes.items())
    return f'''
        <fixedRecordData>
            <name>{name}</name>
            <encoding>HLAfixedRecord</encoding>
            <field><name>Data</name><dataType>OctetArray{size}</dataType></field>
            <wire:layout sizeBits="{size * 8}" {attrs}>{layout}</wire:layout>
        </fixedRecordData>
    '''


class WireXMLTests(unittest.TestCase):
    def load(self, records, enums=''):
        arrays = ''.join(f'''
            <arrayData><name>OctetArray{size}</name><dataType>HLAoctet</dataType>
                <cardinality>{size}</cardinality><encoding>HLAfixedArray</encoding>
            </arrayData>''' for size in (1, 2, 4))
        text = f'''<objectModel xmlns="http://standards.ieee.org/IEEE1516-2010"
            xmlns:wire="urn:openrti-simenv:wire">
            <dataTypes><enumeratedDataTypes>{enums}</enumeratedDataTypes>
                <arrayDataTypes>{arrays}</arrayDataTypes>
                <fixedRecordDataTypes>{records}</fixedRecordDataTypes>
            </dataTypes></objectModel>'''
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'packets.xml'
            path.write_text(text)
            return load_packet_definitions(path, module=__name__)

    def test_offsets_determine_layout_instead_of_xml_order(self):
        definitions = self.load(record('OffsetPacket', 2, '''
            <wire:field name="value" bitOffset="8" bitLength="8"/>
            <wire:field name="tag" bitOffset="0" bitLength="8" fixed="18"/>
        ''', bitNumbering='msb0'))
        packet_type = definitions.packets['OffsetPacket']
        self.assertTrue(issubclass(packet_type, Packet))
        self.assertEqual(packet_type.__module__, __name__)
        self.assertEqual(packet_type.wire_size, 2)
        self.assertEqual(packet_type.encode_fields(value=171), bytes.fromhex('12ab'))
        self.assertEqual(packet_type.decode_fields(bytes.fromhex('12ab')), {'tag': 18, 'value': 171})
        with self.assertRaises(ValueError):
            packet_type.decode_fields(bytes.fromhex('13ab'))

    def test_lsb0_and_per_property_sources(self):
        packet_type = self.load(record('BitPacket', 2, '''
            <wire:field name="tag" bitOffset="0" bitLength="4" fixed="3"/>
            <wire:field name="value" bitOffset="4" bitLength="12">
                <wire:description>Project layout.</wire:description>
                <wire:source aspect="width" reference="example" confidence="medium"/>
                <wire:source aspect="offset" reference="project" confidence="project-defined"/>
            </wire:field>
        ''', bitNumbering='lsb0')).packets['BitPacket']
        expected = bytes.fromhex('c3ab')
        self.assertEqual(packet_type.encode_fields(value=0xabc), expected)
        self.assertEqual(bytes(packet_type(expected)), expected)
        field = packet_type.wire_fields['value']
        self.assertEqual((field.offset, field.bits), (4, 12))
        self.assertEqual(field.description, 'Project layout.')
        self.assertEqual(field.sources[1]['confidence'], 'project-defined')

    def test_inheritance_replacement_enums_and_nested_packets(self):
        enums = '''<enumeratedData><name>Kind</name><representation>HLAoctet</representation>
            <enumerator><name>Normal</name><value>0</value></enumerator>
            <enumerator><name>Special</name><value>2</value></enumerator>
        </enumeratedData>'''
        records = record('Word', 2, '''
            <wire:field name="tag" enum="Kind" bitOffset="0" bitLength="2"/>
            <wire:field name="information" bitOffset="2" bitLength="14"/>
        ''', bitNumbering='lsb0') + record('SpecialWord', 2, '''
            <wire:set field="tag" fixed="2"/>
            <wire:replace field="information">
                <wire:field name="value" bitOffset="2" bitLength="6"/>
                <wire:field name="reserved" bitOffset="8" bitLength="8"/>
            </wire:replace>
        ''', extends='Word') + record('Message', 4, '''
            <wire:field name="first" type="SpecialWord" bitOffset="0" bitLength="16"/>
            <wire:field name="second" type="SpecialWord" bitOffset="16" bitLength="16"/>
        ''', bitNumbering='msb0', message='true')
        definitions = self.load(records, enums)
        word, special, message = (definitions.packets[name] for name in ('Word', 'SpecialWord', 'Message'))
        self.assertTrue(issubclass(special, word))
        self.assertEqual(word().tag, definitions.enums['Kind'].Normal)
        self.assertEqual(special().tag, definitions.enums['Kind'].Special)
        self.assertEqual(bytes(word()), b'\x00\x00')
        expected = bytes.fromhex('16001e00')
        self.assertEqual(message.encode_fields(first={'value': 5}, second={'value': 7}), expected)
        self.assertEqual(message.decode_fields(expected)['second']['value'], 7)
        self.assertTrue(message.wire_message)

    def test_invalid_field_layouts_are_rejected_at_load_time(self):
        for fields in (
            '<wire:field name="value" bitOffset="1" bitLength="8"/>',
            '<wire:field name="value" bitOffset="0" bitLength="7"/>',
            '<wire:field name="a" bitOffset="0" bitLength="5"/>'
            '<wire:field name="b" bitOffset="4" bitLength="4"/>',
            '<wire:field name="a" bitOffset="0" bitLength="4"/>'
            '<wire:field name="a" bitOffset="4" bitLength="4"/>',
            '<wire:field name="value" bitOffset="0" bitLength="8" fixed="256"/>',
            '<wire:field name="value" bitOffset="0" bitLength="8" fixed="0" default="0"/>',
            '<wire:field name="value" bitOffset="0" bitLength="8" offset="0"/>',
            '<wire:unknown/>',
            '<wire:field name="value" type="Missing" bitOffset="0" bitLength="8"/>',
            '<wire:field name="value" enum="Missing" bitOffset="0" bitLength="8"/>',
        ):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.load(record('Invalid', 1, fields, bitNumbering='msb0'))

    def test_field_names_cannot_override_packet_attributes(self):
        for name in ('name', 'fields_desc', 'constant_fields', 'wire_size', 'wire_fields',
                     'wire_bit_numbering', 'wire_message', 'payload', 'self_build', '_layout'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.load(record('Invalid', 1,
                                 f'<wire:field name="{name}" bitOffset="0" bitLength="8"/>',
                                 bitNumbering='msb0'))

    def test_inherited_fixed_values_cannot_be_changed(self):
        base = record('BaseWord', 1,
                      '<wire:field name="tag" bitOffset="0" bitLength="8" fixed="0"/>',
                      bitNumbering='msb0')
        for attribute in ('fixed', 'default'):
            with self.subTest(attribute=attribute), self.assertRaises(ValueError):
                self.load(base + record('DerivedWord', 1,
                                        f'<wire:set field="tag" {attribute}="1"/>', extends='BaseWord'))
        word = self.load(base + record('DerivedWord', 1,
                                      '<wire:set field="tag" default="0"/>',
                                      extends='BaseWord')).packets['DerivedWord']
        with self.assertRaises(ValueError):
            word.encode_fields(tag=1)

    def test_reference_cycles_and_invalid_specializations_are_rejected(self):
        cases = [
            record('Cycle', 1, '<wire:field name="self" type="Cycle" bitOffset="0" bitLength="8"/>',
                   bitNumbering='msb0'),
            record('A', 1, '', extends='B') + record('B', 1, '', extends='A'),
            record('A', 1, '<wire:field name="value" bitOffset="0" bitLength="8"/>',
                   bitNumbering='msb0') + record('B', 1, '<wire:replace field="value">'
                   '<wire:field name="part" bitOffset="0" bitLength="7"/></wire:replace>', extends='A'),
            record('A', 1, '<wire:field name="value" bitOffset="0" bitLength="8"/>',
                   bitNumbering='msb0') + record('B', 1, '<wire:set field="missing" fixed="0"/>', extends='A'),
        ]
        for records in cases:
            with self.subTest(records=records), self.assertRaises(ValueError):
                self.load(records)

    def test_fom_container_length_must_match_wire_layout(self):
        invalid = record('Invalid', 1, '<wire:field name="value" bitOffset="0" bitLength="16"/>',
                         bitNumbering='msb0').replace('sizeBits="8"', 'sizeBits="16"')
        with self.assertRaises(ValueError):
            self.load(invalid)


if __name__ == '__main__':
    unittest.main()
