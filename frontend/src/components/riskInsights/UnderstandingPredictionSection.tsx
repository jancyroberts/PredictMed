import {
  Activity,
  ArrowDownRight,
  ArrowUpRight,
  ChevronDown,
  HeartPulse,
  ShieldAlert,
} from 'lucide-react'
import { useState } from 'react'

import type {
  FeatureAttributionItem,
  HorizonExplainabilityEvidence,
  MemberExplainabilityResponse,
  PatientMlFeaturesResponse,
  PredictionResponse,
  UserRiskCategory,
} from '../../types/api'
import { formatDateOnly } from '../../utils/formatters'
import { formatProbabilityPercent, mapTierToUserRiskCategory } from '../../utils/riskMapping'

interface UnderstandingPredictionSectionProps {
  memberId: string
  memberName: string | null
  confirmedStage: string | null
  latestObservedEgfr: number | null
  latestEgfrCategory: string | null
  lastMeasurementDate: string | null
  featuresInfo: PatientMlFeaturesResponse | null
  prediction: PredictionResponse | null
  explainability: MemberExplainabilityResponse | null
  explainabilityError: string | null
}

const PLAIN_LANGUAGE_LABELS: Record<string, string> = {
  age_years: 'Member age',
  latest_egfr: 'Latest measured eGFR',
  latest_creatinine: 'Latest serum creatinine level',
  baseline_egfr: '1-year baseline eGFR',
  egfr_min_365d: 'Lowest eGFR recorded over the past year',
  egfr_max_365d: 'Highest eGFR recorded over the past year',
  egfr_slope_per_year_365d: '1-year annual eGFR trend',
  egfr_ols_slope_per_year_90d_3obs: 'Recent 90-day eGFR trend',
  egfr_pairwise_annualized_rate: 'Recent change rate between eGFR labs',
  egfr_abs_change_last: 'Change from previous eGFR test',
  egfr_pct_change_last: 'Percent change from previous eGFR test',
  egfr_count_365d: 'Number of eGFR tests in the past year',
  egfr_obs_per_year_365d: 'Frequency of eGFR monitoring',
  latest_uacr: 'Latest urine albumin-to-creatinine ratio (UACR)',
  uacr_slope_per_year_365d: '1-year UACR trend',
  uacr_pct_change_last: 'Recent percent change in UACR',
  uacr_count_365d: 'Number of UACR tests in the past year',
  latest_potassium: 'Latest blood potassium level',
  latest_sodium: 'Latest blood sodium level',
  latest_bicarbonate: 'Latest blood bicarbonate level',
  latest_phosphorus: 'Latest blood phosphorus level',
  latest_calcium: 'Latest blood calcium level',
  latest_hemoglobin: 'Latest hemoglobin level',
  latest_hba1c: 'Latest HbA1c (blood sugar control)',
  latest_serum_albumin: 'Latest blood albumin level',
  latest_systolic_bp: 'Latest systolic blood pressure',
  latest_diastolic_bp: 'Latest diastolic blood pressure',
  latest_bmi: 'Latest body mass index (BMI)',
  aki_episodes_365d: 'Acute kidney injury episodes in the past year',
  days_since_previous_egfr: 'Days between the two most recent eGFR labs',
  days_since_latest_egfr: 'Days since latest eGFR measurement',
  has_diabetes: 'Documented diabetes history',
  has_hypertension: 'Documented high blood pressure history',
  has_heart_failure: 'Documented heart failure history',
  has_cvd: 'Documented cardiovascular disease history',
  aki_history: 'Prior acute kidney injury (AKI) history',
  on_rasi: 'Currently taking blood-pressure kidney protection (RASi)',
  on_sglt2i: 'Currently taking SGLT2 inhibitor therapy',
  on_insulin: 'Currently taking insulin therapy',
  on_esa: 'Currently taking anemia therapy (ESA)',
  ever_rasi: 'Prior use of kidney-protective therapy (RASi)',
  ever_sglt2i: 'Prior use of SGLT2 inhibitor therapy',
  ever_insulin: 'Prior insulin therapy',
  ever_esa: 'Prior anemia therapy (ESA)',
  missing_uacr_365d: 'No recent UACR lab recorded in the past year',
  missing_potassium_365d: 'No recent potassium lab recorded in the past year',
  missing_bicarbonate_365d: 'No recent bicarbonate lab recorded in the past year',
  missing_phosphorus_365d: 'No recent phosphorus lab recorded in the past year',
  missing_hemoglobin_365d: 'No recent hemoglobin lab recorded in the past year',
  missing_hba1c_365d: 'No recent HbA1c lab recorded in the past year',
  missing_albumin_365d: 'No recent albumin lab recorded in the past year',
  sex: 'Member sex',
  confirmed_ckd_stage: 'Confirmed CKD stage',
  latest_egfr_category: 'Latest eGFR category',
  latest_uacr_category: 'Latest UACR category',
}

function toPlainEnglishLabel(item: FeatureAttributionItem): string {
  if (PLAIN_LANGUAGE_LABELS[item.feature_name]) {
    return PLAIN_LANGUAGE_LABELS[item.feature_name]
  }
  return item.display_label
    .replace(/\bFlag\b/gi, '')
    .replace(/\(\s*365d\s*\)/gi, '(past year)')
    .replace(/\s+/g, ' ')
    .trim()
}

function formatObservedFactorValue(item: FeatureAttributionItem): string {
  if (item.missingness_flag || item.observed_value === null || item.observed_value === undefined) {
    return 'Not recorded'
  }
  const val = item.observed_value
  if (typeof val === 'boolean') {
    return val ? 'Yes' : 'No'
  }
  if (typeof val === 'number') {
    if (
      item.feature_name.startsWith('has_') ||
      item.feature_name.startsWith('on_') ||
      item.feature_name.startsWith('ever_') ||
      item.feature_name.startsWith('missing_') ||
      item.feature_name === 'aki_history'
    ) {
      return val === 1 ? 'Yes' : val === 0 ? 'No' : String(val)
    }
    return Number.isInteger(val) ? String(val) : val.toFixed(1)
  }
  return String(val)
}

function strengthLabel(
  absMagnitude: number,
  maxMagnitude: number,
  direction: 'increase' | 'decrease',
): string {
  const ratio = maxMagnitude > 0 ? absMagnitude / maxMagnitude : 0
  const dirWord = direction === 'increase' ? 'risk driver' : 'protective factor'
  if (ratio >= 0.65) {
    return `Strong ${dirWord}`
  }
  if (ratio >= 0.3) {
    return `Moderate ${dirWord}`
  }
  return `Mild ${dirWord}`
}

function formatPlainRiskTier(category: UserRiskCategory): string {
  switch (category) {
    case 'HIGH':
      return 'High'
    case 'MEDIUM':
      return 'Medium'
    case 'LOW':
    default:
      return 'Low'
  }
}

function FactorGroupList({
  items,
  direction,
  maxMagnitude,
}: {
  items: FeatureAttributionItem[]
  direction: 'increase' | 'decrease'
  maxMagnitude: number
}) {
  const isIncrease = direction === 'increase'
  if (items.length === 0) {
    return (
      <p className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2.5 text-xs text-slate-500">
        {isIncrease
          ? 'No notable factors pushing estimated risk higher.'
          : 'No notable protective factors reducing estimated risk.'}
      </p>
    )
  }

  return (
    <ul className="space-y-2.5">
      {items.map((item) => {
        const mag = Math.abs(item.log_odds_contribution)
        const barPct = maxMagnitude > 0 ? Math.max(12, Math.min(100, Math.round((mag / maxMagnitude) * 100))) : 15
        const observedText = formatObservedFactorValue(item)
        return (
          <li
            key={item.feature_name}
            className={`rounded-lg border bg-white p-3 ${
              isIncrease ? 'border-rose-200/80' : 'border-emerald-200/80'
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-semibold text-[#0B1B34]">
                {toPlainEnglishLabel(item)}
              </span>
              <span
                className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                  isIncrease
                    ? 'bg-rose-50 text-rose-800 ring-1 ring-rose-200'
                    : 'bg-emerald-50 text-emerald-800 ring-1 ring-emerald-200'
                }`}
              >
                {isIncrease ? (
                  <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
                ) : (
                  <ArrowDownRight className="h-3 w-3" aria-hidden="true" />
                )}
                {strengthLabel(mag, maxMagnitude, direction)}
              </span>
            </div>

            <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-600">
              <span>
                Observed value:{' '}
                <strong className="font-semibold text-slate-800">{observedText}</strong>
              </span>
            </div>

            <div
              className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-100"
              aria-hidden="true"
            >
              <div
                className={`pm-cri-bar-fill h-full rounded-full ${
                  isIncrease ? 'bg-rose-500' : 'bg-[#0F766E]'
                }`}
                style={{ width: `${barPct}%` }}
              />
            </div>
          </li>
        )
      })}
    </ul>
  )
}

function HorizonFactorsAccordion({
  title,
  evidence,
  defaultOpen,
}: {
  title: string
  evidence: HorizonExplainabilityEvidence
  defaultOpen: boolean
}) {
  const [open, setOpen] = useState(defaultOpen)
  const allMags = [
    ...evidence.top_risk_increasing_factors,
    ...evidence.top_risk_reducing_factors,
  ].map((f) => Math.abs(f.log_odds_contribution))
  const maxMagnitude = allMags.length > 0 ? Math.max(...allMags) : 0

  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50/70">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((prev) => !prev)}
        className="pm-focus-ring flex w-full items-center justify-between gap-3 rounded-xl px-4 py-3 text-left transition-colors hover:bg-slate-100/70"
      >
        <div>
          <h5 className="text-xs font-bold text-[#0B1B34]">{title}</h5>
          <p className="mt-0.5 text-[11px] text-slate-600">
            {evidence.attribution_available
              ? `${evidence.top_risk_increasing_factors.length} risk-increasing · ${evidence.top_risk_reducing_factors.length} risk-decreasing factors`
              : 'Factor breakdown unavailable for this horizon'}
          </p>
        </div>
        <ChevronDown
          className={`h-4 w-4 shrink-0 text-slate-500 transition-transform duration-200 ${
            open ? 'rotate-180' : ''
          }`}
          aria-hidden="true"
        />
      </button>

      <div className="pm-cri-accordion" data-open={open ? 'true' : 'false'}>
        <div className="pm-cri-accordion-inner">
          <div className="border-t border-slate-200/80 p-4">
            {!evidence.attribution_available ? (
              <p className="text-xs text-slate-600">
                Contributing factor details could not be generated for this outlook window.
              </p>
            ) : (
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <div className="space-y-2.5">
                  <div className="flex items-center gap-2 text-xs font-bold text-rose-900">
                    <span className="h-2 w-2 rounded-full bg-rose-500" aria-hidden="true" />
                    <span>Factors Increasing Estimated Risk</span>
                  </div>
                  <FactorGroupList
                    items={evidence.top_risk_increasing_factors}
                    direction="increase"
                    maxMagnitude={maxMagnitude}
                  />
                </div>

                <div className="space-y-2.5">
                  <div className="flex items-center gap-2 text-xs font-bold text-emerald-900">
                    <span className="h-2 w-2 rounded-full bg-[#0F766E]" aria-hidden="true" />
                    <span>Factors Decreasing Estimated Risk</span>
                  </div>
                  <FactorGroupList
                    items={evidence.top_risk_reducing_factors}
                    direction="decrease"
                    maxMagnitude={maxMagnitude}
                  />
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

export function UnderstandingPredictionSection({
  memberId,
  memberName,
  confirmedStage,
  latestObservedEgfr,
  latestEgfrCategory,
  lastMeasurementDate,
  featuresInfo,
  prediction,
  explainability,
  explainabilityError,
}: UnderstandingPredictionSectionProps) {
  const obsEvidence = explainability?.observed_measurements
  const resolvedStage = confirmedStage ?? obsEvidence?.confirmed_ckd_stage ?? null
  const resolvedEgfr = latestObservedEgfr ?? obsEvidence?.latest_egfr ?? null
  const resolvedEgfrCat = latestEgfrCategory ?? obsEvidence?.latest_egfr_category ?? null
  const resolvedUacr =
    obsEvidence?.latest_uacr ??
    (typeof featuresInfo?.features?.latest_uacr === 'number'
      ? featuresInfo.features.latest_uacr
      : null)
  const resolvedSlope = obsEvidence?.egfr_slope_per_year_365d ?? null
  const resolvedAki = obsEvidence?.aki_history ?? null

  const cat90 = prediction
    ? mapTierToUserRiskCategory(prediction.horizon_90d.operational_risk_tier)
    : null
  const cat180 = prediction
    ? mapTierToUserRiskCategory(prediction.horizon_180d.operational_risk_tier)
    : null

  const stageDiffers =
    Boolean(resolvedStage && resolvedEgfrCat) && resolvedStage !== resolvedEgfrCat

  return (
    <section
      aria-labelledby="understanding-prediction-heading"
      className="space-y-5 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs"
    >
      <div className="border-b border-slate-100 pb-4">
        <h2
          id="understanding-prediction-heading"
          className="text-base font-bold text-[#0B1B34]"
        >
          Understanding This Prediction
        </h2>
        <p className="mt-1 text-xs text-slate-600">
          Clear summary of current kidney health, future deterioration risk, and key member-specific
          influences for {memberName ? `${memberName} (${memberId})` : memberId}.
        </p>
      </div>

      {/* A. Current Kidney Health + B. Deterioration Risk */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <article className="pm-cri-card-hover rounded-xl border border-slate-200 bg-slate-50/60 p-4">
          <div className="flex items-center gap-2 text-xs font-bold text-[#0B1B34]">
            <HeartPulse className="h-4 w-4 text-[#0F766E]" aria-hidden="true" />
            <h3>A. Current Kidney Health</h3>
          </div>
          <div className="mt-2.5 space-y-2 text-xs leading-relaxed text-slate-700">
            <p>
              {resolvedStage
                ? `This member has a confirmed historical diagnosis of CKD stage ${resolvedStage}.`
                : 'No confirmed persistent CKD diagnosis stage is recorded in this member’s history.'}{' '}
              {resolvedEgfr !== null
                ? `Their latest measured eGFR is ${resolvedEgfr.toFixed(1)} mL/min/1.73 m²${
                    lastMeasurementDate ? ` (recorded ${formatDateOnly(lastMeasurementDate)})` : ''
                  }${resolvedEgfrCat ? `, which corresponds to single-reading level ${resolvedEgfrCat}` : ''}.`
                : 'A recent eGFR lab reading is not currently available.'}
            </p>

            {(resolvedUacr !== null || resolvedSlope !== null || resolvedAki !== null) && (
              <ul className="space-y-1 text-slate-600">
                {resolvedUacr !== null && (
                  <li>
                    • Latest urine albumin-to-creatinine ratio (UACR):{' '}
                    <strong className="text-slate-800">{resolvedUacr.toFixed(1)} mg/g</strong>
                  </li>
                )}
                {resolvedSlope !== null && (
                  <li>
                    • 1-year eGFR change trend:{' '}
                    <strong className="text-slate-800">
                      {resolvedSlope > 0 ? '+' : ''}
                      {resolvedSlope.toFixed(1)} mL/min/1.73 m²/year
                    </strong>
                  </li>
                )}
                {resolvedAki === true && (
                  <li>
                    • Clinical history includes at least one prior acute kidney injury episode.
                  </li>
                )}
              </ul>
            )}

            {stageDiffers && (
              <p className="rounded-lg border border-sky-200 bg-sky-50/70 p-2.5 text-[11px] text-sky-950">
                Note: The confirmed CKD stage ({resolvedStage}) differs from the latest single eGFR
                reading ({resolvedEgfrCat}) because a formal diagnosis update requires sustained
                readings over 90 days rather than a single lab result.
              </p>
            )}
          </div>
        </article>

        <article className="pm-cri-card-hover rounded-xl border border-slate-200 bg-slate-50/60 p-4">
          <div className="flex items-center gap-2 text-xs font-bold text-[#0B1B34]">
            <Activity className="h-4 w-4 text-[#0369A1]" aria-hidden="true" />
            <h3>B. Deterioration Risk</h3>
          </div>
          {prediction && cat90 && cat180 ? (
            <div className="mt-2.5 space-y-2 text-xs leading-relaxed text-slate-700">
              <p>
                Over the next <strong>90 days</strong>, the estimated probability of kidney-function
                deterioration is{' '}
                <strong>{formatProbabilityPercent(prediction.horizon_90d_probability)}</strong> (
                <strong>{formatPlainRiskTier(cat90)}</strong> risk tier). Over the next{' '}
                <strong>180 days</strong>, the estimated probability is{' '}
                <strong>{formatProbabilityPercent(prediction.horizon_180d_probability)}</strong> (
                <strong>{formatPlainRiskTier(cat180)}</strong> risk tier).
              </p>
              <p className="text-slate-600">
                The 90-day and 180-day figures come from separate risk assessments over short
                (3-month) and medium (6-month) windows, which is why their percentages and tiers can
                differ. Both values estimate likelihood across members with similar health profiles
                and are not a guarantee of future decline.
              </p>
            </div>
          ) : (
            <p className="mt-2.5 text-xs text-slate-600">
              Run a prediction for {memberId} to view a side-by-side explanation of their 90-day and
              180-day deterioration risk estimates.
            </p>
          )}
        </article>
      </div>

      {/* C. Factors Influencing the Prediction */}
      <div className="space-y-3 pt-1">
        <div>
          <h3 className="text-xs font-bold tracking-wide text-[#0B1B34] uppercase">
            C. Factors Influencing the Prediction
          </h3>
          <p className="mt-0.5 text-xs text-slate-600">
            Observed member health measurements and clinical history grouped by whether they push
            estimated risk higher or help lower it.
          </p>
        </div>

        {explainabilityError ? (
          <div
            role="alert"
            className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50/70 p-4 text-xs text-amber-950"
          >
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" aria-hidden="true" />
            <span>
              Individual factor contributions could not be loaded for {memberId}:{' '}
              {explainabilityError}
            </span>
          </div>
        ) : explainability ? (
          <div className="space-y-3">
            <HorizonFactorsAccordion
              title="180-Day Outlook — Key Contributing Factors"
              evidence={explainability.horizon_180d_explanation}
              defaultOpen
            />
            <HorizonFactorsAccordion
              title="90-Day Outlook — Key Contributing Factors"
              evidence={explainability.horizon_90d_explanation}
              defaultOpen
            />
          </div>
        ) : (
          <p className="rounded-xl border border-dashed border-slate-300 bg-slate-50/60 p-4 text-xs text-slate-600">
            Contributing health factors will appear once prediction data has finished loading for{' '}
            {memberId}.
          </p>
        )}
      </div>
    </section>
  )
}
