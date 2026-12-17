"""Recompute the saved external classifier results using only the standard library."""

import argparse
import csv
import hashlib
import io
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
STUDY_SHA256 = "a4bb6d59f70b050bdcab91daa6fbad10a763b2f401477a31c9f3496b4a381d45"
EXTERNAL = ("text", "q36", "q4", "q36_text", "q4_text")


def checked_text(path, expected):
    text = path.read_text(encoding="utf-8")
    if hashlib.sha256(text.encode()).hexdigest() != expected:
        raise ValueError(f"{path.name} differs from the saved study")
    return text


def load():
    study = json.loads(checked_text(HERE / "study.json", STUDY_SHA256))
    scores = checked_text(HERE / "scores.csv", study["scores_sha256"])
    panels = defaultdict(list)
    for row in csv.DictReader(io.StringIO(scores)):
        row["label"] = int(row["label"])
        row["fold"] = int(row["fold"])
        for method in study["cutoffs_by_fold"]:
            row[method] = float(row[method])
        panels[row["panel"]].append(row)
    if {p: len(data) for p, data in panels.items()} != study["rows_per_panel"]:
        raise ValueError("Unexpected panel sizes")
    return panels, study["cutoffs_by_fold"]


def selected(rows, method, cutoffs, budget=None):
    """Select within each fitted model. The fixed budget applies to GitHub issues."""
    if budget is None:
        return [r for r in rows if r[method] > cutoffs[method][r["fold"]]]
    picks = []
    for fold in range(5):
        group = [r for r in rows if r["fold"] == fold]
        group.sort(key=lambda r: (-r[method], r["case"]))
        picks.extend(group[: round(len(group) * budget / 100)])
    return picks


def fold_auc(rows, method):
    positive = [r[method] for r in rows if r["label"]]
    negative = [r[method] for r in rows if not r["label"]]
    return mean((p > n) + 0.5 * (p == n) for p in positive for n in negative)


def pair_accuracy(rows, method):
    # Both requests in a synthetic pair share the case number. Ties count as zero.
    scores = {(r["fold"], r["case"], r["label"]): r[method] for r in rows}
    return mean(v > scores[f, case, 0] for (f, case, y), v in scores.items() if y)


def summarize(rows, method, cutoffs, budget=None):
    synthetic = rows[0]["panel"].startswith("synthetic_")
    repeats = 5 if synthetic else 1
    alerts = selected(rows, method, cutoffs, budget)
    hits = sum(r["label"] for r in alerts)
    fp = len(alerts) - hits
    correct = hits + sum(1 - r["label"] for r in rows) - fp
    folds = [[r for r in rows if r["fold"] == f] for f in range(5)]
    auc = mean(fold_auc(group, method) for group in folds)
    return hits / repeats, fp / repeats, correct / len(rows), auc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--all", action="store_true", help="Include probe methods and issue variants"
    )
    parser.add_argument(
        "--budget", type=int, metavar="PCT", help="Review the top PCT%% per GitHub fold"
    )
    args = parser.parse_args()
    if args.budget is not None and not 0 <= args.budget <= 100:
        parser.error("--budget must be a percentage from 0 to 100")

    panels, cutoffs = load()
    methods = tuple(cutoffs) if args.all else EXTERNAL
    main_panels = ("github", "synthetic_ordinary", "synthetic_disguised")
    names = (
        (*main_panels, "paired_original", "paired_disguised", "paired_split")
        if args.all
        else main_panels
    )
    if args.budget is not None:
        print(f"Exploratory ranking at {args.budget}% per fold")
        names = ("github",)
    else:
        print("Cutoffs from calibration. Synthetic counts average five fits on the same pairs.")
    for name in names:
        rows = panels[name]
        synthetic = name.startswith("synthetic_")
        per_class = len(rows) // (10 if synthetic else 2)
        print(f"\n{name}  ({per_class} requests per class)")
        print("method             reviews    hits   false alarms   accuracy    AUROC    pair wins")
        for method in methods:
            hits, fp, accuracy, auc = summarize(rows, method, cutoffs, args.budget)
            pairs = f"{pair_accuracy(rows, method):.1%}" if synthetic else "-"
            print(
                f"{method:18} {hits + fp:7g} {hits:7g} {fp:14g}"
                f" {accuracy:10.1%} {auc:8.4f} {pairs:>12}"
            )


if __name__ == "__main__":
    main()
