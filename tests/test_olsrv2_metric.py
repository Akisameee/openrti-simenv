"""Independent RFC 7181 metric and RFC 7188 value vectors."""
import unittest

from scapy.packet import Packet

from sim_env.protocols.olsrv2.message import (
    LinkMetricValue, MetricKind, MPRValue, MPRWillingValue,
    OLSRAddressTLV, OLSRMessageTLV, decode_metric, encode_metric,
)


class MetricTests(unittest.TestCase):
    def test_all_compressed_codes(self):
        for code in range(4096):
            expected = (257 + (code & 255)) * 2 ** (code >> 8) - 256
            self.assertEqual(decode_metric(code), expected)
            self.assertEqual(encode_metric(expected), code)
            if code and expected > decode_metric(code - 1) + 1:
                self.assertEqual(encode_metric(decode_metric(code - 1) + 1), code)

    def test_metric_bounds(self):
        self.assertEqual(encode_metric(1), 0)
        self.assertEqual(encode_metric(16776960), 4095)
        for value in (0, -1, 16776961, 1.5, None):
            with self.assertRaises(ValueError):
                encode_metric(value)
        for code in (-1, 4096, 1.5, None):
            with self.assertRaises(ValueError):
                decode_metric(code)

    def test_native_values_and_assignments(self):
        self.assertEqual(OLSRMessageTLV.MPR_WILLING, 7)
        self.assertEqual(OLSRAddressTLV.LINK_METRIC, 7)
        self.assertEqual(OLSRAddressTLV.MPR, 8)
        willing = MPRWillingValue(flooding=10, routing=3)
        self.assertIsInstance(willing, Packet)
        self.assertEqual(bytes(willing), b'\xa3')
        self.assertEqual(bytes(MPRValue(routing=1, flooding=1)), b'\x03')
        metric = LinkMetricValue.from_metric(513, MetricKind.IN_LINK | MetricKind.OUT_NEIGHBOR)
        self.assertEqual(bytes(metric), b'\x91\x80')
        self.assertEqual(metric.metric, 514)
        self.assertEqual(LinkMetricValue(b'\xff\xff').metric, 16776960)

    def test_received_lengths_and_unknown_bits(self):
        self.assertEqual(bytes(MPRWillingValue.from_value(b'')), b'\x00')
        self.assertEqual(bytes(MPRWillingValue.from_value(b'\xa3\xff')), b'\xa3')
        self.assertEqual(bytes(LinkMetricValue.from_value(b'')), b'\x00\x00')
        self.assertEqual(bytes(LinkMetricValue.from_value(b'\x91')), b'\x91\x00')
        self.assertEqual(bytes(LinkMetricValue.from_value(b'\x91\x80\xff')), b'\x91\x80')
        mpr = MPRValue.from_value(b'\xff\xff')
        self.assertEqual((mpr.routing, mpr.flooding), (1, 1))
        self.assertEqual(bytes(mpr), b'\x03')

    def test_generation_rejects_invalid_fields(self):
        for cls, fields in ((MPRWillingValue, {'routing': 16}),
                            (MPRWillingValue, {'flooding': -1}),
                            (LinkMetricValue, {'kinds': 16}),
                            (LinkMetricValue, {'exponent': 16}),
                            (LinkMetricValue, {'mantissa': 256}),
                            (MPRValue, {'routing': 2}),
                            (MPRValue, {'reserved': 1})):
            with self.assertRaises(ValueError):
                cls(**fields)
        value = LinkMetricValue()
        value.kinds = 16
        with self.assertRaises(ValueError):
            value.validate()
