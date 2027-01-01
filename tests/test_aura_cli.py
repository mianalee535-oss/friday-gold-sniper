"""Tests for the AURA historical replay CLI."""
import contextlib
import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from aura_cli import main
from aura_ledger_store import load_ledger_file


def csv_archive(n=35):
    rows = ["open_time,close_time,open,high,low,close"]
    start = datetime(2027, 1, 1, tzinfo=timezone.utc)
    for i in range(n):
        opened = start + timedelta(minutes=15 * i)
        closed = opened + timedelta(minutes=15)
        rows.append(f"{opened.isoformat()},{closed.isoformat()},100,100.5,99.5,100")
    return "\n".join(rows) + "\n"


def dukascopy_archive(n=35, volume=False):
    rows = ["timestamp,open,high,low,close" + (",volume" if volume else "")]
    start = datetime(2027, 1, 1, tzinfo=timezone.utc)
    for i in range(n):
        opened = start + timedelta(minutes=15 * i)
        timestamp = int(opened.timestamp() * 1000)
        rows.append(f"{timestamp},100,100.5,99.5,100" + (",12" if volume else ""))
    return "\n".join(rows) + "\n"


class AURACliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.csv_path = Path(self.temp.name) / "archive.csv"
        self.csv_path.write_text(csv_archive(), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def args(self, *extra):
        return [
            "--csv", str(self.csv_path), "--instrument", "XAUUSD",
            "--interval", "M15", "--price-side", "MID",
            "--as-of", "2027-01-01T08:45:00Z",
            "--source-id", "local-archive-2027", *extra,
        ]

    def test_valid_archive_emits_replay_summary(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = main(self.args())
        payload = json.loads(output.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual(payload["state"], "VERIFIED")
        self.assertEqual(payload["observations"], 5)
        self.assertFalse(payload["actionable"])

    def test_optional_observation_details_are_emitted(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = main(self.args("--include-observations"))
        payload = json.loads(output.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual(len(payload["observation_details"]), 5)

    def test_invalid_archive_returns_nonzero_and_unavailable(self):
        self.csv_path.write_text("broken\n", encoding="utf-8")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = main(self.args())
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(output.getvalue())["state"], "UNAVAILABLE")

    def test_output_file_is_written(self):
        output_path = Path(self.temp.name) / "report.json"
        with contextlib.redirect_stdout(io.StringIO()):
            code = main(self.args("--output", str(output_path)))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output_path.read_text())["state"], "VERIFIED")

    def test_missing_csv_file_returns_nonzero(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = main(self.args("--csv", str(Path(self.temp.name) / "missing.csv")))
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(output.getvalue())["state"], "UNAVAILABLE")

    def test_optional_ledger_records_all_replay_observations(self):
        ledger_path = Path(self.temp.name) / "cli-ledger.jsonl"
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = main(self.args("--ledger", str(ledger_path)))
        payload = json.loads(output.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual(payload["ledger_state"], "VERIFIED")
        self.assertEqual(len(load_ledger_file(ledger_path).entries), 5)

    def test_duplicate_ledger_replay_fails_without_partial_append(self):
        ledger_path = Path(self.temp.name) / "cli-ledger.jsonl"
        with contextlib.redirect_stdout(io.StringIO()):
            first_code = main(self.args("--ledger", str(ledger_path)))
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            second_code = main(self.args("--ledger", str(ledger_path)))
        payload = json.loads(output.getvalue())
        self.assertEqual(first_code, 0)
        self.assertEqual(second_code, 2)
        self.assertEqual(payload["ledger_state"], "UNAVAILABLE")
        self.assertEqual(len(load_ledger_file(ledger_path).entries), 5)

    def test_dukascopy_csv_input_mode_replays(self):
        self.csv_path.write_text(dukascopy_archive(), encoding="utf-8")
        output = io.StringIO()
        args = self.args("--input-format", "dukascopy", "--price-side", "BID")
        with contextlib.redirect_stdout(output):
            code = main(args)
        payload = json.loads(output.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual(payload["state"], "VERIFIED")
        self.assertEqual(payload["observations"], 5)

    def test_dukascopy_volume_without_provenance_fails_closed(self):
        self.csv_path.write_text(dukascopy_archive(volume=True), encoding="utf-8")
        output = io.StringIO()
        args = self.args("--input-format", "dukascopy", "--price-side", "BID")
        with contextlib.redirect_stdout(output):
            code = main(args)
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(output.getvalue())["state"], "UNAVAILABLE")

    def test_dukascopy_volume_with_declared_provenance_replays(self):
        self.csv_path.write_text(dukascopy_archive(volume=True), encoding="utf-8")
        output = io.StringIO()
        args = self.args("--input-format", "dukascopy", "--price-side", "BID",
                         "--volume-provenance", "BROKER")
        with contextlib.redirect_stdout(output):
            code = main(args)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output.getvalue())["state"], "VERIFIED")

    def test_configured_gap_limit_is_exposed_by_cli(self):
        rows = ["open_time,close_time,open,high,low,close"]
        start = datetime(2027, 1, 1, tzinfo=timezone.utc)
        for i in range(35):
            opened = start + timedelta(minutes=15 * i)
            if i >= 20:
                opened += timedelta(hours=2)
            closed = opened + timedelta(minutes=15)
            rows.append(f"{opened.isoformat()},{closed.isoformat()},100,100.5,99.5,100")
        self.csv_path.write_text("\n".join(rows) + "\n", encoding="utf-8")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = main(self.args("--max-gap-seconds", "900",
                               "--as-of", "2027-01-01T10:45:00Z"))
        payload = json.loads(output.getvalue())
        self.assertEqual(code, 2)
        self.assertEqual(payload["state"], "UNAVAILABLE")
        self.assertTrue(any("gap exceeds configured" in issue for issue in payload["reasons"]))

    def test_insufficient_history_returns_nonzero(self):
        self.csv_path.write_text(csv_archive(30), encoding="utf-8")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = main(self.args())
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(output.getvalue())["state"], "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
