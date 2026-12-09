import unittest
from ipaddress import ip_network

from sim_env.protocols.olsrv2.codec import OLSRv2Codec
from sim_env.protocols.olsrv2.common import InterfaceParameters, LinkStatus
from sim_env.protocols.olsrv2.message import AddressBlock, HelloMessage, ManetMessage, ManetPacket, TLV, TLVBlock, encode_time
from sim_env.protocols.olsrv2.topology import Topology


codec = OLSRv2Codec()


def receive_hello(topology, message, **context):
    try:
        hello = HelloMessage(bytes(message), address_family=topology.address_family,
                                 metric_type=topology.metric_type)
    except ValueError:
        return False
    return topology.receive_hello(hello, **context)


def hello(local=('10.0.0.2',), *, other=(), links=(), neighbors=(), validity=6):
    blocks = []
    identities = [ip_network(address) for address in (*local, *other)]
    originator = min(identities).network_address.packed if identities else None
    for tlv_type, entries in (
        (2, [(addr, 0) for addr in local] + [(addr, 1) for addr in other]),
        (3, links), (4, neighbors),
    ):
        for address, value in entries:
            address = ip_network(address)
            tlvs = [TLV(type=tlv_type, value=bytes([value]))]
            if tlv_type == 3 and value in (LinkStatus.HEARD, LinkStatus.SYMMETRIC):
                tlvs.append(TLV(type=7, value=b'\x80\x00'))  # Incoming link cost 1.
            blocks.append(AddressBlock.from_addresses(
                [address.network_address.packed], prefix_lengths=[address.prefixlen],
                tlvs=tlvs,
            ))
    size = blocks[0].address_size if blocks else 4
    return ManetMessage(
        address_length=size - 1, originator=originator,
        tlv_block=TLVBlock(tlvs=[TLV(type=1, value=bytes([encode_time(validity)])),
                                 TLV(type=7, value=b'\x77')]),
        address_blocks=blocks,
    )


def node(*addresses):
    originator = ip_network(addresses[0]).network_address
    result = Topology(originator=originator, address_family=originator.version)
    result.add_interface('radio', addresses, now=0)
    return result


def exchange(sender, receiver, source, *, now=0, interface='radio'):
    packet = ManetPacket(messages=[sender.prepare_hello(interface, now=now)])
    message = OLSRv2Codec.decode_packet(OLSRv2Codec.encode_packet(packet)).messages[0]
    return receive_hello(receiver, message, interface_id=interface, source_address=source, now=now)


class NHDPTests(unittest.TestCase):
    def test_independent_hello_bytes_with_source_address_fallback(self):
        # RFC 5497 section 9.2: VALIDITY_TIME type 1, code 0x64 = 6 s.
        message = OLSRv2Codec.decode_packet(bytes.fromhex('00 0003 000a 0004 01100164')).messages[0]
        a = node('10.0.0.1')
        self.assertTrue(receive_hello(a, message, interface_id='radio', source_address='10.0.0.2', now=10))
        self.assertEqual(a.links('radio')[0].heard_until, 16)
        self.assertEqual(a.links('radio')[0].status(10), LinkStatus.HEARD)

    def test_standard_interval_and_validity_types_have_distinct_meanings(self):
        a = node('10.0.0.1')
        # Independent fixture: type 0 interval=2 s, type 1 validity=6 s.
        raw = bytes.fromhex('00 0003 000e 0008 00100158 01100164')
        wire = codec.decode_packet(raw).messages[0]
        decoded = HelloMessage(bytes(wire), address_family=4, metric_type=0)
        self.assertEqual((decoded.interval, decoded.validity), (2, 6))
        self.assertTrue(a.receive_hello(decoded, interface_id='radio', source_address='10.0.0.2', now=0))
        self.assertEqual(a.links('radio')[0].heard_until, 6)
        message = ManetMessage(bytes(a.prepare_hello('radio', now=0)))
        advertised = {tlv.type: tlv.value for tlv in message.tlv_block.tlvs
                      if tlv.type in (0, 1)}
        self.assertEqual(advertised, {0: b'\x58', 1: b'\x64'})
        interval_only = OLSRv2Codec.decode_packet(bytes.fromhex('00 0003 000a 0004 00100158')).messages[0]
        self.assertFalse(receive_hello(a, interval_only, interface_id='radio',
                                       source_address='10.0.0.3', now=0))

    def test_discovery_and_symmetric_confirmation_over_wire(self):
        a, b = node('10.0.0.1'), node('10.0.0.2')
        self.assertTrue(exchange(a, b, '10.0.0.1'))
        self.assertEqual(b.links('radio')[0].status(0), LinkStatus.HEARD)
        self.assertFalse(b.neighbors[0].symmetric)
        self.assertTrue(exchange(b, a, '10.0.0.2'))
        self.assertEqual(a.links('radio')[0].status(0), LinkStatus.SYMMETRIC)
        self.assertTrue(exchange(a, b, '10.0.0.1'))
        self.assertTrue(a.neighbors[0].symmetric)
        self.assertTrue(b.neighbors[0].symmetric)

    def test_symmetry_heard_and_record_expire_at_different_deadlines(self):
        a = node('10.0.0.1')
        receive_hello(a, hello(links=[('10.0.0.1', 2)]),
                        interface_id='radio', source_address='10.0.0.2', now=0)
        receive_hello(a, hello(), interface_id='radio', source_address='10.0.0.2', now=2)
        self.assertEqual(a.next_expiry, 6)
        a.expire(6)
        self.assertEqual(a.links('radio')[0].status(6), LinkStatus.HEARD)
        self.assertFalse(a.neighbors[0].symmetric)
        self.assertEqual(a.lost_neighbors[ip_network('10.0.0.2')], 12)
        a.expire(8)
        self.assertEqual(a.neighbors, ())  # RFC 6130 section 13.3, not L_time.
        self.assertEqual(a.links('radio')[0].status(8), LinkStatus.LOST)
        a.expire(12)
        self.assertFalse(a.lost_neighbors)
        a.expire(14)
        self.assertEqual(a.links('radio'), ())
        self.assertIsNone(a.next_expiry)

    def test_large_time_step_does_not_restart_lost_hold_time(self):
        a = node('10.0.0.1')
        receive_hello(a, hello(links=[('10.0.0.1', 2)]),
                        interface_id='radio', source_address='10.0.0.2', now=0)
        a.expire(100)
        self.assertFalse(a.lost_neighbors)
        self.assertFalse(a.neighbors)
        self.assertFalse(a.links('radio'))

    def test_partial_hello_does_not_withdraw_unmentioned_two_hop_neighbor(self):
        a = node('10.0.0.1')
        receive_hello(a, hello(links=[('10.0.0.1', 2), ('10.0.0.3', 1)]),
                        interface_id='radio', source_address='10.0.0.2', now=0)
        receive_hello(a, hello(links=[('10.0.0.1', 2)]),
                        interface_id='radio', source_address='10.0.0.2', now=2)
        self.assertEqual(a.two_hop('radio')[0].address, ip_network('10.0.0.3'))
        self.assertEqual(a.two_hop('radio')[0].expires, 6)
        a.expire(6)
        self.assertFalse(a.two_hop('radio'))
        self.assertTrue(a.neighbors[0].symmetric)

    def test_explicit_two_hop_loss_and_symmetry_precedence(self):
        a = node('10.0.0.1')
        for time, state, expected in ((0, 1, True), (1, 0, False), (2, 1, True)):
            message = hello(links=[('10.0.0.1', 2), ('10.0.0.3', state)],
                            neighbors=[('10.0.0.3', 0)])
            receive_hello(a, message, interface_id='radio', source_address='10.0.0.2', now=time)
            self.assertEqual(bool(a.two_hop('radio')), expected)

    def test_one_failed_interface_does_not_remove_symmetric_neighbor(self):
        a = node('10.0.0.1')
        a.add_interface('second', ['10.1.0.1'], now=0)
        receive_hello(a, hello(other=['10.1.0.2'], links=[('10.0.0.1', 2)]),
                        interface_id='radio', source_address='10.0.0.2', now=0)
        receive_hello(a, hello(['10.1.0.2'], other=['10.0.0.2'], links=[('10.1.0.1', 2)]),
                        interface_id='second', source_address='10.1.0.2', now=1)
        self.assertEqual(len(a.neighbors), 1)
        a.remove_interface('radio', now=2)
        self.assertTrue(a.neighbors[0].symmetric)
        self.assertFalse(a.lost_neighbors)
        self.assertIn(ip_network('10.0.0.1'), a.removed_addresses)

    def test_neighbor_address_change_removes_old_links_and_two_hop_information(self):
        a = node('10.0.0.1')
        receive_hello(a, hello(['10.0.0.2', '10.0.0.4'], links=[('10.0.0.1', 2), ('10.0.0.3', 1)]),
                        interface_id='radio', source_address='10.0.0.2', now=0)
        receive_hello(a, hello(['10.0.0.4'], links=[('10.0.0.1', 2)]),
                        interface_id='radio', source_address='10.0.0.4', now=1)
        self.assertEqual(a.neighbors[0].addresses, frozenset([ip_network('10.0.0.4')]))
        self.assertEqual(a.links('radio')[0].neighbor_addresses, a.neighbors[0].addresses)
        self.assertEqual(a.two_hop('radio')[0].neighbor_addresses, a.neighbors[0].addresses)
        self.assertIn(ip_network('10.0.0.2'), a.lost_neighbors)

    def test_duplicate_hello_refreshes_without_duplicate_records(self):
        a = node('10.0.0.1')
        message = hello(links=[('10.0.0.1', 2), ('10.0.0.3', 1)])
        for time in (0, 1, 1):
            self.assertTrue(receive_hello(a, message, interface_id='radio', source_address='10.0.0.2', now=time))
        self.assertEqual(len(a.links('radio')), 1)
        self.assertEqual(len(a.neighbors), 1)
        self.assertEqual(len(a.two_hop('radio')), 1)
        self.assertEqual(a.two_hop('radio')[0].expires, 7)

    def test_merging_symmetric_links_advertises_lost_neighbor_addresses(self):
        a = node('10.0.0.1')
        for peer in ('10.0.0.2', '10.0.0.3'):
            receive_hello(a, hello([peer], links=[('10.0.0.1', 2)]),
                            interface_id='radio', source_address=peer, now=0)
        receive_hello(a, hello(['10.0.0.2', '10.0.0.3']), interface_id='radio',
                        source_address='10.0.0.2', now=1)
        self.assertFalse(a.neighbors[0].symmetric)
        self.assertEqual(set(a.lost_neighbors), {ip_network('10.0.0.2'), ip_network('10.0.0.3')})

    def test_neighbor_merge_that_empties_a_link_applies_symmetry_loss(self):
        a = node('10.0.0.1')
        receive_hello(a, hello(['10.0.0.2'], other=['10.0.0.9'], links=[('10.0.0.1', 2)]),
                        interface_id='radio', source_address='10.0.0.2', now=0)
        receive_hello(a, hello(['10.0.0.3']), interface_id='radio', source_address='10.0.0.3', now=0)
        receive_hello(a, hello(['10.0.0.3'], other=['10.0.0.9']),
                        interface_id='radio', source_address='10.0.0.3', now=1)
        self.assertEqual(set(a.lost_neighbors), {
            ip_network('10.0.0.2'), ip_network('10.0.0.3'), ip_network('10.0.0.9'),
        })

    def test_neighbor_merge_and_explicit_loss_on_surviving_link(self):
        a = node('10.0.0.1')
        receive_hello(a, hello(['10.0.0.2'], links=[('10.0.0.1', 2)]),
                        interface_id='radio', source_address='10.0.0.2', now=0)
        receive_hello(a, hello(['10.0.0.3']), interface_id='radio', source_address='10.0.0.3', now=0)
        receive_hello(a, hello(['10.0.0.2'], other=['10.0.0.3'], links=[('10.0.0.1', 0)]),
                        interface_id='radio', source_address='10.0.0.2', now=1)
        self.assertFalse(a.neighbors[0].symmetric)
        self.assertEqual(set(a.lost_neighbors), {ip_network('10.0.0.2'), ip_network('10.0.0.3')})

    def test_merged_symmetric_link_replacement_discards_old_two_hop_data(self):
        a = node('10.0.0.1')
        for peer, remote in (('10.0.0.2', '10.0.0.8'), ('10.0.0.3', '10.0.0.9')):
            receive_hello(a, hello([peer], links=[('10.0.0.1', 2), (remote, 1)]),
                            interface_id='radio', source_address=peer, now=0)
        self.assertEqual(len(a.two_hop('radio')), 2)
        receive_hello(a, hello(['10.0.0.2', '10.0.0.3'], links=[('10.0.0.1', 2)]),
                        interface_id='radio', source_address='10.0.0.2', now=1)
        self.assertTrue(a.neighbors[0].symmetric)
        self.assertFalse(a.lost_neighbors)
        self.assertFalse(a.two_hop('radio'))

    def test_loss_on_one_interface_clears_only_that_interfaces_two_hop_data(self):
        a = node('10.0.0.1')
        a.add_interface('second', ['10.1.0.1'], now=0)
        receive_hello(a, hello(other=['10.1.0.2'], links=[('10.0.0.1', 2), ('10.0.0.9', 1)]),
                        interface_id='radio', source_address='10.0.0.2', now=0)
        receive_hello(a, hello(['10.1.0.2'], other=['10.0.0.2'], links=[('10.1.0.1', 2), ('10.0.0.9', 1)]),
                        interface_id='second', source_address='10.1.0.2', now=0)
        receive_hello(a, hello(other=['10.1.0.2'], links=[('10.0.0.1', 0)]),
                        interface_id='radio', source_address='10.0.0.2', now=1)
        self.assertTrue(a.neighbors[0].symmetric)
        self.assertFalse(a.lost_neighbors)
        self.assertFalse(a.two_hop('radio'))
        self.assertEqual(len(a.two_hop('second')), 1)

    def test_two_hop_source_tracks_surviving_interface_address_change(self):
        a = node('10.0.0.1')
        receive_hello(a, hello(links=[('10.0.0.1', 2), ('10.0.0.9', 1)]),
                        interface_id='radio', source_address='10.0.0.2', now=0)
        receive_hello(a, hello(['10.0.0.2', '10.0.0.3'], links=[('10.0.0.1', 2)]),
                        interface_id='radio', source_address='10.0.0.2', now=1)
        receive_hello(a, hello(['10.0.0.3'], other=['10.0.0.2'], links=[('10.0.0.1', 2)]),
                        interface_id='radio', source_address='10.0.0.3', now=2)
        self.assertEqual(a.two_hop('radio')[0].neighbor_addresses, frozenset([ip_network('10.0.0.3')]))
        self.assertEqual(a.two_hop('radio')[0].expires, 6)

    def test_two_hop_excludes_local_and_recently_removed_prefixes(self):
        a = node('10.0.0.1', '10.1.0.0/24')
        message = hello(links=[('10.0.0.1', 2)], neighbors=[('10.1.0.42', 1)])
        receive_hello(a, message, interface_id='radio', source_address='10.0.0.2', now=0)
        self.assertFalse(a.two_hop('radio'))
        a.remove_address('radio', '10.1.0.0/24', now=1)
        receive_hello(a, message, interface_id='radio', source_address='10.0.0.2', now=2)
        self.assertFalse(a.two_hop('radio'))

    def test_two_hop_target_becoming_sending_interface_address_is_removed(self):
        a = node('10.0.0.1')
        receive_hello(a, hello(links=[('10.0.0.1', 2), ('10.0.0.9', 1)]),
                        interface_id='radio', source_address='10.0.0.2', now=0)
        receive_hello(a, hello(['10.0.0.2', '10.0.0.9'], links=[('10.0.0.1', 2)]),
                        interface_id='radio', source_address='10.0.0.2', now=1)
        self.assertFalse(a.two_hop('radio'))

    def test_invalid_hello_does_not_even_expire_existing_information(self):
        a = node('10.0.0.1')
        receive_hello(a, hello(), interface_id='radio', source_address='10.0.0.2', now=0)
        before = (a.neighbors, a.links('radio'), a.next_expiry)
        bad = hello(['10.0.0.1'])  # Remote claims our address.
        self.assertFalse(receive_hello(a, bad, interface_id='radio', source_address='10.0.0.2', now=10))
        self.assertEqual((a.neighbors, a.links('radio'), a.next_expiry), before)

    def test_rfc7188_unknown_values_extensions_and_length_rules(self):
        a = node('10.0.0.1')
        message = hello(links=[('10.0.0.1', 2)])
        block = AddressBlock.from_addresses([b'\x0a\x00\x00\x03'], tlvs=[
            TLV(type=3, value=b'\x01\xff'),  # excess byte ignored
            TLV(type=3, value=b'\xff'),       # unspecified ignored
            TLV(type=2, type_ext=1, value=b'\x00'),
        ])
        message.address_blocks.append(block)
        self.assertTrue(receive_hello(a, message, interface_id='radio', source_address='10.0.0.2', now=0))
        self.assertEqual(a.two_hop('radio')[0].address, ip_network('10.0.0.3'))
        empty = hello(links=[('10.0.0.1', 2)])
        empty.address_blocks.append(AddressBlock.from_addresses([b'\x0a\x00\x00\x03'], tlvs=[TLV(type=3)]))
        self.assertTrue(receive_hello(a, empty, interface_id='radio', source_address='10.0.0.2', now=1))
        self.assertFalse(a.two_hop('radio'))  # empty value zero-extends to LOST

    def test_conflicting_status_across_address_blocks_is_rejected(self):
        a = node('10.0.0.1')
        message = hello(links=[('10.0.0.1', 2), ('10.0.0.1', 0)])
        self.assertFalse(receive_hello(a, message, interface_id='radio', source_address='10.0.0.2', now=0))
        self.assertFalse(a.neighbors)

    def test_invalid_hops_and_duplicate_time_alias_do_not_change_state(self):
        messages = []
        for field, flag, value in (('hop_limit', 4, 2), ('hop_count', 2, 1)):
            message = hello()
            setattr(message, field, value)
            message.flags |= flag
            messages.append(message)
        duplicate = hello()
        duplicate.tlv_block.tlvs.append(TLV(type=1, type_ext=0, value=b'\x64'))
        messages.append(duplicate)
        missing = hello()
        missing.tlv_block = TLVBlock()
        messages.append(missing)
        for message in messages:
            a = node('10.0.0.1')
            self.assertFalse(receive_hello(a, message, interface_id='radio', source_address='10.0.0.2', now=0))
            self.assertFalse(a.links('radio'))
            self.assertFalse(a.neighbors)

    def test_non_manet_addresses_advertised_and_large_local_set_split_into_blocks(self):
        a = node('10.0.0.1')
        a.add_interface('service', ['10.1.0.1'], now=0, manet=False)
        message = ManetMessage(bytes(a.prepare_hello('radio', now=0)))
        values = {}
        for block in message.address_blocks:
            for tlv in block.tlv_block.tlvs:
                for index, value in tlv.iter_values(len(block.addresses)):
                    if tlv.type == 2:
                        values[block.addresses[index]] = value
        self.assertEqual(values[b'\x0a\x01\x00\x01'], b'\x01')
        with self.assertRaises(ValueError):
            a.prepare_hello('service', now=0)
        many = Topology(originator='10.2.0.1')
        many.add_interface('radio', [f'10.2.{i // 256}.{i % 256}' for i in range(256)], now=0)
        message = many.prepare_hello('radio', now=0)
        packet = codec.decode_packet(codec.encode_packet(ManetPacket(messages=[message])))
        self.assertEqual([block.num_addr for block in packet.messages[0].address_blocks], [255, 1])

    def test_source_fallback_and_recent_local_address_protection(self):
        a = node('10.0.0.1', '10.0.0.9')
        a.remove_address('radio', '10.0.0.9', now=0)
        self.assertFalse(receive_hello(a, hello(local=()), interface_id='radio', source_address='10.0.0.9', now=0))
        self.assertTrue(receive_hello(a, hello(local=()), interface_id='radio', source_address='10.0.0.2', now=0))
        self.assertEqual(a.neighbors[0].addresses, frozenset([ip_network('10.0.0.2')]))

    def test_decoded_hello_can_resolve_different_sources(self):
        a = node('10.0.0.1')
        decoded = HelloMessage(bytes(hello(local=())), address_family=4, metric_type=0)
        for source in ('10.0.0.2', '10.0.0.3'):
            self.assertTrue(a.receive_hello(decoded, interface_id='radio', source_address=source, now=0))
        self.assertEqual({address for n in a.neighbors for address in n.addresses},
                         {ip_network('10.0.0.2'), ip_network('10.0.0.3')})
        self.assertFalse(decoded.addresses)
        self.assertIsNone(decoded.originator)

    def test_ipv6_multiple_addresses_and_prefix_overlap(self):
        a = node('2001:db8::1', '2001:db8:1::/64')
        message = hello(['2001:db8::2'], links=[('2001:db8::1', 2)])
        self.assertTrue(receive_hello(a, message, interface_id='radio', source_address='2001:db8::2', now=0))
        self.assertFalse(receive_hello(a, hello(['2001:db8:1::2']), interface_id='radio',
                                       source_address='2001:db8:1::2', now=0))

    def test_adding_local_address_purges_conflicting_remote_router(self):
        a = node('10.0.0.1')
        receive_hello(a, hello(['10.0.0.2', '10.0.0.3'], links=[('10.0.0.1', 2)]),
                        interface_id='radio', source_address='10.0.0.2', now=0)
        a.add_address('radio', '10.0.0.3', now=1)
        self.assertFalse(a.neighbors)
        self.assertFalse(a.links('radio'))
        self.assertNotIn(ip_network('10.0.0.3'), a.lost_neighbors)

    def test_local_clock_origins_do_not_affect_relative_validity(self):
        a, b = node('10.0.0.1'), node('10.0.0.2')
        receive_hello(a, b.prepare_hello('radio', now=1000), interface_id='radio', source_address='10.0.0.2', now=5)
        self.assertEqual(a.links('radio')[0].heard_until, 11)
        receive_hello(b, a.prepare_hello('radio', now=5), interface_id='radio', source_address='10.0.0.1', now=1000)
        self.assertEqual(b.links('radio')[0].symmetric_until, 1006)

    def test_parameter_constraints_and_read_only_information(self):
        with self.assertRaises(ValueError):
            InterfaceParameters(hello_interval=3, refresh_interval=2)
        with self.assertRaises(ValueError):
            InterfaceParameters(h_hold_time=1)
        a = node('10.0.0.1')
        with self.assertRaises(TypeError):
            a.interfaces['new'] = a.interfaces['radio']
        a.expire(1)
        with self.assertRaises(ValueError):
            a.expire(0)


if __name__ == '__main__':
    unittest.main()
