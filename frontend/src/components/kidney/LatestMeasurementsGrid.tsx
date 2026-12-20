import { Activity, Droplets, FlaskConical } from 'lucide-react'

import type { LatestBiomarkerMeasurement } from '../../types/api'
import { formatDateOnly } from '../../utils/formatters'
import { formatNumericResult, getDecimalPrecision } from './kidneyHelpers'
import { useKidneyCountUp } from './useKidneyCountUp'

interface LatestMeasurementsGridProps {
  measurements: LatestBiomarkerMeasurement[]
  loading?: boolean
}

const BIOMARKER_STYLE: Record<
  string,
  { icon: typeof Activity; badgeClass: string; displayLabel: string }
> = {
  EGFR: {
    icon: Activity,
    badgeClass: 'bg-sky-50 text-[#0369A1] ring-sky-200',
    displayLabel: 'eGFR',
  },
  CREAT: {
    icon: FlaskConical,
    badgeClass: 'bg-teal-50 text-[#0F766E] ring-teal-200',
    displayLabel: 'Serum Creatinine',
  },
  UACR: {
    icon: Droplets,
    badgeClass: 'bg-indigo-50 text-indigo-700 ring-indigo-200',
    displayLabel: 'UACR',
  },
}

function LatestBiomarkerCard({
  item,
  staggerClass,
}: {
  item: LatestBiomarkerMeasurement
  staggerClass: string
}) {
  const style = BIOMARKER_STYLE[item.test_code] ?? BIOMARKER_STYLE.EGFR
  const Icon = style.icon
  const decimals = item.available ? getDecimalPrecision(item.result_value) : 0
  const animatedVal = useKidneyCountUp(
    item.available && item.result_value !== null ? item.result_value : null,
    decimals,
    540,
  )

  const displayValue =
    item.available && item.result_value !== null
      ? decimals > 0
        ? (animatedVal ?? item.result_value).toFixed(decimals)
        : formatNumericResult(animatedVal ?? item.result_value)
      : 'Not available'

  return (
    <article
      className={`pm-kh-section pm-kh-card ${staggerClass} min-w-0 rounded-xl border border-slate-200 bg-white p-5 shadow-xs`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">
            {style.displayLabel}
          </p>
          {item.available && item.result_value !== null ? (
            <p
              data-testid={`latest-value-${item.test_code}`}
              className="tabular-nums mt-2 text-2xl font-bold tracking-tight text-[#0B1B34]"
            >
              {displayValue}
            </p>
          ) : (
            <p
              data-testid={`latest-value-${item.test_code}`}
              className="mt-2 text-lg font-semibold text-slate-500"
            >
              Not available
            </p>
          )}
        </div>
        <div
          className={`pm-kh-icon-badge flex h-10 w-10 shrink-0 items-center justify-center rounded-lg ring-1 ${style.badgeClass}`}
        >
          <Icon className="h-5 w-5" aria-hidden="true" />
        </div>
      </div>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2.5 text-xs">
        <span className="font-medium text-slate-600">
          {item.available && item.result_value !== null
            ? item.unit || '—'
            : 'No recorded measurement'}
        </span>
        {item.available && item.result_value !== null && (
          <span className="tabular-nums text-slate-500">
            {item.observed_at
              ? formatDateOnly(item.observed_at_raw ?? item.observed_at)
              : 'Date unavailable'}
          </span>
        )}
      </div>
    </article>
  )
}

export function LatestMeasurementsGrid({
  measurements,
  loading = false,
}: LatestMeasurementsGridProps) {
  return (
    <section aria-label="Latest Measurements" className="pm-kh-section pm-kh-stagger-2 space-y-3">
      <div>
        <h2 className="text-base font-bold tracking-tight text-[#0B1B34]">
          Latest Measurements
        </h2>
        <p className="mt-0.5 text-xs text-slate-500">
          Most recent available laboratory results for the selected member.
        </p>
      </div>

      {loading ? (
        <div
          aria-busy="true"
          aria-label="Loading latest measurements"
          className="grid grid-cols-1 gap-4 md:grid-cols-3"
        >
          {[0, 1, 2].map((idx) => (
            <div
              key={idx}
              className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs"
            >
              <div className="flex items-start justify-between">
                <div className="space-y-2.5">
                  <div className="pm-kh-skeleton h-3.5 w-24 rounded" />
                  <div className="pm-kh-skeleton h-7 w-20 rounded" />
                </div>
                <div className="pm-kh-skeleton h-10 w-10 rounded-lg" />
              </div>
              <div className="mt-4 flex justify-between border-t border-slate-100 pt-2.5">
                <div className="pm-kh-skeleton h-3 w-20 rounded" />
                <div className="pm-kh-skeleton h-3 w-16 rounded" />
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          {measurements.map((item, idx) => (
            <LatestBiomarkerCard
              key={item.test_code}
              item={item}
              staggerClass={`pm-kh-stagger-${idx + 1}`}
            />
          ))}
        </div>
      )}
    </section>
  )
}
