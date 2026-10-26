import unittest

from sim_env.protocols.clock import ProtocolClock
from sim_env.protocols.link16.config import Link16NetworkConfig, Link16Resource
from sim_env.protocols.link16.schedule import Link16Schedule


def resource(**changes):
    return Link16Resource(**dict(
        tx_uid=1, npg=5, net=0,
        slot_set='B', index=1, rrn=6, word_capacity=3,
    ) | changes)


def network(**changes):
    return Link16NetworkConfig(**dict(
        ntr_uid=1, time_origin=1.0,
        resources=[
            resource(npg=1, slot_set='A', index=0),
            resource(index=0),
            resource(tx_uid=2),
        ],
    ) | changes)


class Link16ResourceTests(unittest.TestCase):
    def test_interleaved_sets_and_recurrence_rates(self):
        for slot_set, phase in (('A', 3), ('B', 4), ('C', 5)):
            block = resource(slot_set=slot_set)
            self.assertEqual(block.phase_slot, phase)
        for rrn, slots, period in ((6, 1536, 12), (7, 768, 6), (8, 384, 3)):
            block = resource(rrn=rrn)
            self.assertEqual(block.period_slots, slots)
            self.assertEqual(block.period, period)

    def test_epoch_indices_with_the_same_phase_are_equivalent(self):
        self.assertEqual(resource(index=1).phase_slot, resource(index=513).phase_slot)

    def test_invalid_resource_parameters_are_rejected(self):
        for changes in (
            {'tx_uid': -1}, {'tx_uid': 1 << 15}, {'tx_uid': True},
            {'net': 1}, {'net': True},
            {'slot_set': 'D'}, {'index': -1}, {'index': 32768},
            {'rrn': -1}, {'rrn': 16}, {'rrn': True},
            {'npg': 0}, {'npg': 512}, {'word_capacity': 4},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                resource(**changes)

    def test_network_requires_an_entry_resource_owned_by_ntr(self):
        plan = network()
        for resources in (
            plan.resources[1:],
            [plan.resources[0].model_copy(update={'tx_uid': 2}), *plan.resources[1:]],
        ):
            with self.subTest(resources=resources), self.assertRaisesRegex(ValueError, 'NTR'):
                network(resources=resources)

    def test_resource_plan_does_not_impose_component_publish_policy(self):
        plan = network()
        resources = [plan.resources[0], plan.resources[2],
                     resource(tx_uid=2, slot_set='C')]
        self.assertEqual(network(resources=resources, participant_timeout=1).resources, resources)

    def test_removed_rx_lists_are_rejected(self):
        with self.assertRaises(ValueError):
            resource(rx_uids=[2])

    def test_different_recurrence_rates_cannot_hide_a_collision(self):
        plan = network()
        with self.assertRaisesRegex(ValueError, 'overlap'):
            network(resources=[
                *plan.resources[:2],
                resource(tx_uid=2, index=256, rrn=7),
            ])

    def test_old_independent_publish_intervals_are_not_accepted(self):
        for field in ('entry_interval', 'ppli_interval'):
            with self.subTest(field=field), self.assertRaises(ValueError):
                network(**{field: 12.0})


class Link16ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.clock = ProtocolClock(lambda: self.now)
        self.schedule = Link16Schedule(self.clock, time_origin=1.0)

    def test_slot_is_calculated_without_scheduler_events_or_expanded_tables(self):
        slot, start, end = self.schedule.find_slot(resource(), earliest=0.001, now=self.now)
        self.assertEqual((slot, start, end), (4, 1.03125, 1.0390625))
        self.schedule.reserve(start, end)
        self.assertEqual(self.schedule.find_slot(resource(), 0.001, self.now),
                         (1540, 13.03125, 13.0390625))

    def test_message_word_count_must_fit_one_resource_opportunity(self):
        with self.assertRaisesRegex(ValueError, 'capacity'):
            self.schedule.find_slot(resource(), 0.001, self.now, word_count=4)
        self.assertEqual(self.schedule.find_slot(resource(), 0.001, self.now, word_count=3)[1],
                         1.03125)

    def test_epoch_boundary_keeps_recurrence_phase(self):
        self.assertEqual(self.schedule.find_slot(resource(), 769.0, self.now),
                         (98308, 769.03125, 769.0390625))

    def test_exact_boundary_is_accepted_but_a_later_request_skips_the_slot(self):
        self.assertEqual(self.schedule.find_slot(resource(), 1.03125, self.now)[1], 1.03125)
        self.assertEqual(self.schedule.find_slot(resource(), 1.03125 + 1e-10, self.now)[1],
                         13.03125)

    def test_far_ppli_reservation_does_not_block_an_earlier_entry_resource(self):
        _, start, end = self.schedule.find_slot(resource(), 10.0, self.now)
        self.schedule.reserve(start, end)
        entry = resource(npg=1, slot_set='A', index=0)
        self.assertEqual(self.schedule.find_slot(entry, 0.001, self.now),
                         (0, 1.0, 1.0078125))

    def test_clock_offset_changes_physical_time_without_changing_slot_identity(self):
        self.clock.set_time(0.125)
        self.assertEqual(self.schedule.find_slot(resource(), 0.001, self.now),
                         (4, 0.90625, 0.9140625))
        self.assertEqual(self.now, 0.0)

    def test_clock_correction_cannot_overlap_already_submitted_transmissions(self):
        _, start, end = self.schedule.find_slot(resource(), 0.001, self.now)
        self.schedule.reserve(start, end)
        self.clock.set_time(-0.001)
        self.assertGreaterEqual(self.schedule.find_slot(resource(), 0.001, self.now)[1], end)

    def test_reservations_from_another_resource_also_protect_the_radio(self):
        self.schedule.reserve(1.031, 1.035)
        self.assertEqual(self.schedule.find_slot(resource(), 0.001, self.now)[1], 13.03125)

    def test_non_binary_origin_does_not_produce_a_start_before_earliest(self):
        schedule = Link16Schedule(self.clock, time_origin=0.1)
        earliest = 0.1 + 4 / 128
        self.assertEqual(schedule.find_slot(resource(), earliest, self.now)[1], earliest)
        self.assertGreaterEqual(schedule.find_slot(resource(), earliest + 1e-10, self.now)[1],
                                earliest + 1e-10)


if __name__ == '__main__':
    unittest.main()
