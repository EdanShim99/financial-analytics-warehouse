import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests

from scripts import extract_alpha_vantage as extractor


class TestAlphaVantageExtraction(unittest.TestCase):
    def setUp(self):
        self.payload = {
            "Time Series (Daily)": {
                "2026-01-05": {
                    "1. open": "100.00",
                    "2. high": "110.00",
                    "3. low": "95.00",
                    "4. close": "105.00",
                    "5. volume": "1000",
                }
            }
        }

        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.directory = Path(temporary_directory.name)

        directory_patch = patch.object(
            extractor, "RAW_DIRECTORY", self.directory
        )
        directory_patch.start()
        self.addCleanup(directory_patch.stop)

        request_patch = patch.object(extractor.requests, "get")
        self.get = request_patch.start()
        self.addCleanup(request_patch.stop)

        sleep_patch = patch.object(extractor.time, "sleep")
        self.sleep = sleep_patch.start()
        self.addCleanup(sleep_patch.stop)

    def response(self, status=200, payload=None):
        response = Mock()
        response.status_code = status
        response.json.return_value = (
            self.payload if payload is None else payload
        )
        return response

    def saved_files(self):
        return sorted(self.directory.rglob("*.json"))

    def test_success_saves_and_validates(self):
        self.get.return_value = self.response()

        observations = extractor.extract("fake-key", "AAPL")

        self.assertEqual(len(observations), 1)
        self.assertEqual(self.get.call_count, 1)
        self.sleep.assert_not_called()

        files = self.saved_files()
        self.assertEqual(len(files), 1)

        document = json.loads(files[0].read_text())
        self.assertEqual(document["payload"], self.payload)
        self.assertEqual(document["symbol"], "AAPL")
        self.assertEqual(document["attempt"], 1)
        self.assertNotIn("fake-key", files[0].read_text())

    def test_network_failure_retries_then_succeeds(self):
        for error in (requests.Timeout, requests.ConnectionError):
            with self.subTest(error=error.__name__):
                self.get.reset_mock()
                self.sleep.reset_mock()
                self.get.side_effect = [error(), self.response()]

                observations = extractor.extract("fake-key", "AAPL")

                self.assertEqual(len(observations), 1)
                self.assertEqual(self.get.call_count, 2)
                self.sleep.assert_called_once_with(5)

    def test_server_failure_is_saved_and_retried(self):
        self.get.side_effect = [
            self.response(503, {"error": "Unavailable"}),
            self.response(),
        ]

        extractor.extract("fake-key", "AAPL")

        self.assertEqual(self.get.call_count, 2)
        self.assertEqual(len(self.saved_files()), 2)
        self.sleep.assert_called_once_with(5)

    def test_network_retries_stop_after_three_attempts(self):
        self.get.side_effect = requests.Timeout()

        with self.assertRaisesRegex(
            extractor.ExtractionError, "all 3 attempts failed"
        ):
            extractor.extract("fake-key", "AAPL")

        self.assertEqual(self.get.call_count, 3)
        self.assertEqual(
            [call.args[0] for call in self.sleep.call_args_list],
            [5, 10],
        )
        self.assertEqual(len(self.saved_files()), 0)

    def test_server_retries_stop_after_three_attempts(self):
        self.get.return_value = self.response(
            503, {"error": "Unavailable"}
        )

        with self.assertRaisesRegex(
            extractor.ExtractionError, "all 3 attempts failed"
        ):
            extractor.extract("fake-key", "AAPL")

        self.assertEqual(self.get.call_count, 3)
        self.assertEqual(len(self.saved_files()), 3)
        self.assertEqual(self.sleep.call_count, 2)

    def test_http_rate_limit_stops_immediately(self):
        self.get.return_value = self.response(
            429, {"error": "Rate limited"}
        )

        with self.assertRaisesRegex(extractor.ExtractionError, "429"):
            extractor.extract("fake-key", "AAPL")

        self.assertEqual(self.get.call_count, 1)
        self.assertEqual(len(self.saved_files()), 1)
        self.sleep.assert_not_called()

    def test_api_rate_limit_stops_immediately(self):
        self.get.return_value = self.response(
            200, {"Note": "API rate limit reached."}
        )

        with self.assertRaisesRegex(
            extractor.ExtractionError, "rate limit"
        ):
            extractor.extract("fake-key", "AAPL")

        self.assertEqual(self.get.call_count, 1)
        self.assertEqual(len(self.saved_files()), 1)
        self.sleep.assert_not_called()

    def test_invalid_data_is_saved_before_rejection(self):
        invalid_payload = {"Time Series (Daily)": {}}
        self.get.return_value = self.response(200, invalid_payload)

        with self.assertRaises(extractor.ExtractionError):
            extractor.extract("fake-key", "AAPL")

        files = self.saved_files()
        self.assertEqual(len(files), 1)

        document = json.loads(files[0].read_text())
        self.assertEqual(document["payload"], invalid_payload)
        self.assertEqual(self.get.call_count, 1)
        self.sleep.assert_not_called()


if __name__ == "__main__":
    unittest.main()