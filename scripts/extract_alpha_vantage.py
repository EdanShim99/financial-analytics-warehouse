import argparse
import getpass
import json
import os
import time
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

import requests
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_DIRECTORY = PROJECT_ROOT / "data/raw/alpha_vantage"
MAX_ATTEMPTS = 3


class ExtractionError(Exception):
    pass


def save_response(response, symbol, run_id, attempt):
    """Preserve each response before checking its status or contents."""
    try:
        payload = response.json()
    except ValueError:
        payload = response.text

    retrieved_at = datetime.now(timezone.utc)
    
    document = {
        "source": "alpha_vantage",
        "symbol": symbol,
        "function": "TIME_SERIES_DAILY",
        "outputsize": "compact",
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "run_id": run_id,
        "attempt": attempt,
        "http_status": response.status_code,
        "payload": payload,
    }

    partition_dir = (
        RAW_DIRECTORY
        / f"symbol={symbol}"
        / f"dt={retrieved_at.strftime('%Y-%m-%d')}"
    )
    partition_dir.mkdir(parents=True, exist_ok=True)
    path = partition_dir / f"{symbol}_{run_id}_{attempt}.json"

    with path.open("x", encoding="utf-8") as file:
        json.dump(document, file, indent=2)

    print(f"Raw response saved: {path}")
    return payload, path


def validate_payload(payload):
    if not isinstance(payload, dict):
        raise ExtractionError("API response is not a JSON object.")

    for field in ("Error Message", "Note", "Information"):
        if field in payload:
            message = str(payload[field]).lower()
            if any(
                phrase in message
                for phrase in ("rate limit", "call frequency", "requests per")
            ):
                raise ExtractionError(
                    "API rate limit reached. Wait for your quota to reset."
                )
            raise ExtractionError(
                f"API returned '{field}'. Inspect the saved raw response."
            )

    observations = payload.get("Time Series (Daily)")
    if not isinstance(observations, dict) or not observations:
        raise ExtractionError("Missing or empty daily price data.")

    for observation_date, row in observations.items():
        try:
            parsed_date = date.fromisoformat(observation_date)
            if parsed_date.isoformat() != observation_date:
                raise ValueError("Date must use YYYY-MM-DD.")

            prices = [
                Decimal(str(row[field]))
                for field in (
                    "1. open",
                    "2. high",
                    "3. low",
                    "4. close",
                )
            ]

            if any(not value.is_finite() or value <= 0 for value in prices):
                raise ValueError("Prices must be finite and positive.")

            open_price, high, low, close = prices
            if not low <= min(open_price, close) <= max(open_price, close) <= high:
                raise ValueError("Inconsistent OHLC prices.")

            volume = str(row["5. volume"])
            if not volume.isascii() or not volume.isdigit():
                raise ValueError("Volume must be a nonnegative integer.")

        except (
            KeyError,
            TypeError,
            ValueError,
            InvalidOperation,
        ) as error:
            raise ExtractionError(
                f"Invalid observation on {observation_date}: {error}"
            ) from error

    return observations


def extract(api_key, symbol, *, return_raw_path=False):
    """Return validated observations, or their raw file path when requested."""
    run_id = str(uuid.uuid4())

    for attempt in range(1, MAX_ATTEMPTS + 1):
        retry_reason = None

        try:
            response = requests.get(
                "https://www.alphavantage.co/query",
                params={
                    "function": "TIME_SERIES_DAILY",
                    "symbol": symbol,
                    "outputsize": "compact",
                    "apikey": api_key,
                },
                timeout=(10, 30),
            )
        except (requests.Timeout, requests.ConnectionError):
            # Don't print request exceptions: their URLs may contain the key.
            retry_reason = "Temporary network failure"
        except requests.RequestException:
            raise ExtractionError("Request failed; details omitted for security.")
        else:
            payload, raw_path = save_response(response, symbol, run_id, attempt)

            if response.status_code == 429:
                raise ExtractionError(
                    "HTTP 429: rate limit reached. Retry after your quota resets."
                )

            if 500 <= response.status_code < 600:
                retry_reason = f"HTTP {response.status_code}"
            elif not 200 <= response.status_code < 300:
                raise ExtractionError(
                    f"HTTP {response.status_code}: request failed."
                )
            else:
                observations = validate_payload(payload)

                if return_raw_path:
                    return raw_path

                return observations

        if attempt == MAX_ATTEMPTS:
            raise ExtractionError(
                f"{retry_reason}; all {MAX_ATTEMPTS} attempts failed."
            )

        delay = 5 * (2 ** (attempt - 1))
        print(f"{retry_reason}. Retrying in {delay} seconds.")
        time.sleep(delay)


def main():
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")

    parser = argparse.ArgumentParser()
    parser.add_argument("--symbol", default="AAPL")
    parser.add_argument(
        "--validate",
        type=Path,
        help="Validate an existing raw file without calling the API.",
    )
    args = parser.parse_args()

    if args.validate:
        with args.validate.open(encoding="utf-8") as file:
            document = json.load(file)
        observations = validate_payload(document["payload"])
    else:
        api_key = os.getenv("ALPHA_VANTAGE_API_KEY")
        if not api_key:
            api_key = getpass.getpass("Alpha Vantage API key: ")
        if not api_key.strip():
            raise ExtractionError("API key cannot be empty.")

        observations = extract(api_key.strip(), args.symbol.upper())

    print(f"Validated {len(observations)} daily observations.")
    print(f"Date range: {min(observations)} to {max(observations)}")


if __name__ == "__main__":
    try:
        main()
    except (ExtractionError, OSError, ValueError, KeyError) as error:
        raise SystemExit(f"Failed: {error}")