"""Dependency-light smoke test for the offline decision path."""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["DECISION_MODE"] = "mock"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.decision_engine import decide_with_gpt
from app.vision_mock_cases import get_mock_case, list_mock_cases


def main() -> None:
    cases = list_mock_cases()
    assert cases, "expected at least one built-in vision case"
    vision = get_mock_case(cases[0]["case_id"])
    assert isinstance(vision, dict)

    decision = decide_with_gpt(
        model="offline",
        state={"temp_c": 24.0, "humidity": 72.0},
        predictions={"model_vision": vision},
        allowed_methods=[
            {"method_name": "NO_OP_WAIT"},
            {"method_name": "ALERT_CHECK_SENSOR"},
        ],
        quality={"is_good": True, "flags": []},
    )
    assert decision["method_name"] == "NO_OP_WAIT"
    assert 0.0 <= decision["confidence"] <= 1.0
    print("offline smoke test: ok")


if __name__ == "__main__":
    main()
