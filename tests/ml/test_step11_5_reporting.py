"""Automated consistency & integrity tests for Step 11.5 consolidated reporting."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
from sklearn.ensemble import RandomForestClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from xgboost import XGBClassifier

from predictmed.ml.calibration import DEFAULT_STEP3_METRICS_PATH
from predictmed.ml.dataset_prep import DEFAULT_ML_DATASETS_DIR
from predictmed.ml.evaluation import DEFAULT_STEP4_METRICS_PATH, EXPECTED_TEST_SHA256, sha256_file
from predictmed.ml.reporting import (
    DEFAULT_DOCS_M11_DIR,
    DEFAULT_PLOTS_M11_DIR,
    generate_step11_5_reports,
)
from predictmed.ml.training import DEFAULT_STEP2_METRICS_PATH


def test_step11_5_reporting_runs_zero_fit_and_preserves_checksums(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    if not Path(DEFAULT_STEP4_METRICS_PATH).exists():
        pytest.skip("Step 11.4 final test outputs not present")

    def _forbid_fit(*args, **kwargs):
        raise AssertionError("fit() must never be called during Step 11.5 reporting")

    monkeypatch.setattr(LogisticRegression, "fit", _forbid_fit)
    monkeypatch.setattr(RandomForestClassifier, "fit", _forbid_fit)
    monkeypatch.setattr(XGBClassifier, "fit", _forbid_fit)
    monkeypatch.setattr(IsotonicRegression, "fit", _forbid_fit)

    out = generate_step11_5_reports(
        docs_m11_dir=tmp_path / "docs_m11",
        plots_m11_dir=tmp_path / "plots_m11",
    )
    assert out["integrity_verified"] is True
    for key in ("comprehensive_report", "executive_summary", "final_selection_json", "complete_metrics_csv"):
        p = Path(out[key])
        assert p.exists() and p.stat().st_size > 0
    for chart_p in out["charts"].values():
        cp = Path(chart_p)
        assert cp.exists()
        txt = cp.read_text(encoding="utf-8")
        assert txt.startswith("<svg") and txt.strip().endswith("</svg>")

    for h, exp_sha in EXPECTED_TEST_SHA256.items():
        assert sha256_file(Path(DEFAULT_ML_DATASETS_DIR) / f"horizon_{h}d" / "test.parquet") == exp_sha


def test_step11_5_committed_artifacts_match_source_of_truth():
    d_dir = Path(DEFAULT_DOCS_M11_DIR)
    sel_path = d_dir / "MODULE_11_STEP_5_FINAL_MODEL_SELECTION.json"
    csv_path = d_dir / "MODULE_11_STEP_5_COMPLETE_METRICS.csv"
    comp_path = d_dir / "MODULE_11_STEP_5_COMPREHENSIVE_MODEL_COMPARISON.md"
    exec_path = d_dir / "MODULE_11_STEP_5_EXECUTIVE_SUMMARY.md"
    if not sel_path.exists():
        pytest.skip("Step 11.5 reports not generated yet")

    assert comp_path.exists() and exec_path.exists() and csv_path.exists()
    comp_txt = comp_path.read_text(encoding="utf-8")
    exec_txt = exec_path.read_text(encoding="utf-8")
    assert "synthetic data" in comp_txt.lower()
    assert "not" in exec_txt.lower() and "clinical" in exec_txt.lower()

    sel = json.loads(sel_path.read_text(encoding="utf-8"))
    s2 = json.loads(Path(DEFAULT_STEP2_METRICS_PATH).read_text(encoding="utf-8"))
    s3 = json.loads(Path(DEFAULT_STEP3_METRICS_PATH).read_text(encoding="utf-8"))
    s4 = json.loads(Path(DEFAULT_STEP4_METRICS_PATH).read_text(encoding="utf-8"))

    assert sel["is_synthetic"] is True
    assert sel["clinical_validation_status"] == "NOT_CLINICALLY_VALIDATED"
    assert sel["deployment_status"] == "NOT_DEPLOYED"
    assert sel["test_dataset_sha256"]["90d"] == EXPECTED_TEST_SHA256[90]
    assert sel["test_dataset_sha256"]["180d"] == EXPECTED_TEST_SHA256[180]

    for hk in ("90d", "180d"):
        rec = sel["recommendations"][hk]
        m_name = rec["recommended_model"]
        assert rec["locked_test_metrics"]["pr_auc"] == s4[hk]["models"][m_name]["pr_auc"]
        assert rec["locked_test_metrics"]["roc_auc"] == s4[hk]["models"][m_name]["roc_auc"]
        assert rec["locked_test_metrics"]["brier_score"] == s4[hk]["models"][m_name]["brier_score"]
        assert rec["locked_test_metrics"]["ece"] == s4[hk]["models"][m_name]["ece"]

    df = pd.read_csv(csv_path)
    assert len(df) == 18
    for row in df.itertuples():
        hk, mn = row.horizon, row.model
        assert row.cv_pr_auc == pytest.approx(s2[hk]["models"][mn]["cv_pr_auc_mean"], abs=1e-6)
        assert row.test_pr_auc == pytest.approx(s4[hk]["models"][mn]["pr_auc"], abs=1e-6)
        sel_cal = s3[hk]["models"][mn]["selected_calibration"]
        assert row.val_cal_brier == pytest.approx(s3[hk]["models"][mn]["methods"][sel_cal]["brier_score"], abs=1e-6)

    for chart_p in sel["charts"].values():
        cp = Path(chart_p)
        assert cp.exists() and cp.parent == Path(DEFAULT_PLOTS_M11_DIR)
        txt = cp.read_text(encoding="utf-8")
        assert txt.startswith("<svg") and txt.strip().endswith("</svg>")
