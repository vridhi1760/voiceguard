"""JSONL read/write for calls."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from pathlib import Path

from voiceguard.schema import Call


def write_calls(path: str | Path, calls: Iterable[Call]) -> int:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with path.open("w", encoding="utf-8") as f:
        for call in calls:
            f.write(call.model_dump_json() + "\n")
            n += 1
    return n


def read_calls(path: str | Path) -> Iterator[Call]:
    with Path(path).open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield Call.model_validate_json(line)
