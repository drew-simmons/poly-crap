# Adoption eval

Does a CRAP score predict where next year's bug fixes land? This harness
answers that on public repos. It also measures how much setup poly-crap needs
in each language.

## Method

For each repo in `corpus.toml`:

1. Check out T, the last commit at least 365 days before HEAD.
2. Generate coverage at T with the repo's own test suite, then scan with
   poly-crap.
3. Find bug-fix commits in the year after T. A fix is a non-merge commit whose
   subject matches `fix_pattern`, does not match `skip_pattern`, and does not
   carry a Conventional Commits type other than `fix`.
4. Run `poly-crap --diff-base FIX^` at each fix. This lists the functions the
   fix touched, using poly-crap's own hunk-to-function mapping.
5. Map those back to functions at T, by file and symbol first, then by a symbol
   unique at T.
6. Score five predictors of "touched by a fix": CRAP, complexity alone,
   uncovered share alone, lines of code, and random.

The metrics are ROC AUC, recall in the top 10% of functions, and recall
within 20% of the lines of code. Each comes with a 1,000-sample bootstrap 95%
interval and the paired CRAP minus LOC difference.

The corpus is split before any results are seen. The hill climb used only
the tune set. The held-out set was scored after the poly-crap changes were
final. Repos with fewer than 10 buggy functions are reported but left out of
the means.

## Run it

```sh
cargo build --release --locked
uv run bench/adoption/run.py tune
uv run bench/adoption/run.py heldout
```

- Clones and caches go to `$TMPDIR/poly-crap-bench`. Set
  `POLY_CRAP_BENCH_WORK` to move them.
- To measure a poly-crap change, run `--rescan`. It reruns the scans and
  labels but keeps the slow coverage runs.
- The commits are pinned by date and the bootstrap seed is fixed, so a rerun
  reproduces the CSVs byte for byte.

## Results

The full tables are in `results/*-summary.md`. Means are over repos with at
least 10 buggy functions, scope `all`:

| Predictor | Tune AUC | Held-out AUC | Held-out recall, top 10% |
| --- | --- | --- | --- |
| CRAP | 0.646 | 0.639 | 0.265 |
| Complexity | 0.646 | 0.707 | 0.274 |
| Uncovered share | 0.520 | 0.383 | 0.021 |
| Lines of code | 0.719 | 0.720 | 0.317 |
| Random | 0.479 | 0.491 | 0.118 |

- CRAP beats random clearly, but it does not beat lines of code at finding
  where fixes land. On AUC, its 95% interval against LOC is below or across
  zero in every repo.
- Coverage alone points the wrong way on most repos. Functions that later
  needed fixes were better tested, because heavily used code gets both tests
  and bug reports.
- The label rule changed once after the first held-out run. axios's
  `feat: implement prettier and fix all issues` reformat had marked 185
  functions as buggy. The conclusion did not change. Before the fix, held-out
  CRAP had an AUC of 0.654 against 0.751 for LOC
  (`results/heldout-summary-before-label-rule.md`).

These are the gate thresholds across the six repos with enough labels. The
base rate of functions touched by a fix is 16.2%.

| Threshold | Functions flagged | Precision | Lift | Recall |
| --- | --- | --- | --- | --- |
| 5 (default) | 20.8% | 22.8% | 1.8x | 34.9% |
| 8 | 12.1% | 28.0% | 2.2x | 26.0% |
| 15 | 6.1% | 36.1% | 2.9x | 15.4% |
| 30 | 3.2% | 31.8% | 2.2x | 6.0% |

## Hill climb

Each change below came from a gap the tune set exposed, and each one has a
regression test:

| Change | Evidence | Before | After |
| --- | --- | --- | --- |
| Rewrite Go import paths through `go.mod` | cobra coverage match rate | 0.28 | 0.94 |
| Score the functions outside a syntax error | zod functions scored | 938 | 1,386 |
| Name a Rust impl by its type, not the last header token | fd symbol for `impl<'a, W: Write> ReceiverBuffer<'a, W>` | `W>::poll` | `ReceiverBuffer::poll` |

Harness fixes, which change the setup but not poly-crap:

- Pin Python deps to the snapshot date.
- Match the vitest coverage plugin to vitest's version.
- Keep the Rust report when some tests fail.
- The fix-label rule described above.

## Limits

- Six repos with enough labels, from a single snapshot each. Treat the means
  as direction, not precision.
- Labels come from commit subjects. Fixes that don't say "fix" are missed, and
  a function touched by a fix was not necessarily the buggy one.
- No Java repo ran, because no JDK was available. chi's tests need local port
  binding, which the sandbox blocked. ripgrep's and axios's network-dependent
  tests failed in the sandbox, which lowers their coverage.
- The eval asks whether a score predicts where fixes land. It does not ask
  whether a CRAP gate prevents bugs, which needs a before-and-after
  comparison across teams.
