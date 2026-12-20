import { ShieldAlert } from 'lucide-react'

interface GovernanceNoticeProps {
  compact?: boolean
  message?: string
}

export const SYNTHETIC_GOVERNANCE_TEXT =
  'SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE'

export function GovernanceNotice({ compact = false, message }: GovernanceNoticeProps) {
  if (compact) {
    return (
      <div
        role="note"
        aria-label="Synthetic data governance notice"
        className="inline-flex items-center gap-1.5 rounded-full border border-amber-300 bg-amber-50 px-2.5 py-1 text-[11px] font-medium text-amber-900"
      >
        <ShieldAlert className="h-3.5 w-3.5 shrink-0 text-amber-700" aria-hidden="true" />
        <span>Synthetic Data • Non-Clinical</span>
      </div>
    )
  }

  return (
    <div
      role="note"
      aria-label="Synthetic data governance notice"
      className="flex items-start gap-3 rounded-xl border border-amber-200 bg-amber-50/90 px-4 py-3 text-xs text-amber-950"
    >
      <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" aria-hidden="true" />
      <div className="space-y-0.5">
        <p className="font-semibold tracking-wide text-amber-900">{SYNTHETIC_GOVERNANCE_TEXT}</p>
        <p className="text-amber-800">
          {message ??
            'All cohort telemetry, CKD deterioration risk assessments, eGFR forecasts, and agentic feature-selection outputs reflect synthetic validation datasets only and require explicit human oversight.'}
        </p>
      </div>
    </div>
  )
}
