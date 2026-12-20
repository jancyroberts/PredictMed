import {
  Activity,
  Bot,
  CheckCircle2,
  FlaskConical,
  GitBranch,
  Play,
  ShieldCheck,
  Sparkles,
  XCircle,
} from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'

import { GovernanceNotice } from '../components/common/GovernanceNotice'
import { SectionHeader } from '../components/common/SectionHeader'
import { SkeletonBlock } from '../components/common/SkeletonBlock'
import { StatusBadge, type StatusBadgeTone } from '../components/common/StatusBadge'
import { EmptyState, ErrorState } from '../components/common/StatusBanner'
import { SummaryCard } from '../components/common/SummaryCard'
import { AppShell } from '../components/layout/AppShell'
import {
  fetchAgentExperiments,
  fetchAgentStrategies,
  fetchAgentWorkflowEvents,
  fetchAgentWorkflowHealth,
  fetchAgentWorkflows,
  fetchMlflowOverview,
  runAgentWorkflow,
  runCandidateExperiment,
  submitAgentWorkflowReview,
} from '../services/agentService'
import { type ApiClientError, toApiClientError } from '../services/api'
import type {
  AgentStrategiesResponse,
  CandidateExperimentResult,
  MlflowOverviewResponse,
  MlflowRunOverviewItem,
  WorkflowEventsResponse,
  WorkflowHealthResponse,
  WorkflowHumanReviewActionPayload,
  WorkflowListResponse,
  WorkflowStatusResponse,
} from '../types/api'

function workflowStateTone(state: string): StatusBadgeTone {
  if (state === 'WORKFLOW_COMPLETED') return 'emerald'
  if (state === 'FAILED' || state === 'CANCELLED') return 'rose'
  if (state === 'HUMAN_REVIEW_PENDING' || state === 'INTERRUPTED') return 'amber'
  return 'sky'
}

function approvalTone(status: string): StatusBadgeTone {
  if (status === 'APPROVED_FOR_EXPERIMENT') return 'emerald'
  if (status === 'REJECTED') return 'rose'
  if (status === 'HUMAN_REVIEW_PENDING' || status === 'VALIDATION_PENDING') return 'amber'
  return 'slate'
}

function formatPrimaryMetrics(metrics: Record<string, number>): string {
  const entries = Object.entries(metrics)
  if (entries.length === 0) return 'No recorded metrics'
  return entries
    .slice(0, 3)
    .map(([k, v]) => `${k}=${v.toFixed(4)}`)
    .join(' • ')
}

export function AgentActivity() {
  const [health, setHealth] = useState<WorkflowHealthResponse | null>(null)
  const [workflows, setWorkflows] = useState<WorkflowListResponse | null>(null)
  const [experiments, setExperiments] = useState<CandidateExperimentResult[]>([])
  const [strategiesMeta, setStrategiesMeta] = useState<AgentStrategiesResponse | null>(null)
  const [mlflowOverview, setMlflowOverview] = useState<MlflowOverviewResponse | null>(null)

  const [selectedWorkflowId, setSelectedWorkflowId] = useState<string>('')
  const [workflowEvents, setWorkflowEvents] = useState<WorkflowEventsResponse | null>(null)
  const [eventsLoading, setEventsLoading] = useState(false)

  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<ApiClientError | null>(null)

  // Manual safe workflow execution controls (never runs automatically on load)
  const [runModule, setRunModule] = useState<'module11' | 'module13'>('module11')
  const [runHorizon, setRunHorizon] = useState<90 | 180>(180)
  const [runModelFamily, setRunModelFamily] = useState<string>('xgboost')
  const [runLoading, setRunLoading] = useState(false)

  // Human review controls
  const [reviewerId, setReviewerId] = useState('reviewer_team_lead')
  const [reviewDecision, setReviewDecision] =
    useState<WorkflowHumanReviewActionPayload['decision']>('approved_for_experiment')
  const [reviewNotes, setReviewNotes] = useState(
    'Reviewed validation metrics and leakage checks; keep serving models frozen.',
  )
  const [actionLoading, setActionLoading] = useState(false)
  const [actionBanner, setActionBanner] = useState<{
    tone: 'emerald' | 'rose'
    text: string
  } | null>(null)

  const loadWorkspace = useCallback(async (signal?: AbortSignal) => {
    setLoading(true)
    setError(null)
    try {
      const [hRes, wfRes, expRes, stratRes, mlRes] = await Promise.allSettled([
        fetchAgentWorkflowHealth(signal),
        fetchAgentWorkflows({ limit: 50 }, signal),
        fetchAgentExperiments({ limit: 50 }, signal),
        fetchAgentStrategies(signal),
        fetchMlflowOverview(signal),
      ])

      if (signal?.aborted) return

      if (hRes.status === 'fulfilled') {
        setHealth(hRes.value)
      } else if (wfRes.status === 'rejected') {
        setError(toApiClientError(wfRes.reason))
      }

      if (wfRes.status === 'fulfilled') {
        setWorkflows(wfRes.value)
        if (wfRes.value.workflows.length > 0) {
          setSelectedWorkflowId((prev) => prev || wfRes.value.workflows[0].workflow_id)
        }
      }
      if (expRes.status === 'fulfilled') {
        setExperiments(expRes.value.experiments)
      }
      if (stratRes.status === 'fulfilled') {
        setStrategiesMeta(stratRes.value)
      }
      if (mlRes.status === 'fulfilled') {
        setMlflowOverview(mlRes.value)
      }
    } catch (err) {
      if (!signal?.aborted) {
        setError(toApiClientError(err))
      }
    } finally {
      if (!signal?.aborted) {
        setLoading(false)
      }
    }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    void (async () => {
      await Promise.resolve()
      if (!controller.signal.aborted) {
        await loadWorkspace(controller.signal)
      }
    })()
    return () => controller.abort()
  }, [loadWorkspace])

  const loadEvents = useCallback(async (workflowId: string, signal?: AbortSignal) => {
    if (!workflowId) {
      setWorkflowEvents(null)
      return
    }
    setEventsLoading(true)
    try {
      const ev = await fetchAgentWorkflowEvents(workflowId, signal)
      if (!signal?.aborted) {
        setWorkflowEvents(ev)
      }
    } catch {
      if (!signal?.aborted) {
        setWorkflowEvents(null)
      }
    } finally {
      if (!signal?.aborted) {
        setEventsLoading(false)
      }
    }
  }, [])

  useEffect(() => {
    if (!selectedWorkflowId) return
    const controller = new AbortController()
    void (async () => {
      await Promise.resolve()
      if (!controller.signal.aborted) {
        await loadEvents(selectedWorkflowId, controller.signal)
      }
    })()
    return () => controller.abort()
  }, [selectedWorkflowId, loadEvents])

  const workflowItems = useMemo(() => workflows?.workflows ?? [], [workflows])
  const selectedWorkflow: WorkflowStatusResponse | null = useMemo(
    () => workflowItems.find((w) => w.workflow_id === selectedWorkflowId) ?? null,
    [workflowItems, selectedWorkflowId],
  )

  const mlflowParentRuns = useMemo(
    () => (mlflowOverview?.feature_selection_runs ?? []).filter((r) => !r.parent_run_id),
    [mlflowOverview],
  )
  const mlflowCandidateRuns = useMemo(
    () => (mlflowOverview?.feature_selection_runs ?? []).filter((r) => Boolean(r.parent_run_id)),
    [mlflowOverview],
  )

  // Group MLflow candidates by workflow_id for baseline vs candidate comparison
  const mlflowWorkflowGroups = useMemo(() => {
    const groups = new Map<
      string,
      {
        workflowId: string
        parent: MlflowRunOverviewItem | null
        baseline: MlflowRunOverviewItem | null
        candidates: MlflowRunOverviewItem[]
      }
    >()
    for (const run of mlflowParentRuns) {
      const wfId = run.workflow_id ?? run.run_id
      groups.set(wfId, { workflowId: wfId, parent: run, baseline: null, candidates: [] })
    }
    for (const cand of mlflowCandidateRuns) {
      const wfId = cand.workflow_id ?? cand.parent_run_id ?? 'unknown'
      const entry = groups.get(wfId) ?? {
        workflowId: wfId,
        parent: null,
        baseline: null,
        candidates: [],
      }
      if (cand.selection_method === 'baseline_complete_contract') {
        entry.baseline = cand
      }
      entry.candidates.push(cand)
      groups.set(wfId, entry)
    }
    return Array.from(groups.values())
  }, [mlflowParentRuns, mlflowCandidateRuns])

  const kpiStats = useMemo(() => {
    const orchestratedTotal = health?.total_workflows ?? workflowItems.length
    const orchestratedCompleted = workflowItems.filter(
      (w) => w.current_state === 'WORKFLOW_COMPLETED',
    ).length
    const orchestratedRunning = health?.active_workflows ?? 0
    const orchestratedFailed =
      workflowItems.filter((w) => w.current_state === 'FAILED' || w.interrupted).length ||
      (health?.interrupted_workflows ?? 0)
    const orchestratedPending = workflowItems.filter(
      (w) =>
        w.current_state === 'HUMAN_REVIEW_PENDING' ||
        w.human_review?.review_status === 'HUMAN_REVIEW_PENDING' ||
        w.human_review?.review_status === 'REVIEW_ACKNOWLEDGED_PENDING_APPROVAL',
    ).length

    const mlflowParentsFinished = mlflowParentRuns.filter((r) => r.status === 'FINISHED').length
    const mlflowParentsRunning = mlflowParentRuns.filter((r) => r.status === 'RUNNING').length
    const mlflowParentsFailed = mlflowParentRuns.filter(
      (r) => r.status === 'FAILED' || r.status === 'KILLED',
    ).length
    const mlflowPendingCount = mlflowCandidateRuns.filter(
      (r) => r.approval_status === 'VALIDATION_PENDING' || r.reviewer_decision === 'pending_review',
    ).length

    return {
      totalExecutions: orchestratedTotal + mlflowParentRuns.length,
      orchestratedTotal,
      mlflowTotal: mlflowParentRuns.length,
      completed: orchestratedCompleted + mlflowParentsFinished,
      running: orchestratedRunning + mlflowParentsRunning,
      failedOrInterrupted: orchestratedFailed + mlflowParentsFailed,
      experimentsCount: experiments.length + mlflowCandidateRuns.length,
      pendingApprovals: orchestratedPending > 0 ? orchestratedPending : mlflowPendingCount,
      orchestratedPending,
      mlflowPendingCount,
    }
  }, [health, workflowItems, experiments, mlflowParentRuns, mlflowCandidateRuns])

  const allowedFamiliesForSelectedModule = useMemo(() => {
    return (
      strategiesMeta?.supported_modules?.[runModule]?.allowed_model_families ??
      (runModule === 'module11'
        ? ['logistic_regression', 'random_forest', 'xgboost']
        : ['hist_gradient_boosting', 'random_forest', 'ridge'])
    )
  }, [strategiesMeta, runModule])

  const handleModuleChange = (mod: 'module11' | 'module13') => {
    setRunModule(mod)
    const defFam =
      strategiesMeta?.supported_modules?.[mod]?.default_model_family ??
      (mod === 'module11' ? 'xgboost' : 'hist_gradient_boosting')
    setRunModelFamily(defFam)
  }

  const handleRunWorkflow = async () => {
    setRunLoading(true)
    setActionBanner(null)
    try {
      const created = await runAgentWorkflow({
        target_module: runModule,
        target_horizon_days: runHorizon,
        model_family: runModelFamily,
        n_splits: 3,
      })
      setSelectedWorkflowId(created.workflow_id)
      await Promise.all([loadWorkspace(), loadEvents(created.workflow_id)])
      setActionBanner({
        tone: 'emerald',
        text: `Executed workflow ${created.workflow_id} (${created.current_state}). Recommended candidate awaits explicit human review.`,
      })
    } catch (err) {
      setActionBanner({ tone: 'rose', text: toApiClientError(err).message })
    } finally {
      setRunLoading(false)
    }
  }

  const handleSubmitReview = async () => {
    if (!selectedWorkflow || !reviewerId.trim() || !reviewNotes.trim()) return
    setActionLoading(true)
    setActionBanner(null)
    try {
      const updated = await submitAgentWorkflowReview(selectedWorkflow.workflow_id, {
        reviewer_id: reviewerId.trim(),
        decision: reviewDecision,
        notes: reviewNotes.trim(),
      })
      await Promise.all([loadWorkspace(), loadEvents(updated.workflow_id)])
      setActionBanner({
        tone: 'emerald',
        text: `Recorded review decision '${reviewDecision}' on ${updated.workflow_id}. Serving models remain unchanged.`,
      })
    } catch (err) {
      setActionBanner({ tone: 'rose', text: toApiClientError(err).message })
    } finally {
      setActionLoading(false)
    }
  }

  const handleRunExperiment = async () => {
    if (!selectedWorkflow?.recommended_candidate_id) return
    setActionLoading(true)
    setActionBanner(null)
    try {
      const exp = await runCandidateExperiment({
        workflow_id: selectedWorkflow.workflow_id,
        candidate_id: selectedWorkflow.recommended_candidate_id,
      })
      await loadWorkspace()
      setActionBanner({
        tone: 'emerald',
        text: `Recorded experimental evaluation ${exp.experiment_id} (${exp.decision}; auto_registered_for_serving=${String(exp.auto_registered_for_serving)}).`,
      })
    } catch (err) {
      setActionBanner({ tone: 'rose', text: toApiClientError(err).message })
    } finally {
      setActionLoading(false)
    }
  }

  return (
    <AppShell
      title="Agent Activity & Governance Workspace"
      subtitle="Modules 15–17 feature-selection orchestration, MLflow experiment telemetry, and human approval gates"
      breadcrumbs={[{ label: 'Overview', to: '/' }, { label: 'Agent Activity' }]}
      headerActions={
        <div className="flex flex-wrap items-center gap-2">
          <Link
            to="/ckd-risk-insights"
            className="pm-focus-ring rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-[#0369A1] hover:bg-sky-50"
          >
            CKD Risk &amp; Insights
          </Link>
          <Link
            to="/alerts"
            className="pm-focus-ring rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-[#0F766E] hover:bg-teal-50"
          >
            Risk Alerts Queue (100)
          </Link>
        </div>
      }
    >
      <div className="space-y-6">
        <GovernanceNotice />

        {actionBanner ? (
          <div
            role="status"
            className={`rounded-xl border px-4 py-3 text-xs font-medium ${
              actionBanner.tone === 'emerald'
                ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
                : 'border-rose-200 bg-rose-50 text-rose-900'
            }`}
          >
            {actionBanner.text}
          </div>
        ) : null}

        {/* 1. AGENT EXECUTION OVERVIEW */}
        <section aria-label="Agent Execution Overview" className="space-y-4">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <SummaryCard
              title="Total Executions"
              value={loading ? '...' : kpiStats.totalExecutions}
              subtitle={`${kpiStats.orchestratedTotal} orchestrated • ${kpiStats.mlflowTotal} MLflow`}
              icon={Activity}
              accent="teal"
            />
            <SummaryCard
              title="Completed Workflows"
              value={loading ? '...' : kpiStats.completed}
              subtitle="Verified runs (no auto-promotion)"
              icon={CheckCircle2}
              accent="teal"
            />
            <SummaryCard
              title="Running Workflows"
              value={loading ? '...' : kpiStats.running}
              subtitle="Active in orchestrator / MLflow"
              icon={Bot}
              accent="sky"
            />
            <SummaryCard
              title="Failed / Interrupted"
              value={loading ? '...' : kpiStats.failedOrInterrupted}
              subtitle="Audited failures or halts"
              icon={XCircle}
              accent={kpiStats.failedOrInterrupted > 0 ? 'amber' : 'slate'}
            />
            <SummaryCard
              title="FS Experiments"
              value={loading ? '...' : kpiStats.experimentsCount}
              subtitle={`${experiments.length} M17 comparisons • ${mlflowCandidateRuns.length} MLflow`}
              icon={FlaskConical}
              accent="sky"
            />
            <SummaryCard
              title="Pending Approvals"
              value={loading ? '...' : kpiStats.pendingApprovals}
              subtitle="Human review required"
              icon={ShieldCheck}
              accent={kpiStats.pendingApprovals > 0 ? 'amber' : 'slate'}
            />
          </div>

          <div className="pm-card">
            <SectionHeader
              title="1. Agent Execution Overview & Orchestrator Health"
              description="Live orchestration persistence (Module 16) paired with MLflow tracking diagnostics (Module 14/15)"
              badge={
                health ? (
                  <StatusBadge
                    label={health.orchestrator_ready ? 'Orchestrator Ready' : 'Degraded'}
                    tone={health.orchestrator_ready ? 'emerald' : 'amber'}
                    dot
                  />
                ) : undefined
              }
            />
            {loading ? (
              <div className="p-5">
                <SkeletonBlock rows={2} />
              </div>
            ) : error ? (
              <div className="p-5">
                <ErrorState error={error} onRetry={() => void loadWorkspace()} />
              </div>
            ) : (
              <div className="grid grid-cols-1 gap-4 p-5 sm:grid-cols-2 lg:grid-cols-4 text-xs">
                <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3.5">
                  <div className="font-medium text-slate-500">Orchestration Storage</div>
                  <div className="mt-1 text-sm font-semibold text-slate-900">
                    {health?.storage_backend ?? 'Unavailable'}
                  </div>
                  <div className="mt-0.5 text-[11px] text-slate-500">
                    {health?.persistence_mode ?? '—'}
                  </div>
                </div>
                <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3.5">
                  <div className="font-medium text-slate-500">MLflow Server Inspection</div>
                  <div className="mt-1 text-sm font-semibold text-slate-900">
                    {mlflowOverview?.mlflow_available ? 'Connected (:5000)' : 'Unavailable'}
                  </div>
                  <div className="mt-0.5 text-[11px] text-slate-500">
                    {mlflowOverview?.mlflow_available
                      ? `${mlflowOverview.experiments.length} experiments • ${mlflowOverview.recent_runs.length} runs`
                      : (mlflowOverview?.degraded_reason ?? 'Non-fatal tracking fallback')}
                  </div>
                </div>
                <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3.5">
                  <div className="font-medium text-slate-500">Supported Targets</div>
                  <div className="mt-1 text-sm font-semibold text-slate-900">
                    {(health?.supported_modules ?? ['module11', 'module13']).join(' • ')}
                  </div>
                  <div className="mt-0.5 text-[11px] text-slate-500">
                    Horizons: {(health?.supported_horizons ?? [90, 180]).join('d, ')}d
                  </div>
                </div>
                <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3.5">
                  <div className="font-medium text-slate-500">Governance Policy</div>
                  <div className="mt-1 text-sm font-semibold text-slate-900">
                    Human-Gated Promotion
                  </div>
                  <div className="mt-0.5 text-[11px] text-slate-500">
                    Serving models remain frozen until explicit sign-off
                  </div>
                </div>
              </div>
            )}
          </div>
        </section>

        {/* 2. FEATURE SELECTION AGENT ACTIVITY */}
        <section className="pm-card">
          <SectionHeader
            title="2. Feature Selection Agent Activity (Module 15)"
            description="Deterministic candidate generation on training/validation partitions only; locked test splits are strictly excluded"
            badge={
              <StatusBadge
                label={`${strategiesMeta?.strategies.length ?? 6} Strategies`}
                tone="teal"
              />
            }
          />
          <div className="space-y-5 p-5">
            {/* Available strategies + manual bounded workflow execution */}
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
              <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4 lg:col-span-6">
                <div className="flex items-center gap-1.5 text-xs font-bold text-slate-800">
                  <Sparkles className="h-4 w-4 text-[#0F766E]" />
                  <span>Available Selection Strategies</span>
                </div>
                <div className="mt-2.5 flex flex-wrap gap-1.5">
                  {(strategiesMeta?.strategies ?? [
                    'baseline_complete_contract',
                    'correlation_based_selection',
                    'missingness_based_filtering',
                    'redundancy_reduction',
                    'model_based_feature_importance',
                    'combined_feature_selection',
                  ]).map((strat) => (
                    <span
                      key={strat}
                      className="rounded-md border border-slate-200 bg-white px-2.5 py-1 font-mono text-[11px] text-slate-700"
                    >
                      {strat}
                    </span>
                  ))}
                </div>
              </div>

              <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4 lg:col-span-6">
                <div className="text-xs font-bold text-slate-800">
                  Execute Feature-Selection Workflow (On-Demand)
                </div>
                <p className="mt-0.5 text-[11px] text-slate-600">
                  Runs Module 16 orchestrated feature selection against permitted train/validation splits.
                </p>
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <select
                    aria-label="Target module"
                    value={runModule}
                    onChange={(e) => handleModuleChange(e.target.value as 'module11' | 'module13')}
                    className="pm-focus-ring rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-800"
                  >
                    <option value="module11">module11 (CKD Risk)</option>
                    <option value="module13">module13 (eGFR Forecast)</option>
                  </select>
                  <select
                    aria-label="Prediction horizon"
                    value={runHorizon}
                    onChange={(e) => setRunHorizon(Number(e.target.value) as 90 | 180)}
                    className="pm-focus-ring rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-800"
                  >
                    <option value={90}>90-day horizon</option>
                    <option value={180}>180-day horizon</option>
                  </select>
                  <select
                    aria-label="Model family"
                    value={runModelFamily}
                    onChange={(e) => setRunModelFamily(e.target.value)}
                    className="pm-focus-ring rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-800"
                  >
                    {allowedFamiliesForSelectedModule.map((fam) => (
                      <option key={fam} value={fam}>
                        {fam}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    disabled={runLoading}
                    onClick={() => void handleRunWorkflow()}
                    className="pm-focus-ring inline-flex items-center gap-1.5 rounded-lg bg-[#0F766E] px-3 py-1.5 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-50"
                  >
                    <Play className="h-3.5 w-3.5" aria-hidden="true" />
                    {runLoading ? 'Executing Workflow...' : 'Run Feature-Selection Workflow'}
                  </button>
                </div>
              </div>
            </div>

            {/* Persisted + MLflow Feature-Selection Candidates Table */}
            {workflowItems.length === 0 && mlflowCandidateRuns.length === 0 ? (
              <EmptyState
                title="No feature-selection candidate records executed yet"
                description="Use 'Run Feature-Selection Workflow' above or run a controlled Module 15/16 workflow to populate candidate subsets, validation metrics, and subset SHA-256 hashes."
              />
            ) : (
              <div className="overflow-x-auto rounded-lg border border-slate-200">
                <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                  <thead className="bg-slate-50 font-semibold uppercase tracking-wide text-slate-600">
                    <tr>
                      <th className="px-4 py-2.5">Workflow</th>
                      <th className="px-4 py-2.5">Candidate</th>
                      <th className="px-4 py-2.5">Strategy</th>
                      <th className="px-4 py-2.5">Features (Selected / Original)</th>
                      <th className="px-4 py-2.5">Recorded Validation Results</th>
                      <th className="px-4 py-2.5">Subset / Contract Hash</th>
                      <th className="px-4 py-2.5">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 bg-white">
                    {workflowItems.flatMap((wf) =>
                      wf.ranked_candidates.map((cand) => (
                        <tr key={`orch-${wf.workflow_id}-${cand.candidate_id}`} className="hover:bg-slate-50/70">
                          <td className="px-4 py-2.5 font-mono font-semibold text-slate-900">
                            {wf.workflow_id}
                          </td>
                          <td className="px-4 py-2.5 font-mono text-slate-800">{cand.candidate_id}</td>
                          <td className="px-4 py-2.5 text-slate-700">{cand.strategy}</td>
                          <td className="tabular-nums px-4 py-2.5 text-slate-700">
                            {cand.feature_count} / {wf.target_module === 'module11' ? 55 : 67}
                          </td>
                          <td className="tabular-nums px-4 py-2.5 text-slate-800">
                            {cand.validation_primary_metric_name}:{' '}
                            {cand.validation_primary_metric_value !== null
                              ? cand.validation_primary_metric_value.toFixed(4)
                              : 'N/A'}
                          </td>
                          <td className="px-4 py-2.5 font-mono text-[11px] text-slate-500">
                            {cand.feature_subset_sha256.slice(0, 14)}…
                          </td>
                          <td className="px-4 py-2.5">
                            <StatusBadge label={cand.approval_status} tone={approvalTone(cand.approval_status)} />
                          </td>
                        </tr>
                      )),
                    )}
                    {mlflowCandidateRuns.map((run) => (
                      <tr key={`mlf-${run.run_id}`} className="hover:bg-slate-50/70">
                        <td className="px-4 py-2.5 font-mono font-semibold text-slate-900">
                          {run.workflow_id ?? 'MLflow Run'}
                        </td>
                        <td className="px-4 py-2.5 font-mono text-slate-800">
                          {run.candidate_id ?? run.run_name ?? run.run_id.slice(0, 8)}
                        </td>
                        <td className="px-4 py-2.5 text-slate-700">{run.selection_method ?? '—'}</td>
                        <td className="tabular-nums px-4 py-2.5 text-slate-700">
                          {run.feature_count ?? '—'} / {run.original_feature_count ?? '—'}
                        </td>
                        <td className="tabular-nums px-4 py-2.5 text-slate-800">
                          {formatPrimaryMetrics(run.metrics)}
                        </td>
                        <td className="px-4 py-2.5 font-mono text-[11px] text-slate-500">
                          {run.feature_subset_sha256
                            ? `${run.feature_subset_sha256.slice(0, 14)}…`
                            : '—'}
                        </td>
                        <td className="px-4 py-2.5">
                          <StatusBadge
                            label={run.approval_status ?? run.status}
                            tone={approvalTone(run.approval_status ?? run.status)}
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </section>

        {/* 3. RECENT WORKFLOW EXECUTIONS */}
        <section className="pm-card">
          <SectionHeader
            title="3. Recent Workflow Executions (Module 16 Orchestrator)"
            description="Select any workflow row below to inspect its persisted execution events, stage history, and review gate"
            badge={
              <StatusBadge
                label={`${workflowItems.length} Orchestrated`}
                tone={workflowItems.length > 0 ? 'sky' : 'slate'}
              />
            }
          />
          {loading ? (
            <div className="p-5">
              <SkeletonBlock rows={3} />
            </div>
          ) : workflowItems.length === 0 ? (
            <div className="p-5">
              <EmptyState
                title="No Module 16 orchestrated workflows executed yet"
                description="Historical MLflow feature-selection runs are visible in Sections 2 and 4. Trigger an orchestrated workflow above to persist stateful Module 16 workflow & event records."
              />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                <thead className="bg-slate-50 font-semibold uppercase tracking-wide text-slate-600">
                  <tr>
                    <th className="px-4 py-3">Workflow ID</th>
                    <th className="px-4 py-3">Type / Model</th>
                    <th className="px-4 py-3">Target &amp; Horizon</th>
                    <th className="px-4 py-3">Execution Status</th>
                    <th className="px-4 py-3">Created / Completed</th>
                    <th className="px-4 py-3">MLflow Run Ref</th>
                    <th className="px-4 py-3">Review Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 bg-white">
                  {workflowItems.map((wf) => {
                    const isSelected = wf.workflow_id === selectedWorkflowId
                    return (
                      <tr
                        key={wf.workflow_id}
                        onClick={() => setSelectedWorkflowId(wf.workflow_id)}
                        className={`cursor-pointer transition ${
                          isSelected ? 'bg-teal-50/70' : 'hover:bg-slate-50/70'
                        }`}
                      >
                        <td className="px-4 py-3 font-mono font-semibold text-slate-900">
                          {wf.workflow_id}
                        </td>
                        <td className="px-4 py-3 text-slate-700">
                          Feature Selection ({wf.model_family})
                        </td>
                        <td className="px-4 py-3 text-slate-700">
                          {wf.target_module} • {wf.target_horizon_days}d ({wf.task_type})
                        </td>
                        <td className="px-4 py-3">
                          <StatusBadge
                            label={wf.current_state}
                            tone={workflowStateTone(wf.current_state)}
                          />
                        </td>
                        <td className="tabular-nums px-4 py-3 text-slate-500">
                          <div>{new Date(wf.created_at_utc).toLocaleString()}</div>
                          {wf.completed_at_utc ? (
                            <div className="text-[11px] text-emerald-700">
                              Done: {new Date(wf.completed_at_utc).toLocaleString()}
                            </div>
                          ) : null}
                        </td>
                        <td className="px-4 py-3 font-mono text-[11px] text-slate-600">
                          {wf.mlflow_orchestration_run_id
                            ? wf.mlflow_orchestration_run_id.slice(0, 12)
                            : 'Local JSON only'}
                        </td>
                        <td className="px-4 py-3">
                          <StatusBadge
                            label={wf.human_review?.review_status ?? 'Not initialized'}
                            tone={approvalTone(wf.human_review?.review_status ?? '')}
                          />
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* 4. MLFLOW EXPERIMENTS */}
        <section className="pm-card">
          <SectionHeader
            title="4. MLflow Experiments & Registered Models"
            description="Live read-only inspection from configured MLflow tracking server (no automated model promotion)"
            badge={
              <StatusBadge
                label={mlflowOverview?.mlflow_available ? 'MLflow Live' : 'MLflow Offline'}
                tone={mlflowOverview?.mlflow_available ? 'emerald' : 'amber'}
                dot
              />
            }
          />
          {!mlflowOverview || !mlflowOverview.mlflow_available ? (
            <div className="p-5">
              <EmptyState
                title="MLflow tracking telemetry unavailable"
                description={
                  mlflowOverview?.degraded_reason ??
                  'Start the MLflow service to inspect recorded experiments, runs, and model versions.'
                }
              />
            </div>
          ) : (
            <div className="space-y-4 p-5">
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-4">
                {mlflowOverview.experiments.map((exp) => (
                  <div
                    key={exp.experiment_id}
                    className="rounded-lg border border-slate-200 bg-slate-50/70 p-3.5 text-xs"
                  >
                    <div className="font-semibold text-slate-900 truncate" title={exp.name}>
                      {exp.name}
                    </div>
                    <div className="mt-1 flex items-center justify-between text-slate-600">
                      <span>ID: {exp.experiment_id}</span>
                      <span className="tabular-nums font-bold text-[#0F766E]">
                        {exp.run_count} runs
                      </span>
                    </div>
                  </div>
                ))}
              </div>

              {mlflowOverview.registered_models.length > 0 ? (
                <div className="rounded-lg border border-slate-200 bg-slate-50/40 p-3.5 text-xs">
                  <div className="font-bold text-slate-800 mb-2">
                    Frozen Registered Models in MLflow Registry
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {mlflowOverview.registered_models.map((rm) => (
                      <span
                        key={rm.name}
                        className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-white px-2.5 py-1 font-mono text-[11px] text-slate-800"
                      >
                        <GitBranch className="h-3 w-3 text-[#0369A1]" />
                        {rm.name}
                        {rm.latest_versions[0] ? ` (v${rm.latest_versions[0].version})` : ''}
                      </span>
                    ))}
                  </div>
                </div>
              ) : null}

              {mlflowOverview.recent_runs.length > 0 ? (
                <div className="max-h-72 overflow-auto rounded-lg border border-slate-200">
                  <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                    <thead className="sticky top-0 bg-slate-50 font-semibold uppercase tracking-wide text-slate-600">
                      <tr>
                        <th className="px-4 py-2">Experiment</th>
                        <th className="px-4 py-2">Run Name</th>
                        <th className="px-4 py-2">Run ID</th>
                        <th className="px-4 py-2">Status</th>
                        <th className="px-4 py-2">Key Recorded Metrics</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 bg-white">
                      {mlflowOverview.recent_runs.slice(0, 15).map((r) => (
                        <tr key={r.run_id} className="hover:bg-slate-50/70">
                          <td className="px-4 py-2 text-slate-700">{r.experiment_name}</td>
                          <td className="px-4 py-2 font-mono text-slate-900">
                            {r.run_name ?? 'unnamed'}
                          </td>
                          <td className="px-4 py-2 font-mono text-[11px] text-slate-500">
                            {r.run_id.slice(0, 12)}
                          </td>
                          <td className="px-4 py-2">
                            <StatusBadge
                              label={r.status}
                              tone={r.status === 'FINISHED' ? 'emerald' : 'amber'}
                            />
                          </td>
                          <td className="tabular-nums px-4 py-2 text-slate-700">
                            {formatPrimaryMetrics(r.metrics)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : null}
            </div>
          )}
        </section>

        {/* 5. CANDIDATE COMPARISON (MODULE 17 + MLFLOW VALIDATION BASELINES) */}
        <section className="pm-card">
          <SectionHeader
            title="5. Candidate Comparison vs Full-Feature Baseline (Module 17)"
            description="Validation comparison only; experimental candidates remain non-production and never overwrite frozen clinical baselines"
            badge={
              <StatusBadge
                label={`${experiments.length} M17 Runs`}
                tone={experiments.length > 0 ? 'sky' : 'slate'}
              />
            }
          />
          <div className="space-y-4 p-5">
            {experiments.length === 0 && mlflowWorkflowGroups.length === 0 ? (
              <EmptyState
                title="No baseline-vs-candidate comparisons recorded yet"
                description="Module 17 candidate experiment evaluations execute only after explicit human approval of a recommended candidate."
              />
            ) : (
              <>
                {experiments.length > 0 ? (
                  <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                    {experiments.map((exp) => (
                      <article
                        key={exp.experiment_id}
                        className="rounded-lg border border-slate-200 bg-slate-50/70 p-4 text-xs space-y-2"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-mono font-bold text-slate-900">
                            {exp.experiment_id}
                          </span>
                          <StatusBadge
                            label={exp.decision}
                            tone={exp.decision === 'CANDIDATE_COMPETITIVE' ? 'emerald' : 'amber'}
                          />
                        </div>
                        <p className="text-slate-600">
                          Workflow <span className="font-mono">{exp.workflow_id}</span> •{' '}
                          {exp.target_module} ({exp.target_horizon_days}d • {exp.model_family})
                        </p>
                        {exp.baseline_results && exp.experimental_results ? (
                          <div className="grid grid-cols-2 gap-2 rounded border border-slate-200 bg-white p-2.5">
                            <div>
                              <div className="text-[11px] font-semibold text-slate-500">
                                Baseline ({exp.baseline_results.feature_count} features)
                              </div>
                              <div className="mt-0.5 font-mono text-slate-800">
                                {formatPrimaryMetrics(exp.baseline_results.validation_metrics)}
                              </div>
                            </div>
                            <div>
                              <div className="text-[11px] font-semibold text-slate-500">
                                Candidate ({exp.experimental_results.feature_count} features)
                              </div>
                              <div className="mt-0.5 font-mono text-slate-800">
                                {formatPrimaryMetrics(exp.experimental_results.validation_metrics)}
                              </div>
                            </div>
                          </div>
                        ) : null}
                        <p className="text-slate-700">{exp.decision_rationale}</p>
                        <p className="text-[11px] text-slate-500">
                          Completed without production promotion (auto_registered_for_serving: false) •
                          MLflow Run: {exp.mlflow_run_id ?? 'None'}
                        </p>
                      </article>
                    ))}
                  </div>
                ) : null}

                {mlflowWorkflowGroups.length > 0 ? (
                  <div className="space-y-3">
                    <h3 className="text-xs font-bold uppercase tracking-wide text-slate-600">
                      MLflow Recorded Baseline vs Subset Validation Summaries
                    </h3>
                    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                      {mlflowWorkflowGroups.map((grp) => (
                        <div
                          key={grp.workflowId}
                          className="rounded-lg border border-slate-200 bg-slate-50/70 p-4 text-xs space-y-2"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-mono font-bold text-slate-900">
                              {grp.workflowId}
                            </span>
                            <StatusBadge
                              label="Validation Only (Not Promoted)"
                              tone="sky"
                            />
                          </div>
                          {grp.baseline ? (
                            <p className="text-slate-700">
                              <strong>Baseline ({grp.baseline.feature_count} features):</strong>{' '}
                              <span className="font-mono">{formatPrimaryMetrics(grp.baseline.metrics)}</span>
                            </p>
                          ) : null}
                          <div className="text-[11px] text-slate-600">
                            {grp.candidates.length} candidate subsets recorded •{' '}
                            {grp.parent ? `Parent Run: ${grp.parent.run_id.slice(0, 12)}` : ''}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                ) : null}
              </>
            )}
          </div>
        </section>

        {/* 6. HUMAN APPROVAL AND GOVERNANCE */}
        <section className="pm-card">
          <SectionHeader
            title="6. Human Approval and Governance"
            description="Explicit human review gates; experimental approvals authorize evaluation only and never promote models to production"
          />
          <div className="space-y-4 p-5 text-xs">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded-lg border border-amber-200 bg-amber-50/60 p-3">
                <div className="font-semibold text-amber-900">Pending Approval</div>
                <div className="tabular-nums mt-1 text-lg font-bold text-amber-950">
                  {kpiStats.pendingApprovals}
                </div>
              </div>
              <div className="rounded-lg border border-emerald-200 bg-emerald-50/60 p-3">
                <div className="font-semibold text-emerald-900">Approved Experiment</div>
                <div className="tabular-nums mt-1 text-lg font-bold text-emerald-950">
                  {
                    workflowItems.filter(
                      (w) => w.human_review?.review_status === 'APPROVED_FOR_EXPERIMENT',
                    ).length
                  }
                </div>
              </div>
              <div className="rounded-lg border border-rose-200 bg-rose-50/60 p-3">
                <div className="font-semibold text-rose-900">Rejected Experiment</div>
                <div className="tabular-nums mt-1 text-lg font-bold text-rose-950">
                  {
                    workflowItems.filter((w) => w.human_review?.review_status === 'REJECTED')
                      .length
                  }
                </div>
              </div>
              <div className="rounded-lg border border-sky-200 bg-sky-50/60 p-3">
                <div className="font-semibold text-sky-900">Completed (No Promotion)</div>
                <div className="tabular-nums mt-1 text-lg font-bold text-sky-950">
                  {
                    experiments.filter((e) => !e.auto_registered_for_serving).length
                  }
                </div>
              </div>
            </div>

            {selectedWorkflow ? (
              <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-bold text-slate-900">
                    Review Gate for Workflow: <span className="font-mono">{selectedWorkflow.workflow_id}</span>
                  </span>
                  <StatusBadge
                    label={selectedWorkflow.human_review?.review_status ?? selectedWorkflow.current_state}
                    tone={approvalTone(selectedWorkflow.human_review?.review_status ?? '')}
                  />
                </div>
                {selectedWorkflow.current_state === 'HUMAN_REVIEW_PENDING' ? (
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                    <input
                      type="text"
                      aria-label="Reviewer identifier"
                      value={reviewerId}
                      onChange={(e) => setReviewerId(e.target.value)}
                      placeholder="Reviewer ID"
                      className="pm-focus-ring rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                    />
                    <select
                      aria-label="Human review decision"
                      value={reviewDecision}
                      onChange={(e) =>
                        setReviewDecision(
                          e.target.value as WorkflowHumanReviewActionPayload['decision'],
                        )
                      }
                      className="pm-focus-ring rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                    >
                      <option value="approved_for_experiment">
                        Approve for Experiment (No Serving Promotion)
                      </option>
                      <option value="acknowledged_pending">
                        Acknowledge (Keep Pending Approval)
                      </option>
                      <option value="rejected">Reject Candidate</option>
                    </select>
                    <input
                      type="text"
                      aria-label="Review decision notes"
                      value={reviewNotes}
                      onChange={(e) => setReviewNotes(e.target.value)}
                      placeholder="Approval rationale"
                      className="pm-focus-ring rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                    />
                    <div className="sm:col-span-3 flex justify-end">
                      <button
                        type="button"
                        disabled={actionLoading}
                        onClick={() => void handleSubmitReview()}
                        className="pm-focus-ring rounded-lg bg-[#0B1B34] px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
                      >
                        Submit Human Review Decision
                      </button>
                    </div>
                  </div>
                ) : selectedWorkflow.human_review?.review_status === 'APPROVED_FOR_EXPERIMENT' &&
                  selectedWorkflow.recommended_candidate_id ? (
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-slate-700">
                      Candidate{' '}
                      <strong className="font-mono">
                        {selectedWorkflow.recommended_candidate_id}
                      </strong>{' '}
                      approved by <strong>{selectedWorkflow.human_review.reviewer_id ?? 'reviewer'}</strong>.
                    </span>
                    <button
                      type="button"
                      disabled={actionLoading}
                      onClick={() => void handleRunExperiment()}
                      className="pm-focus-ring rounded-lg bg-[#0369A1] px-3 py-1.5 text-xs font-semibold text-white hover:bg-sky-800 disabled:opacity-50"
                    >
                      Run Approved Module 17 Comparison
                    </button>
                  </div>
                ) : (
                  <p className="text-slate-600">
                    Recorded review note: {selectedWorkflow.human_review?.reviewer_notes ?? 'None'}
                  </p>
                )}
              </div>
            ) : (
              <p className="text-slate-600">
                Select an orchestrated workflow in Section 3 (or inspect MLflow candidate statuses above) to review governance decisions.
              </p>
            )}
          </div>
        </section>

        {/* 7. SELECTED WORKFLOW DETAILS AND EVENT HISTORY */}
        <section className="pm-card">
          <SectionHeader
            title={
              selectedWorkflow
                ? `7. Selected Workflow Details & Event History: ${selectedWorkflow.workflow_id}`
                : '7. Selected Workflow Details & Event History'
            }
            description={
              selectedWorkflow
                ? `Execution ID: ${selectedWorkflow.execution_id ?? 'N/A'} • MLflow Run: ${selectedWorkflow.mlflow_orchestration_run_id ?? 'None'} • Contract SHA: ${selectedWorkflow.feature_contract_sha256.slice(0, 12)}…`
                : 'Choose a workflow row in Section 3 to inspect stages, failures, and persisted events'
            }
            badge={
              selectedWorkflow ? (
                <StatusBadge
                  label={selectedWorkflow.current_state}
                  tone={workflowStateTone(selectedWorkflow.current_state)}
                />
              ) : undefined
            }
          />
          {!selectedWorkflow ? (
            <div className="p-5">
              <EmptyState
                title="No orchestrated workflow selected"
                description="Once an orchestrated workflow exists and is selected above, its execution stages, failure diagnostics, and audit events display here."
              />
            </div>
          ) : (
            <div className="space-y-4 p-5">
              {selectedWorkflow.errors.length > 0 ? (
                <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-900">
                  <strong>Failure Diagnostics:</strong> {selectedWorkflow.errors.join(' | ')}
                </div>
              ) : null}

              {selectedWorkflow.state_history.length > 0 ? (
                <div className="flex flex-wrap items-center gap-2 text-[11px]">
                  <span className="font-bold text-slate-600 uppercase">Execution Stages:</span>
                  {selectedWorkflow.state_history.map((st, idx) => (
                    <span
                      key={`${st.to_state}-${idx}`}
                      className="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 font-mono text-slate-800"
                    >
                      {st.to_state}
                    </span>
                  ))}
                </div>
              ) : null}

              {eventsLoading ? (
                <SkeletonBlock rows={3} />
              ) : !workflowEvents || workflowEvents.events.length === 0 ? (
                <EmptyState
                  title="No workflow event log entries found"
                  description="Structured stage transition events are recorded during workflow execution."
                />
              ) : (
                <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200 px-4 py-2 text-xs">
                  {workflowEvents.events.map((ev) => (
                    <li
                      key={ev.event_id}
                      className="flex flex-wrap items-center justify-between gap-2 py-2.5"
                    >
                      <div>
                        <span className="font-mono font-semibold text-slate-900">
                          {ev.event_type}
                        </span>{' '}
                        <span className="text-slate-500">({ev.stage})</span>
                        <p className="mt-0.5 text-slate-700">{ev.message}</p>
                      </div>
                      <span className="tabular-nums text-[11px] text-slate-500">
                        {new Date(ev.timestamp_utc).toLocaleString()}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </section>
      </div>
    </AppShell>
  )
}
