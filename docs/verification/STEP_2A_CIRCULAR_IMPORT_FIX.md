# PredictMed — Step 2A: Timeline / Features Circular Import Fix

**Date:** 2026-12-17  
**Workspace:** `D:\PredictMed` (`/mnt/d/PredictMed`)  
**Status:** **RESOLVED** (both import orders verified in fresh Python processes; 44/44 targeted tests and 118/118 non-integration regression tests passed)

---

## 1. Root Cause

The `predictmed.timeline` and `predictmed.features` packages had a bidirectional package-level dependency caused by two eager cross-package imports combined with eager `__init__.py` re-exports:

1. `predictmed.timeline.__init__` imported `predictmed.timeline.builder` and `predictmed.timeline.kidney`.
2. `src/predictmed/timeline/kidney.py` imported `normalize_unit_text` from `predictmed.features.units`.
3. Importing `predictmed.features.units` triggered `src/predictmed/features/__init__.py`, which eagerly imported `src/predictmed/features/generator.py`.
4. `src/predictmed/features/generator.py` imported `RENAL_PANEL_TEST_CODES` from `predictmed.timeline.kidney` before `kidney.py` had reached line 25 (`RENAL_PANEL_TEST_CODES`), raising:

```text
ImportError: cannot import name 'RENAL_PANEL_TEST_CODES' from partially initialized module 'predictmed.timeline.kidney' (most likely due to a circular import)
```

Whenever `predictmed.timeline` (e.g., `tests/timeline/test_timeline_engine.py`) was imported before `predictmed.features` had finished initializing, test collection crashed immediately.

---

## 2. Files Added & Modified

| File | Change |
|---|---|
| `src/predictmed/schemas/renal.py` *(new)* | Created dependency-neutral module holding the single canonical definitions of `CORE_KIDNEY_TEST_CODES`, `RENAL_PANEL_TEST_CODES`, and `normalize_unit_text()`. |
| `src/predictmed/timeline/kidney.py` | Removed `from predictmed.features.units import normalize_unit_text` and moved constant definitions; imports and re-exports `CORE_KIDNEY_TEST_CODES` and `RENAL_PANEL_TEST_CODES` alongside `normalize_unit_text` from `predictmed.schemas.renal`. |
| `src/predictmed/features/units.py` | Removed duplicate definition of `normalize_unit_text` and imported/re-exported `normalize_unit_text` from `predictmed.schemas.renal`. |
| `src/predictmed/features/generator.py` | Updated `RENAL_PANEL_TEST_CODES` import to target `predictmed.schemas.renal` directly. |

---

## 3. Architectural Fix

Established a strictly one-way (acyclic) package hierarchy without duplicating constants or breaking existing public APIs:

```text
predictmed.schemas.renal  (CORE_KIDNEY_TEST_CODES, RENAL_PANEL_TEST_CODES, normalize_unit_text)
        ▲                               ▲
        │                               │
predictmed.timeline.* ◄──────── predictmed.features.*
```

- `predictmed.timeline` no longer imports anything from `predictmed.features`.
- All existing public exports remain intact:
  - `predictmed.timeline.kidney.{CORE_KIDNEY_TEST_CODES, RENAL_PANEL_TEST_CODES, normalize_unit_text}`
  - `predictmed.timeline.{CORE_KIDNEY_TEST_CODES, RENAL_PANEL_TEST_CODES}`
  - `predictmed.features.units.normalize_unit_text` and `predictmed.features.normalize_unit_text`

---

## 4. Before / After Import Verification (Fresh Python Processes)

| Check | Before Fix | After Fix |
|---|---|---|
| `.venv/bin/python -m pytest -v tests/timeline/test_timeline_engine.py` | `ERROR collecting tests/timeline/test_timeline_engine.py` (`ImportError` on `RENAL_PANEL_TEST_CODES`, exit `1`) | **10 passed** (exit `0`) |
| Order 1 (`import predictmed.timeline` first, then `predictmed.features`) | Failed when initializing `predictmed.timeline.kidney` | `ORDER_1_TIMELINE_FIRST_OK` (exit `0`, verified `RENAL_PANEL_TEST_CODES`, `CORE_KIDNEY_TEST_CODES`, `normalize_unit_text`) |
| Order 2 (`import predictmed.features` first, then `predictmed.timeline`) | Worked only accidentally due to import order | `ORDER_2_FEATURES_FIRST_OK` (exit `0`, verified all re-exports) |

---

## 5. Regression Test Results

| Command | Exit Code | Result |
|---|---|---|
| `.venv/bin/python -m pytest -v tests/timeline/test_timeline_engine.py tests/timeline/test_data_loader.py tests/features/test_lab_trend_engine.py tests/features/test_v1_1_pipeline.py tests/test_lab_event.py tests/test_kafka_ingestion.py` | `0` | **44 passed** (`test_timeline_engine.py`: 10, `test_data_loader.py`: 5, `test_lab_trend_engine.py`: 10, `test_v1_1_pipeline.py`: 4, `test_lab_event.py`: 3, `test_kafka_ingestion.py`: 12; `16.30s`) |
| `.venv/bin/python -m pytest -m "not integration" -v` | `0` | **118 passed, 7 deselected** (`integration`-marked tests deselected per `-m "not integration"` filter; `92.38s`) |

Preservation checks:
- Datasets, Iceberg tables, Kafka production topics, Module 11/13 model artifacts and frozen thresholds, locked `test.parquet` splits, Forecast API contracts, and frontend components were not modified.

---

## 6. Remaining Limitations / Notes

- `src/predictmed/ml/patient_features.py` still imports `RENAL_PANEL_TEST_CODES` via `predictmed.timeline.kidney`; this now works regardless of import order because `predictmed.timeline` has no upward dependency on `predictmed.features`.
- The 7 `integration`-marked tests were deselected by `-m "not integration"` in this code-fix step (read-only Iceberg/API integration tests were previously verified in Step 2; Kafka/feature-ingestion write integration tests remain skipped in non-mutating verification runs).
