import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from boto3.exceptions import S3UploadFailedError
from botocore.exceptions import ClientError

from scripts.upload_to_s3 import upload_file


class TestS3Upload(unittest.TestCase):
    def setUp(self):
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)

        self.source = Path(temporary_directory.name) / "sample.csv"
        self.source.write_text(
            "symbol,trading_date\nAAPL,2026-01-05\n",
            encoding="utf-8",
        )

        self.bucket = "financial-analytics-edan-4"
        self.key = "processed/alpha_vantage/sample.csv"

        # Replace the Session where the upload script uses it.
        session_patch = patch(
            "scripts.upload_to_s3.boto3.Session"
        )
        self.mock_session = session_patch.start()
        self.addCleanup(session_patch.stop)

        self.mock_s3 = (
            self.mock_session.return_value.client.return_value
        )

    def test_successful_upload(self):
        original_contents = self.source.read_bytes()

        destination = upload_file(
            self.source, self.bucket, self.key
        )

        self.mock_session.assert_called_once_with(
            profile_name="financial-analytics"
        )
        self.mock_session.return_value.client.assert_called_once_with(
            "s3"
        )
        self.mock_s3.upload_file.assert_called_once_with(
            str(self.source), self.bucket, self.key
        )
        self.assertEqual(
            destination,
            f"s3://{self.bucket}/{self.key}",
        )
        self.assertEqual(self.source.read_bytes(), original_contents)

    def test_missing_file_is_rejected(self):
        missing_source = self.source.parent / "missing.csv"

        with self.assertRaises(FileNotFoundError):
            upload_file(missing_source, self.bucket, self.key)

        self.mock_session.assert_not_called()

    def test_empty_bucket_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Bucket name"):
            upload_file(self.source, " ", self.key)

        self.mock_session.assert_not_called()

    def test_invalid_keys_are_rejected(self):
        for key in ("", " ", "/processed/sample.csv"):
            with self.subTest(key=key):
                with self.assertRaisesRegex(ValueError, "Object key"):
                    upload_file(self.source, self.bucket, key)

        self.mock_session.assert_not_called()

    def test_aws_client_error_is_reported(self):
        aws_error = ClientError(
            {
                "Error": {
                    "Code": "AccessDenied",
                    "Message": "Access denied",
                }
            },
            "PutObject",
        )
        self.mock_s3.upload_file.side_effect = aws_error

        with self.assertRaisesRegex(
            RuntimeError, "Upload failed"
        ) as caught:
            upload_file(self.source, self.bucket, self.key)

        self.assertIs(caught.exception.__cause__, aws_error)

    def test_upload_failure_is_reported(self):
        upload_error = S3UploadFailedError("Upload failed in transfer")
        self.mock_s3.upload_file.side_effect = upload_error

        with self.assertRaisesRegex(
            RuntimeError, "Upload failed"
        ) as caught:
            upload_file(self.source, self.bucket, self.key)

        self.assertIs(caught.exception.__cause__, upload_error)


if __name__ == "__main__":
    unittest.main()