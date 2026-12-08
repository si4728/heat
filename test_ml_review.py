from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from iris2.ml.review import latest_run_directory, load_latest_ml_review


class MLReviewArtifactTest(unittest.TestCase):
    def test_unavailable_review_distinguishes_missing_folder_and_files(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            root = Path(name) / "artifacts"
            database = Path(name) / "unused.db"
            missing = load_latest_ml_review(database, root)
            self.assertIn("결과 폴더가 없습니다", missing["message"])
            root.mkdir()
            incomplete = load_latest_ml_review(database, root)
            self.assertIn("결과 파일이 없습니다", incomplete["message"])
            self.assertFalse(missing["enabled"])
            self.assertFalse(incomplete["enabled"])

    def test_latest_run_can_be_selected_by_required_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            older = root / "run-1"
            newer = root / "run-2"
            (older / "evaluation").mkdir(parents=True)
            (newer / "evaluation").mkdir(parents=True)
            for run in (older, newer):
                (run / "run_summary.json").write_text("{}", encoding="utf-8")
            (older / "evaluation" / "spatial_pilot.json").write_text("{}", encoding="utf-8")
            (newer / "evaluation" / "anomaly_pilot.json").write_text("{}", encoding="utf-8")
            self.assertEqual(
                latest_run_directory(root, "evaluation/spatial_pilot.json"), older
            )
            self.assertEqual(
                latest_run_directory(root, "evaluation/anomaly_pilot.json"), newer
            )

    def test_matching_snapshot_is_available_and_filterable(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            root = Path(name); database = root / "data.db"; run = root / "artifacts" / "run-1"; (run / "evaluation").mkdir(parents=True)
            digest = "1" * 64
            (run / "run_summary.json").write_text(json.dumps({"run_id": "run-1", "database_sha256_after": digest}), encoding="utf-8")
            (run / "data").mkdir()
            (run / "data" / "dataset_snapshot.json").write_text(json.dumps({"rows_sha256": "not-needed-for-physical-match"}), encoding="utf-8")
            artifact = {"model_version": "test", "row_count": 1, "evaluation": {"status": "PASS_WITH_NOTE", "hard_gate_rows": 1, "review_label_count": 0, "automatic_decision_enabled": False}, "top_30": [{"iris_tube_result_id": 10, "iris_inspection_id": 20, "tube_id": 30, "equipment_code": "E-100", "unit_code": "VCM1", "review_priority_rank": 1, "hard_gate": True}]}
            (run / "evaluation" / "anomaly_pilot.json").write_text(json.dumps(artifact), encoding="utf-8")
            with patch("iris2.ml.review.database_sha256", return_value=digest):
                result = load_latest_ml_review(database, root / "artifacts", unit_code="VCM1", hard_only=True)
            self.assertTrue(result["enabled"])
            self.assertEqual(result["rows"][0]["iris_tube_result_id"], 10)

    def test_changed_database_disables_stale_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            root = Path(name); database = root / "data.db"; run = root / "artifacts" / "run-1"; (run / "evaluation").mkdir(parents=True)
            (run / "run_summary.json").write_text(json.dumps({"database_sha256_after": "0" * 64}), encoding="utf-8")
            (run / "data").mkdir()
            (run / "data" / "dataset_snapshot.json").write_text(json.dumps({}), encoding="utf-8")
            (run / "evaluation" / "anomaly_pilot.json").write_text("{}", encoding="utf-8")
            with patch("iris2.ml.review.database_sha256", return_value="1" * 64):
                result = load_latest_ml_review(database, root / "artifacts")
            self.assertEqual(result["availability"], "STALE")
            self.assertFalse(result["enabled"])


if __name__ == "__main__":
    unittest.main()
