"""Summarise cosmic-ray sessions for the two emcee functions: which tests noticed which mutation.

    python cosmic_ray_report.py session1.sqlite [session2.sqlite ...] > cosmic_ray_results.json

The test command runs every test for every mutation (no -x) with -rfE, so one pass answers for any subset of tests.
"""

import json
import re
import sqlite3
import sys

FUNCTIONS = {"function_1d": range(20, 40), "integrated_time": range(49, 124)}  # lines in emcee 3.1.6 autocorr.py
CLAIMED = "test_1d"
ADDED = {"test_ar1_time", "test_acf_matches_direct_sum"}
QUERY = """select s.start_pos_row, s.operator_name, r.worker_outcome, r.test_outcome, r.output, r.diff
           from mutation_specs s left join work_results r using (job_id) order by s.start_pos_row, s.start_pos_col, s.operator_name"""


def changed_line(diff: str) -> str:
    lines = [line for line in diff.splitlines() if re.match(r"[-+](?![-+])", line)]
    return " -> ".join(line[1:].strip() for line in lines)


def main(paths: list[str]) -> None:
    mutations, waiting = [], 0
    for path in paths:
        for row, operator, worker, outcome, output, diff in sqlite3.connect(path).execute(QUERY):
            if outcome is None:
                waiting += 1
                continue
            failed = set(re.findall(r"^(?:FAILED|ERROR) \S+?::(\w+)", output, re.MULTILINE))
            # A crash on import or a timeout stops every test, so every subset of tests notices it.
            total_stop = outcome != "SURVIVED" and not failed
            mutations.append({
                "function": next(name for name, lines in FUNCTIONS.items() if row in lines), "line": row,
                "operator": operator.removeprefix("core/"), "change": changed_line(diff), "outcome": outcome.lower(),
                "worker": worker.lower(), "noticed_by": ["every test: the run stopped"] if total_stop else sorted(failed)})
    table = {}
    for name in FUNCTIONS:
        mine = [m for m in mutations if m["function"] == name]
        def noticed(allowed, mine=mine) -> int:
            return sum(any(t.startswith("every test") or allowed(t) for t in m["noticed_by"]) for m in mine)
        table[name] = {"mutations": len(mine), "test_1d only": noticed(lambda t: t == CLAIMED),
                       "all five package tests": noticed(lambda t: t not in ADDED), "with the two added tests": noticed(lambda t: True)}
    json.dump({"waiting": waiting, "table": table, "mutations": mutations}, sys.stdout, indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main(sys.argv[1:])
