import unittest

from scapy.packet import Packet

from sim_env.protocols.link16.codec import (
    Link16Codec,
    Link16ContinuationWord,
    Link16ExtensionWord,
    Link16Frame,
    Link16Header,
    Link16InitialWord,
    Link16WordFormat,
)


class Link16CodecTests(unittest.TestCase):
    def test_scapy_packet_can_be_parsed_edited_and_rebuilt(self):
        word = Link16InitialWord(bytes.fromhex('08090000000000000000'))
        self.assertIsInstance(word, Packet)
        self.assertEqual((word.label, word.sublabel, word.message_length_indicator), (2, 2, 2))
        word.label = 3
        self.assertEqual(bytes(word), bytes.fromhex('0c090000000000000000'))
        self.assertEqual(Link16InitialWord(bytes(word)), word)
        expected_frame = b'\x00' * 6 + bytes.fromhex('0c090000000000000000')
        self.assertEqual(Link16Codec.encode(Link16Frame(Link16Header(), (word,))), expected_frame)
        overridden = Link16InitialWord(bytes.fromhex('08090000000000000000'), label=3)
        self.assertEqual(overridden.label, 3)
        self.assertEqual(Link16Codec.encode(Link16Frame(Link16Header(), (overridden,))), expected_frame)
        self.assertEqual(bytes(overridden), bytes.fromhex('0c090000000000000000'))

    def test_scapy_packet_rejects_invalid_fields_and_truncation(self):
        invalid = (
            Link16Header(source_track_number=1 << 15),
            Link16Header(padding=1),
            Link16InitialWord(word_format=Link16WordFormat.Extension),
            Link16ExtensionWord(padding=1),
        )
        for packet in invalid:
            with self.subTest(packet=type(packet).__name__), self.assertRaises(ValueError):
                bytes(packet)
        for packet_type, payload in (
            (Link16Header, b'\x00' * 5),
            (Link16InitialWord, b'\x00' * 9),
            (Link16InitialWord, b'\x02' + b'\x00' * 9),
            (Link16ExtensionWord, b'\x02' + b'\x00' * 8 + b'\x80'),
        ):
            with self.subTest(packet_type=packet_type.__name__), self.assertRaises(ValueError):
                packet_type(payload)

    def test_header_matches_siso_bit_offsets(self):
        # SISO Table 9: fields start at bits 0, 3, 4 and 19.
        frame = Link16Frame(Link16Header(
            time_slot_type=3, relay_transmission_indicator=True,
            source_track_number=0x0123, secure_data_unit_serial_number=0x1234,
        ))
        expected = bytes.fromhex('3b12a0910000')
        self.assertEqual(Link16Codec.encode(frame), expected)
        self.assertEqual(Link16Codec.decode(expected), frame)
        self.assertEqual(bytes(frame.header), expected)
        self.assertEqual(Link16Header(expected), frame.header)

    def test_empty_information_fields_keep_word_headers(self):
        # The generic I/E/C layout does not assert a valid PPLI payload.
        frame = Link16Frame(Link16Header(source_track_number=9), (
            Link16InitialWord(label=2, sublabel=2, message_length_indicator=2),
            Link16ExtensionWord(),
            Link16ContinuationWord(continuation_label=1),
        ))
        expected = bytes.fromhex(
            '900000000000'
            '08090000000000000000'
            '02000000000000000000'
            '05000000000000000000'
        )
        self.assertEqual(Link16Codec.encode(frame), expected)
        self.assertEqual(Link16Codec.decode(expected), frame)
        self.assertEqual(frame.words[0].word_format, Link16WordFormat.Initial)
        self.assertEqual(frame.words[1].word_format, Link16WordFormat.Extension)
        self.assertEqual(frame.words[2].word_format, Link16WordFormat.Continuation)

    def test_opaque_information_and_parity_have_known_wire_values(self):
        frame = Link16Frame(Link16Header(), (
            Link16InitialWord(label=2, sublabel=2, message_length_indicator=2, information=1, parity=1),
            Link16ExtensionWord(information=1, parity=2),
            Link16ContinuationWord(continuation_label=1, information=1, parity=4),
        ))
        expected = bytes.fromhex(
            '000000000000'
            '08290000000000004000'
            '06000000000000008000'
            '85000000000000000001'
        )
        self.assertEqual(Link16Codec.encode(frame), expected)
        self.assertEqual(Link16Codec.decode(expected), frame)
        self.assertEqual(len(expected), 36)

    def test_maximum_field_values_leave_padding_zero(self):
        header = Link16Header(
            time_slot_type=7, relay_transmission_indicator=True,
            source_track_number=(1 << 15) - 1, secure_data_unit_serial_number=(1 << 16) - 1,
        )
        self.assertEqual(Link16Codec.encode(Link16Frame(header)), bytes.fromhex('ffffffff0700'))
        words = (
            (Link16InitialWord(
                label=31, sublabel=7, message_length_indicator=7,
                information=(1 << 57) - 1, parity=31,
            ), 'fcffffffffffffffff07'),
            (Link16ExtensionWord(information=(1 << 68) - 1, parity=31), 'feffffffffffffffff07'),
            (Link16ContinuationWord(
                continuation_label=31, information=(1 << 63) - 1, parity=31,
            ), 'fdffffffffffffffff07'),
        )
        for word, hex_value in words:
            with self.subTest(word=word):
                frame = Link16Frame(Link16Header(), (word,))
                expected = b'\x00' * 6 + bytes.fromhex(hex_value)
                self.assertEqual(Link16Codec.encode(frame), expected)
                self.assertEqual(Link16Codec.decode(expected), frame)

    def test_no_statement_word_and_empty_word_sequence(self):
        empty = Link16Frame(Link16Header())
        self.assertEqual(Link16Codec.encode(empty), b'\x00' * 6)
        self.assertEqual(Link16Codec.decode(b'\x00' * 6), empty)
        frame = Link16Frame(Link16Header(), (Link16InitialWord(label=31, sublabel=7),))
        self.assertEqual(Link16Codec.encode(frame)[6:], bytes.fromhex('fc030000000000000000'))

    def test_encode_rejects_values_outside_unsigned_fields(self):
        frames = [
            Link16Frame(Link16Header(source_track_number=-1)),
            Link16Frame(Link16Header(source_track_number=1 << 15)),
            Link16Frame(Link16Header(relay_transmission_indicator=2)),
            Link16Frame(Link16Header(), (Link16InitialWord(label=32, sublabel=0),)),
            Link16Frame(Link16Header(), (Link16InitialWord(label=0, sublabel=8),)),
            Link16Frame(Link16Header(), (
                Link16InitialWord(label=0, sublabel=0, message_length_indicator=8),
            )),
            Link16Frame(Link16Header(), (Link16InitialWord(label=0, sublabel=0, information=1 << 57),)),
            Link16Frame(Link16Header(), (Link16ExtensionWord(information=1 << 68),)),
            Link16Frame(Link16Header(), (Link16ContinuationWord(continuation_label=32),)),
            Link16Frame(Link16Header(), (
                Link16ContinuationWord(continuation_label=0, information=1 << 63),
            )),
            Link16Frame(Link16Header(), (Link16ExtensionWord(parity=32),)),
        ]
        for frame in frames:
            with self.subTest(frame=frame), self.assertRaisesRegex(ValueError, 'unsigned'):
                Link16Codec.encode(frame)

    def test_decode_rejects_truncation_reserved_format_and_nonzero_padding(self):
        malformed = (b'', b'\x00' * 5, b'\x00' * 7, b'\x00' * 15,
                     b'\x00' * 6 + b'\x03' + b'\x00' * 9,
                     bytes.fromhex('000000000080'), b'\x00' * 15 + b'\x80')
        for payload in malformed:
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                Link16Codec.decode(payload)


if __name__ == '__main__':
    unittest.main()
