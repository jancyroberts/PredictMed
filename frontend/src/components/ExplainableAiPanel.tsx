import { AlertCircle, Brain, CheckCircle2, Info, ShieldAlert } from 'lucide-react'
import { useEffect, useState } from 'react'

import { StatusBadge } from './common/StatusBadge'
import { fetchMemberExplainability } from '../services/careManagementService'
import type { HorizonExplainabilityEvidence, MemberExplainabilityResponse } from '../types/api'

interface ExplainableAiPanelProps {
  memberRef: string
}

function HorizonFactorsCard({
  title,
  evidence,
}: {
  title: string
  evidence: HorizonExplainabilityEvidence
}) {
  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50/60 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-2.5">
        <span className="text-xs font-bold text-slate-900">{title}</span>
        {evidence.attribution_available ? (
          <StatusBadge
            label={evidence.attribution_method ?? 'TreeSHAP'}
            tone="teal"
          />
        ) : (
          <StatusBadge label="Attribution Unavailable" tone="amber" />
        )}
      </div>

      {!evidence.attribution_available ? (
        <p className="mt-2.5 text-xs text-amber-900">
          {evidence.attribution_unavailable_reason ??
            'Feature-level attributions are unavailable for this prediction.'}
        </p>
      ) : (
        <div className="mt-3 space-y-3 text-xs">
          <div>
            <p className="font-semibold text-rose-900">
              Top Factors Raising Model Risk Estimate (Raw Log-Odds)
            </p>
            {evidence.top_risk_increasing_factors.length === 0 ? (
              <p className="mt-1 text-slate-500">None above threshold.</p>
            ) : (
              <ul className="mt-1.5 space-y-1">
                {evidence.top_risk_increasing_factors.map((f) => (
                  <li
                    key={f.feature_name}
                    className="flex items-center justify-between gap-2 rounded bg-white px-2.5 py-1.5 border border-rose-100"
                  >
                    <span className="text-slate-800">
                      {f.display_label}
                      {f.observed_value !== null ? (
                        <span className="ml-1 font-mono text-[11px] text-slate-500">
                          = {String(f.observed_value)}
                        </span>
                      ) : f.missingness_flag ? (
                        <span className="ml-1 text-[11px] text-amber-700">(Missing indicator)</span>
                      ) : null}
                    </span>
                    <span className="tabular-nums font-mono font-semibold text-rose-700">
                      +{f.log_odds_contribution.toFixed(3)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div>
            <p className="font-semibold text-emerald-900">
              Top Factors Lowering Model Risk Estimate (Raw Log-Odds)
            </p>
            {evidence.top_risk_reducing_factors.length === 0 ? (
              <p className="mt-1 text-slate-500">None below threshold.</p>
            ) : (
              <ul className="mt-1.5 space-y-1">
                {evidence.top_risk_reducing_factors.map((f) => (
                  <li
                    key={f.feature_name}
                    className="flex items-center justify-between gap-2 rounded bg-white px-2.5 py-1.5 border border-emerald-100"
                  >
                    <span className="text-slate-800">
                      {f.display_label}
                      {f.observed_value !== null ? (
                        <span className="ml-1 font-mono text-[11px] text-slate-500">
                          = {String(f.observed_value)}
                        </span>
                      ) : f.missingness_flag ? (
                        <span className="ml-1 text-[11px] text-amber-700">(Missing indicator)</span>
                      ) : null}
                    </span>
                    <span className="tabular-nums font-mono font-semibold text-emerald-700">
                      {f.log_odds_contribution.toFixed(3)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <p className="text-[11px] leading-relaxed text-slate-500">
            {evidence.calibration_mapping_note}
          </p>
        </div>
      )}
    </div>
  )
}

export function ExplainableAiPanel({ memberRef }: ExplainableAiPanelProps) {
  const [data, setData] = useState<MemberExplainabilityResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [unavailableMsg, setUnavailableMsg] = useState<string | null>(null)

  useEffect(() => {
    if (!memberRef) {
      return
    }
    const controller = new AbortController()
    let active = true

    void (async () => {
      setLoading(true)
      setUnavailableMsg(null)
      try {
        const res = await fetchMemberExplainability(memberRef, controller.signal)
        if (!active || controller.signal.aborted) return
        setData(res)
      } catch (err) {
        if (!active || controller.signal.aborted) return
        setData(null)
        const msg =
          err instanceof Error
            ? err.message
            : 'Explainability details are unavailable for this patient.'
        setUnavailableMsg(msg)
      } finally {
        if (active) setLoading(false)
      }
    })()

    return () => {
      active = false
      controller.abort()
    }
  }, [memberRef])

  if (!memberRef) {
    return null
  }

  return (
    <section
      aria-label="Explainable AI Attribution Breakdown"
      className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
        <div className="flex items-center gap-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-sky-50 text-[#0369A1] ring-1 ring-sky-200">
            <Brain className="h-4 w-4" />
          </div>
          <div>
            <h3 className="text-sm font-bold text-slate-900">
              Explainable AI — Contributing Factors &amp; Evidence ({memberRef})
            </h3>
            <p className="text-xs text-slate-500">
              Exact native XGBoost TreeSHAP decomposition (Module 18.5) paired with observed baseline labs
            </p>
          </div>
        </div>
        {data && (
          <StatusBadge
            label={`Model ${data.data_freshness.model_version}`}
            tone="sky"
            icon={<CheckCircle2 className="h-3 w-3" />}
          />
        )}
      </div>

      {loading ? (
        <p className="mt-4 text-xs text-slate-600">
          Loading TreeSHAP explanation and care-manager guidance for {memberRef}...
        </p>
      ) : unavailableMsg ? (
        <div className="mt-4 flex items-start gap-2.5 rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-xs text-slate-700">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" />
          <div>
            <p className="font-semibold text-slate-800">
              Operational 100-Member Explainability Unavailable for {memberRef}
            </p>
            <p className="mt-0.5 text-slate-600">{unavailableMsg}</p>
          </div>
        </div>
      ) : data ? (
        <div className="mt-4 space-y-4">
          <div className="rounded-lg border border-teal-200 bg-teal-50/50 p-3.5 text-xs leading-relaxed text-slate-800">
            <div className="mb-1 flex items-center gap-1.5 font-semibold text-[#0F766E]">
              <Info className="h-3.5 w-3.5" />
              <span>Care-Manager Plain-Language Summary</span>
            </div>
            <p>{data.plain_language_summary}</p>
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <HorizonFactorsCard
              title="90-Day Deterioration Attribution"
              evidence={data.horizon_90d_explanation}
            />
            <HorizonFactorsCard
              title="180-Day Deterioration Attribution"
              evidence={data.horizon_180d_explanation}
            />
          </div>

          <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-3 text-[11px] text-amber-950">
            <div className="flex items-start gap-2">
              <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-700" />
              <span>{data.causal_and_clinical_caveat}</span>
            </div>
          </div>
        </div>
      ) : null}
    </section>
  )
}
