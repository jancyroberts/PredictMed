import { Activity, HeartPulse } from 'lucide-react'

import type {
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

export function UnderstandingPredictionSection({
  memberId,
  memberName,
  confirmedStage,
  latestObservedEgfr,
  latestEgfrCategory,
  lastMeasurementDate,
  featuresInfo,
  prediction,
}: UnderstandingPredictionSectionProps) {
  const rawFeatures = featuresInfo?.features
  const resolvedStage = confirmedStage ?? null
  const resolvedEgfr = latestObservedEgfr ?? null
  const resolvedEgfrCat = latestEgfrCategory ?? null
  const resolvedUacr =
    typeof rawFeatures?.latest_uacr === 'number' ? rawFeatures.latest_uacr : null
  const resolvedSlope =
    typeof rawFeatures?.egfr_slope_per_year_365d === 'number'
      ? rawFeatures.egfr_slope_per_year_365d
      : null
  const resolvedAki =
    typeof rawFeatures?.aki_history === 'number'
      ? rawFeatures.aki_history === 1
      : typeof rawFeatures?.aki_history === 'boolean'
        ? rawFeatures.aki_history
        : null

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
          Clear summary of current kidney health and future deterioration risk for{' '}
          {memberName ? `${memberName} (${memberId})` : memberId}.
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
    </section>
  )
}
