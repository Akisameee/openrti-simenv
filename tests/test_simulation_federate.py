import unittest
from types import SimpleNamespace

from simpy import Environment

from sim_env.runtime import SimulationFederate


class SimulationFederateTests(unittest.TestCase):
    def test_final_advance_is_clipped_without_skipping_pending_event(self):
        federate = SimulationFederate.__new__(SimulationFederate)
        federate.config = SimpleNamespace(update_interval=0.125, max_run_time=5.0)
        federate.time = 4.88
        federate.env = Environment(initial_time=federate.time)
        self.assertEqual(federate._next_rti_advance_time(), 5.0)
        federate.env.timeout(4.94 - federate.env.now)
        self.assertEqual(federate._next_rti_advance_time(), 4.94)

    def test_batch_window_sets_the_request_target(self):
        federate = SimulationFederate.__new__(SimulationFederate)
        federate.time = 1.0
        federate.env = Environment(initial_time=1.0)
        federate.config = SimpleNamespace(
            update_interval=0.5,
            max_run_time=2.0,
            event_batch_window=0.125,
        )
        federate.env.timeout(0.25)
        self.assertEqual(federate._next_rti_advance_time(), 1.375)
        federate.config.max_run_time = 1.3125
        self.assertEqual(federate._next_rti_advance_time(), 1.3125)

    def test_processes_resume_only_through_the_granted_time(self):
        federate = SimulationFederate.__new__(SimulationFederate)
        env = federate.env = Environment()
        executed = []

        def process():
            yield env.timeout(0.125)
            executed.append(env.now)
            yield env.timeout(0.125)
            executed.append(env.now)
            yield env.timeout(0.125)
            executed.append(env.now)

        env.process(process())
        federate.time = 0.25
        federate._advance_env()
        self.assertEqual(executed, [0.125, 0.25])
        self.assertEqual(env.peek(), 0.375)
