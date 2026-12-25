import json
import shutil
from pathlib import Path

import pytest

from second_oracle import (
    ClaimError,
    Test,
    append_receipt,
    chain_intact,
    examine,
    load_claims,
    plant_faults,
    suite_passes,
)

EXAMPLES = Path(__file__).parent.parent / "examples"


def verdict(project: Path) -> dict:
    return examine(project, load_claims(project)[0])


def test_wrong_code_with_passing_circular_tests_is_flagged() -> None:
    result = verdict(EXAMPLES / "decay_circular")
    assert result["tests_pass"]["circular"] is True
    assert result["verdict"] == "CIRCULAR"
    # Circular tests notice planted faults too: fault detection alone would have called this suite good.
    assert result["planted_faults"]["noticed"]["circular"] == result["planted_faults"]["total"]


def test_independent_oracle_contradicts_the_wrong_code(tmp_path: Path) -> None:
    project = tmp_path / "p"
    shutil.copytree(EXAMPLES / "decay_checked", project)
    shutil.copy(EXAMPLES / "decay_circular" / "decay.py", project / "decay.py")
    assert verdict(project)["verdict"] == "CONTRADICTED"


def test_corrected_code_is_supported() -> None:
    assert verdict(EXAMPLES / "decay_checked")["verdict"] == "SUPPORTED"


def test_same_author_or_missing_source_is_not_independent(tmp_path: Path) -> None:
    for old, new, expected in (('author = "human"', 'author = "model-a"', "UNCONFIRMED"), ("source = ", "note = ", "CIRCULAR")):
        project = tmp_path / new[:4]
        shutil.copytree(EXAMPLES / "decay_checked", project)
        claims = project / "claims.toml"
        claims.write_text(claims.read_text().replace(old, new))
        assert verdict(project)["verdict"] == expected


PADDED = "def f(x):\n    return x + 0 * x\n"  # the constant 0 matters; "x + 0 / x" does not, except at x = 0


def padded(tmp_path: Path, harmless: str = "") -> Path:
    (tmp_path / "f.py").write_text(PADDED)
    (tmp_path / "test_f.py").write_text("from f import f\n\n\ndef test_f():\n    assert f(2) == 2\n")
    (tmp_path / "claims.toml").write_text(
        '[[claim]]\nid = "f"\nstatement = "f returns x"\nfile = "f.py"\nfunction = "f"\ncode_author = "a"\n'
        '[[claim.test]]\nnode = "test_f.py"\nauthor = "b"\noracle = "analytic"\nsource = "definition"\n' + harmless)
    return tmp_path


def reason(changes: str, code: str = "return x + 0 * x", why: str = "Zero stays zero for every x but 0") -> str:
    return f"[[claim.harmless]]\ncode = '{code}'\nchanges = {changes}\nreason = '{why}'\n"


def test_one_unexplained_change_is_weak_and_its_place_is_shown(tmp_path: Path) -> None:
    result = verdict(padded(tmp_path))
    assert result["verdict"] == "WEAK"
    # x + 0 * x: the swapped sign and the swapped "*" both leave f(2) == 2
    assert result["planted_faults"]["unexplained"] == [
        {"line": 2, "code": "return x + 0 * x", "changes": ["Add -> Sub", "Mult -> Div"]}]


def test_a_reason_covers_only_the_changes_it_names(tmp_path: Path) -> None:
    result = verdict(padded(tmp_path, reason('["Mult -> Div"]')))
    assert result["verdict"] == "WEAK"
    assert result["planted_faults"]["unexplained"][0]["changes"] == ["Add -> Sub"]
    assert result["planted_faults"]["explained"][0]["reason"].startswith("Zero stays")


def test_every_unnoticed_change_explained_is_supported(tmp_path: Path) -> None:
    for name, changes in (("list", '["Add -> Sub", "Mult -> Div"]'), ("all", '"all"')):
        (tmp_path / name).mkdir()
        assert verdict(padded(tmp_path / name, reason(changes)))["verdict"] == "SUPPORTED"


def test_a_reason_for_code_that_has_changed_no_longer_counts(tmp_path: Path) -> None:
    result = verdict(padded(tmp_path, reason('"all"', code="return x + 0 * y")))
    assert result["verdict"] == "WEAK"
    assert result["stale_reasons"] == ["return x + 0 * y"]


def test_an_empty_reason_is_refused(tmp_path: Path) -> None:
    for harmless in (reason('"all"', why=" "), reason("[]")):
        with pytest.raises(ClaimError):
            load_claims(padded(tmp_path, harmless))


def test_a_function_without_a_single_fault_is_not_supported(tmp_path: Path) -> None:
    project = padded(tmp_path)
    (project / "f.py").write_text("def f(x):\n    return x\n")
    assert verdict(project)["verdict"] == "WEAK"


def test_edited_log_is_detected(tmp_path: Path) -> None:
    log = tmp_path / "receipts.jsonl"
    for name in ("a", "b"):
        append_receipt(log, {"claim": name, "verdict": "CIRCULAR"})
    assert chain_intact(log)
    log.write_text(log.read_text().replace("CIRCULAR", "SUPPORTED", 1))
    assert not chain_intact(log)
    assert json.loads(log.read_text().splitlines()[0])["verdict"] == "SUPPORTED"


def test_broken_pytest_run_is_an_error_not_a_caught_fault(tmp_path: Path) -> None:
    with pytest.raises(ClaimError):
        suite_passes(tmp_path, ["missing_test.py"])


def test_each_fault_changes_one_place() -> None:
    faults = plant_faults("def f(x):\n    return x * 2 + 1\n", "f")
    assert len(faults) == 4
    assert len({fault.source for fault in faults}) == 4


def test_equal_changes_on_one_line_are_told_apart() -> None:
    assert [fault.what for fault in plant_faults("def f(a, b, c):\n    return a + b + c\n", "f")] == ["Add -> Sub", "Add -> Sub #2"]


def test_same_author_counts_once_someone_else_confirmed_the_source() -> None:
    test = Test("t.py", "model-a", "analytic", "definition of half-life", checked_by="reviewer")
    assert test.independent_of("model-a")
    assert not Test("t.py", "model-a", "analytic", "definition", checked_by="model-a").independent_of("model-a")
    assert not Test("t.py", "model-a", "same-formula", "definition", checked_by="reviewer").independent_of("model-a")


def test_message_text_gets_no_planted_faults() -> None:
    source = (
        "def f(x, n):\n"
        "    if n < 1:\n"
        "        raise ValueError(f'need {n + 1}', n * 2)\n"
        "    msg = 'mean {0}'.format(x / n)\n"
        "    return x / n, msg\n"
    )
    assert {fault.line for fault in plant_faults(source, "f")} == {2, 5}
