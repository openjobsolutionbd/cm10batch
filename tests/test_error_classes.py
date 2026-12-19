import json
import unittest

import error_classes as ec
import page_health
import retry_policy
from error_classes import (APPLICATION, BROWSER, CATEGORIES, NETWORK, PAGE, PROFILE, RECOVERIES,
                           ErrorBudget, classify, classify_event, classify_exception)


class COMError(Exception):
    pass


class NoSuchProcess(Exception):
    pass


class TableTests(unittest.TestCase):
    def test_every_entry_has_a_valid_category_and_recovery(self):
        for code, (category, recovery, summary) in ec.EVENT_TABLE.items():
            with self.subTest(code=code):
                self.assertIn(category, CATEGORIES)
                self.assertIn(recovery, RECOVERIES)
                self.assertTrue(summary)

    def test_every_retry_policy_kind_is_classified(self):
        for kind in retry_policy.SCHEDULES:
            with self.subTest(kind=kind):
                self.assertIn(kind, ec.EVENT_TABLE)

    def test_every_unhealthy_page_health_status_is_classified(self):
        for status in page_health.BLOCKING | page_health.ATTENTION:
            with self.subTest(status=status):
                self.assertIn(status, ec.EVENT_TABLE)

    def test_categories_match_expectations(self):
        self.assertEqual(classify_event("network_error").category, NETWORK)
        self.assertEqual(classify_event("launch_failed").category, BROWSER)
        self.assertEqual(classify_event("page_not_readable").category, PAGE)
        self.assertEqual(classify_event("login_required").category, PROFILE)
        self.assertEqual(classify_event("state_corrupt").category, APPLICATION)

    def test_unknown_code_is_application_and_stops_safely(self):
        info = classify_event("never_seen_before")
        self.assertEqual((info.category, info.recovery), (APPLICATION, ec.STOP_SAFELY))
        self.assertFalse(info.recoverable)


class ExceptionTests(unittest.TestCase):
    def test_ui_automation_errors_are_page_errors(self):
        self.assertEqual(classify_exception(COMError("x")).category, PAGE)
        self.assertEqual(classify_exception(RuntimeError("x"), context="ui").category, PAGE)

    def test_process_errors_are_browser_and_harmless(self):
        info = classify_exception(NoSuchProcess("gone"))
        self.assertEqual((info.category, info.recovery), (BROWSER, ec.CONTINUE))

    def test_missing_executable_is_permanent_only_in_launch_context(self):
        self.assertEqual(classify_exception(FileNotFoundError("chrome"), "launch").code, "chrome_not_found")
        self.assertEqual(classify_exception(FileNotFoundError("x")).code, "file_io_failed")

    def test_state_file_problems(self):
        self.assertEqual(classify_exception(json.JSONDecodeError("bad", "doc", 0)).recovery, ec.USE_BACKUP)
        self.assertEqual(classify_exception(ValueError("bad"), "state").code, "state_corrupt")
        self.assertEqual(classify_exception(PermissionError("locked"), "state").code, "state_write_failed")

    def test_network_exceptions(self):
        self.assertEqual(classify_exception(TimeoutError()).category, NETWORK)
        self.assertEqual(classify_exception(ConnectionResetError()).category, NETWORK)

    def test_bugs_are_not_swallowed(self):
        for exc in (KeyError("k"), TypeError("t"), AttributeError("a"), IndexError("i"), NameError("n")):
            with self.subTest(exc=type(exc).__name__):
                info = classify_exception(exc)
                self.assertEqual(info.recovery, ec.STOP_SAFELY)
                self.assertFalse(info.recoverable)

    def test_memory_error_stops_safely(self):
        self.assertEqual(classify_exception(MemoryError()).recovery, ec.STOP_SAFELY)

    def test_plain_unknown_exception_stops_safely(self):
        self.assertFalse(classify_exception(RuntimeError("?")).recoverable)

    def test_classify_accepts_both_forms(self):
        self.assertEqual(classify("locked").category, PROFILE)
        self.assertEqual(classify(COMError()).category, PAGE)


class ErrorBudgetTests(unittest.TestCase):
    def test_recoverable_errors_are_bounded(self):
        budget = ErrorBudget(max_consecutive=3)
        info = classify_event("ui_automation_failed")
        self.assertEqual([budget.record(info) for _ in range(4)], [True, True, True, False])

    def test_success_resets_the_budget(self):
        budget = ErrorBudget(max_consecutive=2)
        info = classify_event("ui_automation_failed")
        budget.record(info); budget.record(info)
        budget.success()
        self.assertTrue(budget.record(info))

    def test_unrecoverable_error_is_never_allowed(self):
        self.assertFalse(ErrorBudget().record(classify_event("programming_error")))


if __name__ == "__main__":
    unittest.main()


class ReportErrorIntegrationTests(unittest.TestCase):
    """Loads report_error from Chrome_Opener.py with stand-ins (not a Windows test)."""

    def setUp(self):
        import ast
        from pathlib import Path
        source = (Path(__file__).resolve().parent.parent / "Chrome_Opener.py").read_text(encoding="utf-8")
        node = next(n for n in ast.parse(source).body
                    if isinstance(n, ast.FunctionDef) and n.name == "report_error")
        self.logs, self.events = [], []
        self.ns = {"error_classes": ec, "log": self.logs.append,
                   "diagnostic_event": lambda e, **k: self.events.append((e, k))}
        exec(compile(ast.Module(body=[node], type_ignores=[]), "Chrome_Opener.py", "exec"), self.ns)

    def test_exception_is_logged_and_recorded_consistently(self):
        info = self.ns["report_error"]("state", PermissionError("locked"), context="state")
        self.assertEqual(info.code, "state_write_failed")
        self.assertEqual(len(self.logs), 1)
        self.assertIn("APPLICATION ERROR (state_write_failed)", self.logs[0])
        self.assertIn("recovery: retry", self.logs[0])
        event, details = self.events[0]
        self.assertEqual(event, "error")
        self.assertEqual((details["category"], details["recovery"]), ("application", "retry"))

    def test_event_code_is_accepted(self):
        info = self.ns["report_error"]("Profile 1", "login_required", profile="Profile 1")
        self.assertEqual(info.category, PROFILE)
        self.assertEqual(self.events[0][1]["profile"], "Profile 1")
