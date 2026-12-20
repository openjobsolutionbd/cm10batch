"""Chrome Opener Toolkit - repository health check (Phase 18).

Run:  py Health_Check.py

Read-only. It checks version consistency, file/document consistency, forbidden patterns
(force-kill, AI libraries, fixed profile limits, merge conflict markers), compilation, the
unit-test suite and your saved state files, then prints PASS / WARN / FAIL lines and exits
with 1 if anything FAILED. It never starts Chrome and never changes any file.

It cannot test real Windows + Chrome behaviour; that remains a manual check.
"""
import re
import subprocess
import sys
from pathlib import Path

PASS, WARN, FAIL = "PASS", "WARN", "FAIL"

FORBIDDEN_CODE = [
    (r"taskkill", "force-kill command"),
    (r"\.kill\(", "process kill call"),
    (r"\.terminate\(", "process terminate call"),
    (r"TerminateProcess", "Win32 process termination"),
    (r"""["']/f["']""", "forced shutdown/kill flag"),
    (r"^\s*(?:import|from)\s+(?:openai|anthropic|torch|tensorflow|transformers|llama_cpp|ollama)\b",
     "AI / model library import"),
    (r"\b(?:BATCH_SIZE|PROFILES_PER_BATCH|MAX_PROFILES|PROFILE_LIMIT|MAX_PROFILE_COUNT)\b",
     "fixed profile batch/limit constant"),
    (r"plist\s*\[\s*:\s*\d+\s*\]", "fixed-size slice of the profile list"),
]
CONFLICT_MARKER = re.compile(r"^(<<<<<<< |=======$|>>>>>>> )", re.MULTILINE)
SELF_AND_ANALYSIS = {"Health_Check.py"}


def read(path):
    return path.read_text(encoding="utf-8", errors="replace")


def project_py_files(root):
    return sorted(p for p in root.glob("*.py"))


def test_py_files(root):
    return sorted((root / "tests").glob("*.py")) if (root / "tests").is_dir() else []


# ---------------------------------------------------------------- checks
def check_versions(root):
    out = []
    try:
        version_text = read(root / "VERSION.txt")
        version = re.search(r"^Version:\s*(\S+)", version_text, re.MULTILINE).group(1)
    except (OSError, AttributeError):
        return [(FAIL, "VERSION.txt missing or has no 'Version:' line")]
    readme = read(root / "README.md") if (root / "README.md").exists() else ""
    m = re.search(r"\*\*Current documented version:\*\*\s*(\S+)", readme)
    changelog = read(root / "CHANGELOG.md") if (root / "CHANGELOG.md").exists() else ""
    c = re.search(r"^## (\S+) - (\d{4}-\d{2}-\d{2})", changelog, re.MULTILINE)
    out.append((PASS if m and m.group(1) == version else FAIL,
                f"README version {m.group(1) if m else 'missing'} vs VERSION.txt {version}"))
    out.append((PASS if c and c.group(1) == version else FAIL,
                f"CHANGELOG latest entry {c.group(1) if c else 'missing'} vs VERSION.txt {version}"))
    return out


def readme_table_files(readme_text):
    names = []
    for line in readme_text.splitlines():
        m = re.match(r"\|\s*([A-Za-z0-9_./-]+\.[A-Za-z]+)\s*\|", line)
        if m and m.group(1) != "File":
            names.append(m.group(1))
    return names


def check_files_and_docs(root):
    out = []
    readme = read(root / "README.md") if (root / "README.md").exists() else ""
    listed = readme_table_files(readme)
    missing = [n for n in listed if not (root / n).exists()]
    out.append((PASS if not missing else FAIL, "every file in the README table exists"
                if not missing else f"README lists missing files: {', '.join(missing)}"))
    actual = [p.name for p in project_py_files(root)] + [f"tests/{p.name}" for p in test_py_files(root)
                                                         if p.name != "__init__.py"]
    unlisted = [n for n in actual if n not in listed]
    out.append((PASS if not unlisted else WARN, "every Python file is listed in the README table"
                if not unlisted else f"not in README table: {', '.join(unlisted)}"))
    links = re.findall(r"\]\(([^)#\s]+)\)", readme)
    broken = [l for l in links if not l.startswith(("http://", "https://")) and not (root / l).exists()]
    out.append((PASS if not broken else FAIL, "README links all resolve"
                if not broken else f"README has broken links: {', '.join(broken)}"))
    docs = sorted(p.name for p in (root / "docs").glob("*.md")) if (root / "docs").is_dir() else []
    unlinked = [d for d in docs if f"docs/{d}" not in readme]
    out.append((PASS if not unlinked else WARN, "every docs/*.md is linked from the README"
                if not unlinked else f"docs not linked from README: {', '.join(unlinked)}"))
    return out


def check_compile(root):
    """Syntax-check every Python file without writing any .pyc file."""
    failures = []
    for path in project_py_files(root) + test_py_files(root):
        try:
            compile(read(path), str(path), "exec")
        except SyntaxError as exc:
            failures.append(f"{path.name}: line {exc.lineno}: {exc.msg}")
    return [(PASS, "all Python files compile")] if not failures else [(FAIL, f) for f in failures]


def check_forbidden(root):
    out, hits = [], []
    for path in project_py_files(root):
        if path.name in SELF_AND_ANALYSIS:
            continue
        code_lines = [l for l in read(path).splitlines() if not l.strip().startswith("#")]
        code = "\n".join(code_lines)
        for pattern, label in FORBIDDEN_CODE:
            if re.search(pattern, code, re.MULTILINE):
                hits.append(f"{path.name}: {label}")
    out.append((PASS if not hits else FAIL,
                "no force-kill, AI library, fixed profile limit or batch constant in the code"
                if not hits else "; ".join(hits)))
    markers = [p.name for p in list(root.glob("*.py")) + list(root.glob("*.md")) + list((root / "docs").glob("*.md"))
               if CONFLICT_MARKER.search(read(p))]
    out.append((PASS if not markers else FAIL, "no merge conflict markers"
                if not markers else f"conflict markers in: {', '.join(markers)}"))
    bats = sorted(p.name for p in root.glob("*.bat"))
    if bats:
        out.append((WARN, f"{len(bats)} .bat launcher(s) from earlier versions exist ({', '.join(bats)}); "
                          "the current Python scripts do not need them and this release created none"))
    else:
        out.append((PASS, "no .bat files"))
    return out


def check_tests_cover_modules(root):
    scripts = ("Chrome_Opener", "Analyze_Diagnostics", "Health_Check")
    modules = [p.stem for p in project_py_files(root) if not p.stem.startswith(scripts)]
    corpus = "\n".join(read(p) for p in test_py_files(root))
    untested = [m for m in modules if not re.search(rf"(?:import|from)\s+{m}\b", corpus)]
    return [(PASS if not untested else WARN, "every logic module is imported by at least one test"
             if not untested else f"modules with no test: {', '.join(untested)}")]


def run_unit_tests(root):
    try:
        proc = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=root,
                              capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [(FAIL, f"could not run unit tests: {exc}")]
    tail = proc.stderr.strip().splitlines()[-3:]
    ran = re.search(r"Ran (\d+) tests?", proc.stderr)
    count = ran.group(1) if ran else "?"
    if proc.returncode == 0:
        return [(PASS, f"unit tests: {count} passed")]
    return [(FAIL, f"unit tests failed ({count} run): {' | '.join(tail)}")]


def check_state_files(root):
    out = []
    sys.path.insert(0, str(root))
    try:
        import state_recovery
        import crash_recovery
    except ImportError as exc:
        return [(WARN, f"state checks skipped: {exc}")]
    finally:
        sys.path.pop(0)
    state = root / "profile_state.json"
    if state.exists():
        ok = state_recovery.is_valid_state_file(state)
        out.append((PASS if ok else FAIL, "profile_state.json is valid" if ok
                    else "profile_state.json is INVALID (the Toolkit would fall back to the backup)"))
        backup = root / "profile_state.json.bak"
        if backup.exists():
            out.append((PASS if state_recovery.is_valid_state_file(backup) else WARN,
                        "profile_state.json.bak " + ("is valid" if state_recovery.is_valid_state_file(backup)
                                                      else "is invalid")))
    else:
        out.append((PASS, "no profile_state.json yet (created on first run)"))
    marker = crash_recovery.read_marker(root / "session.json")
    if marker:
        out.append((WARN, f"session.json exists (pid {marker['pid']}, last seen {marker.get('last_seen', '?')}): "
                          "the Toolkit is running, or the last run ended unexpectedly"))
    return out


def run_all(root, with_tests=True):
    results = []
    for check in (check_versions, check_files_and_docs, check_compile, check_forbidden,
                  check_tests_cover_modules, check_state_files):
        results.extend(check(root))
    if with_tests:
        results.extend(run_unit_tests(root))
    results.append((WARN, "NOT TESTED HERE: real Windows + Chrome end-to-end behaviour (manual test required)"))
    return results


def main():
    root = Path(__file__).resolve().parent
    results = run_all(root)
    for level, message in results:
        print(f"[{level}] {message}")
    failed = sum(1 for level, _m in results if level == FAIL)
    warned = sum(1 for level, _m in results if level == WARN)
    print(f"\nSummary: {sum(1 for l, _m in results if l == PASS)} passed, {warned} warning(s), {failed} failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
