import unittest

from page_load import CLEAR, LIMIT, TIMEOUT, WAITING, WINDOW_GONE, PageLoadVerifier


def run(verifier, steps, start=0.0, interval=0.3):
    """steps: iterable of (window_alive, hit, readable, signature, hung). Returns decisions."""
    now = start
    out = []
    for alive, hit, readable, sig, hung in steps:
        decision = verifier.observe(now, alive, hit, readable, sig, window_hung=hung)
        out.append(decision)
        if decision.status != WAITING:
            break
        now += interval
    return out


def page(sig="a", readable=True):
    return (True, None, readable, (sig,) if sig is not None else None, False)


class PageLoadVerifierTests(unittest.TestCase):
    def test_clear_only_after_readable_and_stable_reads(self):
        v = PageLoadVerifier(stable_reads_required=2)
        out = run(v, [page("a"), page("a"), page("a")])
        self.assertEqual([d.status for d in out], [WAITING, WAITING, CLEAR])

    def test_changing_content_resets_stability(self):
        v = PageLoadVerifier(stable_reads_required=2)
        out = run(v, [page("a"), page("a"), page("b"), page("b"), page("b")])
        self.assertEqual([d.status for d in out], [WAITING, WAITING, WAITING, WAITING, CLEAR])

    def test_limit_is_reported_immediately(self):
        v = PageLoadVerifier()
        out = run(v, [(True, "Your usage limit resets at 5 AM", True, None, False)])
        self.assertEqual(out[-1].status, LIMIT)

    def test_unreadable_page_times_out_as_unverified_never_clear(self):
        v = PageLoadVerifier(base_wait=3.0, hard_cap=10.0)
        steps = [page(None, readable=False)] * 40
        out = run(v, steps, interval=0.3)
        self.assertEqual(out[-1].status, TIMEOUT)
        self.assertEqual(out[-1].reason, "page_not_readable")
        self.assertNotIn(CLEAR, [d.status for d in out])

    def test_readable_but_never_stable_page_is_not_clear(self):
        v = PageLoadVerifier(base_wait=3.0, progress_window=0.5, hard_cap=6.0)
        steps = [page(str(i)) for i in range(100)]    # changes every poll
        out = run(v, steps, interval=0.3)
        self.assertEqual(out[-1].status, TIMEOUT)
        self.assertNotIn(CLEAR, [d.status for d in out])

    def test_slow_page_that_keeps_progressing_gets_extra_time_then_verifies(self):
        v = PageLoadVerifier(base_wait=3.0, progress_window=2.0, hard_cap=30.0)
        steps = [page(str(i), readable=(i > 5)) for i in range(25)] + [page("final")] * 4
        out = run(v, steps, interval=0.3)
        self.assertEqual(out[-1].status, CLEAR)
        self.assertTrue(any(d.slow for d in out))

    def test_progressing_page_stops_waiting_at_hard_cap(self):
        v = PageLoadVerifier(base_wait=2.0, progress_window=5.0, hard_cap=5.0)
        steps = [page(str(i)) for i in range(200)]
        out = run(v, steps, interval=0.3)
        self.assertEqual(out[-1].status, TIMEOUT)
        self.assertEqual(out[-1].reason, "page_still_changing_at_wait_limit")
        self.assertLessEqual(out[-1].elapsed, 5.5)

    def test_frozen_page_is_not_extended(self):
        v = PageLoadVerifier(base_wait=3.0, progress_window=5.0, hard_cap=60.0)
        steps = [page("same", readable=False)] * 100
        out = run(v, steps, interval=0.3)
        self.assertEqual(out[-1].status, TIMEOUT)
        self.assertLess(out[-1].elapsed, 10)

    def test_window_vanishing_is_reported(self):
        v = PageLoadVerifier()
        out = run(v, [page("a"), (False, None, False, None, False)])
        self.assertEqual(out[-1].status, WINDOW_GONE)

    def test_hung_window_is_waited_for_and_never_verified(self):
        v = PageLoadVerifier(base_wait=3.0, hard_cap=6.0)
        steps = [(True, None, True, ("a",), True)] * 50
        out = run(v, steps, interval=0.3)
        self.assertEqual(out[-1].status, TIMEOUT)
        self.assertEqual(out[-1].reason, "window_not_responding")

    def test_hung_window_recovers_when_it_responds_again(self):
        v = PageLoadVerifier(base_wait=30.0)
        steps = [(True, None, True, ("a",), True)] * 3 + [page("a")] * 4
        out = run(v, steps)
        self.assertEqual(out[-1].status, CLEAR)

    def test_invalid_configuration_rejected(self):
        with self.assertRaises(ValueError):
            PageLoadVerifier(stable_reads_required=0)


if __name__ == "__main__":
    unittest.main()
