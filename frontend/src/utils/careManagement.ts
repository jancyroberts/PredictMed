import type { StatusBadgeTone } from '../components/common/StatusBadge'
import type { CareReviewStatus, FollowUpType, UserRiskCategory } from '../types/api'

export const RISK_TONE: Record<UserRiskCategory, StatusBadgeTone> = {
  HIGH: 'rose',
  MEDIUM: 'amber',
  LOW: 'emerald',
}

export const REVIEW_TONE: Record<CareReviewStatus, StatusBadgeTone> = {
  COMPLETED: 'emerald',
  IN_REVIEW: 'sky',
  PENDING_REVIEW: 'amber',
  NOT_INITIALIZED: 'slate',
}

export const FOLLOW_UP_TYPES: { value: FollowUpType; label: string }[] = [
  { value: 'PHONE_OUTREACH', label: 'Phone Outreach' },
  { value: 'LAB_COORDINATION', label: 'Lab Coordination' },
  { value: 'CARE_PLAN_REVIEW', label: 'Care Plan Review' },
  { value: 'CLINICIAN_REFERRAL', label: 'Clinician Referral' },
  { value: 'OTHER', label: 'Other Follow-Up' },
]

export const TIMEZONES = [
  'America/New_York',
  'America/Chicago',
  'America/Denver',
  'America/Los_Angeles',
  'UTC',
  'Asia/Kolkata',
]

export function formatProb(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return 'N/A'
  }
  return `${(value * 100).toFixed(1)}%`
}

export function defaultScheduleInput(): string {
  return '2026-12-22T10:00'
}

/** Attach explicit IANA timezone offset (or 'Z') required by the follow-up scheduling API. */
export function appendTimezoneOffset(localDateTime: string, timeZone: string): string {
  const base = localDateTime.length === 16 ? `${localDateTime}:00` : localDateTime
  if (/[Zz]|[+-]\d{2}:?\d{2}$/.test(base)) {
    return base
  }
  if (timeZone === 'UTC') {
    return `${base}Z`
  }
  try {
    const probe = new Date(`${base}Z`)
    if (!Number.isNaN(probe.getTime())) {
      const parts = new Intl.DateTimeFormat('en-US', {
        timeZone,
        timeZoneName: 'shortOffset',
      }).formatToParts(probe)
      const tzPart = parts.find((p) => p.type === 'timeZoneName')?.value ?? ''
      const match = /^GMT(?:([+-])(\d{1,2})(?::(\d{2}))?)?$/.exec(tzPart)
      if (match) {
        if (!match[1]) {
          return `${base}Z`
        }
        const sign = match[1]
        const hh = match[2].padStart(2, '0')
        const mm = (match[3] ?? '00').padStart(2, '0')
        return `${base}${sign}${hh}:${mm}`
      }
    }
  } catch {
    // Fallback to browser local timezone offset below.
  }
  const offsetMin = -new Date(base).getTimezoneOffset()
  const sign = offsetMin >= 0 ? '+' : '-'
  const absMin = Math.abs(offsetMin)
  const hh = String(Math.floor(absMin / 60)).padStart(2, '0')
  const mm = String(absMin % 60).padStart(2, '0')
  return `${base}${sign}${hh}:${mm}`
}

export function getConservativeCareRecommendation(riskCategory: UserRiskCategory | null): {
  shortAction: string
  actions: string[]
} {
  if (riskCategory === 'HIGH') {
    return {
      shortAction: 'Priority care-manager review & clinician assessment',
      actions: [
        'Priority care-manager review.',
        'Recommend appropriate clinician assessment.',
        'Review recent kidney measurements and risk explanation.',
      ],
    }
  }
  if (riskCategory === 'MEDIUM') {
    return {
      shortAction: 'Review kidney-health trends & coordinate follow-up',
      actions: [
        'Review kidney-health trends.',
        'Coordinate appropriate follow-up.',
        'Monitor relevant measurements.',
      ],
    }
  }
  if (riskCategory === 'LOW') {
    return {
      shortAction: 'Routine monitoring per existing care plan',
      actions: ['Routine monitoring according to the existing care plan.'],
    }
  }
  return {
    shortAction: 'Verify missing laboratory inputs',
    actions: ['Verify missing kidney laboratory data before care-management prioritization.'],
  }
}
