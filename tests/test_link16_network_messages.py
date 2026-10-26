import unittest
from unittest.mock import patch

from scapy.packet import Packet

from sim_env.protocols.link16.codec import Link16Codec
from sim_env.protocols.link16.messages import (
    J00InitialEntry, J02NetworkTimeUpdate, J03TimeSlotAssignment,
    J10ConnectivityInterrogation, J11ConnectivityStatus, J14CommunicantStatus,
    J22AirPPLI, formats,
)


# Independent vectors for the project layout, not MIL-STD-6016 conformance vectors.
TIME_FIELDS = {
    'network_time_seconds': 1, 'network_time_fraction': 1 << 31, 'time_quality': 15,
}
CASES = (
    (J00InitialEntry, {
        'initial': {'time_slot_number': 192, 'epoch_number': 0},
        'extension': TIME_FIELDS,
    }, '00041800000000000000' '06000000000000003e00'),
    (J02NetworkTimeUpdate, {
        'extension': TIME_FIELDS,
    }, '00050000000000000000' '06000000000000003e00'),
    (J03TimeSlotAssignment, {
        'initial': {
            'addressee_track_number': 2, 'action': 1, 'slot_direction': 1,
            'npg_number': 5, 'net_number': 3,
        },
        'extension': {'slot_set': 1, 'slot_index': 2, 'recurrence_rate_number': 6},
    }, '80450070810100000000' '26003000000000000000'),
    (J10ConnectivityInterrogation, {
        'initial': {
            'addressee_track_number': 2, 'addressed': 1, 'interrogation_id': 3,
            'max_hops': 2,
        },
    }, '04400070004000000000'),
    (J11ConnectivityStatus, {
        'initial': {'addressee_track_number': 2, 'addressed': 1, 'interrogation_id': 3},
        'extension': {
            'track_number': 3, 'next_hop_track_number': 4, 'hop_count': 2, 'reachable': 1,
        },
    }, '84440070000000000000' '0e000800020100000000'),
    (J14CommunicantStatus, {
        'initial': {
            'track_number': 3, 'received_count': 2, 'expected_count': 4,
            'observation_interval_seconds': 12,
        },
    }, '04620020004000c00000'),
)


class Link16NetworkMessageTests(unittest.TestCase):
    def test_codec_exposes_complete_frame_sizes_and_word_counts(self):
        for message_type, size, words in ((J00InitialEntry, 26, 2), (J22AirPPLI, 36, 3)):
            with self.subTest(message=message_type.__name__):
                self.assertEqual(Link16Codec.frame_size(message_type), size)
                self.assertEqual(Link16Codec.word_count(message_type), words)
                self.assertEqual(len(Link16Codec.encode_message(message_type, header={}, message={})), size)

    def test_project_wire_vectors_and_scapy_roundtrip(self):
        for message_type, fields, wire in CASES:
            with self.subTest(message=message_type.__name__):
                expected = bytes.fromhex('900000000000' + wire)
                payload = Link16Codec.encode_message(
                    message_type, header={'source_track_number': 9}, message=fields,
                )
                self.assertEqual(payload, expected)
                packet_type, decoded = Link16Codec.decode_message(expected)
                self.assertIs(packet_type, message_type)
                self.assertEqual(decoded['header']['source_track_number'], 9)
                for word, supplied in fields.items():
                    for name, value in supplied.items():
                        self.assertEqual(decoded['message'][word][name], value)
                self.assertEqual(bytes(message_type(expected[6:])), expected[6:])
                frame_type = Link16Codec.frame_type(message_type)
                self.assertEqual(bytes(frame_type(expected)), expected)

    def test_all_types_dispatch_without_constructing_scapy_packets(self):
        with patch.object(Packet, '__init__', side_effect=AssertionError('Packet constructed')):
            for message_type, fields, wire in CASES:
                with self.subTest(message=message_type.__name__):
                    payload = Link16Codec.encode_message(message_type, header={}, message=fields)
                    self.assertEqual(payload[6:], bytes.fromhex(wire))
                    self.assertIs(Link16Codec.identify_message(payload), message_type)
                    self.assertIs(Link16Codec.decode_message(payload)[0], message_type)
            ppli = Link16Codec.encode_message(J22AirPPLI, header={}, message={})
            self.assertIs(Link16Codec.decode_message(ppli)[0], J22AirPPLI)

    def test_scapy_time_edit_preserves_fraction_bits(self):
        message = J00InitialEntry(bytes.fromhex(CASES[0][2]))
        message.extension.network_time_seconds = 2
        self.assertEqual(bytes(message), bytes.fromhex(
            '00041800000000000000' '0a000000000000003e00',
        ))
        self.assertEqual(message.extension.network_time_fraction, 1 << 31)

    def test_wrong_lengths_mli_and_padding_are_rejected(self):
        for message_type, fields, _ in CASES:
            payload = Link16Codec.encode_message(message_type, header={}, message=fields)
            wrong_mli, wrong_padding = bytearray(payload), bytearray(payload)
            wrong_mli[7] ^= 0x04
            wrong_padding[15] ^= 0x80
            for malformed in (payload[:-1], payload + b'\x00', bytes(wrong_mli), bytes(wrong_padding)):
                with self.subTest(message=message_type.__name__, payload=malformed), \
                        self.assertRaises(ValueError):
                    Link16Codec.decode_message(malformed)

    def test_time_station_and_count_fields_reject_overflow(self):
        for message_type, fields in (
            (J00InitialEntry, {'extension': {'network_time_fraction': 1 << 32}}),
            (J02NetworkTimeUpdate, {'extension': {'network_time_seconds': -1}}),
            (J03TimeSlotAssignment, {'initial': {'addressee_track_number': 1 << 15}}),
            (J03TimeSlotAssignment, {'extension': {'slot_index': 1 << 15}}),
            (J10ConnectivityInterrogation, {'initial': {'interrogation_id': 1 << 16}}),
            (J11ConnectivityStatus, {'extension': {'hop_count': 1 << 8}}),
            (J14CommunicantStatus, {'initial': {'received_count': 1 << 16}}),
        ):
            with self.subTest(message=message_type.__name__, fields=fields), self.assertRaises(ValueError):
                Link16Codec.encode_message(message_type, header={}, message=fields)

    def test_business_layouts_and_message_sizes_are_marked_project_defined(self):
        for message_type, _, _ in CASES:
            with self.subTest(message=message_type.__name__):
                for word_field in message_type.wire_fields.values():
                    self.assertTrue(any(source['confidence'] == 'project-defined'
                                        for source in word_field.sources))
                    word = formats.packets[word_field.packet_type]
                    for name, field in word.wire_fields.items():
                        if name in ('word_format', 'parity', 'padding', 'label', 'sublabel'):
                            continue
                        self.assertTrue(any(source['confidence'] == 'project-defined'
                                            for source in field.sources), (word.__name__, name))


if __name__ == '__main__':
    unittest.main()
