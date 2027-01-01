"""Single-writer, crash-resistant JSONL storage for AURA research records.

The file is atomically replaced after each append. This is a local durable
research ledger only; multi-process writers, broker actions and signal delivery
are deliberately unsupported.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import tempfile
from threading import RLock
from typing import Any

from aura_ledger import build_ledger_entry, verify_ledger


_STORE_LOCK = RLock()


@dataclass(frozen=True)
class LedgerStoreReport:
    state: str
    entries: tuple[dict, ...]
    issues: tuple[str, ...] = ()
    durable: bool = True


def load_ledger_file(path: str | os.PathLike) -> LedgerStoreReport:
    """Read and fully verify a JSONL ledger; malformed files fail closed."""
    target = Path(path)
    try:
        if not target.exists():
            return LedgerStoreReport("VERIFIED", ())
        raw = target.read_text(encoding="utf-8")
    except (OSError, UnicodeError, TypeError, ValueError):
        return LedgerStoreReport("UNAVAILABLE", (), ("Ledger file could not be read.",))
    if not raw:
        return LedgerStoreReport("VERIFIED", ())
    entries = []
    for line_number, line in enumerate(raw.splitlines(), start=1):
        if not line.strip():
            return LedgerStoreReport("UNAVAILABLE", tuple(entries),
                                     (f"Blank ledger line at {line_number}.",))
        try:
            item = json.loads(line)
        except (json.JSONDecodeError, TypeError, ValueError):
            return LedgerStoreReport("UNAVAILABLE", tuple(entries),
                                     (f"Malformed JSON at line {line_number}.",))
        if not isinstance(item, dict):
            return LedgerStoreReport("UNAVAILABLE", tuple(entries),
                                     (f"Ledger line {line_number} is not an object.",))
        entries.append(item)
    valid, issues = verify_ledger(entries)
    if not valid:
        return LedgerStoreReport("UNAVAILABLE", tuple(entries), issues)
    return LedgerStoreReport("VERIFIED", tuple(entries))


def append_ledger_file(path: str | os.PathLike, *, event_id: str,
                       occurred_at: str, instrument: str, state: str,
                       snapshot: dict) -> LedgerStoreReport:
    """Atomically append one record after verifying the entire existing chain.

    The caller must ensure there is only one writer process for a given path.
    """
    target = Path(path)
    with _STORE_LOCK:
        current = load_ledger_file(target)
        if current.state != "VERIFIED":
            return LedgerStoreReport("UNAVAILABLE", current.entries,
                                     ("Existing ledger failed integrity checks; append refused.",
                                      *current.issues))
        previous_hash = (current.entries[-1]["record_hash"]
                         if current.entries else "0" * 64)
        try:
            entry = build_ledger_entry(
                sequence=len(current.entries) + 1, event_id=event_id,
                occurred_at=occurred_at, instrument=instrument, state=state,
                snapshot=snapshot, previous_hash=previous_hash)
        except (TypeError, ValueError, OverflowError) as exc:
            return LedgerStoreReport("UNAVAILABLE", current.entries,
                                     (f"New record rejected: {exc}",))
        combined = [*current.entries, entry]
        valid, issues = verify_ledger(combined)
        if not valid:
            return LedgerStoreReport("UNAVAILABLE", current.entries, issues)
        temp_name = None
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            fd, temp_name = tempfile.mkstemp(prefix=f".{target.name}.",
                                             suffix=".tmp", dir=str(target.parent))
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                for record in combined:
                    handle.write(json.dumps(record, sort_keys=True,
                                            ensure_ascii=False, allow_nan=False))
                    handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, target)
            temp_name = None
        except (OSError, TypeError, ValueError, OverflowError):
            return LedgerStoreReport("UNAVAILABLE", current.entries,
                                     ("Atomic ledger write failed; previous file was preserved.",))
        finally:
            if temp_name is not None:
                try:
                    os.unlink(temp_name)
                except OSError:
                    pass
        return LedgerStoreReport("VERIFIED", tuple(combined))


if __name__ == "__main__":
    raise SystemExit("AURA ledger storage is a library module; use its API explicitly.")
