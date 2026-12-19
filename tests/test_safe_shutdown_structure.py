"""Structural and stub tests for the safe-shutdown wiring (not a Windows test)."""
import ast
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = (ROOT / "Chrome_Opener.py").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)


def main_try():
    return next(n for n in TREE.body if isinstance(n, ast.Try)
                and any(isinstance(h.type, ast.Name) and h.type.id == "KeyboardInterrupt" for h in n.handlers))


class MainLoopWiringTests(unittest.TestCase):
    def test_try_has_a_clean_exit_branch_that_saves_state_and_releases_the_session(self):
        orelse = ast.unparse(ast.Module(body=main_try().orelse, type_ignores=[]))
        self.assertIn("save_state(state)", orelse)
        self.assertIn("clear_marker", orelse)
        self.assertIn("clear_request", orelse)

    def test_loop_checks_for_a_stop_request_before_doing_any_work(self):
        loop = main_try().body[0]
        self.assertIsInstance(loop, ast.While)
        statements = [ast.unparse(st) for st in loop.body[0].body]
        check = next(i for i, text in enumerate(statements)
                     if text.startswith("if shutdown_requested()") and "break" in text)
        for i, text in enumerate(statements):
            if "sample_resources(" in text or "managed_inspect(" in text or "time.sleep(" in text:
                self.assertGreater(i, check, f"work statement before the stop check: {text[:60]}")

    def test_no_key_press_is_required_after_a_requested_stop(self):
        guarded = [n for n in TREE.body if isinstance(n, ast.If)
                   and "stopped_by_request" in ast.unparse(n.test) and "input(" in ast.unparse(n)]
        self.assertEqual(len(guarded), 1)

    def test_ctrl_c_still_saves_state_and_clears_the_marker(self):
        handler = next(h for h in main_try().handlers if getattr(h.type, "id", "") == "KeyboardInterrupt")
        text = ast.unparse(ast.Module(body=handler.body, type_ignores=[]))
        self.assertIn("save_state(state)", text)
        self.assertIn("clear_marker", text)

    def test_unrecoverable_error_keeps_the_marker_and_reraises(self):
        handler = next(h for h in main_try().handlers if getattr(h.type, "id", "") == "Exception")
        text = ast.unparse(ast.Module(body=handler.body, type_ignores=[]))
        self.assertIn("mark_error", text)
        self.assertIn("raise", text)

    def test_chat_scan_pauses_on_shutdown_request(self):
        self.assertIn("chat scan paused: shutdown requested", SOURCE)


class ShutdownRequestedTests(unittest.TestCase):
    def load(self, ns):
        node = next(n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name == "shutdown_requested")
        exec(compile(ast.Module(body=[node], type_ignores=[]), "Chrome_Opener.py", "exec"), ns)

    def test_true_for_request_file_or_console_event(self):
        flag = {"file": False}
        ns = {"_console_stop": threading.Event(), "SHUTDOWN_REQUEST_FILE": "x",
              "shutdown_coordination": type("S", (), {"stop_requested": staticmethod(lambda p: flag["file"])})}
        self.load(ns)
        self.assertFalse(ns["shutdown_requested"]())
        flag["file"] = True
        self.assertTrue(ns["shutdown_requested"]())
        flag["file"] = False
        ns["_console_stop"].set()
        self.assertTrue(ns["shutdown_requested"]())


class ForcedTerminationAbsentTests(unittest.TestCase):
    def test_shutdown_scripts_never_force_anything(self):
        for name in ("Chrome_Opener_Shut_Down.py", "Chrome_Opener_Close_All.py", "Chrome_Opener.py",
                     "shutdown_coordination.py"):
            text = (ROOT / name).read_text(encoding="utf-8")
            code = "\n".join(l for l in text.splitlines() if not l.strip().startswith("#"))
            for forbidden in ("taskkill", ".kill(", ".terminate(", "TerminateProcess", '"/f"', "'/f'"):
                self.assertNotIn(forbidden, code, f"{forbidden} found in {name}")

    def test_shutdown_script_order_is_toolkit_then_chrome_then_cleanup_then_windows(self):
        text = (ROOT / "Chrome_Opener_Shut_Down.py").read_text(encoding="utf-8")
        positions = [text.index(marker) for marker in
                     ("request_stop(", "Requesting Google Chrome windows to close normally",
                      "clean_user_temp()\n\nprint(\"Cleanup step finished", '"shutdown", "/s"')]
        self.assertEqual(positions, sorted(positions))


if __name__ == "__main__":
    unittest.main()
