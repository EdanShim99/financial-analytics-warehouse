import argparse
import os
import re
from pathlib import Path

from dotenv import load_dotenv

from scripts.extract_alpha_vantage import extract
from scripts.transform_alpha_vantage import transform
from scripts.upload_to_s3 import upload_file


DEFAULT_BUCKET = "financial-analytics-edan-4"
DEFAULT_PROFILE = "financial-analytics"


class PipelineError(Exception):
    pass


def run_pipeline(
    api_key,
    symbol="AAPL",
    bucket=DEFAULT_BUCKET,
    profile=DEFAULT_PROFILE,
):
    """Extract, transform, and upload one symbol's data."""
    if not isinstance(api_key, str) or not api_key.strip():
        raise ValueError("Alpha Vantage API key is missing.")

    symbol = symbol.strip().upper()

    # Prevent path separators and other unsafe filename characters.
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9._^-]*", symbol):
        raise ValueError("Symbol contains unsupported characters.")

    if not bucket.strip():
        raise ValueError("Bucket name must not be empty.")

    if not profile.strip():
        raise ValueError("AWS profile must not be empty.")

    stage = "extraction"

    try:
        print(f"[1/4] Extracting {symbol}...")
        raw_path = extract(
            api_key.strip(),
            symbol,
            return_raw_path=True,
        )

        stage = "transformation"
        print("[2/4] Transforming raw data...")
        processed_path = transform(raw_path)

        raw_root = Path(__file__).resolve().parents[1] / "data/raw/alpha_vantage"
        try:
            raw_rel = raw_path.resolve().relative_to(raw_root.resolve())
        except ValueError:
            raw_rel = Path(raw_path.name)

        processed_rel = raw_rel.with_suffix(".csv")
        
        stage = "raw upload"
        print("[3/4] Uploading raw JSON...")
        raw_destination = upload_file(
            source=raw_path,
            bucket=bucket,
            key=f"raw/alpha_vantage/{raw_rel.as_posix()}",
            profile=profile,
        )

        stage = "processed upload"
        print("[4/4] Uploading processed CSV...")
        processed_destination = upload_file(
            source=processed_path,
            bucket=bucket,
            key=f"processed/alpha_vantage/{processed_rel.as_posix()}",
            profile=profile,
        )

    except Exception as error:
        # Keep the cause available to callers without printing potentially
        # sensitive exception details in the command-line error message.
        raise PipelineError(
            f"Pipeline failed during {stage}. "
            "Any files already saved or uploaded remain in place."
        ) from error

    return {
        "raw_path": raw_path,
        "processed_path": processed_path,
        "raw_s3_uri": raw_destination,
        "processed_s3_uri": processed_destination,
    }


def main():
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")

    parser = argparse.ArgumentParser(
        description="Extract, transform, and upload Alpha Vantage data."
    )
    parser.add_argument("--symbol", default="AAPL")
    parser.add_argument("--bucket", default=DEFAULT_BUCKET)
    parser.add_argument("--profile", default=DEFAULT_PROFILE)
    args = parser.parse_args()

    api_key = os.getenv("ALPHA_VANTAGE_API_KEY")

    if not api_key or not api_key.strip():
        parser.exit(
            status=1,
            message=(
                "Error: ALPHA_VANTAGE_API_KEY is missing. "
                "Set it in your environment or project .env file.\n"
            ),
        )

    try:
        result = run_pipeline(
            api_key=api_key,
            symbol=args.symbol,
            bucket=args.bucket,
            profile=args.profile,
        )
    except (ValueError, PipelineError) as error:
        parser.exit(status=1, message=f"Error: {error}\n")

    print("\nPipeline complete.")
    print(f"Raw:       {result['raw_s3_uri']}")
    print(f"Processed: {result['processed_s3_uri']}")


if __name__ == "__main__":
    main()