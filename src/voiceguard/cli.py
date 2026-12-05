"""Command-line entry point: `python -m voiceguard <command>`."""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from voiceguard.evaluate import format_table, score
from voiceguard.generator import generate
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="voiceguard")
    sub = parser.add_subparsers(dest="command", required=True)

    g = sub.add_parser("generate", help="generate the synthetic datasets")
    g.add_argument("--out", default="data/generated")
    g.set_defaults(func=cmd_generate)

    s = sub.add_parser("stats", help="summarise a JSONL dataset")
    s.add_argument("path")
    s.set_defaults(func=cmd_stats)

    e = sub.add_parser("eval-rules", help="score the rule engine against labels")
    e.add_argument("path")
    e.set_defaults(func=cmd_eval_rules)

    args = parser.parse_args(argv)
    args.func(args)
    return 0
