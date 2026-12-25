# second-oracle

When the same model writes the code and its tests, the tests can pass and still say nothing new. `second-oracle` shows
which passing tests are independent evidence and which ones only repeat the author's assumption.

```
$ python second_oracle.py check examples/decay_circular
CIRCULAR     decay: Amount of a radioactive isotope left after time t
```

That example is wrong on purpose: the rate constant is `1 / half_life` instead of `ln 2 / half_life`. Its own tests pass
3 of 3, because they repeat the same formula. They also notice every fault planted in the code, so mutation testing
alone would have called the suite strong. One test written from the definition of half-life contradicts the code.

## How it works

You list scientific claims in `claims.toml`: the function, who wrote it, its tests, who wrote each test and where the expected
value comes from (`analytic`, `published`, `conservation`, `reference-data`, or `same-formula`, `snapshot`, `none`). A test by the code's own author counts
if `checked_by` names another person who confirmed the source.

| Verdict | Meaning |
|---|---|
| `CIRCULAR` | tests pass, but no expected value has a named source outside the code |
| `UNCONFIRMED` | a source is named, but nobody except the code's author has confirmed it |
| `CONTRADICTED` | some test fails on the current code |
| `WEAK` | independent tests pass, but some planted fault went unnoticed and nobody has explained it |
| `SUPPORTED` | independent tests pass, and every planted fault is noticed or has a recorded reason |

Text for people (`raise`, f-strings, `"...".format()`) gets no planted faults. There is no percentage to reach. For a `WEAK` claim the tool prints the lines to look at. You either add a test, or record why the change does not matter:

```toml
[[claim.harmless]]
code = 'f = np.fft.fft(x - np.mean(x), n=2 * n)'
changes = ["2 -> 3"]
reason = "More padding than needed; the result is the same"
```

A reason covers the changes it names on that exact line (`changes = "all"` covers every change there). When the line is edited, the reason stops counting and the tool says so.

Every check appends a receipt to a hash-chained `receipts.jsonl`; `verify-log` tells you if it was edited later.

## Run

    uv run python second_oracle.py check examples/decay_checked
    uv run python -m pytest

`check` runs the project's own tests, so use it only on code you trust.

## Pilot

`uv run python pilot/run_pilot.py` checks eight textbook functions, each in a wrong and a correct version. The wrong versions pass
their own tests 8 of 8, and those tests notice 34 of 35 planted faults. Independent tests contradict all eight wrong versions and
none of the correct ones.

Of the correct versions, five come out `SUPPORTED` and three `WEAK`, with five unnoticed changes. Two of them alter the speed of light by 1 m/s,
below the tolerance of the test. The other three are real gaps in the independent tests: each used an input where one factor equals 1, so `*` and
`/` give the same result. One more input per function closes them (`answered` rows). An earlier version of this tool asked only for 80 % of faults
noticed and had passed all eight.

One person chose the errors and wrote the tests with an AI model, so read this as feasibility, not as an error rate. Results: `pilot/results.json`.

### A real package

`pilot/emcee/` holds the data for two autocorrelation functions of emcee 3.1.6 (emcee itself is not included; copy the installed package next
to `claims.toml` to repeat).

- **With cosmic-ray** (`cosmic-ray.toml`, `cosmic_ray_report.py`, `cosmic_ray_results.json`): 137 planted faults. The package's five tests notice
  38 of 45 in `function_1d` and 65 of 92 in `integrated_time`; with the first two tests of `test_known_times.py`, 39 and 71. The third test was
  run only against what was still unnoticed in `function_1d` and catches three more. The 34 changes the package's tests miss sit on nine lines.
  Four of them remove the FFT padding and make the autocorrelation of a 1,000-point random walk wrong by up to 0.92, while every package test passes.
- **With this prototype's own fault planter** (`results.json`): 16 faults, 4 of 6 and 6 of 10 noticed by the tests with a known answer. With the
  added tests and one recorded reason `function_1d` becomes `SUPPORTED`; `integrated_time` stays `WEAK`, with two lines to look at. The planter made
  none of the four harmful changes above. It is too simple for real code; version 1.0 will take its faults from cosmic-ray.

All tests pass on the real emcee code; this is about what its tests would not notice.

## Limits

- Authorship and the source of an expected value are declared by people. The tool makes the declaration visible; it cannot prove it.
- `SUPPORTED` means "independently checked at these points", not "correct".
- Python and pytest only. Faults are single-point changes to arithmetic and numbers.
- An early prototype: one worked example, a small pilot and two functions of one real package. No outside users yet.

MIT licence.
