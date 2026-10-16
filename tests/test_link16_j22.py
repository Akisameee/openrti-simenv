import unittest
from unittest.mock import patch

from scapy.fields import PacketField
from scapy.packet import Packet

from sim_env.protocols.packet import FastPacket

from sim_env.protocols.link16.codec import (
    Link16Codec, Link16ContinuationWord, Link16ExtensionWord,
    Link16Frame, Link16Header, Link16InitialWord,
)
from sim_env.protocols.link16.messages import (
    J22AirPPLI, J22ContinuationWord1, J22ExtensionWord0, J22InitialWord,
)


class J22AirPPLITests(unittest.TestCase):
    def test_project_layout_has_known_field_offsets(self):
        # Project-defined business offsets, not a MIL-STD-6016 golden message.
        message = J22AirPPLI(
            initial=J22InitialWord(track_number=9),
            extension=J22ExtensionWord0(latitude_code=1, longitude_code=1, altitude_code=1),
            continuation=J22ContinuationWord1(),
        )
        frame = Link16Frame(Link16Header(source_track_number=9), message.words)
        expected = bytes.fromhex(
            '900000000000'
            '08290100000000000000'
            '06000002000002000000'
            '05000000000000000000'
        )
        self.assertEqual(Link16Codec.encode(frame), expected)
        self.assertEqual(J22AirPPLI.from_words(Link16Codec.decode(expected).words), message)
        self.assertEqual(len(expected), 36)

    def test_scapy_field_edit_keeps_the_wire_offset(self):
        word = J22ExtensionWord0(bytes.fromhex('06000002000002000000'))
        self.assertEqual((word.latitude_code, word.longitude_code, word.altitude_code), (1, 1, 1))
        word.latitude_code = 2
        self.assertEqual(bytes(word), bytes.fromhex('0a000002000002000000'))

    def test_specialized_defaults_do_not_change_generic_words(self):
        self.assertEqual((Link16InitialWord().label, Link16InitialWord().sublabel), (0, 0))
        self.assertEqual(Link16InitialWord().message_length_indicator, 0)
        self.assertEqual(Link16ContinuationWord().continuation_label, 0)
        self.assertEqual(bytes(J22InitialWord()), bytes.fromhex('08090000000000000000'))
        self.assertEqual(bytes(J22ContinuationWord1()), bytes.fromhex('05000000000000000000'))

    def test_unknown_position_values_have_known_codes(self):
        message = J22AirPPLI.from_position(track_number=9)
        self.assertEqual(bytes(message.extension), bytes.fromhex('feffffffffffffff0100'))
        self.assertIsNone(message.lat)
        self.assertIsNone(message.lon)
        self.assertIsNone(message.alt)
        restored = J22AirPPLI.from_words(message.words)
        self.assertEqual(restored.track_number, 9)
        self.assertIsNone(restored.lat)
        self.assertIsNone(restored.lon)
        self.assertIsNone(restored.alt)

    def test_coordinate_endpoints_and_altitude_boundaries(self):
        for lat, lon, alt, expected_codes in (
            (-90.0, -180.0, -1000.0, (0, 0, 0)),
            (90.0, 180.0, 64534.0, ((1 << 23) - 2, (1 << 24) - 2, 65534)),
        ):
            with self.subTest(lat=lat, lon=lon, alt=alt):
                message = J22AirPPLI.from_position(track_number=9, lat=lat, lon=lon, alt=alt)
                self.assertEqual((message.extension.latitude_code, message.extension.longitude_code,
                                  message.extension.altitude_code), expected_codes)
                restored = J22AirPPLI.from_words(message.words)
                self.assertEqual((restored.lat, restored.lon, restored.alt), (lat, lon, alt))

    def test_position_roundtrip_stays_within_quantization_error(self):
        for lat, lon, alt in ((31.2304, 121.4737, 1234.4), (-33.8688, -151.2093, -432.6)):
            with self.subTest(lat=lat):
                message = J22AirPPLI.from_position(track_number=17, lat=lat, lon=lon, alt=alt)
                frame = Link16Frame(Link16Header(source_track_number=17), message.words)
                restored = J22AirPPLI.from_words(Link16Codec.decode(Link16Codec.encode(frame)).words)
                self.assertEqual(restored.track_number, 17)
                self.assertAlmostEqual(restored.lat, lat, delta=90 / ((1 << 23) - 2))
                self.assertAlmostEqual(restored.lon, lon, delta=180 / ((1 << 24) - 2))
                self.assertAlmostEqual(restored.alt, alt, delta=0.5)

    def test_partial_position_preserves_unknown_components(self):
        message = J22AirPPLI.from_position(track_number=0, lat=0.0)
        self.assertEqual(message.lat, 0.0)
        self.assertIsNone(message.lon)
        self.assertIsNone(message.alt)

    def test_position_rejects_out_of_range_or_nonfinite_values(self):
        for kwargs in (
            {'lat': -90.1}, {'lat': 90.1}, {'lon': -180.1}, {'lon': 180.1},
            {'alt': -1000.1}, {'alt': 64534.1},
            {'lat': float('nan')}, {'lon': float('inf')}, {'alt': float('-inf')},
            {'track_number': -1}, {'track_number': 1 << 15},
        ):
            values = {'track_number': 9, **kwargs}
            with self.subTest(values=values), self.assertRaises(ValueError):
                J22AirPPLI.from_position(**values)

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
            with self.subTest(word_count=len(words)), self.assertRaises(ValueError):
                J22AirPPLI.from_words(words)

    def test_message_rejects_attached_payloads(self):
        word = J22InitialWord() / b'\x00'
        with self.assertRaises(ValueError):
            J22AirPPLI.from_words((word, J22ExtensionWord0(), J22ContinuationWord1()))

    def test_reserved_information_and_parity_are_preserved(self):
        message = J22AirPPLI(
            initial=J22InitialWord(track_number=9, reserved=1 << 41, parity=1),
            extension=J22ExtensionWord0(reserved=17, parity=2),
            continuation=J22ContinuationWord1(reserved=(1 << 62) + 7, parity=4),
        )
        frame = Link16Frame(Link16Header(), message.words)
        restored = J22AirPPLI.from_words(Link16Codec.decode(Link16Codec.encode(frame)).words)
        self.assertEqual(restored, message)
        self.assertEqual((restored.initial.reserved, restored.extension.reserved,
                          restored.continuation.reserved), (1 << 41, 17, (1 << 62) + 7))


class CompiledLink16MessageTests(unittest.TestCase):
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
        class OtherInitialWord(Link16InitialWord):
            label = 3
            sublabel = 1
            constant_fields = Link16InitialWord.constant_fields + ('label', 'sublabel')

        with patch.dict(Link16Codec._message_types), patch.dict(Link16Codec._frame_types):
            @Link16Codec.register_message(3, 1)
            class OtherMessage(FastPacket):
                fields_desc = [PacketField('initial', OtherInitialWord(), OtherInitialWord)]

            expected = Link16Codec.encode(Link16Frame(
                Link16Header(source_track_number=2), (OtherInitialWord(information=123),)))
            with patch.object(Packet, '__init__', side_effect=AssertionError('Packet constructed')):
                payload = Link16Codec.encode_message(OtherMessage,
                    header={'source_track_number': 2}, message={'initial': {'information': 123}})
                packet_type, decoded = Link16Codec.decode_message(payload)
            self.assertEqual(payload, expected)
            self.assertIs(packet_type, OtherMessage)
            self.assertEqual(decoded['message']['initial']['information'], 123)

    def test_registration_requires_fixed_dispatch_identifiers(self):
        class MutableInitialWord(Link16InitialWord):
            label = 30
            sublabel = 7

        class MutableMessage(FastPacket):
            fields_desc = [PacketField('initial', MutableInitialWord(), MutableInitialWord)]

        with patch.dict(Link16Codec._message_types, clear=True), patch.dict(Link16Codec._frame_types, clear=True):
            with self.assertRaisesRegex(ValueError, 'constant_fields'):
                Link16Codec.register_message(30, 7)(MutableMessage)

        class FixedInitialWord(MutableInitialWord):
            constant_fields = Link16InitialWord.constant_fields + ('label', 'sublabel')

        class WrongDefaultMessage(FastPacket):
            fields_desc = [PacketField('initial', FixedInitialWord(label=29), FixedInitialWord)]

        with patch.dict(Link16Codec._message_types, clear=True), patch.dict(Link16Codec._frame_types, clear=True):
            with self.assertRaisesRegex(ValueError, 'does not match'):
                Link16Codec.register_message(30, 7)(WrongDefaultMessage)

    def test_compiled_path_rejects_invalid_word_identifiers_and_lengths(self):
        payload = Link16Codec.encode_message(J22AirPPLI, header={},
                                             message=J22AirPPLI.position_fields(1, lat=0, lon=0, alt=0))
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
