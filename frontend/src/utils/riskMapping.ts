import type { OperationalRiskTier, UserRiskCategory } from '../types/api'

/**
 * Provisional operational display mapping derived strictly from the frozen
 * Module 11 Step 11.3 validation thresholds (zero invented boundaries):
 * - LOW: prob < screening_threshold (backend BASELINE_ROUTINE_MONITORING)
 * - MEDIUM: screening_threshold <= prob < max_f1_threshold (backend MODERATE_MONITORING_PRIORITY)
 * - HIGH: prob >= max_f1_threshold (backend ELEVATED_SCREENING_PRIORITY)
 */
export function mapTierToUserRiskCategory(tier: OperationalRiskTier): UserRiskCategory {
  switch (tier) {
    case 'ELEVATED_SCREENING_PRIORITY':
      return 'HIGH'
    case 'MODERATE_MONITORING_PRIORITY':
      return 'MEDIUM'
    case 'BASELINE_ROUTINE_MONITORING':
    default:
      return 'LOW'
  }
}

export function riskCategoryBadgeClass(category: UserRiskCategory): string {
  switch (category) {
    case 'HIGH':
      return 'bg-rose-100 text-rose-900 ring-1 ring-rose-300'
    case 'MEDIUM':
      return 'bg-amber-100 text-amber-900 ring-1 ring-amber-300'
    case 'LOW':
    default:
      return 'bg-emerald-100 text-emerald-800 ring-1 ring-emerald-200'
  }
}

export function formatProbabilityPercent(prob: number): string {
  return `${(prob * 100).toFixed(2)}%`
}

export function describeThresholdComparison(
  prob: number,
  screeningThreshold: number,
  horizonDays: number,
): string {
  const thresholdPct = formatProbabilityPercent(screeningThreshold)
  if (prob >= screeningThreshold) {
    return `Above the ${horizonDays}-day screening threshold (${thresholdPct})`
  }
  return `Below the ${horizonDays}-day screening threshold (${thresholdPct})`
}

export function describeHorizonRisk(
  horizonDays: number,
  prob: number,
  category: UserRiskCategory,
): string {
  const pct = formatProbabilityPercent(prob)
  const qualifier =
    category === 'HIGH'
      ? 'places this record in the highest operational review tier for synthetic v1.1 triage.'
      : category === 'MEDIUM'
        ? 'meets the high-sensitivity screening cutoff and suggests closer synthetic triage review.'
        : 'falls below the model high-sensitivity screening cutoff for this horizon.'
  return `Estimated ${pct} probability of meeting the CKD deterioration outcome within ${horizonDays} days; this ${qualifier}`
}
