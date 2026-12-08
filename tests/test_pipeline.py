import unittest
from pathlib import Path
from unittest.mock import call, patch

from scripts.run_pipeline import PipelineError, run_pipeline


class TestPipeline(unittest.TestCase):
    def setUp(self):
        self.raw_path = Path(
            "data/raw/alpha_vantage/symbol=AAPL/dt=2026-01-05/AAPL_test-run_1.json"
        )
        self.processed_path = Path(
            "data/processed/alpha_vantage/AAPL_test-run_1.csv"
        )
        self.bucket = "financial-analytics-edan-4"

        extract_patch = patch("scripts.run_pipeline.extract")
        transform_patch = patch("scripts.run_pipeline.transform")
        upload_patch = patch("scripts.run_pipeline.upload_file")

        self.mock_extract = extract_patch.start()
        self.addCleanup(extract_patch.stop)

        self.mock_transform = transform_patch.start()
        self.addCleanup(transform_patch.stop)

        self.mock_upload = upload_patch.start()
        self.addCleanup(upload_patch.stop)

        self.mock_extract.return_value = self.raw_path
        self.mock_transform.return_value = self.processed_path

        partition_prefix = "symbol=AAPL/dt=2026-01-05"
        self.raw_uri = (
            f"s3://{self.bucket}/raw/alpha_vantage/"
            f"{partition_prefix}/{self.raw_path.name}"
        )
        self.processed_uri = (
            f"s3://{self.bucket}/processed/alpha_vantage/"
            f"{partition_prefix}/{self.processed_path.name}"
        )
        self.mock_upload.side_effect = [
            self.raw_uri,
            self.processed_uri,
        ]

    def test_successful_pipeline(self):
        result = run_pipeline("test-key", symbol=" aapl ")

        self.mock_extract.assert_called_once_with(
            "test-key",
            "AAPL",
            return_raw_path=True,
        )
        self.mock_transform.assert_called_once_with(self.raw_path)

        partition_prefix = "symbol=AAPL/dt=2026-01-05"
        self.assertEqual(
            self.mock_upload.call_args_list,
            [
                call(
                    source=self.raw_path,
                    bucket=self.bucket,
                    key=(
                        "raw/alpha_vantage/"
                        f"{partition_prefix}/{self.raw_path.name}"
                    ),
                    profile="financial-analytics",
                ),
                call(
                    source=self.processed_path,
                    bucket=self.bucket,
                    key=(
                        "processed/alpha_vantage/"
                        f"{partition_prefix}/{self.processed_path.name}"
                    ),
                    profile="financial-analytics",
                ),
            ],
        )

        self.assertEqual(
            result,
            {
                "raw_path": self.raw_path,
                "processed_path": self.processed_path,
                "raw_s3_uri": self.raw_uri,
                "processed_s3_uri": self.processed_uri,
            },
        )

    def test_missing_key_stops_before_extraction(self):
        for api_key in (None, "", " "):
            with self.subTest(api_key=api_key):
                with self.assertRaises(ValueError):
                    run_pipeline(api_key)

        self.mock_extract.assert_not_called()

    def test_unsafe_symbol_stops_before_extraction(self):
        with self.assertRaises(ValueError):
            run_pipeline("test-key", symbol="../AAPL")

        self.mock_extract.assert_not_called()

    def test_extraction_failure_stops_pipeline(self):
        self.mock_extract.side_effect = RuntimeError("Extraction failed")

        with self.assertRaisesRegex(PipelineError, "extraction"):
            run_pipeline("test-key")

        self.mock_transform.assert_not_called()
        self.mock_upload.assert_not_called()

    def test_transformation_failure_stops_uploads(self):
        self.mock_transform.side_effect = ValueError("Invalid raw data")

        with self.assertRaisesRegex(PipelineError, "transformation"):
            run_pipeline("test-key")

        self.mock_upload.assert_not_called()

    def test_raw_upload_failure_stops_processed_upload(self):
        self.mock_upload.side_effect = RuntimeError("Upload failed")

        with self.assertRaisesRegex(PipelineError, "raw upload"):
            run_pipeline("test-key")

        self.assertEqual(self.mock_upload.call_count, 1)

    def test_processed_upload_failure_is_reported(self):
        self.mock_upload.side_effect = [
            self.raw_uri,
            RuntimeError("Upload failed"),
        ]

        with self.assertRaisesRegex(PipelineError, "processed upload"):
            run_pipeline("test-key")

        self.assertEqual(self.mock_upload.call_count, 2)


if __name__ == "__main__":
    unittest.main()