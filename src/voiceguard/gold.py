"""Parser for the hand-written gold set (data/gold/*.txt).

Format: blocks separated by a header line; A: = agent, C: = customer.
Turn numbers in labels count every line (A and C) from 0.

    ### id: g01 | time: 2026-11-10 11:00 | lang: en | labels: P5@4, P2@0
    A: Hello, this is Priya from Suvidha Capital.
    C: yes
    ...

`labels: none` marks a compliant call. `P1` takes no turn number.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from voiceguard.policy import IST, PolicyId
from voiceguard.schema import Call, Label, Turn


def _parse_header(line: str) -> dict[str, str]:
    fields = {}
    for part in line.lstrip("#").split("|"):
        key, _, value = part.partition(":")
        fields[key.strip().lower()] = value.strip()
    return fields


def _parse_labels(spec: str) -> list[Label]:
    if not spec or spec.lower() == "none":
        return []
    labels = []
    for item in spec.split(","):
        item = item.strip()
        policy, _, turn = item.partition("@")
        labels.append(Label(policy=PolicyId(policy.strip().upper()), turn=int(turn) if turn else None))
    return labels


def parse_gold(path: str | Path) -> list[Call]:
    calls, header, turns = [], None, []

    def flush():
        if header is None:
            return
        start = datetime.strptime(header.get("time", "2026-11-10 11:00"), "%Y-%m-%d %H:%M").replace(tzinfo=IST)
        labels = _parse_labels(header.get("labels", "none"))
        calls.append(Call(call_id=header["id"], start_time=start, language=header.get("lang", "en"),
                          scenario="gold", persona="gold", kind="violation" if labels else "clean",
                          turns=turns, labels=labels))

    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("//"):
            continue
        if line.startswith("###"):
            flush()
            header, turns = _parse_header(line), []
        elif line[:2].upper() in ("A:", "C:"):
            speaker = "agent" if line[0].upper() == "A" else "customer"
            turns.append(Turn(idx=len(turns), speaker=speaker, text=line[2:].strip()))
        else:
            raise ValueError(f"{path}: cannot parse line: {raw!r}")
    flush()
    return calls
