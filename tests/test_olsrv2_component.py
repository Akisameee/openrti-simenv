"""Control component tests with caller-owned logical time; no RTI process."""
import unittest
from types import SimpleNamespace

from scapy.layers.inet import IP, UDP

from sim_env.common import ProtocolType
from sim_env.protocols.clock import ProtocolClock
from sim_env.protocols.common import ProtocolContext, ReceivedFrame
from sim_env.protocols.olsrv2.codec import OLSRv2Codec
from sim_env.protocols.olsrv2.component import OLSRv2ProtocolComponent
from sim_env.protocols.olsrv2.config import OLSRv2NodeConfig
from sim_env.units import NetworkInterface
from sim_env.protocols.olsrv2.topology import Topology
from sim_env.runtime.scheduler import LogicalTimeScheduler


def node_config(uid, **overrides):
    return dict(olsrv2=dict(originator=f'10.0.0.{uid}', **overrides),
        network_interfaces=[dict(name='radio', txid=uid, rxid=uid,
            addresses=[f'10.0.0.{uid}'], source_address=f'10.0.0.{uid}',
            mac=f'02:00:00:00:00:{uid:02x}')])


class ComponentHarness:
    def __init__(self, uid=1, *, node=None):
        self.time = 0.0
        self.scheduler = LogicalTimeScheduler()
        self.frames = []
        self.duration = .001
        self.lookahead = .01
        node = node or node_config(uid)
        interfaces = [NetworkInterface(**i) for i in node['network_interfaces']]
        self.unit = SimpleNamespace(alive=True, data=SimpleNamespace(uid=uid,
            network_interfaces=interfaces, olsrv2=OLSRv2NodeConfig(**node['olsrv2'])))
        self.context = ProtocolContext(
            time_provider=lambda: self.time, lookahead_provider=lambda: self.lookahead,
            scheduler=self.scheduler, unit=self.unit, clock=ProtocolClock(lambda: self.time),
            message_sender=lambda *args: self.fail_application(),
            bytes_sender=lambda *args: self.fail_application(),
            frame_scheduler=self.frames.append, message_deliverer=lambda *args: self.fail_application(),
            transmit_duration=lambda txid, payload: self.duration,
        )
        self.component = OLSRv2ProtocolComponent(ProtocolType.OLSRv2, self.context)
        self.component.txids.update(i.txid for i in interfaces)
        self.component.rxids.update(i.rxid for i in interfaces)

    def fail_application(self):
        raise AssertionError('control plane must not use application messaging')

    def advance(self, until):
        while self.scheduler.next_time is not None and self.scheduler.next_time <= until:
            self.time = self.scheduler.next_time
            self.scheduler.run_due(self.time)
        self.time = until

    def receive(self, payload, rxid=1):
        self.component.receive(ReceivedFrame(
            receive_time=self.time, from_uid=9999, from_txid=9999,
            receive_uid=self.unit.data.uid, receive_rxid=rxid, payload=payload))

    def messages(self):
        return [(frame, message) for frame in self.frames
                for message in OLSRv2Codec.decode_packet(bytes(OLSRv2Codec.decode_frame(frame.payload, mtu=1500)[UDP].payload)).messages]


class ComponentTests(unittest.TestCase):
    def setUp(self):
        self.codec = OLSRv2Codec()

    def test_start_is_idempotent_and_only_hello_without_neighbors(self):
        h = ComponentHarness()
        h.component.start()
        first = h.scheduler.next_time
        h.component.start()
        self.assertEqual(h.scheduler.next_time, first)
        h.advance(10)
        self.assertTrue(h.frames)
        self.assertTrue(all(message.message_type == 0 for _, message in h.messages()))
        starts = [frame.start_time for frame in h.frames]
        self.assertTrue(all(.5 <= b-a <= 2 for a, b in zip(starts, starts[1:])))
        self.assertIsNone(h.component.state)

    def test_reset_cancels_events_and_restart_retains_radio_reservations(self):
        h = ComponentHarness(node=node_config(1, hp_jitter=0, ht_jitter=0))
        h.duration = 1.0
        h.component.start()
        h.advance(0)
        first = h.frames[0]
        h.component.reset()
        self.assertIsNone(h.scheduler.next_time)
        h.advance(.5)
        h.component.start()
        h.advance(3)
        self.assertGreaterEqual(h.frames[1].start_time, first.start_time + first.duration)

    def test_reproducible_jitter_and_network_clock_offset_independence(self):
        a, b, c = ComponentHarness(), ComponentHarness(), ComponentHarness(2)
        b.context.clock.set_time(10000)
        for h in (a, b, c):
            h.component.start()
            h.advance(8)
        self.assertEqual([f.start_time for f in a.frames], [f.start_time for f in b.frames])
        self.assertNotEqual(a.frames[0].start_time, c.frames[0].start_time)

    def test_bad_frames_and_stopped_component_do_not_change_neighbors(self):
        h = ComponentHarness()
        remote = Topology(originator='10.0.0.2')
        remote.add_interface('radio', ['10.0.0.2'], now=0)
        payload = self.codec.encode_control([self.codec.build_hello(remote.prepare_hello('radio', now=0))],
            source_ip='10.0.0.2', source_mac='02:00:00:00:00:02', mtu=1500)[0][0]
        h.receive(payload)
        self.assertEqual(h.component.topology.neighbors, ())
        h.component.start()
        h.receive(payload[:-1] + bytes([payload[-1] ^ 1]))
        self.assertEqual(h.component.topology.neighbors, ())
        h.receive(payload)
        self.assertEqual(len(h.component.topology.neighbors), 1)
        self.assertEqual(str(next(iter(h.component.topology.neighbors[0].addresses))), '10.0.0.2/32')
        self.assertFalse(h.component.topology.neighbors[0].symmetric)
        h.advance(20)
        self.assertEqual(h.component.topology.neighbors, ())

    def test_two_interfaces_use_their_own_source_and_radio(self):
        node = node_config(1)
        node['network_interfaces'].append(dict(name='other', txid=11, rxid=21,
            addresses=['10.1.0.1'], source_address='10.1.0.1', mac='02:00:00:00:01:01'))
        h = ComponentHarness(node=node)
        h.component.start()
        h.advance(1)
        sources = {f.txid: OLSRv2Codec.decode_frame(f.payload, mtu=1500)[IP].src for f in h.frames}
        self.assertEqual(sources, {1: '10.0.0.1', 11: '10.1.0.1'})

    def test_receive_uses_local_interface_mtu(self):
        node = node_config(1)
        node['network_interfaces'][0]['mtu'] = 68
        node['network_interfaces'].append(dict(name='other', txid=11, rxid=21,
            addresses=['10.1.0.1'], source_address='10.1.0.1',
            mac='02:00:00:00:01:01', mtu=1500))
        h = ComponentHarness(node=node)
        h.component.start()
        remote = Topology(originator='10.0.0.2')
        remote.add_interface('remote', [f'10.0.0.{i}' for i in range(2, 25)], now=0)
        payload = self.codec.encode_control([self.codec.build_hello(remote.prepare_hello('remote', now=0))],
            source_ip='10.0.0.2', source_mac='02:00:00:00:00:02', mtu=1500)[0][0]
        self.assertGreater(OLSRv2Codec.decode_frame(payload, mtu=1500)[IP].len, 68)
        h.receive(payload, rxid=1)
        self.assertEqual(h.component.topology.neighbors, ())
        self.assertEqual(h.component.counters['drop_invalid_frame'], 1)
        h.receive(payload, rxid=21)
        self.assertEqual(len(h.component.topology.neighbors), 1)

    def test_application_send_remains_explicitly_unsupported(self):
        h = ComponentHarness()
        with self.assertRaises(NotImplementedError):
            h.component.encode(None)
        with self.assertRaises(NotImplementedError):
            h.component.route([2])

    def test_invalid_radio_binding_is_rejected(self):
        h = ComponentHarness()
        h.component.rxids.add(22)
        with self.assertRaises(ValueError):
            h.component.start()


    def test_sustained_congestion_is_bounded_and_reset_preserves_committed_airtime(self):
        h = ComponentHarness(node=node_config(1, hp_jitter=0, ht_jitter=0,
                                              max_send_delay=.5))
        h.duration = 3
        submitted = []
        h.context._frame_scheduler = lambda frame: (h.frames.append(frame),
                                                    submitted.append((h.time, frame)))
        h.component.start()
        h.advance(0)
        committed = h.frames[0]
        h.component.reset()
        h.advance(.5)
        h.component.start()
        h.advance(15)
        self.assertGreater(h.component.counters['drop_radio_busy'], 0)
        self.assertGreater(len(h.frames), 2)
        self.assertGreaterEqual(h.frames[1].start_time,
                                committed.start_time + committed.duration)
        for previous, following in zip(h.frames, h.frames[1:]):
            self.assertGreaterEqual(following.start_time,
                                    previous.start_time + previous.duration)
        for now, frame in submitted:
            self.assertGreaterEqual(frame.start_time, now + h.lookahead)
            self.assertLessEqual(frame.start_time - now - h.lookahead, .5 + 1e-12)

    def establish_wire_neighbor(self, h, interface_id='radio', source='10.0.0.2', rxid=1):
        remote = Topology(originator=source, will_flooding=15, will_routing=15)
        remote.add_interface('remote', [source], now=0)
        local = h.component.interfaces[interface_id]
        h.component.start()
        delivered = set()
        # Remote core sees only HELLOs actually serialized and submitted by the
        # component. The component receives only checked transport bytes.
        for tick in range(1, 9):
            h.advance(tick)
            for index, frame in enumerate(h.frames):
                if (index in delivered or frame.txid != local.txid
                        or frame.start_time + frame.duration > h.time):
                    continue
                delivered.add(index)
                packet = OLSRv2Codec.decode_packet(bytes(OLSRv2Codec.decode_frame(frame.payload, mtu=1500)[UDP].payload))
                for message in packet.messages:
                    if message.message_type == 0:
                        hello = self.codec.read_hello(message, address_family=remote.address_family,
                                                      metric_type=remote.metric_type)
                        remote.receive_hello(hello, interface_id='remote',
                            source_address=local.source_address, now=h.time)
            payload = self.codec.encode_control([self.codec.build_hello(remote.prepare_hello('remote', now=h.time))],
                source_ip=source, source_mac='02:00:00:00:00:02', mtu=1500)[0][0]
            h.receive(payload, rxid=rxid)
        self.assertTrue(any(n.symmetric for n in h.component.topology.neighbors))
        self.assertTrue(any(n.symmetric for n in remote.neighbors))
        return remote

    def assert_forwarded_tc(self, h, remote, expected_sources):
        advertisement = remote.prepare_tc(now=h.time)
        self.assertIsNotNone(advertisement)
        message = self.codec.build_tc(advertisement)
        remote.record_tc_generated(advertisement, now=h.time)
        self.assertIsNotNone(message)
        initial_limit, initial_count = message.hop_limit, message.hop_count
        payload = self.codec.encode_control([message], source_ip=remote.originator,
            source_mac='02:00:00:00:00:02', mtu=1500)[0][0]
        mark = len(h.frames)
        rxid = h.component.interfaces['radio'].rxid
        h.receive(payload, rxid=rxid)
        h.receive(payload, rxid=rxid)
        h.advance(h.time + .75)
        forwarded = []
        for frame in h.frames[mark:]:
            transport = OLSRv2Codec.decode_frame(frame.payload, mtu=1500)
            for candidate in OLSRv2Codec.decode_packet(bytes(transport[UDP].payload)).messages:
                if candidate.message_type == 1 and candidate.originator == message.originator:
                    forwarded.append((frame.txid, transport[IP].src, candidate))
        self.assertEqual({txid: source for txid, source, _ in forwarded}, expected_sources)
        self.assertEqual(len(forwarded), len(expected_sources))
        for _, _, candidate in forwarded:
            self.assertEqual(candidate.hop_limit, initial_limit - 1)
            self.assertEqual(candidate.hop_count, initial_count + 1)
            self.assertEqual(candidate.seq_num, message.seq_num)
            self.assertEqual(candidate.originator, message.originator)
        self.assertGreater(h.component.counters['duplicate_tc'], 0)

    def test_wire_tc_forwarding_changes_hops_once_and_suppresses_duplicates(self):
        h = ComponentHarness(node=node_config(1, will_flooding=15, will_routing=15))
        remote = self.establish_wire_neighbor(h)
        self.assert_forwarded_tc(h, remote, {1: '10.0.0.1'})

    def test_multi_interface_wire_receive_routes_and_forwards_with_each_source(self):
        node = node_config(1, will_flooding=15, will_routing=15)
        node['network_interfaces'].append(dict(name='other', txid=11, rxid=21,
            addresses=['10.1.0.1'], source_address='10.1.0.1', mac='02:00:00:00:01:01'))
        h = ComponentHarness(node=node)
        remote = self.establish_wire_neighbor(h)
        route = h.component.router.lookup_route('10.0.0.2')
        self.assertIsNotNone(route)
        self.assertEqual(route.interface_id, 'radio')
        self.assertEqual(str(route.next_hop), '10.0.0.2')
        self.assertTrue(h.component.topology.links('radio'))
        self.assertEqual(h.component.topology.links('other'), ())
        self.assert_forwarded_tc(h, remote, {1: '10.0.0.1', 11: '10.1.0.1'})


if __name__ == '__main__':
    unittest.main()
