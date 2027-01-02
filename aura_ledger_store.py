"""Single-writer, crash-resistant JSONL storage for AURA research records.

Records are atomically committed as a batch. This is a local durable research
ledger only; multi-process writers, broker actions and signal delivery are not
supported.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import json
import os
from pathlib import Path
import tempfile
from threading import RLock


MAX_LEDGER_BYTES = 10 * 1024 * 1024
MAX_LEDGER_RECORDS = 100_000
from aura_ledger import build_ledger_entry, verify_ledger


_STORE_LOCK = RLock()
_RECORD_FIELDS = {"event_id", "occurred_at", "instrument", "state", "snapshot"}


@dataclass(frozen=True)
class LedgerStoreReport:
    state: str
    entries: tuple[dict, ...]
    issues: tuple[str, ...] = ()
    durable: bool = True


def load_ledger_file(path: str | os.PathLike) -> LedgerStoreReport:
    """Read and fully verify a JSONL ledger; malformed files fail closed."""
    try:
        target = Path(path)
        if not target.exists():
            return LedgerStoreReport("VERIFIED", ())
        with target.open("rb") as handle:
            payload = handle.read(MAX_LEDGER_BYTES + 1)
        if len(payload) > MAX_LEDGER_BYTES:
            return LedgerStoreReport("UNAVAILABLE", (), (f"Ledger exceeds the {MAX_LEDGER_BYTES}-byte safety limit.",))
        raw = payload.decode("utf-8")
    except (OSError, UnicodeError, TypeError, ValueError):
        return LedgerStoreReport("UNAVAILABLE", (), ("Ledger file could not be read.",))
    if not raw:
        return LedgerStoreReport("VERIFIED", ())
    entries = []
    for line_number, line in enumerate(raw.splitlines(), start=1):
        if line_number > MAX_LEDGER_RECORDS:
            return LedgerStoreReport("UNAVAILABLE", tuple(entries), (f"Ledger exceeds the {MAX_LEDGER_RECORDS}-record safety limit.",))
        if not line.strip():
            return LedgerStoreReport("UNAVAILABLE", tuple(entries),
                                     (f"Blank ledger line at {line_number}.",))
        try:
            item = json.loads(line)
        except (json.JSONDecodeError, TypeError, ValueError, RecursionError):
            return LedgerStoreReport("UNAVAILABLE", tuple(entries),
                                     (f"Malformed or excessively nested JSON at line {line_number}.",))
        if not isinstance(item, dict):
            return LedgerStoreReport("UNAVAILABLE", tuple(entries),
                                     (f"Ledger line {line_number} is not an object.",))
        entries.append(item)
    valid, issues = verify_ledger(entries)
    if not valid:
        return LedgerStoreReport("UNAVAILABLE", tuple(entries), issues)
    return LedgerStoreReport("VERIFIED", tuple(entries))


def _fsync_parent_directory(target: Path) -> bool:
    """Persist the rename where directory fsync is supported by the platform."""
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    try:
        directory_fd = os.open(str(target.parent), flags)
    except OSError:
        return False
    try:
        os.fsync(directory_fd)
        return True
    except OSError:
        return False
    finally:
        try:
            os.close(directory_fd)
        except OSError:
            # The atomic replace may already be committed. A descriptor-close
            # failure must downgrade durability, not escape as a failed append.
            return False


def _atomic_commit(target: Path, entries: list[dict],
                   previous_entries: tuple[dict, ...]) -> LedgerStoreReport:
    temp_name = None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=f".{target.name}.",
                                         suffix=".tmp", dir=str(target.parent))
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            for record in entries:
                handle.write(json.dumps(record, sort_keys=True,
                                        ensure_ascii=False, allow_nan=False))
                handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, target)
        temp_name = None
    except (OSError, TypeError, ValueError, OverflowError):
        return LedgerStoreReport("UNAVAILABLE", previous_entries,
                                 ("Atomic ledger write failed; previous file was preserved.",))
    finally:
        if temp_name is not None:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
    # The replacement is already committed atomically. If directory fsync is
    # unsupported, retain VERIFIED integrity but explicitly downgrade durability.
    durable = _fsync_parent_directory(target)
    issues = (() if durable else
              ("Ledger replaced atomically, but parent-directory fsync was unavailable.",))
    return LedgerStoreReport("VERIFIED", tuple(entries), issues, durable)


def _append_ledger_batch(path: str | os.PathLike,
                        records: list[Mapping] | tuple[Mapping, ...]) -> LedgerStoreReport:
    """Validate and atomically append a complete batch, or append nothing."""
    if not isinstance(records, (list, tuple)):
        return LedgerStoreReport("UNAVAILABLE", (), ("Record batch must be a list or tuple.",))
    try:
        target = Path(path)
    except (TypeError, ValueError, OSError):
        return LedgerStoreReport("UNAVAILABLE", (), ("Ledger path is invalid.",))
    with _STORE_LOCK:
        current = load_ledger_file(target)
        if current.state != "VERIFIED":
            return LedgerStoreReport("UNAVAILABLE", current.entries,
                                     ("Existing ledger failed integrity checks; append refused.",
                                      *current.issues))
        if not records:
            return current
        if len(current.entries) + len(records) > MAX_LEDGER_RECORDS:
            return LedgerStoreReport("UNAVAILABLE", current.entries,
                                     (f"Append would exceed the {MAX_LEDGER_RECORDS}-record safety limit.",))
        combined = list(current.entries)
        previous_hash = (combined[-1]["record_hash"] if combined else "0" * 64)
        try:
            encoded_size = sum(
                len(json.dumps(entry, sort_keys=True, ensure_ascii=False, allow_nan=False).encode("utf-8")) + 1
                for entry in combined)
        except (TypeError, ValueError, OverflowError, RecursionError):
            return LedgerStoreReport("UNAVAILABLE", current.entries,
                                     ("Existing ledger size cannot be measured safely.",))
        if encoded_size > MAX_LEDGER_BYTES:
            return LedgerStoreReport("UNAVAILABLE", current.entries,
                                     (f"Existing ledger exceeds the {MAX_LEDGER_BYTES}-byte safety limit.",))
        for offset, record in enumerate(records, start=1):
            if not isinstance(record, Mapping) or set(record) != _RECORD_FIELDS:
                return LedgerStoreReport("UNAVAILABLE", current.entries,
                                         (f"Batch record {offset} has malformed schema.",))
            try:
                entry = build_ledger_entry(
                    sequence=len(combined) + 1, event_id=record["event_id"],
                    occurred_at=record["occurred_at"], instrument=record["instrument"],
                    state=record["state"], snapshot=record["snapshot"],
                    previous_hash=previous_hash)
            except Exception as exc:
                return LedgerStoreReport("UNAVAILABLE", current.entries,
                                         (f"Batch record {offset} rejected: {exc}",))
            try:
                entry_size = len(json.dumps(
                    entry, sort_keys=True, ensure_ascii=False,
                    allow_nan=False).encode("utf-8")) + 1
            except (TypeError, ValueError, OverflowError, RecursionError):
                return LedgerStoreReport("UNAVAILABLE", current.entries,
                                         ("New ledger record size cannot be measured safely.",))
            encoded_size += entry_size
            if encoded_size > MAX_LEDGER_BYTES:
                return LedgerStoreReport("UNAVAILABLE", current.entries,
                                         (f"Append would exceed the {MAX_LEDGER_BYTES}-byte safety limit.",))
            combined.append(entry)
            previous_hash = entry["record_hash"]
        valid, issues = verify_ledger(combined)
        if not valid:
            return LedgerStoreReport("UNAVAILABLE", current.entries, issues)
        return _atomic_commit(target, combined, current.entries)

def append_ledger_batch(path: str | os.PathLike,
                        records: list[Mapping] | tuple[Mapping, ...]) -> LedgerStoreReport:
    """Fail closed if caller-supplied paths or mappings raise unexpectedly."""
    try:
        return _append_ledger_batch(path, records)
    except Exception:
        return LedgerStoreReport(
            "UNAVAILABLE", (),
            ("Ledger batch or path could not be inspected safely; no write was attempted.",))


def append_ledger_file(path: str | os.PathLike, *, event_id: str,
                       occurred_at: str, instrument: str, state: str,
                       snapshot: dict) -> LedgerStoreReport:
    """Atomically append one record after verifying the entire existing chain."""
    return append_ledger_batch(path, [{
        "event_id": event_id, "occurred_at": occurred_at,
        "instrument": instrument, "state": state, "snapshot": snapshot,
    }])


if __name__ == "__main__":
    raise SystemExit("AURA ledger storage is a library module; use its API explicitly.")
