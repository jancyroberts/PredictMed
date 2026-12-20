"""Command-line inference runner for Module 13 packaged eGFR forecasting."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from predictmed.forecasting.inference import EgfrForecastingService
from predictmed.forecasting.registry import DEFAULT_FORECAST_MANIFEST_PATH, ForecastModelRegistry
from predictmed.forecasting.schemas import ForecastRequest


def run_cli(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run packaged Module 13 longitudinal eGFR forecast inference."
    )
    parser.add_argument("--input", type=Path, required=True, help="Path to ForecastRequest JSON file.")
    parser.add_argument("--horizon", type=int, choices=(90, 180), default=None, help="Override horizon_days.")
    parser.add_argument("--interval", type=int, choices=(80, 90, 95), default=None, help="Override interval_level.")
    parser.add_argument(
        "--coverage-mode",
        choices=("patient_weighted_marginal", "patient_max_simultaneous"),
        default=None,
        help="Override prediction interval coverage mode.",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=DEFAULT_FORECAST_MANIFEST_PATH,
        help="Path to Module 13 forecast model manifest JSON.",
    )
    parser.add_argument("--output", type=Path, default=None, help="Optional output JSON path.")
    args = parser.parse_args(argv)

    payload = json.loads(args.input.read_text(encoding="utf-8"))
    if args.horizon is not None:
        payload["horizon_days"] = args.horizon
    if args.interval is not None:
        payload["interval_level"] = args.interval
    if args.coverage_mode is not None:
        payload["coverage_mode"] = args.coverage_mode

    request = ForecastRequest.model_validate(payload)
    registry = ForecastModelRegistry(manifest_path=args.manifest)
    service = EgfrForecastingService(registry=registry)
    response = service.predict(request)
    out_json = response.model_dump_json(indent=2)

    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(out_json + "\n", encoding="utf-8")
    else:
        print(out_json)
    return 0


if __name__ == "__main__":
    raise SystemExit(run_cli())
