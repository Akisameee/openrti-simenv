import unittest

from sim_env.protocols.clock import ProtocolClock


class ProtocolClockTests(unittest.TestCase):
    def test_time_advances_with_simulation_without_ticks(self):
        simulation_time = [1.0]
        clock = ProtocolClock(lambda: simulation_time[0], offset=0.125)
        self.assertEqual(clock.time, 1.125)
        simulation_time[0] = 2.0
        self.assertEqual(clock.time, 2.125)

    def test_time_conversion_preserves_both_time_domains(self):
        clock = ProtocolClock(lambda: 0.0, offset=-0.125)
        self.assertEqual(clock.to_local(1.0), 0.875)
        self.assertEqual(clock.to_sim(1.0), 1.125)
        self.assertEqual(clock.to_sim(clock.to_local(2.0)), 2.0)

    def test_setting_clock_does_not_change_simulation_time(self):
        simulation_time = [5.0]
        clock = ProtocolClock(lambda: simulation_time[0])
        clock.set_time(1.0)
        self.assertEqual(simulation_time[0], 5.0)
        self.assertEqual(clock.time, 1.0)
        self.assertEqual(clock.to_sim(2.0), 6.0)
        simulation_time[0] = 5.5
        self.assertEqual(clock.time, 1.5)

    def test_clocks_do_not_share_corrections(self):
        first = ProtocolClock(lambda: 1.0)
        second = ProtocolClock(lambda: 1.0)
        first.set_time(2.0)
        self.assertEqual(first.time, 2.0)
        self.assertEqual(second.time, 1.0)

    def test_monotonic_time_and_event_timestamps_are_unaffected_by_corrections(self):
        simulation_time = [5.0]
        clock = ProtocolClock(lambda: simulation_time[0], offset=0.125)
        received = clock.to_monotonic(4.0)
        self.assertEqual(clock.monotonic_time, 5.0)
        for network_time in (100.0, -100.0):
            clock.set_time(network_time)
            self.assertEqual(clock.time, network_time)
            self.assertEqual(clock.monotonic_time - received, 1.0)
            self.assertEqual(clock.to_monotonic(4.0), received)
        simulation_time[0] = 6.0
        self.assertEqual(clock.monotonic_time - received, 2.0)
        self.assertEqual(clock.time, -99.0)

    def test_nonfinite_offset_or_time_is_rejected(self):
        clock = ProtocolClock(lambda: 1.0)
        for value in (float('nan'), float('inf'), float('-inf')):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    ProtocolClock(lambda: 1.0, offset=value)
                with self.assertRaises(ValueError):
                    clock.set_time(value)
                self.assertEqual(clock.time, 1.0)


if __name__ == '__main__':
    unittest.main()
