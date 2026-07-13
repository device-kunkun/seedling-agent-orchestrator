"""Run a complete Seedling Agent loop without network services or devices."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from app.offline_workflow import run_offline_workflow
from app.vision_mock_cases import list_mock_cases


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run the Agent control loop with built-in sensor and vision data.",
    )
    parser.add_argument(
        "--case",
        default="first_leaf_normal",
        help="built-in vision case id (default: first_leaf_normal)",
    )
    parser.add_argument("--at", default="14:00", help="sensor timestamp (default: 14:00)")
    parser.add_argument("--unit-id", default="offline-demo", help="synthetic unit id")
    parser.add_argument("--list-cases", action="store_true", help="print available cases and exit")
    parser.add_argument("--compact", action="store_true", help="emit compact JSON")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if args.list_cases:
        print(json.dumps(list_mock_cases(), ensure_ascii=False, indent=2))
        return 0

    try:
        result = run_offline_workflow(
            vision_case=args.case,
            unit_id=args.unit_id,
            at=args.at,
        )
    except KeyError:
        available = ", ".join(item["case_id"] for item in list_mock_cases())
        parser.error(f"unknown case '{args.case}'; choose one of: {available}")
    except ValueError as exc:
        parser.error(str(exc))

    print(
        json.dumps(
            result,
            ensure_ascii=False,
            indent=None if args.compact else 2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
