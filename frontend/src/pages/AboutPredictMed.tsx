import { Database, Layers, ShieldCheck, Sliders } from 'lucide-react'
import { Link } from 'react-router-dom'

import { GovernanceNotice } from '../components/common/GovernanceNotice'
import { SectionHeader } from '../components/common/SectionHeader'
import { StatusBadge } from '../components/common/StatusBadge'
import { AppShell } from '../components/layout/AppShell'

export function AboutPredictMed() {
  return (
    <AppShell
      title="About PredictMed"
      subtitle="Platform architecture, synthetic data governance, and clinical validation boundaries"
      breadcrumbs={[{ label: 'Overview', to: '/' }, { label: 'About PredictMed' }]}
      headerActions={
        <Link
          to="/settings"
          className="pm-focus-ring inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          <Sliders className="h-3.5 w-3.5" />
          <span>System Settings</span>
        </Link>
      }
    >
      <div className="space-y-6">
        <GovernanceNotice />

        <div className="grid grid-cols-1 gap-5 md:grid-cols-3">
          <div className="pm-card p-5">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <Database className="h-4 w-4 text-[#0F766E]" />
              <span>Lakehouse & Streaming Stack</span>
            </div>
            <p className="mt-2 text-xs leading-relaxed text-slate-600">
              Built on Apache Kafka, PySpark Structured Streaming, Apache Iceberg REST Catalog,
              MinIO object storage, Apache Airflow orchestration, and FastAPI services.
            </p>
          </div>
          <div className="pm-card p-5">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <Layers className="h-4 w-4 text-[#0369A1]" />
              <span>Dual Predictive Intelligence</span>
            </div>
            <p className="mt-2 text-xs leading-relaxed text-slate-600">
              Combines Module 11 calibrated XGBoost CKD deterioration probability classification with
              Module 13 HistGradientBoosting eGFR trajectory forecasting and conformal intervals.
            </p>
          </div>
          <div className="pm-card p-5">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <ShieldCheck className="h-4 w-4 text-amber-700" />
              <span>Human-in-the-Loop Controls</span>
            </div>
            <p className="mt-2 text-xs leading-relaxed text-slate-600">
              Autonomous feature-selection workflows require explicit human review before experimental
              benchmarking and never auto-promote models to serving.
            </p>
          </div>
        </div>

        <div className="pm-card">
          <SectionHeader
            title="Validation & Non-Clinical Boundary"
            description="PredictMed HIL Use Case 2 — Payer Context (Virtusa Season 6 Hackathon, Team VCSE_SIT)"
            badge={<StatusBadge label="Non-Clinical Research Prototype" tone="amber" />}
          />
          <div className="space-y-3 p-5 text-sm text-slate-700">
            <p>
              All displayed cohort counts, renal laboratory trajectories, deterioration probabilities,
              and forecasting intervals operate exclusively on synthetic validation datasets.
            </p>
            <p className="text-xs text-slate-500">
              Use the navigation rail to inspect the live clinical cohort, review renal biomarkers,
              run synthetic CKD risk assessments, and monitor orchestrated agent workflows.
            </p>
          </div>
        </div>
      </div>
    </AppShell>
  )
}
