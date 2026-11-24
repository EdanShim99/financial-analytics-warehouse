import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import transform_alpha_vantage as transformer
from scripts.extract_alpha_vantage import ExtractionError


class TestAlphaVantageTransformation(unittest.TestCase):
    def setUp(self):
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)

        self.directory = Path(temporary_directory.name)
        self.source = self.directory / "AAPL_test.json"
        self.output_directory = self.directory / "processed"

        # Redirect the transformer's output to a temporary directory.
        path_patch = patch.object(
            transformer, "Path", return_value=self.output_directory
        )
        path_patch.start()
        self.addCleanup(path_patch.stop)

        observation = {
            "1. open": "100.00",
            "2. high": "110.00",
            "3. low": "95.00",
            "4. close": "105.00",
            "5. volume": "1000",
        }

        self.document = {
            "symbol": "AAPL",
            "retrieved_at": "2026-01-07T12:00:00+00:00",
            "run_id": "test-run",
            "payload": {
                "Time Series (Daily)": {
                    # Intentionally reverse chronological order.
                    "2026-01-06": dict(observation),
                    "2026-01-05": dict(observation),
                }
            },
        }
        self.write_source()

    def write_source(self):
        self.source.write_text(
            json.dumps(self.document), encoding="utf-8"
        )

    def read_output(self):
        destination = transformer.transform(self.source)
        with destination.open(encoding="utf-8", newline="") as file:
            reader = csv.DictReader(file)
            return reader.fieldnames, list(reader)

    def test_columns_and_row_count(self):
        columns, rows = self.read_output()

        self.assertEqual(columns, transformer.COLUMNS)
        self.assertEqual(len(rows), 2)

    def test_dates_are_sorted(self):
        _, rows = self.read_output()

        self.assertEqual(
            [row["trading_date"] for row in rows],
            ["2026-01-05", "2026-01-06"],
        )

    def test_metadata_and_values_are_preserved(self):
        _, rows = self.read_output()

        for row in rows:
            self.assertEqual(row["symbol"], "AAPL")
            self.assertEqual(
                row["retrieved_at"], self.document["retrieved_at"]
            )
            self.assertEqual(row["run_id"], "test-run")
            self.assertEqual(row["open"], "100.00")
            self.assertEqual(row["high"], "110.00")
            self.assertEqual(row["low"], "95.00")
            self.assertEqual(row["close"], "105.00")
            self.assertEqual(row["volume"], "1000")

    def test_rerun_produces_identical_contents(self):
        destination = transformer.transform(self.source)
        original_contents = destination.read_bytes()

        second_destination = transformer.transform(self.source)

        self.assertEqual(destination, second_destination)
        self.assertEqual(
            original_contents, second_destination.read_bytes()
        )
        self.assertEqual(
            len(list(self.output_directory.glob("*.csv"))), 1
        )

    def test_invalid_data_is_rejected_before_writing(self):
        self.document["payload"]["Time Series (Daily)"][
            "2026-01-05"
        ]["1. open"] = "-1"
        self.write_source()

        with self.assertRaises(ExtractionError):
            transformer.transform(self.source)

        self.assertFalse(self.output_directory.exists())

    def test_missing_metadata_is_rejected_before_writing(self):
        del self.document["run_id"]
        self.write_source()

        with self.assertRaisesRegex(ValueError, "run_id"):
            transformer.transform(self.source)

        self.assertFalse(self.output_directory.exists())


if __name__ == "__main__":
    unittest.main()