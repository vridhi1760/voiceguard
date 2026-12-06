"""Command-line entry point: `python -m voiceguard <command>`."""

from __future__ import annotations

import argparse
import json
import time
import warnings
from collections import Counter
from pathlib import Path

from voiceguard.classifier import CLASSIFIER_POLICIES, TurnClassifier
from voiceguard.evaluate import format_table, score
from voiceguard.pipeline import Auditor, StreamStats, audit_stream
from voiceguard.policy import PolicyId
from voiceguard.generator import generate
from voiceguard.gold import parse_gold
from voiceguard.io import read_calls, write_calls
from voiceguard.rules import RULE_POLICIES, run_rules

# Fixed dataset recipe: identical output on every machine.
DATASETS = {
    "train": (3000, 101),
    "val": (1000, 202),
    "test": (400, 303),
    "samples": (500, 404),
}


def cmd_generate(args: argparse.Namespace) -> None:
    out = Path(args.out)
    for name, (n, seed) in DATASETS.items():
        split = "train" if name == "samples" else name
        count = write_calls(out / f"{name}.jsonl", generate(n, seed, split))
        print(f"  {name:<8} {count:>5} calls -> {out / f'{name}.jsonl'}")


def cmd_stats(args: argparse.Namespace) -> None:
    calls = list(read_calls(args.path))
    kinds = Counter(c.kind for c in calls)
    langs = Counter(c.language for c in calls)
    policies = Counter(label.policy.value for c in calls for label in c.labels)
    print(f"{args.path}: {len(calls)} calls")
    print("  kind     ", dict(sorted(kinds.items())))
    print("  language ", dict(sorted(langs.items())))
    print("  policies ", dict(sorted(policies.items())))


def cmd_eval_rules(args: argparse.Namespace) -> None:
    calls = list(read_calls(args.path))
    scores = score(((c, run_rules(c)) for c in calls), sorted(RULE_POLICIES, key=lambda p: p.value))
    print(format_table(scores, f"Rule engine on {args.path} ({len(calls)} calls)"))
    for p, s in scores.items():
        if s.fn_examples or s.fp_examples:
            print(f"  {p.value} missed={s.fn_examples} false_alarms={s.fp_examples}")


def _train(data: Path) -> TurnClassifier:
    warnings.filterwarnings("ignore")  # scipy/sklearn version chatter, not actionable
    t0 = time.perf_counter()
    clf = TurnClassifier().fit(list(read_calls(data / "train.jsonl")))
    val_f1 = clf.tune_thresholds(list(read_calls(data / "val.jsonl")))
    print(f"  classifier trained in {time.perf_counter() - t0:.1f}s | flag >= {clf.FLAG}, review >= {clf.REVIEW}")
    print("  validation F1 at flag threshold: " + ", ".join(f"{p.value} {f:.3f}" for p, f in val_f1.items()))
    return clf


def _metrics_dict(scores) -> dict:
    return {p.value: {"tp": s.tp, "fp": s.fp, "fn": s.fn, "precision": round(s.precision, 4),
                      "recall": round(s.recall, 4), "f1": round(s.f1, 4)} for p, s in scores.items()}


def cmd_run(args: argparse.Namespace) -> None:
    data, out = Path(args.data), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    print("[1/4] generating synthetic datasets")
    cmd_generate(argparse.Namespace(out=str(data)))

    print("[2/4] training")
    auditor = Auditor(_train(data))

    print("[3/4] evaluating on held-out test split (wording never seen in training)")
    test = list(read_calls(data / "test.jsonl"))
    verdicts = {c.call_id: auditor.audit(c) for c in test}
    all_policies = sorted(PolicyId, key=lambda p: p.value)
    strict = score(((c, [f for f in verdicts[c.call_id].findings
                         if f.detector == "rules" or f.confidence >= auditor.classifier.thresholds[f.policy].flag])
                    for c in test), all_policies)
    with_review = score(((c, verdicts[c.call_id].findings) for c in test), all_policies)
    print(format_table(strict, "  automatic verdicts only"))
    print(format_table(with_review, "  automatic + review band (what a human/LLM reviewer would see)"))

    prevalence = 0.02
    print(f"  precision at a realistic {prevalence:.0%} violation rate (worst case, 95% bound on false-positive rate):")
    n_calls = len(test)
    realistic = {}
    for p, s in strict.items():
        negatives = n_calls - (s.tp + s.fn)
        fpr_upper = (s.fp + 3) / negatives if negatives else 1.0  # rule of three (+ observed FPs)
        tpr = s.recall
        worst_precision = tpr * prevalence / (tpr * prevalence + fpr_upper * (1 - prevalence)) if tpr else 0.0
        realistic[p.value] = {"fpr_upper_95": round(fpr_upper, 4), "worst_case_precision": round(worst_precision, 3)}
        print(f"    {p.value}: FPR <= {fpr_upper:.3f}  ->  precision >= {worst_precision:.2f}")

    print(f"[4/4] streaming audit of {args.samples}")
    stats = StreamStats()
    with open(args.samples, encoding="utf-8") as f, open(out / "verdicts.jsonl", "w", encoding="utf-8") as w:
        statuses = Counter()
        for v in audit_stream(auditor, f, stats):
            statuses[v.status] += 1
            w.write(v.model_dump_json() + "\n")
    print(f"  verdicts: {dict(sorted(statuses.items()))} -> {out / 'verdicts.jsonl'}")
    print(f"  throughput {stats.throughput:,.0f} calls/s on one CPU core | latency ms "
          f"p50 {stats.percentile(0.50):.2f}  p95 {stats.percentile(0.95):.2f}  p99 {stats.percentile(0.99):.2f}")
    print(f"  100,000 calls/day needs {100_000 / 86_400:.2f} calls/s on average; "
          f"headroom at 1 core = {stats.throughput / (100_000 / 86_400):,.0f}x")

    metrics = {"test_strict": _metrics_dict(strict), "test_with_review": _metrics_dict(with_review),
               "realistic_prevalence_2pct": realistic,
               "thresholds": {p.value: vars(th) for p, th in auditor.classifier.thresholds.items()},
               "stream": {"calls": stats.calls, "calls_per_s": round(stats.throughput, 1),
                          "p50_ms": round(stats.percentile(0.5), 3), "p95_ms": round(stats.percentile(0.95), 3),
                          "p99_ms": round(stats.percentile(0.99), 3)},
               "verdict_counts": dict(statuses)}
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2))
    print(f"  metrics -> {out / 'metrics.json'}")


def cmd_eval_gold(args: argparse.Namespace) -> None:
    calls = parse_gold(args.path)
    print(f"[gold] {len(calls)} hand-written calls from {args.path}")
    auditor = Auditor(_train(Path(args.data)))
    verdicts = [auditor.audit(c) for c in calls]
    all_policies = sorted(PolicyId, key=lambda p: p.value)
    print(format_table(score(((c, v.findings) for c, v in zip(calls, verdicts)), all_policies),
                       "  automatic + review band"))
    print("  per call:")
    for c, v in zip(calls, verdicts):
        truth = ",".join(sorted(l.policy.value for l in c.labels)) or "none"
        found = ",".join(sorted({f.policy.value for f in v.findings})) or "none"
        mark = "OK " if (truth == "none") == (v.status == "pass") and set(truth.split(",")) <= set(found.split(",")) | {"none"} else "XX "
        print(f"   {mark}{c.call_id:<6} truth={truth:<10} status={v.status:<13} found={found}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="voiceguard")
    sub = parser.add_subparsers(dest="command", required=True)

    g = sub.add_parser("generate", help="generate the synthetic datasets")
    g.add_argument("--out", default="data/generated")
    g.set_defaults(func=cmd_generate)

    s = sub.add_parser("stats", help="summarise a JSONL dataset")
    s.add_argument("path")
    s.set_defaults(func=cmd_stats)

    r = sub.add_parser("run", help="end-to-end: generate, train, evaluate, stream-audit samples")
    r.add_argument("--data", default="data/generated")
    r.add_argument("--samples", default="data/generated/samples.jsonl")
    r.add_argument("--out", default="out")
    r.set_defaults(func=cmd_run)

    gd = sub.add_parser("eval-gold", help="score the full system on the hand-written gold set")
    gd.add_argument("--path", default="data/gold/gold.txt")
    gd.add_argument("--data", default="data/generated")
    gd.set_defaults(func=cmd_eval_gold)

    e = sub.add_parser("eval-rules", help="score the rule engine against labels")
    e.add_argument("path")
    e.set_defaults(func=cmd_eval_rules)

    args = parser.parse_args(argv)
    args.func(args)
    return 0
