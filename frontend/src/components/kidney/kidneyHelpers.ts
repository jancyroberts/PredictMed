import type {
  KidneyDateRangeOption,
  KidneyHistoryCoverage,
  KidneyObservationItem,
  LatestBiomarkerMeasurement,
} from '../../types/api'

const CORE_BIOMARKER_META: ReadonlyArray<{ code: 'EGFR' | 'CREAT' | 'UACR'; label: string }> = [
  { code: 'EGFR', label: 'eGFR' },
  { code: 'CREAT', label: 'Serum Creatinine' },
  { code: 'UACR', label: 'UACR' },
]

export const CORE_TEST_CODES = new Set(['EGFR', 'CREAT', 'UACR'])

export const DATE_RANGE_OPTIONS: ReadonlyArray<{
  value: KidneyDateRangeOption
  label: string
  months: number | null
}> = [
  { value: 'ALL', label: 'All Available', months: null },
  { value: '3M', label: '3 Months', months: 3 },
  { value: '6M', label: '6 Months', months: 6 },
  { value: '12M', label: '12 Months', months: 12 },
]

export function parseObservationDate(iso: string | null | undefined): Date | null {
  if (!iso) {
    return null
  }
  const parsed = new Date(iso)
  return Number.isNaN(parsed.getTime()) ? null : parsed
}

export function subtractCalendarMonths(date: Date, months: number): Date {
  const year = date.getFullYear()
  const monthIndex = date.getMonth() - months
  const day = date.getDate()

  // Jump to first of target month to compute month length accurately without rollover
  const targetFirst = new Date(
    year,
    monthIndex,
    1,
    date.getHours(),
    date.getMinutes(),
    date.getSeconds(),
    date.getMilliseconds(),
  )
  const lastDayOfTargetMonth = new Date(
    targetFirst.getFullYear(),
    targetFirst.getMonth() + 1,
    0,
  ).getDate()
  targetFirst.setDate(Math.min(day, lastDayOfTargetMonth))
  return targetFirst
}

export function computeHistoryCoverage(
  observations: KidneyObservationItem[],
  backendCoverage?: KidneyHistoryCoverage | null,
): KidneyHistoryCoverage {
  if (backendCoverage && backendCoverage.available_ranges.length > 0) {
    return backendCoverage
  }

  const dated = observations
    .map((obs) => parseObservationDate(obs.observed_at))
    .filter((dt): dt is Date => dt !== null)
    .sort((a, b) => a.getTime() - b.getTime())

  if (dated.length === 0) {
    return {
      earliest_observed_at: null,
      latest_observed_at: null,
      dated_observation_count: 0,
      span_days: 0,
      span_months: 0,
      available_ranges: ['ALL'],
    }
  }

  const earliest = dated[0]
  const latest = dated[dated.length - 1]
  const spanDays = Math.max(0, Math.floor((latest.getTime() - earliest.getTime()) / 86_400_000))
  const spanMonths = spanDays >= 30 ? Math.floor(spanDays / 30.4375) : 0
  const availableRanges: KidneyDateRangeOption[] = ['ALL']

  if (dated.length >= 2) {
    for (const opt of DATE_RANGE_OPTIONS) {
      if (opt.months !== null && earliest.getTime() <= subtractCalendarMonths(latest, opt.months).getTime()) {
        availableRanges.push(opt.value)
      }
    }
  }

  return {
    earliest_observed_at: earliest.toISOString(),
    latest_observed_at: latest.toISOString(),
    dated_observation_count: dated.length,
    span_days: spanDays,
    span_months: spanMonths,
    available_ranges: availableRanges,
  }
}

export function formatAvailableHistoryLabel(coverage: KidneyHistoryCoverage): string {
  if (coverage.dated_observation_count === 0) {
    return 'Available history: No dated records'
  }
  if (coverage.dated_observation_count === 1 || coverage.span_days === 0) {
    return 'Available history: 1 day'
  }
  if (coverage.span_days < 30) {
    return `Available history: < 1 month (${coverage.span_days} day${coverage.span_days === 1 ? '' : 's'})`
  }
  return `Available history: ${coverage.span_months} month${coverage.span_months === 1 ? '' : 's'}`
}

export function filterObservationsByDateRange(
  observations: KidneyObservationItem[],
  range: KidneyDateRangeOption,
  coverage: KidneyHistoryCoverage,
): KidneyObservationItem[] {
  if (range === 'ALL') {
    return observations
  }
  const months = DATE_RANGE_OPTIONS.find((opt) => opt.value === range)?.months
  const latest = parseObservationDate(coverage.latest_observed_at)
  if (!months || !latest) {
    return observations
  }
  const cutoffMs = subtractCalendarMonths(latest, months).getTime()
  const latestMs = latest.getTime()

  return observations.filter((obs) => {
    const dt = parseObservationDate(obs.observed_at)
    if (!dt) {
      return false
    }
    const ms = dt.getTime()
    return ms >= cutoffMs && ms <= latestMs
  })
}

export function extractLatestCoreMeasurements(
  observations: KidneyObservationItem[],
  backendLatest?: LatestBiomarkerMeasurement[] | null,
): LatestBiomarkerMeasurement[] {
  if (backendLatest && backendLatest.length > 0) {
    return backendLatest
  }

  return CORE_BIOMARKER_META.map(({ code, label }) => {
    const candidates = observations.filter(
      (obs) => obs.test_code === code && obs.result_value !== null,
    )
    if (candidates.length === 0) {
      return {
        test_code: code,
        label,
        available: false,
        result_value: null,
        unit: null,
        observed_at: null,
        observed_at_raw: null,
      }
    }

    const sorted = [...candidates].sort((a, b) => {
      const aDt = parseObservationDate(a.observed_at)?.getTime() ?? -1
      const bDt = parseObservationDate(b.observed_at)?.getTime() ?? -1
      if (aDt !== bDt) {
        return bDt - aDt
      }
      return b.result_id.localeCompare(a.result_id)
    })
    const newest = sorted[0]
    return {
      test_code: code,
      label,
      available: true,
      result_value: newest.result_value,
      unit: newest.unit,
      observed_at: newest.observed_at,
      observed_at_raw: newest.observed_at_raw,
    }
  })
}

export function getDecimalPrecision(value: number | null | undefined): number {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return 0
  }
  const normalized = Number(value.toFixed(2)).toString()
  const dotIndex = normalized.indexOf('.')
  return dotIndex === -1 ? 0 : normalized.length - dotIndex - 1
}

export function formatNumericResult(value: number): string {
  return Number(value.toFixed(2)).toString()
}

export function sortObservationsNewestFirst(
  observations: KidneyObservationItem[],
): KidneyObservationItem[] {
  return [...observations].sort((a, b) => {
    const aMs = parseObservationDate(a.observed_at)?.getTime()
    const bMs = parseObservationDate(b.observed_at)?.getTime()
    if (aMs !== undefined && bMs !== undefined && aMs !== bMs) {
      return bMs - aMs
    }
    if (aMs !== undefined && bMs === undefined) {
      return -1
    }
    if (aMs === undefined && bMs !== undefined) {
      return 1
    }
    return b.result_id.localeCompare(a.result_id)
  })
}

export function sortObservationsChronological(
  observations: KidneyObservationItem[],
): KidneyObservationItem[] {
  return [...observations].sort((a, b) => {
    const aMs = parseObservationDate(a.observed_at)?.getTime()
    const bMs = parseObservationDate(b.observed_at)?.getTime()
    if (aMs !== undefined && bMs !== undefined && aMs !== bMs) {
      return aMs - bMs
    }
    if (aMs !== undefined && bMs === undefined) {
      return -1
    }
    if (aMs === undefined && bMs !== undefined) {
      return 1
    }
    return a.result_id.localeCompare(b.result_id)
  })
}
