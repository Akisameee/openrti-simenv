from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from scapy.packet import Packet

from sim_env.protocols.link16 import codec
from sim_env.protocols.link16.codec import (
    Link16Codec, Link16ContinuationWord, Link16ExtensionWord,
    Link16Frame, Link16Header, Link16InitialWord,
)
from sim_env.protocols.link16.messages import (
    J22AirPPLI, J22ContinuationWord1, J22ExtensionWord0, J22InitialWord, formats,
)
from sim_env.protocols.xml_loader import load_packet_definitions


class J22AirPPLITests(unittest.TestCase):
    def test_project_layout_has_known_field_offsets(self):
        # Project-defined business offsets, not a MIL-STD-6016 golden message.
        message = J22AirPPLI(
            initial=J22InitialWord(track_number=9),
            extension=J22ExtensionWord0(latitude_code=1, longitude_code=1, altitude_code=1),
            continuation=J22ContinuationWord1(),
        )
        expected = bytes.fromhex(
            '900000000000'
            '08290100000000000000'
            '06000002000002000000'
            '05000000000000000000'
        )
        frame = Link16Frame(Link16Header(source_track_number=9),
                            (message.initial, message.extension, message.continuation))
        self.assertEqual(Link16Codec.encode(frame), expected)
        self.assertEqual(J22AirPPLI(expected[6:]), message)
        self.assertEqual(len(expected), 36)
        self.assertIs(formats.packets['J22AirPPLI'], J22AirPPLI)

    def test_scapy_field_edit_keeps_the_wire_offset(self):
        word = J22ExtensionWord0(bytes.fromhex('06000002000002000000'))
        self.assertEqual((word.latitude_code, word.longitude_code, word.altitude_code), (1, 1, 1))
        word.latitude_code = 2
        self.assertEqual(bytes(word), bytes.fromhex('0a000002000002000000'))

    def test_specialized_defaults_do_not_change_generic_words(self):
        self.assertTrue(issubclass(J22InitialWord, Link16InitialWord))
        self.assertEqual((Link16InitialWord().label, Link16InitialWord().sublabel), (0, 0))
        self.assertEqual(Link16InitialWord().message_length_indicator, 0)
        self.assertEqual(Link16ContinuationWord().continuation_label, 0)
        self.assertEqual(bytes(J22InitialWord()), bytes.fromhex('08090000000000000000'))
        self.assertEqual(bytes(J22ContinuationWord1()), bytes.fromhex('05000000000000000000'))

    def test_unknown_position_values_have_known_codes(self):
        self.assertEqual(bytes(J22ExtensionWord0()), bytes.fromhex('feffffffffffffff0100'))
        restored = J22AirPPLI.decode_fields(J22AirPPLI.encode_fields(initial={'track_number': 9}))
        self.assertEqual(restored['initial']['track_number'], 9)
        self.assertEqual(restored['extension'], {
            'padding': 0, 'parity': 0, 'reserved': 0, 'altitude_code': 65535,
            'longitude_code': (1 << 24) - 1, 'latitude_code': (1 << 23) - 1, 'word_format': 2,
        })

    def test_message_rejects_wrong_word_count_and_identifiers(self):
        for words in (
            (), (Link16InitialWord(),),
            (Link16InitialWord(label=2, sublabel=3, message_length_indicator=2),
             Link16ExtensionWord(), Link16ContinuationWord(continuation_label=1)),
            (Link16InitialWord(label=2, sublabel=2, message_length_indicator=1),
             Link16ExtensionWord(), Link16ContinuationWord(continuation_label=1)),
            (Link16InitialWord(label=2, sublabel=2, message_length_indicator=2),
             Link16ExtensionWord(), Link16ContinuationWord(continuation_label=0)),
            (J22InitialWord(), J22ContinuationWord1(), J22ExtensionWord0()),
            (J22InitialWord(), J22ExtensionWord0(), J22ContinuationWord1(), J22InitialWord()),
        ):
            payload = b''.join(bytes(word) for word in words)
            with self.subTest(word_count=len(words)), self.assertRaises(ValueError):
                J22AirPPLI.decode_fields(payload)

    def test_message_rejects_attached_payloads(self):
        message = J22AirPPLI(initial=J22InitialWord() / b'\x00')
        with self.assertRaises(ValueError):
            bytes(message)

    def test_reserved_information_and_parity_are_preserved(self):
        message = J22AirPPLI(
            initial=J22InitialWord(track_number=9, reserved=1 << 41, parity=1),
            extension=J22ExtensionWord0(reserved=17, parity=2),
            continuation=J22ContinuationWord1(reserved=(1 << 62) + 7, parity=4),
        )
        restored = J22AirPPLI(bytes(message))
        self.assertEqual(restored, message)
        self.assertEqual((restored.initial.reserved, restored.extension.reserved,
                          restored.continuation.reserved), (1 << 41, 17, (1 << 62) + 7))


class CompiledLink16MessageTests(unittest.TestCase):
    def load_formats(self, extra):
        path = Path(__file__).resolve().parents[1] / 'sim_env/protocols/link16/format.xml'
        tree = ET.parse(path)
        records = tree.getroot().find(
            '{http://standards.ieee.org/IEEE1516-2010}dataTypes/'
            '{http://standards.ieee.org/IEEE1516-2010}fixedRecordDataTypes',
        )
        records.extend(ET.fromstring(f'''
            <types xmlns="http://standards.ieee.org/IEEE1516-2010" xmlns:wire="urn:openrti-simenv:wire">
                {extra}
            </types>'''))
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'format.xml'
            tree.write(path)
            return load_packet_definitions(path, module=__name__)

    def test_whole_nested_frame_has_the_existing_known_wire_vector(self):
        expected = bytes.fromhex(
            '900000000000'
            '08290100000000000000'
            '06000002000002000000'
            '05000000000000000000'
        )
        fields = {
            'initial': {'track_number': 9},
            'extension': {'latitude_code': 1, 'longitude_code': 1, 'altitude_code': 1},
        }
        payload = Link16Codec.encode_message(J22AirPPLI,
            header={'source_track_number': 9}, message=fields)
        self.assertEqual(payload, expected)
        packet_type, decoded = Link16Codec.decode_message(payload)
        self.assertIs(packet_type, J22AirPPLI)
        self.assertEqual(decoded['header']['source_track_number'], 9)
        self.assertEqual(decoded['message']['extension']['latitude_code'], 1)
        frame_type = Link16Codec.frame_type(J22AirPPLI)
        parsed = frame_type(payload)
        self.assertEqual(parsed.message.initial.track_number, 9)
        self.assertEqual(bytes(parsed), expected)
        parsed.message.extension.latitude_code = 2
        self.assertEqual(bytes(parsed)[16:26], bytes.fromhex('0a000002000002000000'))

    def test_another_registered_message_uses_the_same_codec(self):
        definitions = self.load_formats('''
            <fixedRecordData><name>OtherInitialWord</name><encoding>HLAfixedRecord</encoding>
                <field><name>Data</name><dataType>OctetArray10</dataType></field>
                <wire:layout extends="Link16InitialWord">
                    <wire:set field="label" fixed="3"/><wire:set field="sublabel" fixed="1"/>
                </wire:layout>
            </fixedRecordData>
            <fixedRecordData><name>OtherMessage</name><encoding>HLAfixedRecord</encoding>
                <field><name>Data</name><dataType>OctetArray10</dataType></field>
                <wire:layout bitNumbering="msb0" message="true">
                    <wire:field name="initial" type="OtherInitialWord" bitOffset="0" bitLength="80"/>
                </wire:layout>
            </fixedRecordData>
        ''')
        other = definitions.packets['OtherMessage']
        with patch.object(codec, 'Link16InitialWord', definitions.packets['Link16InitialWord']), \
                patch.dict(Link16Codec._message_types, clear=True), \
                patch.dict(Link16Codec._frame_types, clear=True):
            for packet_type in definitions.packets.values():
                if packet_type.wire_message:
                    Link16Codec._register_message(packet_type)
            expected = bytes.fromhex('2000000000008c600f00000000000000')
            with patch.object(Packet, '__init__', side_effect=AssertionError('Packet constructed')):
                payload = Link16Codec.encode_message(other,
                    header={'source_track_number': 2}, message={'initial': {'information': 123}})
                packet_type, decoded = Link16Codec.decode_message(payload)
                j22 = definitions.packets['J22AirPPLI']
                j22_payload = Link16Codec.encode_message(j22, header={}, message={})
                self.assertIs(Link16Codec.decode_message(j22_payload)[0], j22)
            self.assertEqual(payload, expected)
            self.assertIs(packet_type, other)
            self.assertEqual(decoded['message']['initial']['information'], 123)

    def test_registration_requires_fixed_dispatch_identifiers(self):
        definitions = self.load_formats('''
            <fixedRecordData><name>MutableMessage</name><encoding>HLAfixedRecord</encoding>
                <field><name>Data</name><dataType>OctetArray10</dataType></field>
                <wire:layout bitNumbering="msb0" message="true">
                    <wire:field name="initial" type="Link16InitialWord" bitOffset="0" bitLength="80"/>
                </wire:layout>
            </fixedRecordData>
        ''')
        with patch.object(codec, 'Link16InitialWord', definitions.packets['Link16InitialWord']), \
                patch.dict(Link16Codec._message_types), patch.dict(Link16Codec._frame_types):
            with self.assertRaisesRegex(ValueError, 'constant_fields'):
                Link16Codec._register_message(definitions.packets['MutableMessage'])
            with self.assertRaisesRegex(ValueError, 'already registered'):
                Link16Codec._register_message(definitions.packets['J22AirPPLI'])

    def test_compiled_path_rejects_invalid_word_identifiers_and_lengths(self):
        payload = Link16Codec.encode_message(J22AirPPLI, header={}, message={'initial': {'track_number': 1}})
        for offset, mask in ((5, 0x80), (7, 0x04), (16, 0x01), (26, 0x04)):
            malformed = bytearray(payload)
            malformed[offset] ^= mask
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                Link16Codec.decode_message(bytes(malformed))
        for malformed in (b'', payload[:-1], payload + b'\x00'):
            with self.subTest(length=len(malformed)), self.assertRaises(ValueError):
                Link16Codec.decode_message(malformed)
        with self.assertRaises(ValueError):
            Link16Codec.encode_message(J22AirPPLI, header={}, message={'initial': {'label': 3}})


if __name__ == '__main__':
    unittest.main()
