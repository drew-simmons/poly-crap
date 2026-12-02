# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy>=2", "scipy>=1.13", "scikit-learn>=1.5"]
# ///
"""Does a CRAP score predict where next year's bug fixes land?

For each repo in corpus.toml:

  1. snapshot   check out T, the last commit a horizon before HEAD; generate
                coverage; scan with poly-crap
  2. label      find bug-fix commits in (T, T + horizon]; ask poly-crap which
                functions each fix touched; map them back to functions at T
  3. score      compare CRAP against complexity, uncovered share, LOC and
                random as predictors of "touched by a fix"

Every step caches its output under the work directory, so a rerun only redoes
what is missing. Results land in results/.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import subprocess
import sys
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.stats import rankdata
from sklearn.metrics import roc_auc_score

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
RESULTS = HERE / "results"
PREDICTORS = ("crap", "complexity", "uncovered", "loc", "random")
THRESHOLDS = (5.0, 8.0, 15.0, 30.0)
TOP_SHARE = 0.10
EFFORT_SHARE = 0.20
# Repos with fewer buggy functions than this are reported but left out of the
# aggregate: two positives cannot rank anything.
MIN_BUGGY = 10
# "all" is the out-of-box run. "measured" keeps functions the coverage report
# saw, which is what --missing skip gives a team that configures the scan.
SCOPES = ("all", "measured")


def work_dir() -> Path:
    # Clones live outside the repository: they are large, and a sandbox may
    # forbid writing .git/config below a checkout.
    default = Path(os.environ.get("TMPDIR", "/tmp")) / "poly-crap-bench"
    return Path(os.environ.get("POLY_CRAP_BENCH_WORK", default))


def binary() -> str:
    found = os.environ.get("POLY_CRAP_BIN")
    if found:
        return found
    for profile in ("release", "debug"):
        path = REPO_ROOT / "target" / profile / "poly-crap"
        if path.is_file():
            return str(path)
    sys.exit("build poly-crap first: cargo build --release --locked")


def tool_env(work: Path) -> dict[str, str]:
    caches = work / "caches"
    return {
        **os.environ,
        "CARGO_HOME": str(caches / "cargo"),
        "CARGO_TARGET_DIR": str(caches / "cargo-target"),
        "GOPATH": str(caches / "go"),
        "GOCACHE": str(caches / "go-build"),
        "GOFLAGS": "-mod=mod",
        "UV_CACHE_DIR": str(caches / "uv"),
        "npm_config_cache": str(caches / "npm"),
        "npm_config_store_dir": str(caches / "pnpm"),
        "COREPACK_HOME": str(caches / "corepack"),
        "CI": "1",
    }


def git(repo: Path, *args: str, check: bool = True) -> str:
    out = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=False
    )
    if check and out.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {out.stderr.strip()}")
    return out.stdout.strip()


def poly_crap(path: Path, *args: str) -> dict:
    out = subprocess.run(
        [
            binary(),
            "--path",
            str(path),
            "--format",
            "json",
            "--min",
            "0",
            "--color",
            "never",
            *args,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if out.returncode == 2:
        raise RuntimeError(f"poly-crap: {out.stderr.strip()}")
    return json.loads(out.stdout)


@dataclass
class Repo:
    name: str
    url: str
    language: str
    split: str
    coverage: str
    report: str

    def dir(self, work: Path) -> Path:
        return work / self.name


def load_corpus() -> tuple[dict, list[Repo]]:
    corpus = tomllib.loads((HERE / "corpus.toml").read_text())
    return corpus, [Repo(**entry) for entry in corpus.pop("repo")]


def read_json(path: Path):
    return json.loads(path.read_text()) if path.is_file() else None


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=1, sort_keys=True) + "\n")


# ------------------------------------------------------------------ snapshot


def clone(repo: Repo, work: Path) -> Path:
    mirror = repo.dir(work) / "git"
    if not mirror.exists():
        mirror.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "git",
                "clone",
                "-q",
                "--template=",
                "--no-checkout",
                repo.url,
                str(mirror),
            ],
            check=True,
        )
    return mirror


def pick_snapshot(mirror: Path, horizon_days: int) -> dict:
    head = git(mirror, "rev-parse", "HEAD")
    head_time = int(git(mirror, "log", "-1", "--format=%ct", head))
    before = head_time - horizon_days * 86400
    snapshot = git(
        mirror, "rev-list", "-1", "--first-parent", f"--before={before}", head
    )
    snapshot_time = int(git(mirror, "log", "-1", "--format=%ct", snapshot))
    return {
        "head": head,
        "snapshot": snapshot,
        "snapshot_time": snapshot_time,
        "window_end": snapshot_time + horizon_days * 86400,
    }


def checkout(mirror: Path, target: Path, commit: str) -> None:
    if not target.exists():
        git(mirror, "worktree", "add", "-q", "--detach", str(target), commit)
    else:
        git(target, "checkout", "-q", "--force", "--detach", commit)
        git(target, "clean", "-q", "-fdx", "-e", ".venv", "-e", "node_modules")


def generate_coverage(repo: Repo, tree: Path, work: Path, snapshot_time: int) -> dict:
    started = time.monotonic()
    env = tool_env(work) | {
        "SNAPSHOT_DATE": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(snapshot_time))
    }
    out = subprocess.run(
        repo.coverage,
        shell=True,
        cwd=tree,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    report = tree / repo.report
    return {
        "coverage_seconds": round(time.monotonic() - started, 1),
        "coverage_exit": out.returncode,
        "coverage_ok": report.is_file() and report.stat().st_size > 0,
        "coverage_log_tail": (out.stdout + out.stderr)[-2000:],
    }


def snapshot(repo: Repo, corpus: dict, work: Path) -> dict | None:
    state_path = repo.dir(work) / "snapshot.json"
    state = read_json(state_path)
    if state and "scan_seconds" in state:
        return state
    mirror = clone(repo, work)
    state = pick_snapshot(mirror, corpus["horizon_days"])
    tree = repo.dir(work) / "tree"
    checkout(mirror, tree, state["snapshot"])
    state |= generate_coverage(repo, tree, work, state["snapshot_time"])
    if not state["coverage_ok"]:
        write_json(state_path, state)
        return None
    started = time.monotonic()
    try:
        scan = poly_crap(
            tree, "--no-auto-coverage", "--coverage", str(tree / repo.report)
        )
    except RuntimeError as error:
        # A test run that dies early can still leave a report with no records.
        state |= {
            "coverage_ok": False,
            "coverage_log_tail": state["coverage_log_tail"] + f"\n{error}",
        }
        write_json(state_path, state)
        return None
    state["scan_seconds"] = round(time.monotonic() - started, 2)
    write_json(repo.dir(work) / "scan.json", scan)
    write_json(state_path, state)
    return state


# --------------------------------------------------------------------- label


def fix_commits(mirror: Path, state: dict, corpus: dict) -> list[tuple[str, str]]:
    fix = re.compile(corpus["fix_pattern"], re.IGNORECASE)
    skip = re.compile(corpus["skip_pattern"], re.IGNORECASE)
    log = git(
        mirror,
        "log",
        "--no-merges",
        "--format=%H%x1f%ct%x1f%s",
        f"{state['snapshot']}..{state['head']}",
    )
    commits = []
    for line in log.splitlines():
        sha, when, subject = line.split("\x1f", 2)
        in_window = int(when) <= state["window_end"]
        if in_window and fix.search(subject) and not skip.search(subject):
            commits.append((sha, subject))
    return commits


def touched_functions(probe: Path, sha: str) -> list[dict]:
    report = poly_crap(probe, "--diff-base", f"{sha}^", "--no-auto-coverage")
    return [
        {
            "file": str(Path(entry["file"]).resolve().relative_to(probe.resolve())),
            "symbol": entry["symbol"],
            "language": entry["language"],
        }
        for entry in report["entries"]
    ]


def label(repo: Repo, state: dict, corpus: dict, work: Path) -> dict:
    labels_path = repo.dir(work) / "labels.json"
    labels = read_json(labels_path) or {}
    mirror = clone(repo, work)
    pending = [c for c in fix_commits(mirror, state, corpus) if c[0] not in labels]
    probe = repo.dir(work) / "probe"
    for index, (sha, subject) in enumerate(pending, 1):
        checkout(mirror, probe, sha)
        try:
            labels[sha] = {"subject": subject, "touched": touched_functions(probe, sha)}
        except (RuntimeError, ValueError) as error:
            labels[sha] = {"subject": subject, "touched": [], "error": str(error)}
        if index % 25 == 0:
            write_json(labels_path, labels)
    write_json(labels_path, labels)
    current = {sha for sha, _ in fix_commits(mirror, state, corpus)}
    return {sha: value for sha, value in labels.items() if sha in current}


# --------------------------------------------------------------------- score


def functions_at_snapshot(repo: Repo, work: Path) -> list[dict]:
    scan = read_json(repo.dir(work) / "scan.json")
    tree = (repo.dir(work) / "tree").resolve()
    rows = []
    for entry in scan["entries"]:
        rows.append(
            {
                "file": str(Path(entry["file"]).resolve().relative_to(tree)),
                "symbol": entry["symbol"],
                "language": entry["language"],
                "crap": entry["score"],
                "complexity": entry["complexity"],
                "uncovered": 100.0
                - (entry["coverage"] if entry["coverage"] is not None else 0.0),
                "measured": entry["coverage"] is not None,
                "loc": entry["end_line"] - entry["start_line"] + 1,
            }
        )
    return rows


def mark_buggy(functions: list[dict], labels: dict) -> np.ndarray:
    """Exact (file, symbol) first; then a symbol unique at T, which survives a
    file move. The same order baseline::compare uses."""
    exact = {
        (f["file"], f["symbol"])
        for touched in labels.values()
        for f in touched["touched"]
    }
    touched_symbols = {
        f["symbol"] for touched in labels.values() for f in touched["touched"]
    }
    counts: dict[str, int] = {}
    for function in functions:
        counts[function["symbol"]] = counts.get(function["symbol"], 0) + 1
    return np.array(
        [
            (f["file"], f["symbol"]) in exact
            or (counts[f["symbol"]] == 1 and f["symbol"] in touched_symbols)
            for f in functions
        ]
    )


def ranked_order(scores: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    # Ties break at random with a fixed seed, so integer complexity scores do
    # not inherit whatever order the scan emitted.
    jitter = rng.random(len(scores))
    return np.lexsort((jitter, -scores))


def recall_top(scores, buggy, rng) -> float:
    top = max(1, math.ceil(TOP_SHARE * len(scores)))
    return buggy[ranked_order(scores, rng)[:top]].sum() / max(1, buggy.sum())


def recall_effort(scores, buggy, loc, rng) -> float:
    order = ranked_order(scores, rng)
    within = np.cumsum(loc[order]) <= EFFORT_SHARE * loc.sum()
    return buggy[order][within].sum() / max(1, buggy.sum())


def auc(scores, buggy) -> float:
    return (
        float(roc_auc_score(buggy, scores))
        if 0 < buggy.sum() < len(buggy)
        else float("nan")
    )


def partial_spearman(x, y, control) -> float:
    rx, ry, rc = (rankdata(v) for v in (x, y, control))
    rx, ry = (v - np.polyval(np.polyfit(rc, v, 1), rc) for v in (rx, ry))
    return float(np.corrcoef(rx, ry)[0, 1])


def metrics(columns: dict, buggy: np.ndarray, seed: int) -> dict:
    rng = np.random.default_rng(seed)
    loc = columns["loc"]
    return {
        name: {
            "auc": auc(columns[name], buggy),
            "recall_top10": recall_top(columns[name], buggy, rng),
            "recall_effort20": recall_effort(columns[name], buggy, loc, rng),
        }
        for name in PREDICTORS
    }


def bootstrap(columns: dict, buggy: np.ndarray, seed: int, rounds: int) -> dict:
    rng = np.random.default_rng(seed)
    samples: dict[str, list[float]] = {}
    for _ in range(rounds):
        pick = rng.integers(0, len(buggy), len(buggy))
        resampled = {k: v[pick] for k, v in columns.items()}
        result = metrics(resampled, buggy[pick], int(rng.integers(1 << 31)))
        for name, values in result.items():
            for metric, value in values.items():
                samples.setdefault(f"{name}.{metric}", []).append(value)
        for metric in ("auc", "recall_top10", "recall_effort20"):
            diff = result["crap"][metric] - result["loc"][metric]
            samples.setdefault(f"crap_minus_loc.{metric}", []).append(diff)
    return {
        key: [float(np.nanpercentile(v, 2.5)), float(np.nanpercentile(v, 97.5))]
        for key, v in samples.items()
    }


def thresholds(columns: dict, buggy: np.ndarray) -> list[dict]:
    rows = []
    for t in THRESHOLDS:
        flagged = columns["crap"] > t
        rows.append(
            {
                "threshold": t,
                "flagged_share": float(flagged.mean()),
                "precision": float(buggy[flagged].mean())
                if flagged.any()
                else float("nan"),
                "recall": float(buggy[flagged].sum() / max(1, buggy.sum())),
                "base_rate": float(buggy.mean()),
            }
        )
    return rows


def score_scope(functions: list[dict], buggy: np.ndarray, corpus: dict) -> dict:
    rng = np.random.default_rng(corpus["seed"])
    columns = {
        name: np.array([f[name] for f in functions], dtype=float)
        for name in PREDICTORS
        if name != "random"
    }
    columns["random"] = rng.random(len(functions))
    return {
        "functions": len(functions),
        "buggy": int(buggy.sum()),
        "point": metrics(columns, buggy, corpus["seed"]),
        "ci": bootstrap(columns, buggy, corpus["seed"], corpus["bootstrap"]),
        "partial_spearman_crap_given_loc": partial_spearman(
            columns["crap"], buggy, columns["loc"]
        ),
        "partial_spearman_cc_given_loc": partial_spearman(
            columns["complexity"], buggy, columns["loc"]
        ),
        "thresholds": thresholds(columns, buggy),
    }


def score(repo: Repo, corpus: dict, labels: dict, work: Path) -> dict:
    functions = functions_at_snapshot(repo, work)
    buggy = mark_buggy(functions, labels)
    measured = np.array([f["measured"] for f in functions])
    return {
        "fix_commits": len(labels),
        "fix_commits_touching_code": sum(1 for v in labels.values() if v["touched"]),
        "all": score_scope(functions, buggy, corpus),
        "measured": score_scope(
            [f for f, keep in zip(functions, measured) if keep], buggy[measured], corpus
        ),
    }


# -------------------------------------------------------------------- output


def friction(repo: Repo, state: dict, work: Path) -> dict:
    row = {
        "repo": repo.name,
        "language": repo.language,
        "split": repo.split,
        "coverage_ok": state.get("coverage_ok", False),
        "coverage_seconds": state.get("coverage_seconds"),
        "scan_seconds": state.get("scan_seconds"),
    }
    scan = read_json(repo.dir(work) / "scan.json")
    if scan:
        d = scan["diagnostics"]
        row |= {
            "parse_rate": d["parsed_files"] / max(1, d["candidate_files"]),
            "coverage_match_rate": d["matched_files"] / max(1, d["analyzed_files"]),
            "warnings": d["warning_count"],
            "functions": len(scan["entries"]),
            # Near zero means the test run died early and still wrote a report.
            "functions_with_any_coverage": sum(
                1 for e in scan["entries"] if (e["coverage"] or 0) > 0
            )
            / max(1, len(scan["entries"])),
        }
    return row


def scrub(text: str, work: Path) -> str:
    """Keep machine-specific paths out of committed results."""
    for path, name in ((work.resolve(), "$WORK"), (work, "$WORK"), (Path.home(), "~")):
        text = text.replace(str(path), name)
    return text


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    keys = list(dict.fromkeys(k for row in rows for k in row))
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=keys, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {k: round(v, 4) if isinstance(v, float) else v for k, v in row.items()}
            )


def flatten(repo: Repo, result: dict) -> list[dict]:
    rows = []
    for scope in SCOPES:
        scoped = result[scope]
        for name in PREDICTORS + ("crap_minus_loc",):
            row = {
                "repo": repo.name,
                "language": repo.language,
                "scope": scope,
                "predictor": name,
                "functions": scoped["functions"],
                "buggy": scoped["buggy"],
            }
            for metric in ("auc", "recall_top10", "recall_effort20"):
                point = scoped["point"]
                value = (
                    point["crap"][metric] - point["loc"][metric]
                    if name == "crap_minus_loc"
                    else point[name][metric]
                )
                low, high = scoped["ci"][f"{name}.{metric}"]
                row |= {metric: value, f"{metric}_lo": low, f"{metric}_hi": high}
            rows.append(row)
    return rows


def summarize(split: str, rows: list[dict], friction_rows: list[dict]) -> str:
    """Mean of per-repo metrics over repos with enough positives, plus how many
    repos show CRAP beating or losing to LOC with a 95% interval clear of 0."""
    lines = [f"# Adoption eval: {split} set", ""]
    for scope in SCOPES:
        scoped = [r for r in rows if r["scope"] == scope]
        powered = sorted({r["repo"] for r in scoped if r["buggy"] >= MIN_BUGGY})
        lines += [
            f"## Scope: {scope}",
            "",
            f"Repos with at least {MIN_BUGGY} buggy functions: {', '.join(powered) or 'none'}.",
            "",
            "| Predictor | Mean AUC | Mean recall, top 10% of functions | Mean recall, 20% of LOC |",
            "| --- | --- | --- | --- |",
        ]
        for name in PREDICTORS:
            picked = [
                r for r in scoped if r["predictor"] == name and r["repo"] in powered
            ]
            if not picked:
                continue
            means = [
                sum(r[key] for r in picked) / len(picked)
                for key in ("auc", "recall_top10", "recall_effort20")
            ]
            lines.append(f"| {name} | " + " | ".join(f"{m:.3f}" for m in means) + " |")
        lines += ["", "CRAP minus LOC, per repo (95% bootstrap interval):", ""]
        for r in scoped:
            if r["predictor"] != "crap_minus_loc" or r["repo"] not in powered:
                continue
            cells = [
                f"{m} {r[m]:+.3f} [{r[m + '_lo']:+.3f}, {r[m + '_hi']:+.3f}]"
                for m in ("auc", "recall_top10", "recall_effort20")
            ]
            lines.append(f"- {r['repo']}: " + "; ".join(cells))
        lines.append("")
    dropped = [f["repo"] for f in friction_rows if not f.get("coverage_ok")]
    lines += [
        f"Dropped (coverage could not be generated): {', '.join(dropped) or 'none'}.",
        "",
    ]
    return "\n".join(lines)


def run(split: str, only: set[str]) -> int:
    corpus, repos = load_corpus()
    work = work_dir()
    selected = [r for r in repos if r.split == split and (not only or r.name in only)]
    metric_rows, friction_rows, threshold_rows, details = [], [], [], {}
    for repo in selected:
        print(f"[{repo.name}] snapshot", file=sys.stderr, flush=True)
        state = snapshot(repo, corpus, work)
        if state is None:
            state = read_json(repo.dir(work) / "snapshot.json") or {}
            print(f"[{repo.name}] dropped: coverage failed", file=sys.stderr)
            friction_rows.append(friction(repo, state, work))
            details[repo.name] = {
                "dropped": "coverage failed",
                "log_tail": scrub(state.get("coverage_log_tail", "")[-600:], work),
            }
            continue
        print(f"[{repo.name}] label", file=sys.stderr, flush=True)
        labels = label(repo, state, corpus, work)
        print(f"[{repo.name}] score", file=sys.stderr, flush=True)
        result = score(repo, corpus, labels, work)
        metric_rows += flatten(repo, result)
        friction_rows.append(friction(repo, state, work))
        threshold_rows += [
            {"repo": repo.name, "scope": scope, **row}
            for scope in SCOPES
            for row in result[scope]["thresholds"]
        ]
        details[repo.name] = result | {
            "snapshot": state["snapshot"],
            "head": state["head"],
        }
    RESULTS.mkdir(exist_ok=True)
    write_csv(RESULTS / f"{split}.csv", metric_rows)
    write_csv(RESULTS / f"{split}-friction.csv", friction_rows)
    write_csv(RESULTS / f"{split}-thresholds.csv", threshold_rows)
    write_json(RESULTS / f"{split}-details.json", details)
    (RESULTS / f"{split}-summary.md").write_text(
        summarize(split, metric_rows, friction_rows)
    )
    print(f"wrote results/{split}*.csv", file=sys.stderr)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("split", choices=["tune", "heldout"])
    parser.add_argument(
        "--repo", action="append", default=[], help="limit to these repos"
    )
    parser.add_argument(
        "--rescan",
        action="store_true",
        help="rerun the poly-crap scans, keeping coverage and clones",
    )
    ns = parser.parse_args()
    if ns.rescan:
        rescan(ns.split, set(ns.repo))
    return run(ns.split, set(ns.repo))


def rescan(split: str, only: set[str]) -> None:
    """Drop cached scans and labels so a poly-crap change is measured, while the
    slow coverage runs are reused."""
    _, repos = load_corpus()
    work = work_dir()
    for repo in repos:
        if repo.split != split or (only and repo.name not in only):
            continue
        state = read_json(repo.dir(work) / "snapshot.json")
        if not state or not state.get("coverage_ok"):
            continue
        tree = repo.dir(work) / "tree"
        started = time.monotonic()
        scan = poly_crap(
            tree, "--no-auto-coverage", "--coverage", str(tree / repo.report)
        )
        state["scan_seconds"] = round(time.monotonic() - started, 2)
        write_json(repo.dir(work) / "scan.json", scan)
        write_json(repo.dir(work) / "snapshot.json", state)
        (repo.dir(work) / "labels.json").unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
