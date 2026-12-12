"""Control component tests with caller-owned logical time; no RTI process."""
from struct import pack
from ipaddress import ip_address
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from zlib import crc32

from scapy.layers.inet import IP, UDP
from scapy.layers.l2 import Ether

from simpy import Environment

from sim_env.protocols.common import ReceivedFrame
from sim_env.protocols.manager import ProtocolManager
from sim_env.protocols.olsrv2 import codec
from sim_env.protocols.olsrv2.protocol import OLSRv2Protocol
from sim_env.protocols.olsrv2.config import OLSRv2Config
from sim_env.protocols.olsrv2.message import ControlFrame, HelloMessage, ManetMessage, ManetPacket, TLV, TLVBlock
from sim_env.units import NetworkInterface
from sim_env.protocols.olsrv2.topology import Topology


def node_config(uid, **overrides):
    return dict(olsrv2_config=overrides,
        network_interfaces=[dict(name='radio', txid=uid, rxid=uid,
            addresses=[f'10.0.0.{uid}'], source_address=f'10.0.0.{uid}',
            mac=f'02:00:00:00:00:{uid:02x}')])


class ComponentHarness:
    def __init__(self, uid=1, *, node=None):
        self.time = 0.0
        self.env = Environment()
        self.frames = []
        self.submission_times = []
        self.duration = .001
        self.lookahead = .01
        node = node or node_config(uid)
        interfaces = [NetworkInterface(**i) for i in node['network_interfaces']]
        self.unit = SimpleNamespace(
            alive=True,
            federate=self,
            config=self,
            data=SimpleNamespace(uid=uid, network_interfaces=interfaces, protocol_types=[]),
            team_config=SimpleNamespace(olsrv2_config=OLSRv2Config(**node['olsrv2_config'])),
        )
        self.manager = ProtocolManager(self.unit, self.env, self.fail_application)
        self.manager.send = self.manager.send_bytes = self.fail_application
        self.manager.schedule_frame = self.schedule_frame
        self.component = OLSRv2Protocol(self.manager)
        self.component.txids.update(i.txid for i in interfaces)
        self.component.rxids.update(i.rxid for i in interfaces)

    def schedule_frame(self, frame):
        self.frames.append(frame)
        self.submission_times.append(self.time)
        return SimpleNamespace(duration=self.duration)

    def fail_application(self, *args):
        raise AssertionError('control plane must not use application messaging')

    def advance(self, until):
        while self.env.peek() <= until:
            self.time = self.env.peek()
            self.env.step()
        self.time = until
        if self.env.now < until:
            self.env.run(until=until)

    def receive(self, payload, rxid=1):
        self.component.receive(ReceivedFrame(
            receive_time=self.time, from_uid=9999, from_txid=9999,
            receive_uid=self.unit.data.uid, receive_rxid=rxid, payload=payload))

    def messages(self):
        messages = []
        for frame in self.frames:
            transport = codec.decode_frame(frame.payload)
            messages.extend((frame, message) for message in transport[ManetPacket].messages)
        return messages


class ComponentTests(unittest.TestCase):
    def encode(self, message, source_ip):
        frame = ControlFrame.from_packet(
            ManetPacket(messages=[message]),
            source_ip=source_ip,
            source_mac='02:00:00:00:00:02',
            destination_ip=OLSRv2Config().control_ip,
            destination_mac='01:00:5e:00:00:6d',
            control_port=269,
        )
        return codec.encode_frame(frame)

    def test_start_is_idempotent_and_only_hello_without_neighbors(self):
        h = ComponentHarness()
        h.component.start()
        first = h.env.peek()
        h.component.start()
        self.assertEqual(h.env.peek(), first)
        h.advance(10)
        self.assertTrue(h.frames)
        self.assertTrue(all(message.message_type == 0 for _, message in h.messages()))
        starts = [frame.start_time for frame in h.frames]
        self.assertTrue(all(.5 <= b-a <= 2 for a, b in zip(starts, starts[1:])))
        self.assertIsNone(h.component.state)

    def test_reset_stops_publication_and_restart_retains_radio_reservations(self):
        h = ComponentHarness(node=node_config(1, hp_jitter=0, ht_jitter=0))
        h.duration = 1.0
        h.component.start()
        h.advance(0)
        first = h.frames[0]
        h.component.reset()
        h.advance(.5)
        self.assertEqual(h.frames, [first])
        h.component.start()
        h.advance(3)
        self.assertGreaterEqual(h.frames[1].start_time, first.start_time + h.duration)

    def test_skipped_frame_does_not_reserve_airtime(self):
        h = ComponentHarness(node=node_config(1, hp_jitter=0))
        h.component.start()
        interface = h.component.interfaces['radio']
        with patch.object(h.manager, 'schedule_frame', return_value=None) as schedule:
            h.advance(0)
        schedule.assert_called_once()
        self.assertEqual(interface.tx_available, float('-inf'))
        self.assertEqual(interface.last_hello_tx, float('-inf'))

    def test_reproducible_jitter_and_network_clock_offset_independence(self):
        a, b, c = ComponentHarness(), ComponentHarness(), ComponentHarness(2)
        b.manager.clock.set_time(10000)
        for h in (a, b, c):
            h.component.start()
            h.advance(8)
        self.assertEqual([f.start_time for f in a.frames], [f.start_time for f in b.frames])
        self.assertNotEqual(a.frames[0].start_time, c.frames[0].start_time)

    def test_bad_frames_and_stopped_component_do_not_change_neighbors(self):
        h = ComponentHarness()
        remote = Topology(originator='10.0.0.2')
        remote.add_interface('radio', ['10.0.0.2'], now=0)
        payload = self.encode(remote.prepare_hello('radio', now=0), remote.originator)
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
        sources = {f.txid: codec.decode_frame(f.payload)[IP].src for f in h.frames}
        self.assertEqual(sources, {1: '10.0.0.1', 11: '10.1.0.1'})

    def test_heard_link_triggers_only_its_interface_and_renewal_only_moves_expiry(self):
        node = node_config(1, hp_jitter=0, ht_jitter=0)
        node['network_interfaces'].append(
            dict(
                name='other', txid=11, rxid=21,
                addresses=['10.1.0.1'], source_address='10.1.0.1', mac='02:00:00:00:01:01',
            )
        )
        h = ComponentHarness(node=node)
        h.component.start()
        h.advance(0)
        radio = h.component.interfaces['radio']
        other = h.component.interfaces['other']
        other_periodic = other.hello_event
        remote = Topology(originator='10.0.0.2')
        remote.add_interface('radio', ['10.0.0.2'], now=0)
        payload = self.encode(remote.prepare_hello('radio', now=0), remote.originator)

        h.receive(payload)
        self.assertEqual(radio.hello_event.value, .5)
        self.assertIs(other.hello_event, other_periodic)
        self.assertEqual(h.component._expiry_event.value, 6)
        h.advance(.5)
        self.assertEqual([frame.txid for frame in h.frames[2:]], [1])
        radio_periodic = radio.hello_event
        h.advance(1)
        h.receive(payload)
        self.assertIs(radio.hello_event, radio_periodic)
        self.assertIs(other.hello_event, other_periodic)
        self.assertEqual(h.component._expiry_event.value, 7)

    def test_periodic_hello_includes_due_change_without_triggering_another_hello(self):
        h = ComponentHarness(node=node_config(1, hp_jitter=0, ht_jitter=0))
        h.component.start()
        h.advance(0)
        h.component.topology.add_address('radio', '10.0.0.9', now=0)
        h.advance(2)
        interface = h.component.interfaces['radio']
        self.assertEqual(interface.hello_revision, h.component.topology.hello_revision('radio'))
        self.assertEqual(interface.hello_event.value, 4)
        self.assertEqual([message.interval for _, message in h.messages()], [2, 2])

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
        payload = self.encode(remote.prepare_hello('remote', now=0), remote.originator)
        self.assertGreater(codec.decode_frame(payload)[IP].len, 68)
        h.receive(payload, rxid=1)
        self.assertEqual(h.component.topology.neighbors, ())
        h.receive(payload, rxid=21)
        self.assertEqual(len(h.component.topology.neighbors), 1)

    def test_mtu_packetization_and_oversize(self):
        messages = [HelloMessage() for _ in range(8)]
        oversized = HelloMessage(tlv_block=TLVBlock(tlvs=[TLV(type=250, value=b'x' * 60)]))
        messages.insert(3, oversized)
        with self.assertLogs('sim_env.protocols.olsrv2.codec', level='ERROR'):
            frames = [
                codec.decode_frame(payload)
                for payload in codec.encode_frames(
                    messages, mtu=68, source_ip=ip_address('10.0.0.1'),
                    source_mac='02:00:00:00:00:01', config=OLSRv2Config(),
                )
            ]
        self.assertEqual([len(frame[ManetPacket].messages) for frame in frames], [6, 2])
        self.assertTrue(all(frame[IP].len <= 68 for frame in frames))

    def test_disallows_unusable_sending_addresses(self):
        for source in ('0.0.0.0', '127.0.0.1', '224.0.0.1', '240.0.0.1', '255.255.255.255'):
            node = node_config(1)
            node['network_interfaces'][0].update(source_address=source, addresses=[source])
            with self.subTest(source=source), self.assertRaises(ValueError):
                ComponentHarness(node=node)

    def test_trigger_can_advance_but_not_delay_hello(self):
        h = ComponentHarness(node=node_config(1, hp_jitter=0, ht_jitter=.25))
        h.component.start()
        h.advance(0)
        interface = h.component.interfaces['radio']
        with patch.object(interface.rng, 'uniform', side_effect=[0, .25]):
            h.component._schedule_hello(interface, h.time, periodic=False)
            earlier = interface.hello_event
            h.component._schedule_hello(interface, h.time, periodic=False)
        self.assertIs(interface.hello_event, earlier)
        h.advance(.5)
        self.assertEqual([message.interval for _, message in h.messages()], [2, None])

    def test_changed_tc_keeps_earlier_deadline(self):
        h = ComponentHarness()
        h.component.start()
        with patch.object(h.component._rng, 'uniform', side_effect=[.1, .4]):
            h.component.topology.set_attached_network('172.16.0.0/16', metric=1, now=0)
            h.component._refresh_timers()
            earlier = h.component._tc_event
            h.component.topology.set_attached_network('172.16.0.0/16', metric=2, now=0)
            h.component._refresh_timers()
        self.assertIsNotNone(earlier)
        self.assertIs(h.component._tc_event, earlier)

    def test_control_port_is_checked_per_team_on_cached_frames(self):
        sender = ComponentHarness(2, node=node_config(2, control_port=4754, hp_jitter=0))
        sender.component.start()
        sender.advance(0)
        payload = sender.frames[0].payload
        frame = codec.decode_frame(payload)
        self.assertEqual((frame[UDP].sport, frame[UDP].dport), (4754, 4754))
        self.assertIsInstance(frame[ManetPacket].messages[0], HelloMessage)

        for port, expected in ((269, 0), (4754, 1), (1269, 0)):
            with self.subTest(port=port):
                receiver = ComponentHarness(node=node_config(1, control_port=port))
                receiver.component.start()
                receiver.receive(payload)
                self.assertEqual(len(receiver.component.topology.neighbors), expected)

    def test_control_channel_rejects_valid_frames_before_topology(self):
        h = ComponentHarness()
        h.component.start()
        remote = Topology(originator='10.0.0.2')
        remote.add_interface('radio', ['10.0.0.2'], now=0)
        hello = remote.prepare_hello('radio', now=0)
        cases = (
            (Ether, 'dst', '02:00:00:00:00:01'),
            (Ether, 'src', '00:00:00:00:00:00'),
            (Ether, 'src', '01:00:00:00:00:01'),
            (Ether, 'src', 'ff:ff:ff:ff:ff:ff'),
            (IP, 'dst', '224.0.0.110'),
            (IP, 'src', '0.0.0.0'),
            (IP, 'src', '127.0.0.1'),
            (IP, 'src', '224.0.0.1'),
            (IP, 'src', '240.0.0.1'),
            (IP, 'src', '255.255.255.255'),
            (IP, 'ttl', 2),
            (UDP, 'sport', 270),
            (UDP, 'dport', 270),
        )
        with patch.object(h.component.topology, 'receive_hello') as receive_hello:
            for layer, field, value in cases:
                with self.subTest(layer=layer.__name__, field=field, value=value):
                    frame = ControlFrame.from_packet(
                        ManetPacket(messages=[hello]),
                        source_ip='10.0.0.2',
                        source_mac='02:00:00:00:00:02',
                        destination_ip=h.component.config.control_ip,
                        destination_mac=h.component.config.control_mac,
                        control_port=h.component.config.control_port,
                    )
                    (frame if layer is Ether else frame[layer]).setfieldval(field, value)
                    body = bytes(frame).ljust(60, b'\0')
                    payload = body + pack('<I', crc32(body))
                    h.receive(payload)
            receive_hello.assert_not_called()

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
        h.component.start()
        h.advance(0)
        committed = h.frames[0]
        h.component.reset()
        h.advance(.5)
        h.component.start()
        h.advance(15)
        self.assertGreater(len(h.frames), 2)
        self.assertGreaterEqual(h.frames[1].start_time, committed.start_time + h.duration)
        for previous, following in zip(h.frames, h.frames[1:]):
            self.assertGreaterEqual(following.start_time, previous.start_time + h.duration)
        for now, frame in zip(h.submission_times, h.frames):
            self.assertGreaterEqual(frame.start_time, now + h.lookahead)
            self.assertLessEqual(frame.start_time - now - h.lookahead, .5 + 1e-12)

    def establish_wire_neighbor(self, h, interface_id='radio', source='10.0.0.2', rxid=1):
        remote = Topology(originator=source, will_flooding=15, will_routing=15)
        remote.add_interface('remote', [source], now=0)
        local = h.component.interfaces[interface_id].network
        h.component.start()
        delivered = set()
        # Remote core sees only HELLOs actually serialized and submitted by the
        # component. The component receives only checked transport bytes.
        for tick in range(1, 9):
            h.advance(tick)
            for index, frame in enumerate(h.frames):
                if (
                    index in delivered
                    or frame.txid != local.txid
                    or frame.start_time + h.duration > h.time
                ):
                    continue
                delivered.add(index)
                transport = codec.decode_frame(frame.payload)
                for message in transport[ManetPacket].messages:
                    if message.message_type == 0:
                        remote.receive_hello(message, interface_id='remote',
                            source_address=local.source_address, now=h.time)
            payload = self.encode(remote.prepare_hello('remote', now=h.time), source)
            h.receive(payload, rxid=rxid)
        self.assertTrue(any(n.symmetric for n in h.component.topology.neighbors))
        self.assertTrue(any(n.symmetric for n in remote.neighbors))
        return remote

    def assert_forwarded_tc(self, h, remote, expected_sources):
        advertisement = remote.prepare_tc(now=h.time)
        self.assertIsNotNone(advertisement)
        message = advertisement
        remote.record_tc_generated(advertisement, now=h.time)
        self.assertIsNotNone(message)
        initial_limit, initial_count = message.hop_limit, message.hop_count
        payload = self.encode(message, remote.originator)
        mark = len(h.frames)
        rxid = h.component.interfaces['radio'].network.rxid
        h.receive(payload, rxid=rxid)
        h.receive(payload, rxid=rxid)
        forwarded = []
        for frame in h.frames[mark:]:
            transport = codec.decode_frame(frame.payload)
            for candidate in transport[ManetPacket].messages:
                if candidate.message_type == 1 and candidate.originator == message.originator:
                    forwarded.append((frame.txid, transport[IP].src, candidate))
        self.assertEqual({txid: source for txid, source, _ in forwarded}, expected_sources)
        self.assertEqual(len(forwarded), len(expected_sources))
        for _, _, candidate in forwarded:
            self.assertEqual(candidate.hop_limit, initial_limit - 1)
            self.assertEqual(candidate.hop_count, initial_count + 1)
            self.assertEqual(candidate.seq_num, message.seq_num)
            self.assertEqual(candidate.originator, message.originator)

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
