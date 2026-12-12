"""Physical control frames, including an independently constructed wire vector."""
import struct
import unittest
from unittest.mock import patch
import zlib
from ipaddress import IPv4Address, ip_address

from scapy.layers.inet import IP, UDP
from scapy.layers.l2 import Ether

from hla import HLAbyte
from sim_env.protocols.olsrv2 import codec
from sim_env.protocols.olsrv2.config import OLSRv2Config
from sim_env.protocols.olsrv2.message import (
    ControlFrame, HelloMessage, ManetMessage, ManetPacket, MessageTLVBlock, TCMessage, TLV, TLVBlock, ValidityTimeTLV,
)
from sim_env.protocols.olsrv2.topology import Topology


VECTOR = bytes.fromhex(
    '01005e00006d0200000000010800450000230001400001118f5b'
    '0a000001e000006d010d010d000f0a4800000300060000'
    '00000000000000000000003bd2dd98'
)


def fcs(body):
    return body + struct.pack('<I', zlib.crc32(body))


def changed(offset, value):
    body = bytearray(VECTOR[:-4])
    body[offset:offset + len(value)] = value
    # Repair outer checksums so each case exercises its intended boundary.
    body[24:26] = b'\0\0'
    words = struct.unpack('!10H', body[14:34])
    total = sum(words)
    total = (total & 65535) + (total >> 16)
    total = (total & 65535) + (total >> 16)
    body[24:26] = struct.pack('!H', (~total) & 65535)
    return fcs(bytes(body))


class TransportTests(unittest.TestCase):
    def setUp(self):
        codec.decode_frame.cache_clear()
        self.addCleanup(codec.decode_frame.cache_clear)

    def encode(self, messages, *, source_ip='10.0.0.1'):
        return codec.encode_frame(ControlFrame.from_packet(
            ManetPacket(messages=messages),
            source_ip=source_ip,
            source_mac='02:00:00:00:00:01',
            destination_ip=IPv4Address('224.0.0.109'),
            destination_mac='01:00:5e:00:00:6d',
            control_port=269,
        ))

    def test_encoding_does_not_decode_or_populate_cache(self):
        node = Topology(originator='10.0.0.1')
        node.add_interface('radio', ['10.0.0.1'], now=0)
        hello = node.prepare_hello('radio', now=0)
        with patch.object(ControlFrame, 'dissect', side_effect=AssertionError('unexpected frame decode')):
            payload, = codec.encode_frames(
                [hello], mtu=1500, source_ip=node.originator,
                source_mac='02:00:00:00:00:01', config=OLSRv2Config(),
            )
        self.assertEqual(codec.decode_frame.cache_info().currsize, 0)
        hello.originator = ip_address('10.0.0.9')
        frame = codec.decode_frame(payload)
        self.assertEqual(frame.original, payload)
        self.assertEqual(bytes(frame), payload)
        message, = frame[ManetPacket].messages
        self.assertIsInstance(message, HelloMessage)
        self.assertEqual(message.originator, node.originator)

    def test_cache_is_keyed_by_entire_frame(self):
        first = codec.decode_frame(self.encode([HelloMessage()]))
        second = codec.decode_frame(self.encode([HelloMessage()], source_ip='10.0.0.2'))
        self.assertEqual(first[IP].src, '10.0.0.1')
        self.assertEqual(second[IP].src, '10.0.0.2')
        self.assertIsNot(first, second)

    def test_only_valid_frames_are_cached(self):
        with patch.object(codec, '_validate_frame', wraps=codec._validate_frame) as check:
            first = codec.decode_frame(VECTOR)
            self.assertIs(first, codec.decode_frame(VECTOR))
            check.assert_called_once_with(first)
        corrupt = VECTOR[:-1] + bytes([VECTOR[-1] ^ 1])
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, 'invalid Ethernet FCS'):
                codec.decode_frame(corrupt)
        self.assertEqual(codec.decode_frame.cache_info().currsize, 1)

    def test_forwarded_tc_with_hop_dependent_time(self):
        original = TCMessage(
            originator=ip_address('10.0.0.1'), seq_num=7, hop_limit=3, hop_count=0,
            tlv_block=MessageTLVBlock(tlvs=[ValidityTimeTLV(value=bytes((0, 1, 8)))]),
        )
        payload = self.encode([original.forwarded()], source_ip='10.0.0.2')
        tc, = codec.decode_frame(payload)[ManetPacket].messages
        self.assertEqual((tc.hop_count, tc.hop_limit, tc.validity), (1, 2, 2 / 1024))
        self.assertEqual(original.hop_count, 0)

    def test_control_cache_evicts_least_recent_payload(self):
        payloads = [
            self.encode([ManetMessage(message_type=200, seq_num=i)])
            for i in range(257)
        ]
        first = codec.decode_frame(payloads[0])
        second = codec.decode_frame(payloads[1])
        for payload in payloads[2:256]:
            codec.decode_frame(payload)
        self.assertIs(codec.decode_frame(payloads[0]), first)
        codec.decode_frame(payloads[256])
        self.assertIs(codec.decode_frame(payloads[0]), first)
        self.assertIsNot(codec.decode_frame(payloads[1]), second)
        self.assertEqual(codec.decode_frame.cache_info().currsize, 256)

    def test_frame_decoded_from_openrti_parameter(self):
        parameter = bytearray(HLAbyte.encode(VECTOR))
        frame = codec.decode_frame(HLAbyte.decode(parameter))
        self.assertEqual(frame[IP].src, '10.0.0.1')

    def test_independent_minimum_frame_vector(self):
        self.assertEqual(self.encode([ManetMessage(message_type=0)]), VECTOR)
        frame = codec.decode_frame(VECTOR)
        (message,) = frame[ManetPacket].messages
        self.assertEqual(message.message_type, 0)
        self.assertIsInstance(frame, ControlFrame)
        self.assertEqual(frame[IP].src, '10.0.0.1')
        self.assertEqual(frame[ManetPacket].original, bytes.fromhex('00000300060000'))
        self.assertEqual(frame[IP].len, 35)
        self.assertEqual(frame[UDP].len, 15)

    def test_manet_dissection_is_local_to_control_frames(self):
        # Scapy normally dispatches UDP port 4754 to GRE.
        for port in (269, 4754):
            with self.subTest(port=port):
                payload = changed(34, struct.pack('!HHHH', port, port, 15, 0))
                self.assertNotIn(ManetPacket, Ether(payload))
                frame = codec.decode_frame(payload)
                self.assertEqual(frame[UDP].dport, port)
                self.assertIsInstance(frame[UDP].payload, ManetPacket)
                self.assertEqual(bytes(frame), payload)

    def test_invalid_physical_and_header_boundaries(self):
        cases = [VECTOR[:-1], VECTOR + b'\0', b'',
                 VECTOR[:20] + bytes([VECTOR[20] ^ 1]) + VECTOR[21:],
                 changed(12, b'\x86\xdd'),
                 changed(14, b'\x46'), changed(16, b'\0\x22'),
                 changed(20, b'\x20\0'), changed(20, b'\0\x01'),
                 changed(23, b'\x06'),
                 changed(38, b'\0\x0e'), changed(40, b'\0\x01')]
        for payload in cases:
            with self.subTest(payload=payload.hex()), self.assertRaises(ValueError):
                codec.decode_frame(payload)
            self.assertEqual(codec.decode_frame.cache_info().currsize, 0)

    def test_zero_udp_checksum_and_nonzero_padding_are_legal(self):
        payload = changed(40, b'\0\0')
        frame = codec.decode_frame(payload)
        self.assertEqual(frame[UDP].chksum, 0)
        body = bytearray(payload[:-4])
        body[-1] = 123
        frame = codec.decode_frame(fcs(bytes(body)))
        self.assertEqual(frame[ManetPacket].original, bytes.fromhex('00000300060000'))

    def test_ip_checksum_and_malformed_manet(self):
        body = bytearray(VECTOR[:-4])
        body[24] ^= 1
        payload = fcs(bytes(body))
        with self.assertRaisesRegex(ValueError, 'invalid IPv4 checksum'):
            codec.decode_frame(payload)
        self.assertEqual(codec.decode_frame.cache_info().currsize, 0)
        body = bytearray(changed(40, b'\0\0')[:-4])
        body[42] = 0xf0  # Unsupported RFC 5444 version.
        with self.assertRaises(ValueError):
            codec.decode_frame(fcs(bytes(body)))

    def test_unknown_message_and_unknown_tlv_survive_transport(self):
        messages = [ManetMessage(message_type=201),
                    ManetMessage(message_type=0, tlv_block=TLVBlock(tlvs=[TLV(type=250)]))]
        frame = codec.decode_frame(self.encode(messages))
        decoded = frame[ManetPacket].messages
        self.assertEqual(decoded[0].message_type, 201)
        self.assertEqual(decoded[1].tlv_block.tlvs[0].type, 250)
