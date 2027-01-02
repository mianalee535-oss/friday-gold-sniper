import json
import tempfile
import unittest
from pathlib import Path

from friday2_liquidity_cli import load_archive, main


def archive(count=40):
    from datetime import datetime, timedelta, timezone
    start = datetime(2026, 10, 1, tzinfo=timezone.utc)
    rows = []
    for i in range(count):
        center = 2000 + (i % 7 - 3) * 1.4
        rows.append({
            "time": (start + timedelta(minutes=5 * i)).isoformat(),
            "open": center - 0.2, "high": center + 1.0,
            "low": center - 1.0, "close": center + (0.2 if i % 2 else -0.1),
        })
    return {"M5": rows}


class LiquidityCliTests(unittest.TestCase):
    def test_load_archive_converts_canonical_candles(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.json"
            path.write_text(json.dumps(archive()), encoding="utf-8")
            loaded = load_archive(str(path))
            self.assertEqual(len(loaded["M5"]), 40)

    def test_load_archive_rejects_extra_fields(self):
        payload = archive()
        payload["M5"][0]["volume"] = 4
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_archive(str(path))

    def test_load_archive_rejects_boolean_and_huge_prices(self):
        for value in (True, 10 ** 1000):
            payload = archive()
            payload["M5"][0]["open"] = value
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "input.json"
                path.write_text(json.dumps(payload), encoding="utf-8")
                with self.subTest(value_type=type(value).__name__):
                    with self.assertRaises(ValueError):
                        load_archive(str(path))

    def test_cli_writes_research_only_output_atomically(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "input.json"
            destination = Path(directory) / "output.json"
            source.write_text(json.dumps(archive()), encoding="utf-8")
            code = main(["--input", str(source), "--output", str(destination)])
            self.assertEqual(code, 0)
            result = json.loads(destination.read_text(encoding="utf-8"))
            self.assertEqual(result["status"], "READY")
            self.assertTrue(result["research_only"])
            self.assertFalse(result["actionable"])

    def test_cli_fails_closed_on_invalid_archive(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "input.json"
            destination = Path(directory) / "output.json"
            source.write_text("[]", encoding="utf-8")
            self.assertEqual(main(["--input", str(source), "--output", str(destination)]), 2)
            self.assertFalse(destination.exists())


if __name__ == "__main__":
    unittest.main()
