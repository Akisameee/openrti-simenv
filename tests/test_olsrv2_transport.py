"""Physical control frames, including an independently constructed wire vector."""
import struct
import unittest
from unittest.mock import patch
import zlib
from ipaddress import ip_address

from scapy.layers.inet import IP, UDP
from scapy.layers.l2 import Ether

from hla import HLAbyte
from sim_env.protocols.olsrv2.codec import OLSRv2Codec
from sim_env.protocols.olsrv2.message import HelloMessage, ManetMessage, ManetPacket, TCMessage, TLV, TLVBlock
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

    def test_control_decode_uses_wire_image_and_receiving_mtu(self):
        message = ManetMessage(message_type=0, tlv_block=TLVBlock(
            tlvs=[TLV(type=254, flags=0x11, value=b'x' * 32)]))
        ((payload, _),) = self.codec.encode_control([message], source_ip='10.0.0.1',
                                        source_mac='02:00:00:00:00:01', mtu=1500)
        message.message_type = 255
        source, (decoded,) = self.codec.decode_control(payload, mtu=1500)
        self.assertEqual(str(source), '10.0.0.1')
        self.assertEqual(decoded.message_type, 0)
        self.assertEqual(decoded.size, decoded.wire_size)
        self.assertEqual(decoded.tlv_block.tlvs[0].flags, 0x10)

        decoded.message_type = 255
        _, (fresh,) = self.codec.decode_control(payload, mtu=1500)
        self.assertEqual(fresh.message_type, 0)
        with self.assertRaisesRegex(ValueError, 'IPv4 length'):
            self.codec.decode_control(payload, mtu=68)

    def test_control_cache_reuses_wire_and_contents_across_codecs(self):
        time = TLVBlock(tlvs=[TLV(type=1, value=b'\x64')])
        messages = [ManetMessage(message_type=0, tlv_block=time),
                    ManetMessage(message_type=1, originator=b'\x0a\x00\x00\x01', seq_num=7,
                                 hop_limit=3, hop_count=0, tlv_block=time),
                    ManetMessage(message_type=0), ManetMessage(message_type=201)]
        first, second = [
            self.codec.encode_control(messages, source_ip=source, source_mac='02:00:00:00:00:01', mtu=1500)[0][0]
            for source in ('10.0.0.1', '10.0.0.2')
        ]
        source, original = self.codec.decode_control(first, mtu=1500, copy=False)
        self.assertEqual(str(source), '10.0.0.1')
        self.assertEqual(len(original), 4)
        self.assertIsInstance(original[0], HelloMessage)
        self.assertIsInstance(original[1], TCMessage)
        self.assertIs(type(original[2]), ManetMessage)
        self.assertIs(type(original[3]), ManetMessage)
        self.assertEqual(self.codec.update_message(original[1], hop_limit=2, hop_count=1).hop_limit, 2)

        source, decoded = OLSRv2Codec().decode_control(second, mtu=1500, copy=False)
        self.assertEqual(str(source), '10.0.0.2')
        self.assertIs(original, decoded)
        self.assertEqual(original[1].hop_limit, 3)

        _, different_metric = OLSRv2Codec(metric_type=1).decode_control(second, mtu=1500, copy=False)
        self.assertIsNot(original, different_metric)
        self.assertEqual(different_metric[0].metric_type, 1)

    def test_encode_seeds_control_cache_with_prepared_data_and_owned_wire_image(self):
        topology = Topology(originator='10.0.0.1')
        topology.add_interface('radio', ['10.0.0.1'], now=0)
        hello = topology.prepare_hello('radio', now=0)
        with patch.object(self.codec, 'decode_packet', side_effect=AssertionError('already prepared')):
            (payload, _), = self.codec.encode_control(
                [hello], source_ip='10.0.0.1', source_mac='02:00:00:00:00:01', mtu=1500,
            )
        hello.originator = ip_address('10.0.0.9')

        receiver = OLSRv2Codec()
        with patch.object(receiver, 'decode_packet', side_effect=AssertionError('already cached')):
            _, (decoded,) = receiver.decode_control(payload, mtu=1500, copy=False)
        expected, = receiver.decode_packet(bytes(receiver.decode_frame(payload, mtu=1500)[UDP].payload)).messages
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
        (payload, _), = self.codec.encode_control(
            [forwarded], source_ip='10.0.0.2', source_mac='02:00:00:00:00:02', mtu=1500,
        )
        receiver = OLSRv2Codec()
        with patch.object(receiver, 'decode_packet', side_effect=AssertionError('already cached')):
            _, (tc,) = receiver.decode_control(payload, mtu=1500, copy=False)
        self.assertEqual((tc.hop_count, tc.hop_limit, tc.validity), (1, 2, 2 / 1024))

    def test_control_cache_evicts_least_recent_payload(self):
        self.enterContext(patch.multiple(OLSRv2Codec, _cache_size=2, _control_caches={}))
        codec = OLSRv2Codec()
        sender = OLSRv2Codec(metric_type=1)
        payloads = [
            sender.encode_control([ManetMessage(message_type=kind)], source_ip='10.0.0.1',
                                  source_mac='02:00:00:00:00:01', mtu=1500)[0][0]
            for kind in (200, 201, 202)
        ]
        with patch.object(codec, 'decode_packet', wraps=codec.decode_packet) as decode_packet:
            for index in (0, 1, 0, 2, 0, 1):
                codec.decode_control(payloads[index], mtu=1500, copy=False)
            self.assertEqual(decode_packet.call_count, 4)

    def test_frame_decoded_from_openrti_parameter(self):
        parameter = bytearray(HLAbyte.encode(VECTOR))
        frame = OLSRv2Codec.decode_frame(HLAbyte.decode(parameter), mtu=1500)
        self.assertEqual(frame[IP].src, '10.0.0.1')

    def test_independent_minimum_frame_vector(self):
        actual = self.codec.encode_control([ManetMessage(message_type=0)], source_ip='10.0.0.1',
                                source_mac='02:00:00:00:00:01', mtu=1500)
        self.assertEqual([payload for payload, _ in actual], [VECTOR])
        frame = OLSRv2Codec.decode_frame(VECTOR, mtu=1500)
        self.assertIsInstance(frame, Ether)
        self.assertEqual(frame[IP].src, '10.0.0.1')
        self.assertEqual(bytes(frame[UDP].payload), bytes.fromhex('00000300060000'))
        self.assertEqual(frame[IP].len, 35)
        self.assertEqual(frame[UDP].len, 15)

    def test_invalid_physical_and_header_boundaries(self):
        cases = [VECTOR[:-1], VECTOR + b'\0', b'',
                 VECTOR[:20] + bytes([VECTOR[20] ^ 1]) + VECTOR[21:],
                 changed(0, b'\x02'), changed(12, b'\x86\xdd'),
                 changed(14, b'\x46'), changed(16, b'\0\x22'),
                 changed(20, b'\x20\0'), changed(20, b'\0\x01'),
                 changed(22, b'\x02'), changed(23, b'\x06'),
                 changed(30, b'\xe0\0\0\x6e'), changed(36, b'\0\x50'),
                 changed(38, b'\0\x0e'), changed(40, b'\0\x01')]
        for payload in cases:
            with self.subTest(payload=payload.hex()), self.assertRaises(ValueError):
                OLSRv2Codec.decode_frame(payload, mtu=1500)

    def test_invalid_sources(self):
        for source in ('0.0.0.0', '127.0.0.1', '224.0.0.1', '240.0.0.1', '255.255.255.255'):
            with self.subTest(source=source):
                with self.assertRaises(ValueError):
                    self.codec.encode_control([ManetMessage(message_type=0)], source_ip=source,
                                   source_mac='02:00:00:00:00:01', mtu=1500)
                # Zero UDP checksum is legal; repair IPv4 checksum and FCS after
                # changing the source so those checks cannot mask this failure.
                body = bytearray(changed(26, bytes(map(int, source.split('.'))))[:-4])
                body[40:42] = b'\0\0'
                with self.assertRaises(ValueError):
                    OLSRv2Codec.decode_frame(fcs(bytes(body)), mtu=1500)
        for mac in (b'\0' * 6, bytes.fromhex('010000000001'), b'\xff' * 6):
            with self.subTest(mac=mac.hex()), self.assertRaises(ValueError):
                OLSRv2Codec.decode_frame(changed(6, mac), mtu=1500)

    def test_zero_udp_checksum_and_nonzero_padding_are_legal(self):
        frame = changed(40, b'\0\0')
        self.assertEqual(OLSRv2Codec.decode_frame(frame, mtu=1500)[UDP].chksum, 0)
        body = bytearray(frame[:-4])
        body[-1] = 123
        OLSRv2Codec.decode_frame(fcs(bytes(body)), mtu=1500)

    def test_ip_checksum_and_malformed_manet(self):
        body = bytearray(VECTOR[:-4])
        body[24] ^= 1
        with self.assertRaises(ValueError):
            OLSRv2Codec.decode_frame(fcs(bytes(body)), mtu=1500)
        body = bytearray(changed(40, b'\0\0')[:-4])
        body[42] = 0xf0  # Unsupported RFC 5444 version.
        with self.assertRaises(ValueError):
            OLSRv2Codec.decode_packet(bytes(OLSRv2Codec.decode_frame(fcs(bytes(body)), mtu=1500)[UDP].payload))

    def test_mtu_packetization_and_oversize(self):
        messages = [ManetMessage(message_type=0) for _ in range(8)]
        with patch.object(ManetPacket, 'to_control_frame', autospec=True,
                          side_effect=ManetPacket.to_control_frame) as to_control_frame:
            frames = self.codec.encode_control(messages, source_ip='10.0.0.1',
                                               source_mac='02:00:00:00:00:01', mtu=68)
        self.assertEqual([len(call.args[0].messages) for call in to_control_frame.call_args_list], [6, 2])
        self.assertEqual(len(frames), 2)
        self.assertEqual([len(OLSRv2Codec.decode_packet(bytes(OLSRv2Codec.decode_frame(p, mtu=68)[UDP].payload)).messages)
                          for p, _ in frames], [6, 2])
        self.assertEqual([len(contained) for _, contained in frames], [6, 2])
        for original, contained in zip(messages, [m for _, group in frames for m in group]):
            self.assertIs(original, contained)
        with self.assertRaises(ValueError):
            self.codec.encode_control([ManetMessage(message_type=0,
                           tlv_block=TLVBlock(tlvs=[TLV(type=250, value=b'x' * 60)]))],
                           source_ip='10.0.0.1', source_mac='02:00:00:00:00:01', mtu=68)
        with self.assertRaises(ValueError):
            OLSRv2Codec.decode_frame(frames[0][0], mtu=67)

    def test_unknown_message_and_unknown_tlv_survive_transport(self):
        messages = [ManetMessage(message_type=201),
                    ManetMessage(message_type=0, tlv_block=TLVBlock(tlvs=[TLV(type=250)]))]
        (payload, contained), = self.codec.encode_control(messages, source_ip='10.0.0.1',
                                  source_mac='02:00:00:00:00:01', mtu=1500)
        packet = OLSRv2Codec.decode_packet(bytes(OLSRv2Codec.decode_frame(payload, mtu=1500)[UDP].payload))
        self.assertEqual(packet.messages[0].message_type, 201)
        self.assertEqual(packet.messages[1].tlv_block.tlvs[0].type, 250)
        self.assertEqual(self.codec.encode_control([], source_ip='10.0.0.1',
                                       source_mac='02:00:00:00:00:01', mtu=1500), [])
