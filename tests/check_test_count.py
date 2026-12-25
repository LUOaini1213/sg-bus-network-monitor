"""CI check: the test counts in README.md and docs/TESTING.md are the numbers pytest collects.

    python tests/check_test_count.py      # exit 1 and the two numbers when they differ
"""
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def collected():
    """(all tests, tests per file)"""
    out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", "tests"],
                         cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.search(r"^(\d+) tests? collected", out.stdout, re.M)
    if out.returncode != 0 or not m:
        sys.exit(f"pytest could not collect the tests (exit {out.returncode}):\n{out.stdout[-2000:]}{out.stderr[-2000:]}")
    return int(m.group(1)), Counter(re.findall(r"^tests/(test_\w+\.py)::", out.stdout, re.M))


def stated_per_file():
    """The table in docs/TESTING.md: "`test_x.py`, 12"."""
    return {f: int(n) for f, n in re.findall(r"`(test_\w+\.py)`, (\d+)", (ROOT / "docs" / "TESTING.md").read_text(encoding="utf-8"))}


def stated():
    m = re.search(r"^  - ([\d,]+) tests, and `tests/mutate.py`", (ROOT / "README.md").read_text(encoding="utf-8"), re.M)
    if not m:
        sys.exit("README.md no longer states the test count in the Validation > Tests list")
    return int(m.group(1).replace(",", ""))


if __name__ == "__main__":
    (have, files), say = collected(), stated()
    if have != say:
        sys.exit(f"README.md says {say} tests; pytest collects {have}")
    wrong = {f: (n, files[f]) for f, n in stated_per_file().items() if n != files[f]}
    if wrong:
        sys.exit(f"docs/TESTING.md says, and pytest collects: {wrong}")
    print(f"README test count matches: {have}; docs/TESTING.md: {len(stated_per_file())} files match")
