import sys
from pathlib import Path

from contractkit.checker import check
from contractkit.cli import main

PASSING_MODULE = '''
import sys
from pathlib import Path
sys.path.insert(0, {root!r})
from contractkit import ensures, requires

@requires(lambda x: x > 0)
@ensures(lambda x, result: result == x + 1)
def increment(x):
    return x + 1

def example_increment_works():
    return increment(41) == 42
'''

FAILING_MODULE = '''
import sys
from pathlib import Path
sys.path.insert(0, {root!r})
from contractkit import ensures

@ensures(lambda x, result: result == x + 1)
def increment(x):
    return x + 2

def example_increment_works():
    return increment(41) == 42
'''


def _write(tmp_path, name, template):
    root = str(Path(__file__).resolve().parent.parent)
    path = tmp_path / name
    path.write_text(template.format(root=root))
    return path


def test_checker_passes_a_good_module(tmp_path):
    path = _write(tmp_path, "good_mod.py", PASSING_MODULE)
    passed, report = check(path)
    assert passed
    assert "PASS  example_increment_works" in report
    assert "increment: requires" in report
    assert "Verdict: PASS" in report


def test_checker_fails_a_broken_module_with_detail(tmp_path):
    path = _write(tmp_path, "bad_mod.py", FAILING_MODULE)
    passed, report = check(path)
    assert not passed
    assert "FAIL  example_increment_works" in report
    assert "ensures clause failed" in report
    assert "Verdict: FAIL" in report


def test_cli_exit_codes(tmp_path, capsys):
    good = _write(tmp_path, "good_cli.py", PASSING_MODULE)
    bad = _write(tmp_path, "bad_cli.py", FAILING_MODULE)
    assert main(["check", str(good)]) == 0
    assert main(["check", str(bad)]) == 1
    capsys.readouterr()


def test_ledger_demo_passes():
    root = Path(__file__).resolve().parent.parent
    passed, report = check(root / "demos" / "ledger.py")
    assert passed, report
    assert report.count("PASS  example_") == 5


def test_broken_ledger_demo_is_caught():
    root = Path(__file__).resolve().parent.parent
    passed, report = check(root / "demos" / "ledger_broken.py")
    assert not passed
    assert "FAIL  example_transfer_conserves_total" in report
    assert "ensures clause failed" in report
