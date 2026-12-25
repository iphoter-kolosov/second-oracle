"""second-oracle: does a passing test suite say anything the code's author did not already say?

For each scientific claim listed in claims.toml it
  1. runs the claim's tests on the code as it is,
  2. splits the tests into independent and circular ones (who wrote them, where the expected value comes from),
  3. plants small faults in the target function and lists the places where the independent tests notice nothing,
  4. appends a receipt to a hash-chained log that a person can read and re-check.
"""
from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

INDEPENDENT_ORACLES = {"analytic", "published", "conservation", "reference-data"}
CIRCULAR_ORACLES = {"same-formula", "snapshot", "none"}
ANY_CHANGE = "all"  # a harmless reason that covers every change on its line, for example in an error message
TEST_TIMEOUT_S = 60  # a planted fault can create an endless loop; a timeout counts as noticed
GENESIS = "0" * 64
SWAPS: dict[type[ast.operator], type[ast.operator]] = {
    ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.Div, ast.Div: ast.Mult, ast.Pow: ast.Mult,
}


class ClaimError(ValueError):
    """claims.toml is incomplete or points at something that does not exist."""


@dataclass(frozen=True)
class Test:
    node: str
    author: str
    oracle: str
    source: str
    checked_by: str = ""  # who confirmed the source, needed when code and test share an author

    def names_a_source(self) -> bool:
        return self.oracle in INDEPENDENT_ORACLES and bool(self.source.strip())

    def independent_of(self, code_author: str) -> bool:
        second_person = self.author != code_author or self.checked_by.strip() not in {"", code_author}
        return second_person and self.names_a_source()


@dataclass(frozen=True)
class Harmless:
    """Why an unnoticed change does not matter. Tied to the text of the line, so editing that line voids the reason."""

    code: str
    changes: tuple[str, ...]  # one line can hold harmless and harmful changes, so the reason names its own
    reason: str

    def covers(self, code: str, change: str) -> bool:
        return self.code == code and (change in self.changes or self.changes == (ANY_CHANGE,))


class Fault(NamedTuple):
    what: str
    source: str  # the whole file with this one change
    line: int


@dataclass(frozen=True)
class Claim:
    id: str
    statement: str
    file: str
    function: str
    code_author: str
    tests: tuple[Test, ...]
    harmless: tuple[Harmless, ...] = ()


def load_harmless(claim: str, raw: dict[str, object]) -> Harmless:
    changes = raw["changes"]
    names = (ANY_CHANGE,) if changes == ANY_CHANGE else tuple(changes) if isinstance(changes, list) else ()
    if not names or not str(raw["reason"]).strip():
        raise ClaimError(f"{claim}: a harmless entry needs a reason and a list of changes (or \"{ANY_CHANGE}\")")
    return Harmless(str(raw["code"]).strip(), names, str(raw["reason"]).strip())


def load_claims(project: Path) -> list[Claim]:
    data = tomllib.loads((project / "claims.toml").read_text(encoding="utf-8"))
    claims = []
    for raw in data.get("claim", []):
        tests = tuple(Test(t["node"], t["author"], t["oracle"], t.get("source", ""), t.get("checked_by", "")) for t in raw.get("test", []))
        for test in tests:
            if test.oracle not in INDEPENDENT_ORACLES | CIRCULAR_ORACLES:
                raise ClaimError(f"{raw['id']}: unknown oracle '{test.oracle}'")
        if not tests:
            raise ClaimError(f"{raw['id']}: no tests listed")
        claims.append(Claim(raw["id"], raw["statement"], raw["file"], raw["function"], raw["code_author"], tests,
                            tuple(load_harmless(raw["id"], entry) for entry in raw.get("harmless", []))))
    if not claims:
        raise ClaimError("claims.toml lists no claims")
    return claims


def find_function(tree: ast.Module, name: str) -> ast.FunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise ClaimError(f"function '{name}' not found")


def is_message(node: ast.AST) -> bool:
    """Text for people: a raise statement, an f-string or "...".format(). A changed number there is not a wrong result."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "format":
        return isinstance(node.func.value, ast.Constant) and isinstance(node.func.value.value, str)
    return isinstance(node, ast.Raise | ast.JoinedStr)


def plant_faults(source: str, function: str) -> list[Fault]:
    """Every single-point fault in the function. Equal changes on one line are numbered; text for people is left alone."""
    original = list(ast.walk(find_function(ast.parse(source), function)))
    in_message = {id(part) for node in original if is_message(node) for part in ast.walk(node)}
    faults: list[Fault] = []
    for index, original_node in enumerate(original):
        if id(original_node) in in_message:
            continue
        tree = copy.deepcopy(ast.parse(source))
        node = list(ast.walk(find_function(tree, function)))[index]
        if isinstance(node, ast.BinOp) and type(node.op) in SWAPS:
            before, node.op = type(node.op).__name__, SWAPS[type(node.op)]()
            what = f"{before} -> {type(node.op).__name__}"
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            node.op = ast.UAdd()
            what = "sign flipped"
        elif isinstance(node, ast.Constant) and type(node.value) in (int, float):
            before_value, node.value = node.value, node.value + 1
            what = f"{before_value} -> {node.value}"
        else:
            continue
        twins = sum(fault.line == node.lineno and fault.what.split(" #")[0] == what for fault in faults)
        faults.append(Fault(f"{what} #{twins + 1}" if twins else what, ast.unparse(tree), node.lineno))
    return faults


def suite_passes(project: Path, nodes: list[str]) -> bool:
    command = [sys.executable, "-B", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *nodes]
    try:
        run = subprocess.run(command, cwd=project, capture_output=True, text=True, timeout=TEST_TIMEOUT_S,
                             check=False)
    except subprocess.TimeoutExpired:
        return False
    if run.returncode not in (0, 1):  # 2+ means pytest itself could not run: never read that as a caught fault
        raise ClaimError(f"pytest could not run {nodes}: {run.stdout[-400:]}{run.stderr[-400:]}")
    return run.returncode == 0


def review(source: str, missed: list[Fault], reasons: tuple[Harmless, ...]) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Split unnoticed changes into (places still to look at, changes somebody has explained)."""
    lines = source.splitlines()
    places: dict[int, list[str]] = {}
    explained: list[dict[str, object]] = []
    for fault in missed:
        code = lines[fault.line - 1].strip()
        reason = next((entry.reason for entry in reasons if entry.covers(code, fault.what)), None)
        if reason is None:
            places.setdefault(fault.line, []).append(fault.what)
        else:
            explained.append({"line": fault.line, "code": code, "change": fault.what, "reason": reason})
    return [{"line": n, "code": lines[n - 1].strip(), "changes": sorted(places[n])} for n in sorted(places)], explained


def examine(project: Path, claim: Claim) -> dict[str, object]:
    source = (project / claim.file).read_text(encoding="utf-8")
    independent = [t.node for t in claim.tests if t.independent_of(claim.code_author)]
    circular = [t.node for t in claim.tests if not t.independent_of(claim.code_author)]
    groups = {"independent": independent, "circular": circular}
    baseline = {name: suite_passes(project, nodes) if nodes else None for name, nodes in groups.items()}
    faults = plant_faults(source, claim.function)
    noticed: dict[str, list[Fault]] = {name: [] for name in groups}
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "project"
        shutil.copytree(project, work, ignore=shutil.ignore_patterns("__pycache__", ".git", "receipts.jsonl"))
        for fault in faults:
            (work / claim.file).write_text(fault.source, encoding="utf-8")
            for name, nodes in groups.items():
                if baseline[name] and not suite_passes(work, nodes):
                    noticed[name].append(fault)
    missed = [fault for fault in faults if fault not in noticed["independent"]]
    unexplained, explained = review(source, missed, claim.harmless)
    if False in baseline.values():
        verdict = "CONTRADICTED"
    elif not independent:
        verdict = "UNCONFIRMED" if any(t.names_a_source() for t in claim.tests) else "CIRCULAR"
    elif unexplained or not faults:  # without a single planted fault nothing is known about the tests
        verdict = "WEAK"
    else:
        verdict = "SUPPORTED"
    return {
        "claim": claim.id, "statement": claim.statement, "verdict": verdict,
        "code": {"file": claim.file, "function": claim.function, "author": claim.code_author,
                 "sha256": hashlib.sha256(source.encode()).hexdigest()},
        "tests": [{**vars(t), "independent": t.independent_of(claim.code_author)} for t in claim.tests],
        "tests_pass": baseline,
        "planted_faults": {"total": len(faults), "noticed": {k: len(v) for k, v in noticed.items()},
                           "unexplained": unexplained, "explained": explained},
        "stale_reasons": [h.code for h in claim.harmless if h.code not in {line.strip() for line in source.splitlines()}],
        "human_signoff": None,
    }


def digest(receipt: dict[str, object]) -> str:
    body = {k: v for k, v in receipt.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def read_log(log: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


def append_receipt(log: Path, receipt: dict[str, object]) -> dict[str, object]:
    previous = read_log(log)
    entry = {**receipt, "at": datetime.now(UTC).isoformat(timespec="seconds"),
             "prev": previous[-1]["hash"] if previous else GENESIS}
    entry["hash"] = digest(entry)
    with log.open("a", encoding="utf-8") as out:
        out.write(json.dumps(entry, sort_keys=True, ensure_ascii=False) + "\n")
    return entry


def chain_intact(log: Path) -> bool:
    prev = GENESIS
    for entry in read_log(log):
        if entry["prev"] != prev or entry["hash"] != digest(entry):
            return False
        prev = str(entry["hash"])
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["check", "verify-log"])
    parser.add_argument("project", type=Path)
    args = parser.parse_args()
    log = args.project / "receipts.jsonl"
    if args.command == "verify-log":
        intact = chain_intact(log)
        print("log intact" if intact else "log CHANGED after it was written")
        return 0 if intact else 1
    supported = True
    for claim in load_claims(args.project):
        receipt = append_receipt(log, examine(args.project, claim))
        faults = receipt["planted_faults"]
        print(f"{receipt['verdict']:<12} {claim.id}: {claim.statement}")
        print(f"  tests pass: {receipt['tests_pass']}")
        print(f"  planted faults noticed: {faults['noticed']} of {faults['total']}")
        if receipt["verdict"] == "WEAK":
            for place in faults["unexplained"]:
                print(f"  look at line {place['line']}: {place['code']}\n    nobody noticed: {', '.join(place['changes'])}")
        for code in receipt["stale_reasons"]:
            print(f"  reason no longer matches the code: {code}")
        supported &= receipt["verdict"] == "SUPPORTED"
    return 0 if supported else 1


if __name__ == "__main__":
    sys.exit(main())
