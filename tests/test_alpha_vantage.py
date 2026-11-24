import copy
import unittest

from scripts.extract_alpha_vantage import (
    ExtractionError,
    validate_payload,
)


class TestAlphaVantageValidation(unittest.TestCase):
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

    def test_valid_data_passes(self):
        observations = validate_payload(self.payload)
        self.assertEqual(len(observations), 1)
        self.assertIn("2026-01-05", observations)

    def test_missing_fields_fail(self):
        fields = list(self.payload["Time Series (Daily)"]["2026-01-05"])

        for field in fields:
            with self.subTest(field=field):
                payload = copy.deepcopy(self.payload)
                del payload["Time Series (Daily)"]["2026-01-05"][field]

                with self.assertRaises(ExtractionError):
                    validate_payload(payload)

    def test_invalid_dates_fail(self):
        for invalid_date in ("not-a-date", "2026-02-30", "20260105"):
            with self.subTest(date=invalid_date):
                row = self.payload["Time Series (Daily)"]["2026-01-05"]
                payload = {"Time Series (Daily)": {invalid_date: row}}

                with self.assertRaises(ExtractionError):
                    validate_payload(payload)

    def test_invalid_prices_fail(self):
        for value in ("-1", "0", "NaN", "Infinity", "abc"):
            with self.subTest(price=value):
                payload = copy.deepcopy(self.payload)
                payload["Time Series (Daily)"]["2026-01-05"]["1. open"] = value

                with self.assertRaises(ExtractionError):
                    validate_payload(payload)

    def test_invalid_volume_fails(self):
        for value in ("-1", "1.5", "abc", ""):
            with self.subTest(volume=value):
                payload = copy.deepcopy(self.payload)
                payload["Time Series (Daily)"]["2026-01-05"]["5. volume"] = value

                with self.assertRaises(ExtractionError):
                    validate_payload(payload)

    def test_inconsistent_prices_fail(self):
        for field, value in (
            ("2. high", "99"),
            ("3. low", "106"),
        ):
            with self.subTest(field=field):
                payload = copy.deepcopy(self.payload)
                payload["Time Series (Daily)"]["2026-01-05"][field] = value

                with self.assertRaises(ExtractionError):
                    validate_payload(payload)

    def test_empty_or_missing_observations_fail(self):
        for payload in ({}, {"Time Series (Daily)": {}}):
            with self.subTest(payload=payload):
                with self.assertRaises(ExtractionError):
                    validate_payload(payload)

    def test_api_error_fails(self):
        with self.assertRaisesRegex(ExtractionError, "Error Message"):
            validate_payload({"Error Message": "Invalid API call."})

    def test_rate_limit_fails(self):
        with self.assertRaisesRegex(ExtractionError, "rate limit"):
            validate_payload({"Note": "API rate limit reached."})


if __name__ == "__main__":
    unittest.main()