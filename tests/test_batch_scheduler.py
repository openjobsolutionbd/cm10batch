import unittest

from batch_scheduler import active_batch_index, eligible_profiles, split_profile_batches


class BatchSchedulerTests(unittest.TestCase):
    def setUp(self):
        self.profiles = [f"Profile {i}" for i in range(1, 19)]

    def test_splits_profiles_into_ordered_groups_of_seven(self):
        self.assertEqual(split_profile_batches(self.profiles), (tuple(self.profiles[:7]), tuple(self.profiles[7:14]), tuple(self.profiles[14:18])))

    def test_next_batch_waits_until_every_profile_in_current_batch_is_complete(self):
        completed = set(self.profiles[:6])
        self.assertEqual(active_batch_index(self.profiles, completed), 0)
        completed.add(self.profiles[6])
        self.assertEqual(active_batch_index(self.profiles, completed), 1)

    def test_only_current_batch_and_earlier_completed_batches_are_eligible(self):
        completed = set(self.profiles[:7])
        self.assertEqual(eligible_profiles(self.profiles, completed), tuple(self.profiles[:14]))

    def test_reset_reopens_from_earlier_batches_remain_eligible(self):
        completed = set(self.profiles[:14])
        self.assertEqual(eligible_profiles(self.profiles, completed), tuple(self.profiles))

    def test_no_later_batch_can_skip_an_incomplete_profile(self):
        completed = set(self.profiles[:7]) - {self.profiles[3]}
        allowed = eligible_profiles(self.profiles, completed)
        self.assertEqual(allowed, tuple(self.profiles[:7]))
        self.assertNotIn(self.profiles[7], allowed)

    def test_partial_final_batch_is_supported(self):
        completed = set(self.profiles[:14])
        self.assertEqual(active_batch_index(self.profiles, completed), 2)
        completed.update(self.profiles[14:])
        self.assertEqual(active_batch_index(self.profiles, completed), 3)

    def test_invalid_batch_size_is_rejected(self):
        for value in (0, -1, True, 1.5):
            with self.subTest(value=value), self.assertRaises(ValueError):
                split_profile_batches(self.profiles, value)


if __name__ == "__main__":
    unittest.main()
