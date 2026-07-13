from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.offline_workflow import run_offline_workflow
from app.vision_mock_cases import list_mock_cases


class OfflineWorkflowTests(unittest.TestCase):
    def test_normal_case_completes_with_safe_no_op(self) -> None:
        result = run_offline_workflow(vision_case="first_leaf_normal")

        self.assertEqual(result["decision"]["method_name"], "NO_OP_WAIT")
        self.assertEqual(result["final_method"], "NO_OP_WAIT")
        self.assertEqual(result["execution"]["mode"], "simulated")
        self.assertTrue(result["execution"]["ok"])
        self.assertEqual(
            [item["step"] for item in result["trace"]],
            ["sense", "perceive", "reason", "validate", "act", "observe"],
        )

    def test_abnormal_vision_case_requests_manual_check(self) -> None:
        result = run_offline_workflow(vision_case="vision_inference_failed_abnormal")

        self.assertEqual(result["decision"]["method_name"], "ALERT_CHECK_SENSOR")
        self.assertEqual(result["final_method"], "ALERT_CHECK_SENSOR")
        self.assertEqual(result["trace"][1]["status"], "degraded")

    def test_demo_forces_offline_modes_and_restores_environment(self) -> None:
        previous_decision = os.environ.get("DECISION_MODE")
        previous_executor = os.environ.get("EXECUTOR_MODE")
        os.environ["DECISION_MODE"] = "openai"
        os.environ["EXECUTOR_MODE"] = "mqtt"
        try:
            result = run_offline_workflow(vision_case="first_leaf_normal")
            self.assertFalse(result["mode"]["network"])
            self.assertEqual(result["execution"]["mode"], "simulated")
            self.assertEqual(os.environ["DECISION_MODE"], "openai")
            self.assertEqual(os.environ["EXECUTOR_MODE"], "mqtt")
        finally:
            if previous_decision is None:
                os.environ.pop("DECISION_MODE", None)
            else:
                os.environ["DECISION_MODE"] = previous_decision
            if previous_executor is None:
                os.environ.pop("EXECUTOR_MODE", None)
            else:
                os.environ["EXECUTOR_MODE"] = previous_executor

    def test_every_builtin_case_is_json_serializable(self) -> None:
        for case in list_mock_cases():
            with self.subTest(case=case["case_id"]):
                result = run_offline_workflow(vision_case=case["case_id"])
                json.dumps(result, ensure_ascii=False)

    def test_cli_emits_machine_readable_json(self) -> None:
        completed = subprocess.run(
            [sys.executable, "scripts/offline_demo.py", "--compact"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        payload = json.loads(completed.stdout)
        self.assertEqual(payload["mode"]["decision"], "mock")


if __name__ == "__main__":
    unittest.main()
