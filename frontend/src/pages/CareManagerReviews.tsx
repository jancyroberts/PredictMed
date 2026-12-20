import {
  CalendarClock,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  RotateCcw,
  Save,
  Search,
  UserCheck,
} from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'

import { ExplainableAiPanel } from '../components/ExplainableAiPanel'
import { GovernanceNotice } from '../components/common/GovernanceNotice'
import { SectionHeader } from '../components/common/SectionHeader'
import { SkeletonBlock } from '../components/common/SkeletonBlock'
import { StatusBadge } from '../components/common/StatusBadge'
import { EmptyState, ErrorState } from '../components/common/StatusBanner'
import { SummaryCard } from '../components/common/SummaryCard'
import { AppShell } from '../components/layout/AppShell'
import type { ApiClientError } from '../services/api'
import { toApiClientError } from '../services/api'
import {
  assignMemberCareManager,
  cancelFollowUp,
  completeFollowUp,
  completeMemberReview,
  createFollowUp,
  fetchAssignments,
  fetchCareManagementMembers,
  fetchCareManagementSummary,
  fetchFollowUps,
  fetchMemberReview,
  fetchMemberReviewHistory,
  reopenMemberReview,
  saveMemberReviewNotes,
  startMemberReview,
} from '../services/careManagementService'
import type {
  CareManagementMemberSummary,
  CareManagementSummaryResponse,
  CareReviewStatus,
  FollowUpRecord,
  FollowUpType,
  MemberAssignmentRecord,
  MemberReviewHistoryResponse,
  MemberReviewRecord,
  UserRiskCategory,
} from '../types/api'
import {
  FOLLOW_UP_TYPES,
  REVIEW_TONE,
  RISK_TONE,
  TIMEZONES,
  appendTimezoneOffset,
  defaultScheduleInput,
  formatProb,
} from '../utils/careManagement'

export function CareManagerReviews() {
  const [summary, setSummary] = useState<CareManagementSummaryResponse | null>(null)
  const [members, setMembers] = useState<CareManagementMemberSummary[]>([])
  const [totalMatched, setTotalMatched] = useState<number>(0)
  const [assignmentsByRef, setAssignmentsByRef] = useState<Record<string, MemberAssignmentRecord>>({})
  const [allFollowUps, setAllFollowUps] = useState<FollowUpRecord[]>([])

  const [queueLoading, setQueueLoading] = useState(true)
  const [queueError, setQueueError] = useState<ApiClientError | null>(null)

  const [riskFilter, setRiskFilter] = useState<'' | UserRiskCategory>('')
  const [statusFilter, setStatusFilter] = useState<'' | CareReviewStatus>('')
  const [searchQuery, setSearchQuery] = useState('')

  const [selectedMemberRef, setSelectedMemberRef] = useState<string>('')

  const [memberReview, setMemberReview] = useState<MemberReviewRecord | null>(null)
  const [reviewHistory, setReviewHistory] = useState<MemberReviewHistoryResponse | null>(null)
  const [memberDetailLoading, setMemberDetailLoading] = useState(false)
  const [memberDetailError, setMemberDetailError] = useState<ApiClientError | null>(null)

  // Assignment form state
  const [careManagerId, setCareManagerId] = useState('CM-ALICE')
  const [assignedBy, setAssignedBy] = useState('Lead Care Manager')
  const [assignmentReason, setAssignmentReason] = useState('')

  // Review workflow form state
  const [reviewActor, setReviewActor] = useState('Care Manager')
  const [reviewNotes, setReviewNotes] = useState('')
  const [followUpRec, setFollowUpRec] = useState('')
  const [reviewReason, setReviewReason] = useState('')

  // Follow-up form state
  const [followUpCareManager, setFollowUpCareManager] = useState('CM-ALICE')
  const [followUpType, setFollowUpType] = useState<FollowUpType>('PHONE_OUTREACH')
  const [scheduledAtInput, setScheduledAtInput] = useState<string>(defaultScheduleInput)
  const [scheduledTimezone, setScheduledTimezone] = useState('America/New_York')
  const [followUpDesc, setFollowUpDesc] = useState(
    'Outreach for repeat kidney labs and CKD care coordination',
  )
  const [showAllCalendar, setShowAllCalendar] = useState(false)

  const [actionPending, setActionPending] = useState(false)
  const [actionFeedback, setActionFeedback] = useState<{
    tone: 'emerald' | 'rose'
    message: string
  } | null>(null)

  const loadQueueData = useCallback(
    async (signal?: AbortSignal) => {
      setQueueLoading(true)
      setQueueError(null)
      try {
        const [summaryRes, membersRes, assignmentsRes, followUpsRes] = await Promise.all([
          fetchCareManagementSummary(undefined, signal),
          fetchCareManagementMembers(
            {
              risk_category: riskFilter || undefined,
              review_status: statusFilter || undefined,
              search: searchQuery.trim() || undefined,
              limit: 100,
              offset: 0,
            },
            signal,
          ),
          fetchAssignments(undefined, signal),
          fetchFollowUps({ limit: 200, offset: 0 }, signal),
        ])

        if (signal?.aborted) {
          return
        }
        setSummary(summaryRes)
        setMembers(membersRes.members)
        setTotalMatched(membersRes.total)

        const map: Record<string, MemberAssignmentRecord> = {}
        for (const rec of assignmentsRes.assignments) {
          map[rec.member_ref] = rec
        }
        setAssignmentsByRef(map)
        setAllFollowUps(followUpsRes.follow_ups)

        setSelectedMemberRef((prev) => {
          if (prev && membersRes.members.some((m) => m.member_ref === prev)) {
            return prev
          }
          return membersRes.members[0]?.member_ref ?? ''
        })
      } catch (err) {
        if (!signal?.aborted) {
          setQueueError(toApiClientError(err))
        }
      } finally {
        if (!signal?.aborted) {
          setQueueLoading(false)
        }
      }
    },
    [riskFilter, statusFilter, searchQuery],
  )

  useEffect(() => {
    const controller = new AbortController()
    void (async () => {
      await Promise.resolve()
      if (!controller.signal.aborted) {
        await loadQueueData(controller.signal)
      }
    })()
    return () => controller.abort()
  }, [loadQueueData])

  const loadMemberWorkbench = useCallback(
    async (memberRef: string, signal?: AbortSignal) => {
      if (!memberRef) {
        setMemberReview(null)
        setReviewHistory(null)
        return
      }
      setMemberDetailLoading(true)
      setMemberDetailError(null)
      try {
        const [revRes, histRes] = await Promise.all([
          fetchMemberReview(memberRef, signal),
          fetchMemberReviewHistory(memberRef, signal),
        ])
        if (signal?.aborted) {
          return
        }
        setMemberReview(revRes.review)
        setReviewHistory(histRes)
        setReviewNotes(revRes.review.review_notes ?? '')
        setFollowUpRec(revRes.review.follow_up_recommendation ?? '')

        const assigned = assignmentsByRef[memberRef]?.assigned_care_manager
        if (assigned) {
          setCareManagerId(assigned)
          setFollowUpCareManager(assigned)
        }
      } catch (err) {
        if (!signal?.aborted) {
          setMemberDetailError(toApiClientError(err))
        }
      } finally {
        if (!signal?.aborted) {
          setMemberDetailLoading(false)
        }
      }
    },
    [assignmentsByRef],
  )

  useEffect(() => {
    const controller = new AbortController()
    void (async () => {
      await Promise.resolve()
      if (!controller.signal.aborted) {
        await loadMemberWorkbench(selectedMemberRef, controller.signal)
      }
    })()
    return () => controller.abort()
  }, [selectedMemberRef, loadMemberWorkbench])

  const selectedMember = useMemo(
    () => members.find((m) => m.member_ref === selectedMemberRef) ?? null,
    [members, selectedMemberRef],
  )

  const selectedAssignment = selectedMemberRef
    ? assignmentsByRef[selectedMemberRef] ?? null
    : null

  const memberFollowUps = useMemo(
    () => allFollowUps.filter((f) => f.member_ref === selectedMemberRef),
    [allFollowUps, selectedMemberRef],
  )

  const upcomingFollowUpsCount = useMemo(
    () => allFollowUps.filter((f) => f.status === 'SCHEDULED').length,
    [allFollowUps],
  )

  const handleAssignCareManager = async () => {
    if (!selectedMemberRef || !careManagerId.trim()) {
      return
    }
    setActionPending(true)
    setActionFeedback(null)
    try {
      const res = await assignMemberCareManager(selectedMemberRef, {
        care_manager_id: careManagerId.trim(),
        assigned_by: assignedBy.trim() || 'Lead Care Manager',
        reason: assignmentReason.trim() || undefined,
      })
      if (res.assignment) {
        setAssignmentsByRef((prev) => ({
          ...prev,
          [selectedMemberRef]: res.assignment!,
        }))
        setFollowUpCareManager(res.assignment.assigned_care_manager ?? careManagerId.trim())
      }
      setAssignmentReason('')
      setActionFeedback({
        tone: 'emerald',
        message: `Assigned ${selectedMemberRef} to ${careManagerId.trim()}.`,
      })
    } catch (err) {
      setActionFeedback({
        tone: 'rose',
        message: toApiClientError(err).message,
      })
    } finally {
      setActionPending(false)
    }
  }

  const runReviewAction = async (
    action: 'start' | 'save' | 'complete' | 'reopen',
  ) => {
    if (!selectedMemberRef) {
      return
    }
    setActionPending(true)
    setActionFeedback(null)
    const actor = reviewActor.trim() || 'Care Manager'
    try {
      if (action === 'start') {
        await startMemberReview(selectedMemberRef, {
          actor,
          review_notes: reviewNotes.trim() || undefined,
          follow_up_recommendation: followUpRec.trim() || undefined,
          reason: reviewReason.trim() || 'Initiated care-manager review',
        })
      } else if (action === 'save') {
        await saveMemberReviewNotes(selectedMemberRef, {
          actor,
          review_notes: reviewNotes,
          follow_up_recommendation: followUpRec.trim() || undefined,
        })
      } else if (action === 'complete') {
        await completeMemberReview(selectedMemberRef, {
          actor,
          review_notes: reviewNotes.trim() || undefined,
          follow_up_recommendation: followUpRec.trim() || undefined,
          reason: reviewReason.trim() || 'Completed clinical review sign-off',
        })
      } else {
        await reopenMemberReview(selectedMemberRef, {
          actor,
          reason: reviewReason.trim() || 'Reopened review for follow-up',
          review_notes: reviewNotes.trim() || undefined,
        })
      }
      setReviewReason('')
      await Promise.all([
        loadQueueData(),
        loadMemberWorkbench(selectedMemberRef),
      ])
      setActionFeedback({
        tone: 'emerald',
        message: `Updated review state for ${selectedMemberRef}.`,
      })
    } catch (err) {
      setActionFeedback({
        tone: 'rose',
        message: toApiClientError(err).message,
      })
    } finally {
      setActionPending(false)
    }
  }

  const handleScheduleFollowUp = async () => {
    if (!selectedMemberRef || !scheduledAtInput.trim() || !followUpDesc.trim()) {
      return
    }
    setActionPending(true)
    setActionFeedback(null)
    try {
      const normalizedIso = appendTimezoneOffset(scheduledAtInput.trim(), scheduledTimezone)
      await createFollowUp({
        member_ref: selectedMemberRef,
        assigned_care_manager: followUpCareManager.trim() || 'CM-ALICE',
        scheduled_at: normalizedIso,
        timezone_name: scheduledTimezone,
        follow_up_type: followUpType,
        description: followUpDesc.trim(),
        created_by: reviewActor.trim() || 'Care Manager',
      })
      await loadQueueData()
      setActionFeedback({
        tone: 'emerald',
        message: `Scheduled ${followUpType} for ${selectedMemberRef} (${scheduledTimezone}).`,
      })
    } catch (err) {
      setActionFeedback({
        tone: 'rose',
        message: toApiClientError(err).message,
      })
    } finally {
      setActionPending(false)
    }
  }

  const handleFollowUpStatus = async (
    followUpId: string,
    mode: 'complete' | 'cancel',
  ) => {
    setActionPending(true)
    setActionFeedback(null)
    const actor = reviewActor.trim() || 'Care Manager'
    try {
      if (mode === 'complete') {
        await completeFollowUp(followUpId, {
          actor,
          notes: 'Completed during care-manager review session',
        })
      } else {
        await cancelFollowUp(followUpId, {
          actor,
          notes: 'Cancelled by care manager',
        })
      }
      await loadQueueData()
      setActionFeedback({
        tone: 'emerald',
        message: `Follow-up ${followUpId} marked as ${mode === 'complete' ? 'COMPLETED' : 'CANCELLED'}.`,
      })
    } catch (err) {
      setActionFeedback({
        tone: 'rose',
        message: toApiClientError(err).message,
      })
    } finally {
      setActionPending(false)
    }
  }

  const currentReviewStatus: CareReviewStatus =
    memberReview?.review_status ?? selectedMember?.review_status ?? 'PENDING_REVIEW'

  return (
    <AppShell
      title="Care Manager Reviews"
      subtitle="Operational 100-member care-management queue, persistent review lifecycle, follow-up scheduling, and TreeSHAP explainability"
      breadcrumbs={[{ label: 'Overview', to: '/' }, { label: 'Care Manager Reviews' }]}
      headerActions={
        <div className="flex flex-wrap items-center gap-2">
          <Link
            to="/alerts"
            className="pm-focus-ring rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-[#0F766E] hover:bg-teal-50"
          >
            Risk & eGFR Alerts
          </Link>
          <Link
            to="/patients"
            className="pm-focus-ring rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            Patient Directory
          </Link>
        </div>
      }
    >
      <div className="space-y-6">
        <GovernanceNotice />

        {/* Operational Cohort KPI Row */}
        <section aria-label="Care Management Operational KPIs">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <SummaryCard
              title="Operational Cohort"
              value={summary ? summary.total_non_test_cohort_members : '...'}
              subtitle={
                summary
                  ? `${summary.total_eligible_members_assessed} assessed • capped at 100 non-test members`
                  : 'Loading deterministic 100-member scope'
              }
              icon={UserCheck}
              accent="teal"
              badge={{ label: '100-Member Scope', tone: 'teal' }}
            />
            <SummaryCard
              title="High Risk Priority"
              value={summary ? summary.high_risk_count : '...'}
              subtitle={
                summary
                  ? `${summary.medium_risk_count} Medium • ${summary.low_risk_count} Low risk`
                  : 'Waiting for summary'
              }
              icon={ClipboardCheck}
              accent={summary && summary.high_risk_count > 0 ? 'rose' : 'sky'}
              badge={{
                label: 'Module 11 Queue',
                tone: summary && summary.high_risk_count > 0 ? 'rose' : 'sky',
              }}
            />
            <SummaryCard
              title="Active Review Queue"
              value={
                summary ? (summary.members_requiring_review_count ?? 0) : '...'
              }
              subtitle={
                summary
                  ? `${summary.members_under_review_count ?? 0} currently IN_REVIEW`
                  : 'Loading review queue counts'
              }
              icon={Clock}
              accent="amber"
              badge={{
                label: summary?.review_tracking_status ?? 'INITIALIZED',
                tone: 'amber',
              }}
            />
            <SummaryCard
              title="Completed Sign-Offs"
              value={summary ? (summary.completed_reviews_count ?? 0) : '...'}
              subtitle={`${upcomingFollowUpsCount} scheduled follow-up${upcomingFollowUpsCount === 1 ? '' : 's'}`}
              icon={CheckCircle2}
              accent="sky"
              badge={{ label: 'Persistent JSON Store', tone: 'emerald' }}
            />
          </div>
        </section>

        {actionFeedback ? (
          <div
            role="status"
            className={`rounded-xl border px-4 py-3 text-xs font-medium ${
              actionFeedback.tone === 'emerald'
                ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
                : 'border-rose-200 bg-rose-50 text-rose-900'
            }`}
          >
            {actionFeedback.message}
          </div>
        ) : null}

        {queueError ? (
          <ErrorState error={queueError} onRetry={() => void loadQueueData()} />
        ) : (
          <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
            {/* Left Column: 100-Member Priority Queue */}
            <section className="pm-card xl:col-span-5">
              <SectionHeader
                title="Prioritized Operational Queue"
                description={`Showing ${members.length} of ${totalMatched} non-test operational cohort members`}
                badge={<StatusBadge label="JSON Persistent" tone="teal" />}
              />

              <div className="border-b border-slate-100 bg-slate-50/70 p-4 space-y-3">
                <div className="relative">
                  <Search
                    className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400"
                    aria-hidden="true"
                  />
                  <input
                    type="search"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="Filter by PAT000... ID"
                    aria-label="Filter care management members"
                    className="pm-focus-ring w-full rounded-lg border border-slate-200 bg-white py-2 pl-9 pr-3 text-xs text-slate-900"
                  />
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <select
                    aria-label="Filter by risk category"
                    value={riskFilter}
                    onChange={(e) => setRiskFilter(e.target.value as '' | UserRiskCategory)}
                    className="pm-focus-ring rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-800"
                  >
                    <option value="">All Risk Tiers</option>
                    <option value="HIGH">HIGH Risk</option>
                    <option value="MEDIUM">MEDIUM Risk</option>
                    <option value="LOW">LOW Risk</option>
                  </select>
                  <select
                    aria-label="Filter by review status"
                    value={statusFilter}
                    onChange={(e) => setStatusFilter(e.target.value as '' | CareReviewStatus)}
                    className="pm-focus-ring rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-800"
                  >
                    <option value="">All Review States</option>
                    <option value="PENDING_REVIEW">PENDING_REVIEW</option>
                    <option value="IN_REVIEW">IN_REVIEW</option>
                    <option value="COMPLETED">COMPLETED</option>
                  </select>
                </div>
              </div>

              {queueLoading ? (
                <div className="p-4">
                  <SkeletonBlock rows={6} />
                </div>
              ) : members.length === 0 ? (
                <div className="p-4">
                  <EmptyState
                    title="No matching operational members"
                    description="Try clearing the risk or review-status filters."
                  />
                </div>
              ) : (
                <div className="max-h-[760px] divide-y divide-slate-100 overflow-y-auto">
                  {members.map((m) => {
                    const active = m.member_ref === selectedMemberRef
                    const assignedCm = assignmentsByRef[m.member_ref]?.assigned_care_manager
                    return (
                      <button
                        key={m.member_ref}
                        type="button"
                        onClick={() => setSelectedMemberRef(m.member_ref)}
                        className={`pm-focus-ring block w-full px-4 py-3 text-left transition ${
                          active
                            ? 'border-l-4 border-[#0F766E] bg-teal-50/70'
                            : 'hover:bg-slate-50'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <span className="font-mono text-[11px] font-semibold text-slate-500">
                              #{m.queue_priority_rank ?? '—'}
                            </span>
                            <span className="font-mono text-sm font-bold text-slate-900">
                              {m.member_ref}
                            </span>
                          </div>
                          <div className="flex items-center gap-1.5">
                            {m.risk_category ? (
                              <StatusBadge
                                label={m.risk_category}
                                tone={RISK_TONE[m.risk_category]}
                              />
                            ) : null}
                            <StatusBadge
                              label={m.review_status}
                              tone={REVIEW_TONE[m.review_status]}
                            />
                          </div>
                        </div>

                        <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
                          <span>
                            180d: <strong>{formatProb(m.horizon_180d_probability)}</strong> • 90d:{' '}
                            <strong>{formatProb(m.horizon_90d_probability)}</strong>
                          </span>
                          <span>
                            eGFR:{' '}
                            {m.latest_egfr !== null && m.latest_egfr !== undefined
                              ? `${m.latest_egfr.toFixed(1)}`
                              : 'N/A'}
                            {m.confirmed_ckd_stage ? ` • ${m.confirmed_ckd_stage}` : ''}
                          </span>
                        </div>
                        <div className="mt-1 text-[11px] text-slate-500">
                          Assigned CM: {assignedCm ?? 'Unassigned'}
                        </div>
                      </button>
                    )
                  })}
                </div>
              )}
            </section>

            {/* Right Column: Member Review Workbench, Follow-Ups & XAI */}
            <div className="space-y-6 xl:col-span-7">
              {!selectedMember ? (
                <div className="pm-card p-6">
                  <EmptyState
                    title="Select a member from the queue"
                    description="Choose any member in the 100-member operational cohort to manage assignments, review notes, follow-ups, and TreeSHAP explainability."
                  />
                </div>
              ) : (
                <>
                  {/* Selected Member Summary & Assignment */}
                  <section className="pm-card p-5 space-y-4">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <h2 className="font-mono text-lg font-bold text-slate-900">
                            {selectedMember.member_ref}
                          </h2>
                          {selectedMember.risk_category ? (
                            <StatusBadge
                              label={`${selectedMember.risk_category} Risk`}
                              tone={RISK_TONE[selectedMember.risk_category]}
                            />
                          ) : null}
                          <StatusBadge
                            label={currentReviewStatus}
                            tone={REVIEW_TONE[currentReviewStatus]}
                          />
                        </div>
                        <p className="mt-1 text-xs text-slate-600">
                          Priority Rank #{selectedMember.queue_priority_rank ?? 'N/A'} • Index:{' '}
                          {selectedMember.index_datetime.slice(0, 10)} • Confirmed Stage:{' '}
                          {selectedMember.confirmed_ckd_stage ?? 'Unconfirmed'} • Latest eGFR:{' '}
                          {selectedMember.latest_egfr !== null &&
                          selectedMember.latest_egfr !== undefined
                            ? `${selectedMember.latest_egfr.toFixed(1)} (${selectedMember.latest_egfr_category ?? 'N/A'})`
                            : 'N/A'}
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <Link
                          to={`/patients/${encodeURIComponent(selectedMember.member_ref)}`}
                          className="pm-focus-ring rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-[#0F766E] hover:bg-teal-50"
                        >
                          Patient Profile
                        </Link>
                        <Link
                          to={`/kidney-health?patient=${encodeURIComponent(selectedMember.member_ref)}`}
                          className="pm-focus-ring rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                        >
                          Kidney Labs (4 Graphs)
                        </Link>
                      </div>
                    </div>

                    {/* Assignment Row */}
                    <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4 space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-xs font-semibold uppercase tracking-wide text-slate-700">
                          Care Manager Assignment
                        </span>
                        <span className="text-xs text-slate-600">
                          Current:{' '}
                          <strong>
                            {selectedAssignment?.assigned_care_manager ?? 'Unassigned'}
                          </strong>
                          {selectedAssignment
                            ? ` (${selectedAssignment.reassignment_history.length} assignment event${selectedAssignment.reassignment_history.length === 1 ? '' : 's'})`
                            : ''}
                        </span>
                      </div>
                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                        <input
                          type="text"
                          value={careManagerId}
                          onChange={(e) => setCareManagerId(e.target.value)}
                          placeholder="Care manager ID (e.g. CM-ALICE)"
                          aria-label="Care manager identifier"
                          className="pm-focus-ring rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                        />
                        <input
                          type="text"
                          value={assignedBy}
                          onChange={(e) => setAssignedBy(e.target.value)}
                          placeholder="Assigned by"
                          aria-label="Assigned by actor"
                          className="pm-focus-ring rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                        />
                        <input
                          type="text"
                          value={assignmentReason}
                          onChange={(e) => setAssignmentReason(e.target.value)}
                          placeholder="Optional assignment reason"
                          aria-label="Assignment reason"
                          className="pm-focus-ring rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                        />
                      </div>
                      <div className="flex justify-end">
                        <button
                          type="button"
                          disabled={actionPending}
                          onClick={() => void handleAssignCareManager()}
                          className="pm-focus-ring inline-flex items-center gap-1.5 rounded-lg bg-[#0B1B34] px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
                        >
                          <UserCheck className="h-3.5 w-3.5" aria-hidden="true" />
                          Assign Care Manager
                        </button>
                      </div>
                    </div>
                  </section>

                  {/* Persistent Review Workflow & Notes */}
                  <section className="pm-card p-5 space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <h3 className="text-sm font-bold text-slate-900">
                          Persistent Clinical Review & Sign-Off
                        </h3>
                        <p className="text-xs text-slate-500">
                          All review transitions and notes persist across backend restarts.
                        </p>
                      </div>
                      {memberDetailLoading ? (
                        <StatusBadge label="Syncing..." tone="slate" />
                      ) : null}
                    </div>

                    {memberDetailError ? (
                      <ErrorState
                        error={memberDetailError}
                        onRetry={() => void loadMemberWorkbench(selectedMemberRef)}
                      />
                    ) : (
                      <>
                        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                          <label className="text-xs font-medium text-slate-700">
                            Acting Care Manager
                            <input
                              type="text"
                              value={reviewActor}
                              onChange={(e) => setReviewActor(e.target.value)}
                              className="pm-focus-ring mt-1 w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                            />
                          </label>
                          <label className="text-xs font-medium text-slate-700">
                            Follow-Up Recommendation
                            <input
                              type="text"
                              value={followUpRec}
                              onChange={(e) => setFollowUpRec(e.target.value)}
                              placeholder="e.g. Repeat BMP + UACR in 30 days"
                              className="pm-focus-ring mt-1 w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                            />
                          </label>
                        </div>

                        <label className="block text-xs font-medium text-slate-700">
                          Review Notes
                          <textarea
                            rows={3}
                            value={reviewNotes}
                            onChange={(e) => setReviewNotes(e.target.value)}
                            placeholder="Document outreach findings, lab verification, and care coordination notes..."
                            className="pm-focus-ring mt-1 w-full rounded-lg border border-slate-200 bg-white p-2.5 text-xs text-slate-900"
                          />
                        </label>

                        <label className="block text-xs font-medium text-slate-700">
                          Transition Reason (optional)
                          <input
                            type="text"
                            value={reviewReason}
                            onChange={(e) => setReviewReason(e.target.value)}
                            placeholder="Reason for start, completion, or reopening"
                            className="pm-focus-ring mt-1 w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                          />
                        </label>

                        <div className="flex flex-wrap items-center gap-2 pt-1">
                          {(currentReviewStatus === 'PENDING_REVIEW' ||
                            currentReviewStatus === 'NOT_INITIALIZED') && (
                            <button
                              type="button"
                              disabled={actionPending}
                              onClick={() => void runReviewAction('start')}
                              className="pm-focus-ring inline-flex items-center gap-1.5 rounded-lg bg-[#0F766E] px-3 py-1.5 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-50"
                            >
                              <ClipboardCheck className="h-3.5 w-3.5" aria-hidden="true" />
                              Start Review
                            </button>
                          )}

                          {currentReviewStatus === 'IN_REVIEW' && (
                            <>
                              <button
                                type="button"
                                disabled={actionPending}
                                onClick={() => void runReviewAction('save')}
                                className="pm-focus-ring inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-50"
                              >
                                <Save className="h-3.5 w-3.5" aria-hidden="true" />
                                Save Review Notes
                              </button>
                              <button
                                type="button"
                                disabled={actionPending}
                                onClick={() => void runReviewAction('complete')}
                                className="pm-focus-ring inline-flex items-center gap-1.5 rounded-lg bg-[#0F766E] px-3 py-1.5 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-50"
                              >
                                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                                Complete Review
                              </button>
                            </>
                          )}

                          {currentReviewStatus === 'COMPLETED' && (
                            <button
                              type="button"
                              disabled={actionPending}
                              onClick={() => void runReviewAction('reopen')}
                              className="pm-focus-ring inline-flex items-center gap-1.5 rounded-lg border border-amber-300 bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-900 hover:bg-amber-100 disabled:opacity-50"
                            >
                              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                              Reopen Review
                            </button>
                          )}
                        </div>
                      </>
                    )}
                  </section>

                  {/* Review Audit History */}
                  <section className="pm-card p-5 space-y-3">
                    <div className="flex items-center justify-between gap-2">
                      <h3 className="text-sm font-bold text-slate-900">Review History</h3>
                      <span className="text-xs text-slate-500">
                        {reviewHistory ? `${reviewHistory.event_count} audit events` : ''}
                      </span>
                    </div>
                    {!reviewHistory || reviewHistory.history.length === 0 ? (
                      <EmptyState
                        title="No review history recorded yet"
                        description="Review state transitions, clinical notes, and sign-off events appear here automatically once initiated."
                      />
                    ) : (
                      <ul className="space-y-2.5">
                        {reviewHistory.history.map((entry) => (
                          <li
                            key={entry.event_id}
                            className="rounded-lg border border-slate-200 bg-slate-50/70 p-3 text-xs"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span className="font-semibold text-slate-900">
                                {entry.action} ({entry.previous_status} → {entry.new_status})
                              </span>
                              <span className="tabular-nums text-[11px] text-slate-500">
                                {new Date(entry.timestamp_utc).toLocaleString()} • {entry.actor}
                              </span>
                            </div>
                            {entry.review_notes ? (
                              <p className="mt-1 text-slate-700">Notes: {entry.review_notes}</p>
                            ) : null}
                            {entry.reason ? (
                              <p className="mt-0.5 text-[11px] text-slate-500">
                                Reason: {entry.reason}
                              </p>
                            ) : null}
                          </li>
                        ))}
                      </ul>
                    )}
                  </section>

                  {/* Timezone-Aware Follow-Up Scheduling & Calendar */}
                  <section className="pm-card p-5 space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <CalendarClock className="h-4 w-4 text-[#0F766E]" aria-hidden="true" />
                        <h3 className="text-sm font-bold text-slate-900">
                          Timezone-Aware Follow-Up Scheduling
                        </h3>
                      </div>
                      <button
                        type="button"
                        onClick={() => setShowAllCalendar((prev) => !prev)}
                        className="pm-focus-ring rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      >
                        {showAllCalendar
                          ? `Show ${selectedMemberRef} Only`
                          : `View All Cohort Follow-Ups (${allFollowUps.length})`}
                      </button>
                    </div>

                    <div className="grid grid-cols-1 gap-3 rounded-lg border border-slate-200 bg-slate-50/70 p-4 sm:grid-cols-2">
                      <label className="text-xs font-medium text-slate-700">
                        Care Manager
                        <input
                          type="text"
                          value={followUpCareManager}
                          onChange={(e) => setFollowUpCareManager(e.target.value)}
                          className="pm-focus-ring mt-1 w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                        />
                      </label>
                      <label className="text-xs font-medium text-slate-700">
                        Follow-Up Type
                        <select
                          value={followUpType}
                          onChange={(e) => setFollowUpType(e.target.value as FollowUpType)}
                          className="pm-focus-ring mt-1 w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                        >
                          {FOLLOW_UP_TYPES.map((item) => (
                            <option key={item.value} value={item.value}>
                              {item.label}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className="text-xs font-medium text-slate-700">
                        Scheduled Date &amp; Time
                        <input
                          type="datetime-local"
                          value={scheduledAtInput}
                          onChange={(e) => setScheduledAtInput(e.target.value)}
                          className="pm-focus-ring mt-1 w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                        />
                      </label>
                      <label className="text-xs font-medium text-slate-700">
                        IANA Timezone
                        <select
                          value={scheduledTimezone}
                          onChange={(e) => setScheduledTimezone(e.target.value)}
                          className="pm-focus-ring mt-1 w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                        >
                          {TIMEZONES.map((tz) => (
                            <option key={tz} value={tz}>
                              {tz}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className="text-xs font-medium text-slate-700 sm:col-span-2">
                        Follow-Up Instructions
                        <input
                          type="text"
                          value={followUpDesc}
                          onChange={(e) => setFollowUpDesc(e.target.value)}
                          className="pm-focus-ring mt-1 w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                        />
                      </label>
                      <div className="sm:col-span-2 flex justify-end">
                        <button
                          type="button"
                          disabled={actionPending}
                          onClick={() => void handleScheduleFollowUp()}
                          className="pm-focus-ring inline-flex items-center gap-1.5 rounded-lg bg-[#0369A1] px-3 py-1.5 text-xs font-semibold text-white hover:bg-sky-800 disabled:opacity-50"
                        >
                          <CalendarClock className="h-3.5 w-3.5" aria-hidden="true" />
                          Schedule Follow-Up
                        </button>
                      </div>
                    </div>

                    {(showAllCalendar ? allFollowUps : memberFollowUps).length === 0 ? (
                      <EmptyState
                        title="No follow-ups scheduled"
                        description="Schedule a timezone-aware outreach, lab coordination, or care-plan review above."
                      />
                    ) : (
                      <div className="space-y-2.5">
                        {(showAllCalendar ? allFollowUps : memberFollowUps).map((fu) => (
                          <div
                            key={fu.follow_up_id}
                            className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white p-3 text-xs"
                          >
                            <div>
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="font-mono font-semibold text-slate-900">
                                  {fu.member_ref}
                                </span>
                                <StatusBadge
                                  label={fu.follow_up_type}
                                  tone="sky"
                                />
                                <StatusBadge
                                  label={fu.status}
                                  tone={
                                    fu.status === 'COMPLETED'
                                      ? 'emerald'
                                      : fu.status === 'CANCELLED'
                                        ? 'slate'
                                        : 'amber'
                                  }
                                />
                              </div>
                              <p className="mt-1 text-slate-700">{fu.description}</p>
                              <p className="mt-0.5 text-[11px] text-slate-500">
                                Scheduled: {fu.scheduled_at} ({fu.scheduled_timezone}) • UTC:{' '}
                                {fu.scheduled_at_utc} • CM: {fu.assigned_care_manager}
                              </p>
                            </div>
                            {fu.status === 'SCHEDULED' ? (
                              <div className="flex items-center gap-2">
                                <button
                                  type="button"
                                  disabled={actionPending}
                                  onClick={() => void handleFollowUpStatus(fu.follow_up_id, 'complete')}
                                  className="pm-focus-ring rounded border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-[11px] font-semibold text-emerald-800 hover:bg-emerald-100"
                                >
                                  Mark Completed
                                </button>
                                <button
                                  type="button"
                                  disabled={actionPending}
                                  onClick={() => void handleFollowUpStatus(fu.follow_up_id, 'cancel')}
                                  className="pm-focus-ring rounded border border-slate-200 bg-slate-50 px-2.5 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-100"
                                >
                                  Cancel
                                </button>
                              </div>
                            ) : null}
                          </div>
                        ))}
                      </div>
                    )}
                  </section>

                  {/* Explainable AI Panel */}
                  <ExplainableAiPanel memberRef={selectedMember.member_ref} />
                </>
              )}
            </div>
          </div>
        )}
      </div>
    </AppShell>
  )
}
