"""Pilot: eight textbook functions, each with a known conceptual error and in its correct form.

Circular tests repeat the function's own formula. Independent tests use a definition, a law or a textbook value.
All cases were chosen and written by one person with an AI model, so this shows feasibility, not an error rate.
"""
from __future__ import annotations

import json
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
from second_oracle import examine, load_claims

WORKERS = 4
# name: (arguments, wrong formula, right formula, circular inputs, independent assertions, source, oracle)
CASES = {
    "decay": ("n0, half_life, t", "n0 * math.exp(-t / half_life)", "n0 * math.exp(-math.log(2) * t / half_life)",
              ["(100.0, 5.0, 3.0)", "(40.0, 8.0, 16.0)"],
              ["f(80.0, 10.0, 10.0) == approx(40.0)", "f(80.0, 10.0, 30.0) == approx(10.0)"],
              "Definition of half-life", "analytic"),
    "sample_variance": ("xs", "sum((x - sum(xs) / len(xs)) ** 2 for x in xs) / len(xs)",
                        "sum((x - sum(xs) / len(xs)) ** 2 for x in xs) / (len(xs) - 1)",
                        ["([1.0, 2.0, 4.0],)", "([3.0, 5.0],)"],
                        ["sum(f([a, b]) for a in (0.0, 1.0) for b in (0.0, 1.0)) / 4 == approx(0.25)",
                         "f([2.0, 4.0, 6.0]) == approx(f([12.0, 14.0, 16.0]))"],
                        "Unbiased: the mean over all samples of a fair 0/1 draw equals its variance 1/4", "analytic"),
    "standard_error": ("sd, n", "sd / n", "sd / n ** 0.5", ["(2.0, 16)", "(5.0, 10)"],
                       ["f(3.0, 1) == approx(3.0)", "f(1.0, 400) == approx(f(1.0, 100) / 2)"],
                       "Four times the data halves the standard error", "analytic"),
    "simpson_cell": ("g, a, b", "(b - a) / 6 * (g(a) + 2 * g((a + b) / 2) + g(b))",
                     "(b - a) / 6 * (g(a) + 4 * g((a + b) / 2) + g(b))",
                     ["(math.sin, 0.0, 1.0)", "(math.exp, 0.0, 2.0)"],
                     ["f(lambda x: x ** 3, 0.0, 2.0) == approx(4.0)", "f(lambda x: 1.0, 1.0, 4.0) == approx(3.0)"],
                     "Simpson's rule is exact for polynomials up to degree three", "analytic"),
    "gas_pressure": ("n, temp_c, volume", "n * 8.314462618 * temp_c / volume",
                     "n * 8.314462618 * (temp_c + 273.15) / volume",
                     ["(1.0, 25.0, 0.02)", "(2.0, 80.0, 0.1)"],
                     ["f(1.0, 0.0, 0.022414) == approx(101325, rel=1e-3)"],
                     "Molar volume of an ideal gas at 0 C and 1 atm, 22.414 L", "published"),
    "relativistic_energy": ("m, v", "0.5 * m * v ** 2", "m * 299792458.0 ** 2 * (1 / math.sqrt(1 - (v / 299792458.0) ** 2) - 1)",
                            ["(1.0, 1.0e8)", "(2.0, 2.0e8)"],
                            ["f(1.0, 299792458.0 * 3 ** 0.5 / 2) == approx(299792458.0 ** 2)"],
                            "At Lorentz factor 2 the kinetic energy equals the rest energy", "analytic"),
    "elastic_velocity": ("m1, m2, u", "(m1 - m2) / (m1 + m2) * u", "2 * m1 / (m1 + m2) * u",
                         ["(1.0, 2.0, 3.0)", "(5.0, 1.0, 2.0)"],
                         ["m1 * u == approx(m1 * (f(m1, m2, u) - u) + m2 * f(m1, m2, u))"],
                         "Momentum is conserved and relative speed is reversed", "conservation"),
    "serial_dilution": ("c0, factor, steps", "c0 / (factor * steps)", "c0 / factor ** steps",
                        ["(100.0, 10.0, 3)", "(8.0, 2.0, 5)"],
                        ["f(1000.0, 10.0, 3) == approx(1.0)", "f(7.0, 10.0, 0) == approx(7.0)"],
                        "Three tenfold dilutions of 1000 give 1", "analytic"),
}
# What the first run asked about, and the answer: name -> (added assertions, harmless changes, why they are harmless).
# In all three functions the first test used an input where one factor equals 1, so "*" and "/" give the same result.
ANSWERS = {
    "sample_variance": (
        ["sum(f([a, b, c]) for a in (0.0, 1.0) for b in (0.0, 1.0) for c in (0.0, 1.0)) / 8 == approx(0.25)"], [], ""),
    "simpson_cell": (["f(lambda x: x ** 3, 0.0, 4.0) == approx(64.0)"], [], ""),
    "relativistic_energy": (
        ["f(1.0, 299792458.0 * 8 ** 0.5 / 3) == approx(2 * 299792458.0 ** 2)"],
        ["299792458.0 -> 299792459.0", "299792458.0 -> 299792459.0 #2"],
        "One metre per second in the speed of light is far below the tolerance of the test"),
}
HEAD = "import math\nfrom pytest import approx, mark\nfrom model import f\n\n"


def build(folder: Path, name: str, variant: str) -> None:
    args, wrong, right, inputs, asserts, source, oracle = CASES[name]
    formula = wrong if variant == "wrong" else right
    added, harmless, reason = ANSWERS[name] if variant == "answered" else ([], [], "")
    (folder / "model.py").write_text(f"import math\n\n\ndef f({args}):\n    return {formula}\n")
    (folder / "test_circular.py").write_text(
        HEAD + f"@mark.parametrize('case', [{', '.join(inputs)}])\ndef test_c(case):\n    {args}, = case\n"
        f"    assert f({args}) == approx({formula})\n")
    setup = "    m1, m2, u = 3.0, 2.0, 5.0\n" if name == "elastic_velocity" else ""
    (folder / "test_independent.py").write_text(
        HEAD + "def test_i():\n" + setup + "".join(f"    assert {a}\n" for a in asserts + added))
    (folder / "claims.toml").write_text(
        f'[[claim]]\nid = "{name}"\nstatement = "{name}"\nfile = "model.py"\nfunction = "f"\ncode_author = "model"\n'
        f'[[claim.test]]\nnode = "test_circular.py"\nauthor = "model"\noracle = "same-formula"\n'
        f'[[claim.test]]\nnode = "test_independent.py"\nauthor = "person"\noracle = "{oracle}"\nsource = "{source}"\n'
        + (f"[[claim.harmless]]\ncode = 'return {formula}'\nchanges = {json.dumps(harmless)}\nreason = '{reason}'\n" if harmless else ""))


def run(job: tuple[str, str]) -> dict[str, object]:
    name, variant = job
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        build(folder, name, variant)
        result = examine(folder, load_claims(folder)[0])
    faults = result["planted_faults"]
    return {"function": name, "variant": variant, "tests_pass": result["tests_pass"], "faults": faults["total"],
            "noticed": faults["noticed"], "unexplained": faults["unexplained"], "verdict": result["verdict"]}


def main() -> None:
    jobs = [(name, variant) for name in CASES for variant in ("wrong", "right")] + [(name, "answered") for name in ANSWERS]
    with ThreadPoolExecutor(WORKERS) as pool:
        rows = list(pool.map(run, jobs))
    (HERE / "results.json").write_text(json.dumps(rows, indent=1) + "\n")
    for r in rows:
        print(f"{r['function']:<20}{r['variant']:<9} pass={r['tests_pass']} faults={r['faults']} {r['noticed']} {r['verdict']}")


if __name__ == "__main__":
    main()
