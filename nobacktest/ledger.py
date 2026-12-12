"""Append only, hash chained ledger. Each line commits to the line before it."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

GENESIS = "0" * 64


def _digest(record: dict) -> str:
    body = {k: v for k, v in record.items() if k != "hash"}
    blob = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(blob).hexdigest()


def last_hash(path: Path) -> str:
    if not path.exists() or path.stat().st_size == 0:
        return GENESIS
    with path.open("rb") as fh:
        lines = fh.read().splitlines()
    return json.loads(lines[-1])["hash"]


def append(path: Path, record: dict) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    record = dict(record)
    record["prev"] = last_hash(path)
    record["hash"] = _digest(record)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n")
    return record


def read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def verify(path: Path) -> tuple[bool, str]:
    prev = GENESIS
    rows = read(path)
    for i, row in enumerate(rows, start=1):
        if row.get("prev") != prev:
            return False, f"line {i}: broken link to the previous record"
        if row.get("hash") != _digest(row):
            return False, f"line {i}: record was edited after it was written"
        prev = row["hash"]
    return True, f"{len(rows)} records, chain intact"
