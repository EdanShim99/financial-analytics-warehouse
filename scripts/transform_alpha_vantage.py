import argparse
import csv
import json
from decimal import Decimal
from pathlib import Path

from scripts.extract_alpha_vantage import validate_payload


COLUMNS = [
    "symbol",
    "trading_date",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "retrieved_at",
    "run_id",
]


def transform(source):
    with source.open(encoding="utf-8") as file:
        document = json.load(file)

    observations = validate_payload(document["payload"])

    metadata = {}
    for field in ("symbol", "retrieved_at", "run_id"):
        value = document.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Missing or invalid metadata: {field}")
        metadata[field] = value

    rows = []
    for trading_date, observation in sorted(observations.items()):
        rows.append({
            "symbol": metadata["symbol"],
            "trading_date": trading_date,
            "open": format(Decimal(observation["1. open"]), "f"),
            "high": format(Decimal(observation["2. high"]), "f"),
            "low": format(Decimal(observation["3. low"]), "f"),
            "close": format(Decimal(observation["4. close"]), "f"),
            "volume": int(observation["5. volume"]),
            "retrieved_at": metadata["retrieved_at"],
            "run_id": metadata["run_id"],
        })

    directory = Path("data/processed/alpha_vantage")
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / f"{source.stem}.csv"

    with destination.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=COLUMNS,
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(rows)

    print(f"Wrote {len(rows)} rows.")
    print(f"File: {destination}")
    return destination


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path, help="Raw JSON file to transform.")
    args = parser.parse_args()
    transform(args.source)


if __name__ == "__main__":
    main()