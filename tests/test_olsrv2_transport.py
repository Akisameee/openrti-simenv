"""Physical control frames, including an independently constructed wire vector."""
import struct
import unittest
from unittest.mock import patch
import zlib
from ipaddress import IPv4Address, ip_address

from hla import HLAbyte
from sim_env.protocols.olsrv2.codec import OLSRv2Codec
from sim_env.protocols.olsrv2.message import ControlFrame, HelloMessage, ManetMessage, ManetPacket, TCMessage, TLV, TLVBlock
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
        self.enterContext(patch.object(OLSRv2Codec, '_control_caches', {}))
        self.codec = OLSRv2Codec()

    def encode(self, messages, *, source_ip='10.0.0.1'):
        return self.codec.encode_frame(ControlFrame.from_packet(
            ManetPacket(messages=messages),
            source_ip=source_ip,
            source_mac='02:00:00:00:00:01',
            destination_ip=IPv4Address('224.0.0.109'),
            destination_mac='01:00:5e:00:00:6d',
            control_port=269,
        ))

    def test_control_decode_uses_wire_image(self):
        message = ManetMessage(message_type=0, tlv_block=TLVBlock(
            tlvs=[TLV(type=254, flags=0x11, value=b'x' * 32)]))
        payload = self.encode([message])
        message.message_type = 255
        frame = self.codec.decode_frame(payload)
        self.codec.validate_frame(frame)
        (decoded,) = frame.messages
        self.assertEqual(frame.ip.src, '10.0.0.1')
        self.assertEqual(decoded.message_type, 0)
        self.assertEqual(decoded.size, decoded.wire_size)
        self.assertEqual(decoded.tlv_block.tlvs[0].flags, 0x10)

        decoded.message_type = 255
        (fresh,) = self.codec.decode_frame(payload).messages
        self.assertEqual(fresh.message_type, 0)

    def test_control_cache_reuses_wire_and_contents_across_codecs(self):
        time = TLVBlock(tlvs=[TLV(type=1, value=b'\x64')])
        messages = [ManetMessage(message_type=0, tlv_block=time),
                    ManetMessage(message_type=1, originator=b'\x0a\x00\x00\x01', seq_num=7,
                                 hop_limit=3, hop_count=0, tlv_block=time),
                    ManetMessage(message_type=0), ManetMessage(message_type=201)]
        first, second = [
            self.encode(messages, source_ip=source)
            for source in ('10.0.0.1', '10.0.0.2')
        ]
        first_frame = self.codec.decode_frame(first, copy=False)
        original = first_frame.messages
        self.assertEqual(first_frame.ip.src, '10.0.0.1')
        self.assertEqual(len(original), 4)
        self.assertIsInstance(original[0], HelloMessage)
        self.assertIsInstance(original[1], TCMessage)
        self.assertIs(type(original[2]), ManetMessage)
        self.assertIs(type(original[3]), ManetMessage)
        self.assertEqual(self.codec.update_message(original[1], hop_limit=2, hop_count=1).hop_limit, 2)

        second_frame = OLSRv2Codec().decode_frame(second, copy=False)
        self.assertEqual(second_frame.ip.src, '10.0.0.2')
        self.assertIs(original, second_frame.messages)
        self.assertIs(first_frame.manet.underlayer, first_frame.udp)
        self.assertIs(second_frame.manet.underlayer, second_frame.udp)
        self.assertEqual(original[1].hop_limit, 3)

        different_metric = OLSRv2Codec(metric_type=1).decode_frame(second, copy=False).messages
        self.assertIsNot(original, different_metric)
        self.assertEqual(different_metric[0].metric_type, 1)

    def test_encode_seeds_control_cache_with_prepared_data_and_owned_wire_image(self):
        topology = Topology(originator='10.0.0.1')
        topology.add_interface('radio', ['10.0.0.1'], now=0)
        hello = topology.prepare_hello('radio', now=0)
        with patch.object(ManetPacket, 'from_bytes', side_effect=AssertionError('already prepared')):
            payload = self.encode([hello])
        hello.originator = ip_address('10.0.0.9')

        receiver = OLSRv2Codec()
        with patch.object(ManetPacket, 'from_bytes', side_effect=AssertionError('already cached')):
            frame = receiver.decode_frame(payload, copy=False)
        receiver.validate_frame(frame)
        (decoded,) = frame.messages
        expected, = ManetPacket.from_bytes(bytes(frame.manet)).messages
        self.assertIsInstance(decoded, HelloMessage)
        self.assertEqual(bytes(decoded), bytes(expected))
        self.assertEqual(decoded.size, expected.size)
        self.assertEqual(decoded.originator, ip_address('10.0.0.1'))
        self.assertEqual(decoded.addresses, hello.addresses)
        self.assertEqual(decoded.validity, hello.validity)

    def test_encode_seeds_forwarded_tc_with_hop_dependent_time(self):
        wire = ManetMessage(message_type=1, originator=b'\x0a\x00\x00\x01', seq_num=7, hop_limit=3, hop_count=0,
                            tlv_block=TLVBlock(tlvs=[TLV(type=1, value=bytes((0, 1, 8)))]))
        original = TCMessage(bytes(wire))
        forwarded = self.codec.update_message(original, hop_limit=2, hop_count=1)
        payload = self.encode([forwarded], source_ip='10.0.0.2')
        receiver = OLSRv2Codec()
        with patch.object(ManetPacket, 'from_bytes', side_effect=AssertionError('already cached')):
            (tc,) = receiver.decode_frame(payload, copy=False).messages
        self.assertEqual((tc.hop_count, tc.hop_limit, tc.validity), (1, 2, 2 / 1024))

    def test_control_cache_evicts_least_recent_payload(self):
        self.enterContext(patch.multiple(OLSRv2Codec, _cache_size=2, _control_caches={}))
        codec = OLSRv2Codec()
        sender = OLSRv2Codec(metric_type=1)
        payloads = [
            sender.encode_frame(ControlFrame.from_packet(
                ManetPacket(messages=[ManetMessage(message_type=kind)]),
                source_ip='10.0.0.1',
                source_mac='02:00:00:00:00:01',
                destination_ip=IPv4Address('224.0.0.109'),
                destination_mac='01:00:5e:00:00:6d',
                control_port=269,
            ))
            for kind in (200, 201, 202)
        ]
        with patch.object(ManetPacket, 'from_bytes', wraps=ManetPacket.from_bytes) as decode_packet:
            for index in (0, 1, 0, 2, 0, 1):
                codec.decode_frame(payloads[index], copy=False)
            self.assertEqual(decode_packet.call_count, 4)

    def test_frame_decoded_from_openrti_parameter(self):
        parameter = bytearray(HLAbyte.encode(VECTOR))
        frame = self.codec.decode_frame(HLAbyte.decode(parameter))
        self.codec.validate_frame(frame)
        self.assertEqual(frame.ip.src, '10.0.0.1')

    def test_independent_minimum_frame_vector(self):
        self.assertEqual(self.encode([ManetMessage(message_type=0)]), VECTOR)
        frame = self.codec.decode_frame(VECTOR)
        self.codec.validate_frame(frame)
        (message,) = frame.messages
        self.assertEqual(message.message_type, 0)
        self.assertIsInstance(frame, ControlFrame)
        self.assertEqual(frame.ip.src, '10.0.0.1')
        self.assertEqual(bytes(frame.manet), bytes.fromhex('00000300060000'))
        self.assertEqual(frame.ip.len, 35)
        self.assertEqual(frame.udp.len, 15)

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
                frame = self.codec.decode_frame(payload)
                self.codec.validate_frame(frame)

    def test_zero_udp_checksum_and_nonzero_padding_are_legal(self):
        payload = changed(40, b'\0\0')
        frame = self.codec.decode_frame(payload)
        self.codec.validate_frame(frame)
        self.assertEqual(frame.udp.chksum, 0)
        body = bytearray(payload[:-4])
        body[-1] = 123
        frame = self.codec.decode_frame(fcs(bytes(body)))
        self.codec.validate_frame(frame)
        self.assertEqual(bytes(frame.manet), bytes.fromhex('00000300060000'))

    def test_ip_checksum_and_malformed_manet(self):
        body = bytearray(VECTOR[:-4])
        body[24] ^= 1
        frame = self.codec.decode_frame(fcs(bytes(body)))
        (message,) = frame.messages
        self.assertEqual(message.message_type, 0)
        with self.assertRaisesRegex(ValueError, 'invalid IPv4 checksum'):
            self.codec.validate_frame(frame)
        body = bytearray(changed(40, b'\0\0')[:-4])
        body[42] = 0xf0  # Unsupported RFC 5444 version.
        with self.assertRaises(ValueError):
            self.codec.decode_frame(fcs(bytes(body)))

    def test_unknown_message_and_unknown_tlv_survive_transport(self):
        messages = [ManetMessage(message_type=201),
                    ManetMessage(message_type=0, tlv_block=TLVBlock(tlvs=[TLV(type=250)]))]
        frame = self.codec.decode_frame(self.encode(messages))
        self.codec.validate_frame(frame)
        decoded = frame.messages
        self.assertEqual(decoded[0].message_type, 201)
        self.assertEqual(decoded[1].tlv_block.tlvs[0].type, 250)
