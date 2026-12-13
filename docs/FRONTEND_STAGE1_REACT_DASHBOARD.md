# PredictMed – Frontend Development Stage 1: React Environment Setup & Clinical Dashboard

**Status:** Implemented & Verified (Pending Human Approval)  
**Frontend URL:** `http://localhost:5173` (Vite Dev Server)  
**Backend API URL:** `http://localhost:8000` (Swagger UI: `http://localhost:8000/docs`)

---

## 1. Environment Inspection & Tooling Installation (WSL2 Ubuntu 24.04)

### Environment Snapshot (Before Setup)
- **OS / Runtime:** WSL2 Ubuntu 24.04 (`x86_64`), Git `2.43.0`
- **Memory & Disk:** `7.6 GiB` total RAM (`5.1 GiB` available), `954 GiB` available disk space
- **Initial Node/npm state:** Missing inside WSL2
- **Python / Backend state:** Preserved unchanged (`Python 3.12.3` in `.venv`), no existing Python dependencies upgraded

### Official Node.js LTS Installation (Non-Root User Install)
Checked official release metadata from `https://nodejs.org/dist/index.json` (active LTS codename `"Lithium"` = `v26.14.0`, dated `2026-11-30`), downloaded the official archive, verified its SHA-256 checksum, and installed locally without `sudo` or global packages:

```bash
mkdir -p "$HOME/.local/bin"
curl -fsSL https://nodejs.org/dist/v26.14.0/node-v26.14.0-linux-x64.tar.xz -o /tmp/node-v26.14.0-linux-x64.tar.xz
echo "9d71dc178e15eb59247e7acfc863b1ad501d0c8feffbec81ff775d43cfb0e8f1  /tmp/node-v26.14.0-linux-x64.tar.xz" | sha256sum -c -
tar -xJf /tmp/node-v26.14.0-linux-x64.tar.xz -C "$HOME/.local"
ln -sfn "$HOME/.local/node-v26.14.0-linux-x64" "$HOME/.local/node"
ln -sfn "$HOME/.local/node/bin/node" "$HOME/.local/bin/node"
ln -sfn "$HOME/.local/node/bin/npm" "$HOME/.local/bin/npm"
ln -sfn "$HOME/.local/node/bin/npx" "$HOME/.local/bin/npx"
rm -f /tmp/node-v26.14.0-linux-x64.tar.xz
```

| Tool | Version Installed |
|---|---|
| Node.js (LTS `"Lithium"`) | `v26.14.0` |
| npm | `11.21.3` |

---

## 2. React Stack & Package Versions (`frontend/package.json`)

Scaffolded via `npm create vite@latest frontend -- --template react-ts`, with dependencies installed locally inside `frontend/node_modules/` (zero global npm packages):

### Runtime Dependencies
- `react`: `^19.3.1`
- `react-dom`: `^19.3.1`
- `react-router-dom`: `^7.18.7`
- `axios`: `^1.22.0`
- `recharts`: `^3.11.3`
- `lucide-react`: `^1.89.0`

### Build, TypeScript, Tailwind & Test Tooling
- `vite`: `^8.4.0` (installed `8.4.2`)
- `typescript`: `~7.0.2`
- `tailwindcss` + `@tailwindcss/vite`: `^4.3.5`
- `oxlint`: `^1.94.0`
- `vitest` (`5.1.2`), `@testing-library/react` (`^16.3.3`), `@testing-library/jest-dom` (`^8.0.0`), `jsdom` (`^31.0.1`)

---

## 3. FastAPI CORS Configuration

Updated [config.py](file:///home/jancy/predictmed/src/predictmed/api/config.py) and [app.py](file:///home/jancy/predictmed/src/predictmed/api/app.py) to enable scoped `CORSMiddleware`:
- **Allowed Origins:** `["http://localhost:5173", "http://127.0.0.1:5173"]` (overridable via `PREDICTMED_CORS_ORIGINS` / `CORS_ALLOWED_ORIGINS`; never wildcard `"*"`)
- **Allowed Methods:** `["GET", "OPTIONS"]`
- **Allowed Headers:** `["Accept", "Content-Type"]`
- **`allow_credentials`:** `False`
- Verified via pytest (`test_cors_allows_vite_origin_and_blocks_untrusted_origin`): Vite origin succeeds (`200`) and untrusted origins receive no `access-control-allow-origin` header.

---

## 4. Files Created & Modified

### Backend & Root Config Updates
- `.gitignore` — added `node_modules/` and `!.env.example`
- `src/predictmed/api/config.py` & `src/predictmed/api/app.py` — scoped Vite CORS support
- `tests/api/test_patients_api.py` — added CORS origin allow/block unit test

### Frontend Project (`frontend/`)
- Configuration & Env:
  - `frontend/.env.example`, `frontend/.env` (`VITE_API_BASE_URL=http://localhost:8000`)
  - `frontend/package.json`, `frontend/vite.config.ts`, `frontend/vitest.config.ts`, `frontend/index.html`, `frontend/src/index.css`
- Types, Services & Utilities:
  - `frontend/src/types/api.ts` — exact TypeScript contracts matching FastAPI schemas
  - `frontend/src/services/api.ts` — Axios instance using `VITE_API_BASE_URL` and sanitized `ApiClientError` handling
  - `frontend/src/services/patientService.ts` — typed API functions for `/health`, `/patients`, `/patients/{id}`, `/timeline/clinical`, `/kidney-observations`, `/insurance`
  - `frontend/src/utils/formatters.ts` — date/currency/null formatting helpers
  - `frontend/src/hooks/cohortContext.ts`, `frontend/src/hooks/useCohort.tsx`, `frontend/src/hooks/useAsyncData.ts`
- Layout & Reusable Components:
  - `frontend/src/components/layout/Sidebar.tsx` — dark navy `#0b1b34` sidebar (`PREDICTMED` — *Agentic AI for CKD Deterioration Detection*, 8 Lucide nav links, responsive mobile drawer)
  - `frontend/src/components/layout/Topbar.tsx` — light clinical header with live Iceberg health badge
  - `frontend/src/components/layout/AppShell.tsx`
  - `frontend/src/components/common/MetricCard.tsx`, `PatientSelectorBar.tsx`, `StatusBanner.tsx`
  - `frontend/src/components/charts/KidneySeriesChart.tsx` — Recharts line graphs with `connectNulls={false}` (never interpolates missing points), verbatim units & reference range tooltips
- Pages:
  - `frontend/src/pages/Overview.tsx` (`/`) — KPI summary (`20` patients, validated `data_quality_warnings` count, live selected-patient kidney observation metrics, undated/unlinked counts), recent clinical events, recent labs, 20-patient table
  - `frontend/src/pages/Patients.tsx` (`/patients`) — searchable & filterable 20-patient directory with `limit=10` pagination
  - `frontend/src/pages/PatientDetails.tsx` (`/patients/:patientId`) — demographics (leading-zero phones preserved), diagnoses, latest vitals, latest kidney labs, prescription history, separate insurance card, Phase 3 data-quality notices
  - `frontend/src/pages/PatientTimeline.tsx` (`/timeline`, `/patients/:patientId/timeline`) — chronological clinical timeline (`GET /patients/{id}/timeline/clinical`), event category filters, date range filters, standalone lab report toggle, undated toggle, expandable structured/original source JSON details, pagination
  - `frontend/src/pages/KidneyMonitoring.tsx` (`/kidney`, `/patients/:patientId/kidney`) — separate Recharts graphs for `EGFR`, `CREAT`, `UACR`, and other biomarkers (`NA`, `BUN`, etc.), qualitative `UPROT_DS` table (`null` numeric/unit), full test-code filterable table preserving literal `"NA"`
  - `frontend/src/pages/ClinicalAlerts.tsx` (`/alerts`) — separates live Phase 3 `data_quality_warnings` from disabled Future AI Functionality & Streaming Thresholds (0 fake alerts)
  - `frontend/src/pages/Insurance.tsx` (`/insurance`, `/patients/:patientId/insurance`) — isolated financial/membership/policy/claim table with `DECIMAL(12,2)` INR formatting and graceful empty state for unlinked patients
  - `frontend/src/pages/CareManagerReviews.tsx` (`/reviews`) — read-only care coordination UI structure showing `Workflow Backend Pending` / `Unassigned` without fabricated reviews
  - `frontend/src/pages/Settings.tsx` (`/settings`) & `NotFound.tsx`
- Tests:
  - `frontend/src/test/setup.ts`, `frontend/src/test/Dashboard.test.tsx`

---

## 5. Verification, Tests & Real Data Validation

### Frontend Lint, Unit Tests & Production Build
- `npm run lint` (`oxlint`): **0 warnings and 0 errors** (`30` files, `116` rules)
- `npm test` (`vitest run`): **Test Files 1 passed, 4 passed**
- `npm run build` (`tsc -b && vite build`): **Built cleanly in `1.18s`** (`dist/index.html`, CSS, JS bundle)

### Backend Tests & Compilation
- `.venv/bin/pytest -v -m "not integration"`: **43 passed, 5 deselected** (includes all 11 FastAPI unit tests + new CORS test, exporter test, Kafka unit tests, data loader & Phase 3 timeline tests)
- `.venv/bin/python -m compileall -q src tests`: **Exit code 0**
- Note: Full `pytest -v` (47 tests including live Iceberg/Kafka/Spark integration) passed at the end of Backend Stage 2 prior to adding the CORS unit test (`48` total tests now exist).

### Live Browser Verification (`http://localhost:5173` ↔ `http://localhost:8000`)
Verified interactively via headless browser across desktop (`1440x900`), tablet (`768x1024`), and mobile (`390x844`):
1. **20-patient directory & search:** `GET /patients` renders 20 cohort patients (`10` per page with working pagination) and searches `HP00037` (`Kumar Balaji`) cleanly.
2. **HP00037 Clinical Timeline:** Loads `178` chronological clinical events (`GET /patients/HP00037/timeline/clinical`), expands structured attributes and original CSV traceability (`diagnoses.csv` row `#33`), with zero insurance records included.
3. **HP00048 Missing Data Preservation:** Displays `0000650947` phone number, `No diagnosis records present`, `No prescription records present`, and `No linked insurance coverage`.
4. **Kidney Monitoring (`HP00037`):** Recharts renders `EGFR` (`mL/min/1.73 m2`), `CREAT` (`mg/dL`), `UACR` (`mg/g`), and `NA` (`mmol/L`); qualitative `UPROT_DS` observations display `Negative`, `1+`, `Trace` with `null` numeric values/units; literal `"NA"` Sodium rows display unchanged.
5. **Insurance Separation (`/patients/HP00037/insurance`):** Displays `IM00031`, `Vitality Test Insurance Co`, and claim `CLM00035` (`INR 8,300.00` billed, `encounter_id: null`) separately from clinical events.
6. **Honest Placeholders & Responsive Layout:** `/alerts` shows `0` AI alerts (`Disabled in Stage 1`), `/reviews` shows `Workflow Backend Pending` / `Unassigned` without fabricated reviews, and mobile/tablet drawer navigation works cleanly with `0` console errors and `0` CORS/HTTP errors.
7. **Verified host screenshot:** `C:/Users/Jancy/.gemini/antigravity/brain/230f356a-d93d-4d5b-b7ba-d1ab4b0b4a65/browser_evidence/b6ffc345-72bf-4712-b04d-2b8497d7f298/final_step_30.png` (captured during responsive mobile drawer check on `http://localhost:5173`).

---

## 6. Startup Commands

### Start FastAPI Backend (`:8000`)
```bash
cd ~/predictmed
source .venv/bin/activate
uvicorn predictmed.api.app:app --host 0.0.0.0 --port 8000
```

### Start React Vite Frontend (`:5173`)
```bash
cd ~/predictmed/frontend
npm run dev -- --host 0.0.0.0
```

Open **`http://localhost:5173`** in your browser (Swagger docs at **`http://localhost:8000/docs`**).

---

## 7. Unresolved Notes / Future Stages
- `vite build` notes a bundle chunk (`829.29 kB`) above the default 500 kB Vite warning threshold due to Recharts + Lucide icons in a single entry bundle; route-based `React.lazy()` code-splitting can be added in a future UI stage.
- **Clinical Alerts (Agentic AI)**, **Care Manager Reviews persistence**, **Kafka streaming UI updates**, and **Airflow orchestration** remain intentionally unimplemented in Stage 1 per scope boundaries.
