import unittest

from sim_env.runtime.scheduler import LogicalTimeScheduler


class LogicalTimeSchedulerTests(unittest.TestCase):
    def test_event_name_is_scoped_to_owner(self):
        scheduler = LogicalTimeScheduler()
        called = []
        scheduler.call_at(1.0, lambda: called.append('old'), owner=1, name='hello')
        scheduler.call_at(2.0, lambda: called.append('other'), owner=2, name='hello')
        scheduler.call_at(3.0, lambda: called.append('new'), owner=1, name='hello')
        self.assertEqual(scheduler.next_time, 2.0)
        self.assertTrue(scheduler.cancel('hello', owner=2))
        scheduler.run_due(3.0)
        self.assertEqual(called, ['new'])
        self.assertIsNone(scheduler.next_time)

    def test_recurring_event_can_move_later_from_its_callback(self):
        scheduler = LogicalTimeScheduler()
        called = []

        def old_interval():
            called.append('old interval')
            return 1.5

        def move_later():
            called.append('first')
            scheduler.call_every(
                lambda: 2.0,
                lambda: called.append('second'),
                start_time=6.5,
                name='hello',
            )

        scheduler.call_every(
            old_interval,
            move_later,
            start_time=4.0,
            name='hello',
        )
        scheduler.run_due(4.25)
        self.assertEqual(scheduler.next_time, 6.5)
        scheduler.run_due(6.75)
        self.assertEqual(called, ['first', 'second'])
        self.assertEqual(scheduler.next_time, 8.75)
        self.assertTrue(scheduler.cancel('hello'))
        self.assertIsNone(scheduler.next_time)
