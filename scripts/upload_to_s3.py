import argparse
from pathlib import Path

import boto3
from boto3.exceptions import S3UploadFailedError
from botocore.exceptions import BotoCoreError, ClientError


def upload_file(source, bucket, key, profile="financial-analytics"):
    source = Path(source)

    if not source.is_file():
        raise FileNotFoundError(f"Local file not found: {source}")

    if not bucket.strip():
        raise ValueError("Bucket name must not be empty.")

    if not key.strip() or key.startswith("/"):
        raise ValueError(
            "Object key must not be empty or start with '/'."
        )

    destination = f"s3://{bucket}/{key}"

    try:
        session = boto3.Session(profile_name=profile)
        s3 = session.client("s3")
        s3.upload_file(str(source), bucket, key)
    except (BotoCoreError, ClientError, S3UploadFailedError) as error:
        raise RuntimeError(
            f"Upload failed: {source} -> {destination}. "
            f"AWS error: {error}"
        ) from error

    return destination


def main():
    parser = argparse.ArgumentParser(
        description="Upload a local file to Amazon S3."
    )
    parser.add_argument("source", type=Path, help="Local file to upload.")
    parser.add_argument("--bucket", required=True, help="S3 bucket name.")
    parser.add_argument("--key", required=True, help="Full S3 object key.")
    parser.add_argument(
        "--profile",
        default="financial-analytics",
        help="AWS profile to use (default: financial-analytics).",
    )
    args = parser.parse_args()

    try:
        destination = upload_file(
            source=args.source,
            bucket=args.bucket,
            key=args.key,
            profile=args.profile,
        )
    except (FileNotFoundError, ValueError, RuntimeError) as error:
        parser.exit(status=1, message=f"Error: {error}\n")

    print(f"Uploaded: {args.source} -> {destination}")


if __name__ == "__main__":
    main()