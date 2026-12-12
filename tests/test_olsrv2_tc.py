"""TC wire and topology regressions; execute with uv run python -m unittest when requested."""
import unittest
from ipaddress import ip_address, ip_network
from math import inf

import networkx as nx

from sim_env.protocols.olsrv2 import codec
from sim_env.protocols.olsrv2.common import seq_newer
from sim_env.protocols.olsrv2.message import ManetMessage, OLSRMessageTLV, TCAddress, TCMessage, TLV
from sim_env.protocols.olsrv2.topology import Topology
from sim_env.protocols.olsrv2.topology.tc import TCInformation


LOCAL = ip_address('10.0.0.10')


def address(value='10.0.0.2/32', metric=1, roles=3, hops=None):
    return TCAddress(ip_network(value), roles, metric, hops)


def build_tc(*, addresses, **kwargs):
    return TCMessage.from_entries(entries=addresses, validity=15, hop_limit=255, **kwargs)


def editable_wire(tc):
    message = ManetMessage(bytes(tc))
    message.size = None
    message.tlv_block.length = None
    for block in message.address_blocks:
        block.tlv_block.length = None
    return message


class TCTests(unittest.TestCase):
    def setUp(self):
        self.graph = nx.DiGraph()
        self.tc = TCInformation(self.graph)
        self.source = ip_address('10.0.0.1')

    def apply(self, ansn, entries=(), *, complete=True, expires=15, owned=(), local_attached=()):
        return self.tc.apply(
            self.source, ansn, list(entries), complete=complete,
            expires=expires, owned=owned, local_attached=local_attached,
        )

    def test_independent_empty_tc_wire(self):
        # Type 1, originator + sequence, IPv4; 21 octets, validity and complete ANSN.
        raw = bytes.fromhex('019300150a00000100070009011001700810020001')
        result = codec.decode_message(raw)
        self.assertIsInstance(result, TCMessage)
        assert result.originator == ip_address('10.0.0.1')
        assert result.seq_num == 7 and result.ansn == 1 and result.complete
        self.assertEqual(result.read_addresses(0), [])
        self.assertEqual(codec.encode_message(result), raw)

    def test_tc_build_roundtrip_and_unknown_tlv(self):
        entries = [address(), address('192.168.0.0/24', 4, 0, 2)]
        tc = TCMessage.from_entries(
            originator=ip_address('10.0.0.1'), seq_num=4, ansn=9, complete=False,
            entries=entries, validity=15, hop_limit=5,
        )
        tc.hop_count = 2
        tc.tlv_block.tlvs.append(TLV(type=250, value=b'extension'))
        raw = bytes(tc)
        result = TCMessage(raw)
        self.assertEqual(bytes(result), raw)
        self.assertEqual(
            (result.originator, result.seq_num, result.ansn, result.complete, result.hop_limit, result.hop_count),
            (tc.originator, tc.seq_num, tc.ansn, tc.complete, tc.hop_limit, tc.hop_count),
        )
        self.assertEqual(result.read_addresses(0), entries)
        sequence = next(tlv for tlv in result.tlv_block.tlvs if tlv.type == OLSRMessageTLV.CONTENT_SEQUENCE)
        sequence.value = 10
        self.assertEqual(result.ansn, 10)
        self.assertEqual(TCMessage(bytes(result)).ansn, 10)

    def test_wrap_and_half_range(self):
        assert seq_newer(0, 65535)
        assert not seq_newer(65535, 0)
        assert not seq_newer(32768, 0) and not seq_newer(0, 32768)

    def test_fragments_complete_purges_only_older_and_missing_metric_withdraws(self):
        self.assertTrue(self.apply(65535, [address()]))
        target = address('10.0.0.3')
        self.assertTrue(self.apply(0, [target], complete=False))
        self.assertTrue(self.apply(0))
        self.assertEqual(list(self.graph.edges), [(self.source, target.address.network_address)])
        self.assertFalse(self.apply(65535, expires=20))
        self.assertEqual(self.tc.next_expiry, 15)
        self.assertTrue(self.apply(0, [address('10.0.0.3', None)]))
        self.assertFalse(self.graph.edges)
        self.assertFalse(self.tc.routable)

    def test_advertising_expiry_cascades_and_refresh_preserves_routes(self):
        self.apply(1, [address(), address('10.0.0.3')], expires=30)
        self.assertFalse(self.apply(1, [address()], expires=2))
        self.assertEqual(self.tc.next_expiry, 2)
        self.assertTrue(self.tc.expire(2))
        self.assertFalse(self.tc.advertising)
        self.assertFalse(self.tc.routable)
        self.assertFalse(self.graph.edges)
        self.assertEqual(self.tc.next_expiry, inf)

    def test_fragment_expiry_and_withdrawal_are_local_to_originator(self):
        other = ip_address('10.0.0.4')
        gateway = address('192.168.0.0/24', roles=0, hops=2)
        self.apply(1, [address(), gateway], expires=2)
        self.apply(2, [address('10.0.0.3')], complete=False, expires=10)
        self.tc.apply(other, 1, [address(), gateway], complete=True, expires=7, owned=(), local_attached=())
        self.assertEqual(self.tc.next_expiry, 2)
        self.tc.expire(2)
        self.assertEqual(set(self.graph[self.source]), {ip_address('10.0.0.3')})
        self.assertEqual([item.originator for item in self.tc.attached], [other])
        self.assertEqual(self.tc.next_expiry, 7)
        self.apply(3, expires=12)
        self.assertNotIn(self.source, self.graph)
        self.assertEqual(set(self.graph[other]), {ip_address('10.0.0.2')})
        self.assertEqual([item.originator for item in self.tc.routable], [other])
        self.tc.expire(7)
        self.assertEqual(self.tc.next_expiry, 12)
        self.assertFalse(self.tc.expire(12))
        self.assertEqual(self.tc.next_expiry, inf)

    def test_invalid_read_does_not_mutate_and_short_ansn_rejected(self):
        topology = Topology(originator=LOCAL)
        topology.add_interface('radio', [LOCAL], now=0)
        message = editable_wire(build_tc(originator=self.source, seq_num=1, ansn=2, addresses=[]))
        message.tlv_block.tlvs[-1] = TLV(type=8, value=b'\x01')
        tc = TCMessage(bytes(message))
        with self.assertRaises(ValueError):
            tc.read_addresses(0)
        result = topology.receive_tc(tc, interface_id='radio', source_address=self.source, now=10)
        self.assertFalse(result.accepted)
        self.assertEqual(topology._now, 0)
        self.assertFalse(topology.processed_messages)

    def test_ipv6_and_owned_originator(self):
        message = build_tc(originator=ip_address('fd00::1'), seq_num=1, ansn=2,
                           addresses=[address('fd00::2/128')])
        received = TCMessage(bytes(message))
        self.assertEqual(received.read_addresses(0), [address('fd00::2/128')])
        topology = Topology(originator='fd00::3', address_family=6)
        topology.add_interface('radio', ['fd00::1'], now=0)
        self.assertFalse(topology.receive_tc(received, interface_id='radio',
                                             source_address='fd00::4', now=1).accepted)
        self.assertEqual(topology._now, 0)

    def test_owned_gateway_requires_full_coverage(self):
        gateway = address('192.168.0.0/24', roles=0, hops=2)
        self.apply(1, [gateway], owned=[ip_network('192.168.0.1/32')])
        self.assertEqual(len(self.tc.attached), 1)
        self.tc.purge_owned([ip_network('192.168.0.0/25'), ip_network('192.168.0.128/25')], ())
        self.assertFalse(self.tc.attached)

    def test_gateway_may_contain_originator(self):
        message = build_tc(originator=ip_address('10.0.0.1'), seq_num=1, ansn=2,
                           addresses=[address('10.0.0.0/24', roles=0, hops=1)])
        received = TCMessage(bytes(message))
        self.assertEqual(received.read_addresses(0)[0].address, ip_network('10.0.0.0/24'))

    def test_local_attached_subnet_is_not_owned(self):
        local = [ip_network('192.168.0.0/24')]
        gateway = address('192.168.0.0/25', roles=0, hops=1)
        self.apply(1, [gateway], local_attached=local)
        self.assertEqual(len(self.tc.attached), 1)
        self.tc.purge_owned((), local)
        self.assertEqual(len(self.tc.attached), 1)
        self.tc.purge_owned((), [gateway.address])
        self.assertFalse(self.tc.attached)

    def test_hop_dependent_validity_uses_receiver_distance(self):
        message = editable_wire(build_tc(originator=ip_address('10.0.0.1'), seq_num=1, ansn=2, addresses=[]))
        message.tlv_block.tlvs[0] = TLV(type=1, value=bytes([0, 0, 8]))
        received = TCMessage(bytes(message))
        self.assertEqual(received.validity, 2 / 1024)

    def test_duplicate_metrics_and_conflicting_gateway_rejected(self):
        for extra in (TLV(type=7, value=b'\x10\x00'), TLV(type=10, value=b'\x01')):
            message = editable_wire(build_tc(originator=ip_address('10.0.0.1'), seq_num=1, ansn=2,
                                             addresses=[address()]))
            message.address_blocks[0].tlv_block.tlvs.append(extra)
            with self.assertRaises(ValueError):
                TCMessage(bytes(message)).read_addresses(0)

    def test_no_ansn_empty_message_does_not_refresh(self):
        tc = build_tc(originator=self.source, seq_num=7, ansn=1, addresses=[])
        tc.tlv_block.tlvs.pop()
        decoded = TCMessage(bytes(tc))
        self.assertEqual((decoded.ansn, decoded.complete, decoded.read_addresses(0)), (None, False, []))
        self.assertFalse(self.apply(decoded.ansn, complete=decoded.complete))
        self.assertFalse(self.tc.advertising)

    def test_same_ansn_fragment_and_empty_complete_preserve_current(self):
        self.apply(1, [address()], complete=False)
        self.apply(1, [address('10.0.0.3')], complete=False)
        self.apply(1)
        self.assertEqual(self.graph.number_of_edges(), 2)
        self.apply(2)
        self.assertEqual(self.graph.number_of_edges(), 0)
