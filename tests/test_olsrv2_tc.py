"""TC wire and topology regressions; execute with uv run python -m unittest when requested."""
from ipaddress import ip_address, ip_network

import unittest

from sim_env.protocols.olsrv2.codec import OLSRv2Codec
from sim_env.protocols.olsrv2.common import seq_newer
from sim_env.protocols.olsrv2.message import ContentSequenceValue, ManetMessage, OLSRMessageTLV, TCAddress, TCMessage, TLV
from sim_env.protocols.olsrv2.topology import Topology


codec = OLSRv2Codec()


LOCAL = ip_address('10.0.0.10')


def parsed(ansn=1, addresses=(), complete=True, validity=15):
    return TCMessage(originator=ip_address('10.0.0.1'), seq_num=7, ansn=ansn,
                     complete=complete, validity=validity, addresses=tuple(addresses))


def address(value='10.0.0.2/32', metric=1, roles=3, hops=None):
    return TCAddress(ip_network(value), roles, metric, hops)


def build_tc(*, addresses, **kwargs):
    return TCMessage(addresses=tuple(addresses), **kwargs)


def editable_wire(tc):
    message = ManetMessage(bytes(tc))
    message.size = None
    message.tlv_block.length = None
    for block in message.address_blocks:
        block.tlv_block.length = None
    return message


class TCTests(unittest.TestCase):
    def test_independent_empty_tc_wire(self):
        # Type 1, originator + sequence, IPv4; 21 octets, validity and complete ANSN.
        raw = bytes.fromhex('019300150a00000100070009011001700810020001')
        result = codec.decode_message(raw)
        self.assertIsInstance(result, TCMessage)
        assert result.originator == ip_address('10.0.0.1')
        assert result.seq_num == 7 and result.ansn == 1 and result.complete
        assert result.addresses == ()
        self.assertEqual(codec.encode_message(result), raw)

    def test_tc_build_roundtrip_and_unknown_tlv(self):
        tc = TCMessage(originator=ip_address('10.0.0.1'), seq_num=4, ansn=9, complete=False,
                       addresses=(address(), address('192.168.0.0/24', 4, 0, 2)), hop_limit=5, hop_count=2)
        tc.tlv_block.tlvs.append(TLV(type=250, value=b'extension'))
        raw = bytes(tc)
        result = TCMessage(raw)
        self.assertEqual(bytes(result), raw)
        self.assertEqual((result.originator, result.seq_num, result.ansn, result.complete,
                          result.addresses, result.hop_limit, result.hop_count),
                         (tc.originator, tc.seq_num, tc.ansn, tc.complete, tc.addresses, tc.hop_limit, tc.hop_count))

        sequence = next(tlv for tlv in result.tlv_block.tlvs if tlv.type == OLSRMessageTLV.CONTENT_SEQUENCE)
        sequence.value = bytes(ContentSequenceValue(ansn=10))
        self.assertEqual(result.ansn, 10)
        self.assertEqual(TCMessage(bytes(result)).ansn, 10)

    def test_wrap_and_half_range(self):
        assert seq_newer(0, 65535)
        assert not seq_newer(65535, 0)
        assert not seq_newer(32768, 0) and not seq_newer(0, 32768)

    def test_fragments_complete_purges_only_older_and_missing_metric_withdraws(self):
        topology = Topology(originator=LOCAL)
        assert topology._apply_tc(parsed(65535, [address()]), now=0, owned=())
        assert topology._apply_tc(parsed(0, [address('10.0.0.3/32')], False), now=1, owned=())
        assert topology._apply_tc(parsed(0), now=2, owned=())
        assert list(topology._graph.edges) == [(ip_address('10.0.0.1'), ip_address('10.0.0.3'))]
        assert not topology._apply_tc(parsed(65535), now=3, owned=())
        assert topology._apply_tc(parsed(0, [address('10.0.0.3/32', None)]), now=4, owned=())
        assert not topology._graph.edges and topology.routable == ()

    def test_advertising_expiry_cascades_and_snapshot_ignores_refresh(self):
        topology = Topology(originator=LOCAL)
        topology._apply_tc(parsed(1, [address(), address('10.0.0.3/32')], validity=30), now=0, owned=())
        signature = topology._tc_route_input
        topology._apply_tc(parsed(1, [address()], validity=1), now=1, owned=())
        assert topology._tc_route_input == signature
        topology.expire(2)
        assert topology.advertising == topology.routable == ()
        assert not topology._graph.edges
        assert topology.next_expiry is None

    def test_invalid_read_does_not_mutate_and_short_ansn_rejected(self):
        topology = Topology(originator=LOCAL)
        topology._apply_tc(parsed(1, [address()]), now=0, owned=())
        snapshot = topology._tc_route_input
        message = editable_wire(build_tc(originator=ip_address('10.0.0.1'), seq_num=1, ansn=2, addresses=[]))
        message.tlv_block.tlvs[-1] = TLV(type=8, value=b'\x01')
        with self.assertRaises(ValueError):
            TCMessage(bytes(message))
        assert topology._tc_route_input == snapshot


    def test_ipv6_and_owned_originator(self):
        message = build_tc(originator=ip_address('fd00::1'), seq_num=1, ansn=2,
                           addresses=[address('fd00::2/128')])
        received = TCMessage(bytes(message), address_family=6)
        self.assertEqual(received.addresses, (address('fd00::2/128'),))
        topology = Topology(originator='fd00::3', address_family=6)
        topology.add_interface('radio', ['fd00::1'], now=0)
        self.assertFalse(topology.receive_tc(received, interface_id='radio',
                                             source_address='fd00::4', now=1).accepted)
        self.assertEqual(topology._now, 0)

    def test_owned_gateway_requires_full_coverage(self):
        topology = Topology(originator=LOCAL)
        gateway = address('192.168.0.0/24', roles=0, hops=2)
        topology._apply_tc(parsed(addresses=[gateway]), now=0,
                       owned=[ip_network('192.168.0.1/32')])
        self.assertEqual(len(topology.remote_attached), 1)
        topology._purge_owned_tc([ip_network('192.168.0.0/25'),
                              ip_network('192.168.0.128/25')])
        self.assertEqual(topology.remote_attached, ())


    def test_gateway_may_contain_originator(self):
        message = build_tc(originator=ip_address('10.0.0.1'), seq_num=1, ansn=2,
                           addresses=[address('10.0.0.0/24', roles=0, hops=1)])
        received = TCMessage(bytes(message))
        self.assertEqual(received.addresses[0].address, ip_network('10.0.0.0/24'))

    def test_local_attached_subnet_is_not_owned(self):
        topology = Topology(originator=LOCAL)
        local = [ip_network('192.168.0.0/24')]
        gateway = address('192.168.0.0/25', roles=0, hops=1)
        topology._apply_tc(parsed(addresses=[gateway]), now=0, owned=(), local_attached=local)
        self.assertEqual(len(topology.remote_attached), 1)
        topology._purge_owned_tc((), local_attached=local)
        self.assertEqual(len(topology.remote_attached), 1)
        topology._purge_owned_tc((), local_attached=[gateway.address])
        self.assertEqual(topology.remote_attached, ())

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
                TCMessage(bytes(message))

    def test_no_ansn_empty_message_does_not_refresh(self):
        topology = Topology(originator=LOCAL)
        tc = parsed(None, complete=False)
        decoded = TCMessage(bytes(tc))
        self.assertEqual((decoded.ansn, decoded.complete, decoded.addresses), (None, False, ()))
        self.assertFalse(topology._apply_tc(decoded, now=0, owned=()))
        self.assertEqual(topology.advertising, ())

    def test_same_ansn_fragment_and_empty_complete_preserve_current(self):
        topology = Topology(originator=LOCAL)
        topology._apply_tc(parsed(1, [address()], False), now=0, owned=())
        topology._apply_tc(parsed(1, [address('10.0.0.3/32')], False), now=1, owned=())
        topology._apply_tc(parsed(1), now=2, owned=())
        self.assertEqual(topology._graph.number_of_edges(), 2)
        topology._apply_tc(parsed(2), now=3, owned=())
        self.assertEqual(topology._graph.number_of_edges(), 0)
