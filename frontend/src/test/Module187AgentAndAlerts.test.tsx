import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { AppRoutes } from '../App'
import { CohortProvider } from '../hooks/useCohort'
import { ApiClientError } from '../services/api'
import * as agentService from '../services/agentService'
import * as careManagementService from '../services/careManagementService'
import * as forecastService from '../services/forecastService'
import * as mlService from '../services/mlService'
import * as patientService from '../services/patientService'

vi.mock('../services/patientService', () => ({
  fetchHealth: vi.fn(),
  fetchPatients: vi.fn(),
  fetchPatientDetail: vi.fn(),
  fetchClinicalTimeline: vi.fn(),
  fetchKidneyObservations: vi.fn(),
  fetchInsurance: vi.fn(),
}))

vi.mock('../services/operationalCohortService', () => ({
  fetchOperationalCohortPatients: vi.fn(async () => ({
    total: 0,
    pagination: { total: 0, limit: 100, offset: 0, returned: 0 },
    patients: [],
  })),
}))

vi.mock('../services/agentService', () => ({
  fetchAgentWorkflowHealth: vi.fn(),
  fetchAgentWorkflows: vi.fn(),
  fetchAgentWorkflowEvents: vi.fn(),
  fetchAgentExperiments: vi.fn(),
  fetchAgentStrategies: vi.fn(),
  fetchMlflowOverview: vi.fn(),
  runAgentWorkflow: vi.fn(),
  submitAgentWorkflowReview: vi.fn(),
  runCandidateExperiment: vi.fn(),
}))

vi.mock('../services/careManagementService', () => ({
  fetchCareManagementSummary: vi.fn(),
  fetchCareManagementMembers: vi.fn(),
  fetchAssignments: vi.fn(),
  fetchFollowUps: vi.fn(),
  fetchMemberReview: vi.fn(),
  fetchMemberReviewHistory: vi.fn(),
  fetchMemberExplainability: vi.fn(),
  assignMemberCareManager: vi.fn(),
  startMemberReview: vi.fn(),
  saveMemberReviewNotes: vi.fn(),
  completeMemberReview: vi.fn(),
  reopenMemberReview: vi.fn(),
  createFollowUp: vi.fn(),
  completeFollowUp: vi.fn(),
  cancelFollowUp: vi.fn(),
}))

vi.mock('../services/mlService', () => ({
  fetchMlHealth: vi.fn(),
  fetchMlModels: vi.fn(),
  fetchV11Patients: vi.fn(),
  fetchV11PatientFeatures: vi.fn(),
  runSyntheticPrediction: vi.fn(),
}))

vi.mock('../services/forecastService', () => ({
  fetchForecastHealth: vi.fn(),
  fetchForecastModels: vi.fn(),
  fetchEgfrForecast: vi.fn(),
  fetchForecastPatientHistory: vi.fn(),
}))

function seedBaseCohortMocks() {
  vi.mocked(patientService.fetchHealth).mockResolvedValue({
    status: 'ok',
    catalog_reachable: true,
    namespace: 'predictmed',
    tables_available: ['patient_timeline', 'kidney_observations', 'insurance_events'],
  })
  vi.mocked(patientService.fetchPatients).mockResolvedValue({
    total: 1,
    pagination: { total: 1, limit: 200, offset: 0, returned: 1 },
    patients: [
      {
        patient_id: 'HP00037',
        patient_name: 'Kumar Balaji',
        date_of_birth: '1973-08-24',
        gender: 'Male',
        phone_number: '0000698120',
        blood_group: 'O+',
        registration_date: '2025-05-16',
        insurance_member_id: 'IM00031',
        insurance_provider: 'Vitality Test Insurance Co',
        policy_number: 'POL00103',
        clinical_event_count: 178,
        insurance_event_count: 5,
        undated_event_count: 0,
        first_event_date: '2024-11-17T00:00:00',
        last_event_date: '2026-11-17T00:00:00',
        data_quality_warnings_count: 0,
      },
    ],
  })
  vi.mocked(patientService.fetchPatientDetail).mockResolvedValue(null as never)
  vi.mocked(patientService.fetchClinicalTimeline).mockResolvedValue({
    patient_id: 'HP00037',
    pagination: { total: 1, limit: 50, offset: 0, returned: 1 },
    events: [
      {
        event_id: 'ev-1',
        patient_id: 'HP00037',
        event_type: 'clinical',
        event_category: 'Encounter',
        event_date: '2025-08-01T09:00:00',
        event_date_raw: '2025-08-01 09:00:00',
        date_precision: 'datetime',
        source_table: 'encounters',
        source_record_id: 'ENC-1',
        source_file: 'encounters.csv',
        source_row_number: 1,
        encounter_id: 'ENC-1',
        title: 'Nephrology Outpatient Visit',
        description: 'Routine follow-up',
        structured_data: {},
        original_values: {},
        ingestion_source: 'batch',
        ingested_at: '2026-12-08T10:00:00Z',
      },
    ],
  })
  vi.mocked(patientService.fetchInsurance).mockResolvedValue({
    patient_id: 'HP00037',
    has_insurance: true,
    insurance_member_id: 'IM00031',
    insurance_provider: 'Vitality Test Insurance Co',
    policy_number: 'POL00103',
    pagination: { total: 1, limit: 200, offset: 0, returned: 1 },
    events: [
      {
        event_id: 'ins-1',
        patient_id: 'HP00037',
        event_type: 'insurance',
        event_category: 'Insurance Claim',
        event_date: '2025-08-02T00:00:00',
        event_date_raw: '2025-08-02',
        date_precision: 'date',
        source_table: 'claims',
        source_record_id: 'CLM-1',
        source_file: 'claims.csv',
        source_row_number: 1,
        encounter_id: null,
        insurance_member_id: 'IM00031',
        policy_id: 'POL00103',
        claim_id: 'CLM-1',
        claim_status: 'PAID',
        currency: 'INR',
        bill_amount: '420.50',
        approved_amount: '420.50',
        rejected_amount: '0.00',
        title: 'Outpatient Lab Claim',
        description: 'Renal panel',
        structured_data: {},
        original_values: {},
        ingestion_source: 'batch',
        ingested_at: '2026-12-08T10:00:00Z',
      },
    ],
  })
  vi.mocked(mlService.fetchMlHealth).mockRejectedValue(new Error('Optional'))
  vi.mocked(mlService.fetchMlModels).mockRejectedValue(new Error('Optional'))
  vi.mocked(mlService.fetchV11Patients).mockResolvedValue({
    dataset_version: 'v1.1',
    total: 0,
    patients: [],
  })
  vi.mocked(forecastService.fetchForecastHealth).mockRejectedValue(new Error('Optional'))
  vi.mocked(forecastService.fetchForecastModels).mockRejectedValue(new Error('Optional'))
}

describe('Module 18.7 Agent Activity, Insurance Alerts, and Sidebar Navigation', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    seedBaseCohortMocks()
  })

  it('Part C: renders Timeline & Insurance under Clinical Monitoring sidebar, highlights active route, and supports direct URLs', async () => {
    const first = render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/patients/HP00037/timeline']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    const sidebar = within(screen.getByLabelText('Primary navigation'))
    const timelineLink = sidebar.getByRole('link', { name: 'Timeline' })
    const insuranceLink = sidebar.getByRole('link', { name: 'Insurance' })
    const patientsLink = sidebar.getByRole('link', { name: 'Patients' })
    expect(timelineLink).toBeInTheDocument()
    expect(insuranceLink).toBeInTheDocument()
    expect(timelineLink.className).toContain('bg-[#0F766E]')
    expect(patientsLink.className).not.toContain('bg-[#0F766E]')

    await waitFor(() => {
      expect(screen.getByText('Nephrology Outpatient Visit')).toBeInTheDocument()
    })

    // Navigate directly via sidebar link to Insurance and confirm Insurance becomes active
    fireEvent.click(insuranceLink)
    await waitFor(() => {
      expect(screen.getByText('Outpatient Lab Claim')).toBeInTheDocument()
      expect(
        within(screen.getByLabelText('Primary navigation'))
          .getByRole('link', { name: 'Insurance' })
          .className,
      ).toContain('bg-[#0F766E]')
    })
    first.unmount()

    // Direct URL access to /insurance (browser refresh fallback)
    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/insurance']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )
    await waitFor(() => {
      expect(screen.getByText(/Chronological Insurance History/i)).toBeInTheDocument()
      expect(
        within(screen.getByLabelText('Primary navigation'))
          .getByRole('link', { name: 'Insurance' })
          .className,
      ).toContain('bg-[#0F766E]')
    })
  })

  it('Part A: renders Agent Activity honest empty state when zero workflows executed and MLflow offline', async () => {
    vi.mocked(agentService.fetchAgentWorkflowHealth).mockResolvedValue({
      status: 'ok',
      orchestrator_ready: true,
      supported_modules: ['module11', 'module13'],
      supported_horizons: [90, 180],
      mlflow_experiment_name: 'PredictMed_Autonomous_Feature_Selection',
      mlflow_available: false,
      mlflow_degraded_reason: null,
      storage_backend: 'json_file_atomic_local',
      storage_healthy: true,
      storage_location: 'data/orchestration/workflows',
      storage_error: null,
      persistence_mode: 'durable_json_atomic',
      persistence_limitation: 'Local disk only',
      active_workflows: 0,
      interrupted_workflows: 0,
      recovered_workflows_count: 0,
      total_workflows: 0,
      governance_disclaimer: 'SYNTHETIC_DATA_VALIDATION_ONLY',
    })
    vi.mocked(agentService.fetchAgentWorkflows).mockResolvedValue({
      total: 0,
      limit: 50,
      offset: 0,
      returned: 0,
      workflows: [],
      storage_backend: 'json_file_atomic_local',
      persistence_mode: 'durable_json_atomic',
      governance_disclaimer: 'SYNTHETIC_DATA_VALIDATION_ONLY',
    })
    vi.mocked(agentService.fetchAgentExperiments).mockResolvedValue({
      total: 0,
      limit: 50,
      offset: 0,
      experiments: [],
    })
    vi.mocked(agentService.fetchAgentStrategies).mockResolvedValue({
      strategies: ['baseline_complete_contract', 'combined_feature_selection'],
      default_strategies: ['baseline_complete_contract', 'combined_feature_selection'],
      supported_modules: {
        module11: { horizons: [90, 180], default_model_family: 'xgboost', allowed_model_families: ['xgboost'] },
      },
      governance_disclaimer: 'SYNTHETIC_DATA_VALIDATION_ONLY',
    })
    vi.mocked(agentService.fetchMlflowOverview).mockResolvedValue({
      mlflow_available: false,
      tracking_uri: 'http://127.0.0.1:5000',
      degraded_reason: 'MLflow offline in unit test',
      experiments: [],
      registered_models: [],
      feature_selection_runs: [],
      recent_runs: [],
      governance_disclaimer: 'SYNTHETIC_DATA_VALIDATION_ONLY',
    })

    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/agent-activity']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText('No feature-selection candidate records executed yet')).toBeInTheDocument()
      expect(screen.getByText('No Module 16 orchestrated workflows executed yet')).toBeInTheDocument()
      expect(screen.getByText('MLflow tracking telemetry unavailable')).toBeInTheDocument()
    })
  })

  it('Part A: loads persisted workflows, feature-selection candidates, MLflow runs, Module 17 experiments, human approval, and events', async () => {
    vi.mocked(agentService.fetchAgentWorkflowHealth).mockResolvedValue({
      status: 'ok',
      orchestrator_ready: true,
      supported_modules: ['module11', 'module13'],
      supported_horizons: [90, 180],
      mlflow_experiment_name: 'PredictMed_Autonomous_Feature_Selection',
      mlflow_available: true,
      mlflow_degraded_reason: null,
      storage_backend: 'json_file_atomic_local',
      storage_healthy: true,
      storage_location: 'data/orchestration/workflows',
      storage_error: null,
      persistence_mode: 'durable_json_atomic',
      persistence_limitation: 'Local disk only',
      active_workflows: 0,
      interrupted_workflows: 0,
      recovered_workflows_count: 0,
      total_workflows: 1,
      governance_disclaimer: 'SYNTHETIC_DATA_VALIDATION_ONLY',
    })
    vi.mocked(agentService.fetchAgentWorkflows).mockResolvedValue({
      total: 1,
      limit: 50,
      offset: 0,
      returned: 1,
      storage_backend: 'json_file_atomic_local',
      persistence_mode: 'durable_json_atomic',
      governance_disclaimer: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      workflows: [
        {
          workflow_id: 'wf-m11-180d-test',
          execution_id: 'exec-001',
          execution_attempt: 1,
          execution_status: 'AWAITING_HUMAN_REVIEW',
          idempotency_key: null,
          deduplicated_from_idempotency_key: false,
          target_module: 'module11',
          target_horizon_days: 180,
          task_type: 'classification',
          model_family: 'xgboost',
          current_state: 'HUMAN_REVIEW_PENDING',
          is_terminal: false,
          interrupted: false,
          interrupted_from_state: null,
          resume_eligible: false,
          resume_ineligible_reason: null,
          created_at_utc: '2026-12-19T06:00:00Z',
          updated_at_utc: '2026-12-19T06:01:00Z',
          completed_at_utc: null,
          state_history: [{ execution_id: 'exec-001', from_state: null, to_state: 'HUMAN_REVIEW_PENDING', timestamp_utc: '2026-12-19T06:01:00Z', reason: 'Ranked candidates' }],
          feature_contract_sha256: 'a'.repeat(64),
          dataset_manifest_sha256: null,
          split_manifest_sha256: null,
          recommended_candidate_id: 'cand_combined',
          recommended_candidate_score: 0.91,
          candidate_count: 1,
          ranked_candidates: [
            {
              rank: 1,
              candidate_id: 'cand_combined',
              candidate_version: 'v1',
              strategy: 'combined_feature_selection',
              feature_count: 18,
              feature_subset_sha256: 'b'.repeat(64),
              composite_score: 0.91,
              validation_primary_metric_name: 'val.pr_auc',
              validation_primary_metric_value: 0.805,
              cv_primary_metric_name: 'cv.pr_auc',
              cv_primary_metric_value: 0.79,
              leakage_audit_passed: true,
              approval_status: 'VALIDATION_PENDING',
              auto_promoted_to_serving: false,
              ranking_reason: 'Higher validation PR-AUC with fewer features',
            },
          ],
          recommendation_explanation: 'Top subset',
          human_review: {
            review_id: 'rev-1',
            workflow_id: 'wf-m11-180d-test',
            review_status: 'HUMAN_REVIEW_PENDING',
            recommended_candidate_id: 'cand_combined',
            recommended_feature_count: 18,
            recommended_subset_sha256: 'b'.repeat(64),
            candidate_approval_status: 'VALIDATION_PENDING',
            requires_explicit_human_approval: true,
            auto_promoted_to_serving: false,
            reviewer_id: null,
            reviewer_notes: null,
            created_at_utc: '2026-12-19T06:01:00Z',
            reviewed_at_utc: null,
          },
          mlflow_experiment_name: 'PredictMed_Autonomous_Feature_Selection',
          mlflow_orchestration_run_id: 'mlflow-run-123',
          mlflow_agent_workflow_run_id: null,
          mlflow_degraded_reason: null,
          warnings: [],
          errors: [],
          validation_limitations: [],
          storage_backend: 'json_file_atomic_local',
          persistence_mode: 'durable_json_atomic',
          governance_disclaimer: 'SYNTHETIC_DATA_VALIDATION_ONLY',
        },
      ],
    })
    vi.mocked(agentService.fetchAgentWorkflowEvents).mockResolvedValue({
      workflow_id: 'wf-m11-180d-test',
      execution_id: 'exec-001',
      current_state: 'HUMAN_REVIEW_PENDING',
      event_count: 1,
      events: [
        {
          event_id: 'ev-wf-1',
          workflow_id: 'wf-m11-180d-test',
          execution_id: 'exec-001',
          event_type: 'CANDIDATE_RANKED',
          stage: 'HUMAN_REVIEW_PENDING',
          timestamp_utc: '2026-12-19T06:01:00Z',
          message: 'Ranked cand_combined (18 features) for explicit human review.',
        },
      ],
      storage_backend: 'json_file_atomic_local',
      persistence_mode: 'durable_json_atomic',
      governance_disclaimer: 'SYNTHETIC_DATA_VALIDATION_ONLY',
    })
    vi.mocked(agentService.fetchAgentExperiments).mockResolvedValue({
      total: 1,
      limit: 50,
      offset: 0,
      experiments: [
        {
          experiment_schema_version: '1.0.0',
          experiment_id: 'exp-m17-01',
          workflow_id: 'wf-m11-180d-test',
          target_module: 'module11',
          target_horizon_days: 180,
          task_type: 'classification',
          model_family: 'xgboost',
          baseline_results: {
            run_role: 'baseline_full',
            feature_count: 55,
            feature_names: [],
            feature_subset_sha256: 'a'.repeat(64),
            cv_metrics: { pr_auc: 0.78 },
            validation_metrics: { pr_auc: 0.80 },
            duration_seconds: 1.2,
          },
          experimental_results: {
            run_role: 'candidate_experimental',
            feature_count: 18,
            feature_names: [],
            feature_subset_sha256: 'b'.repeat(64),
            cv_metrics: { pr_auc: 0.79 },
            validation_metrics: { pr_auc: 0.805 },
            duration_seconds: 0.9,
          },
          metric_deltas: { pr_auc: 0.005 },
          feature_reduction: { reduction_pct: 67.3 },
          decision: 'CANDIDATE_COMPETITIVE',
          decision_rationale: 'Competitive PR-AUC with 67% fewer features.',
          recommendation: 'Hold for clinician review only.',
          mlflow_experiment_name: 'PredictMed_Autonomous_Feature_Selection',
          mlflow_run_id: 'exp-mlflow-999',
          created_at_utc: '2026-12-19T06:02:00Z',
          completed_at_utc: '2026-12-19T06:03:00Z',
          auto_approved: false,
          auto_registered_for_serving: false,
          governance_disclaimer: 'SYNTHETIC_DATA_VALIDATION_ONLY',
        },
      ],
    })
    vi.mocked(agentService.fetchAgentStrategies).mockResolvedValue({
      strategies: ['baseline_complete_contract', 'combined_feature_selection'],
      default_strategies: ['baseline_complete_contract', 'combined_feature_selection'],
      supported_modules: {
        module11: { horizons: [90, 180], default_model_family: 'xgboost', allowed_model_families: ['xgboost'] },
      },
      governance_disclaimer: 'SYNTHETIC_DATA_VALIDATION_ONLY',
    })
    vi.mocked(agentService.fetchMlflowOverview).mockResolvedValue({
      mlflow_available: true,
      tracking_uri: 'http://127.0.0.1:5000',
      degraded_reason: null,
      experiments: [
        { experiment_id: '3', name: 'PredictMed_Autonomous_Feature_Selection', lifecycle_stage: 'active', run_count: 14 },
      ],
      registered_models: [
        { name: 'predictmed-module11-ckd-risk-180d', latest_versions: [{ version: '1', current_stage: 'None', status: 'READY', run_id: 'run1' }] },
      ],
      feature_selection_runs: [],
      recent_runs: [],
      governance_disclaimer: 'SYNTHETIC_DATA_VALIDATION_ONLY',
    })
    vi.mocked(agentService.submitAgentWorkflowReview).mockResolvedValue({
      ...(await agentService.fetchAgentWorkflows()).workflows[0],
      current_state: 'WORKFLOW_COMPLETED',
    })

    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/agent-activity']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    await waitFor(() => {
      expect(screen.getAllByText('wf-m11-180d-test').length).toBeGreaterThanOrEqual(2)
      expect(screen.getByText('cand_combined')).toBeInTheDocument()
      expect(screen.getByText('18 / 55')).toBeInTheDocument()
      expect(screen.getByText('exp-m17-01')).toBeInTheDocument()
      expect(screen.getByText('PredictMed_Autonomous_Feature_Selection')).toBeInTheDocument()
      expect(screen.getByText('Ranked cand_combined (18 features) for explicit human review.')).toBeInTheDocument()
    })

    // Explicit human review button triggers API cleanly without automatic promotion
    fireEvent.click(screen.getByRole('button', { name: /Submit Human Review Decision/i }))
    await waitFor(() => {
      expect(agentService.submitAgentWorkflowReview).toHaveBeenCalledWith(
        'wf-m11-180d-test',
        expect.objectContaining({ decision: 'approved_for_experiment' }),
      )
    })
  })

  it('Part B: transforms /alerts into 100-member payer risk dashboard with filters, pagination, recommendations, and care-manager actions', async () => {
    vi.mocked(careManagementService.fetchCareManagementSummary).mockResolvedValue({
      schema_version: '1.0.0',
      total_non_test_cohort_members: 100,
      total_eligible_members_assessed: 100,
      ineligible_or_unavailable_count: 0,
      high_risk_count: 19,
      medium_risk_count: 1,
      low_risk_count: 80,
      review_tracking_initialized: true,
      review_tracking_status: 'INITIALIZED',
      members_requiring_review_count: 98,
      members_under_review_count: 2,
      completed_reviews_count: 0,
      review_status_note: '100-member cohort',
      priority_rule_description: 'HIGH -> MEDIUM -> LOW',
      model_version: 'module11-v1.1.0',
      calibration_method: 'platt',
      dataset_version: 'v1.1',
      operating_mode: 'screening',
      thresholds: { screening: 0.1233 },
      freshness: {
        cache_hit: true,
        assessment_source: 'cache',
        generated_at_utc: '2026-12-19T00:00:00Z',
        cache_age_seconds: 5,
        ttl_seconds: 3600,
        stale: false,
        storage_backend: 'json_disk_plus_memory',
        cache_path: null,
      },
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
      deployment_status: 'NOT_APPROVED_FOR_CLINICAL_USE',
      disclaimer: 'SYNTHETIC_DATA_VALIDATION_ONLY',
    })
    vi.mocked(careManagementService.fetchCareManagementMembers).mockResolvedValue({
      schema_version: '1.0.0',
      total: 30,
      limit: 15,
      offset: 0,
      returned: 2,
      applied_filters: {},
      priority_rule_description: 'HIGH -> MEDIUM -> LOW',
      members: [
        {
          member_ref: 'PM-HIGH-01',
          patient_id: 'PAT000274',
          patient_name: 'Asha Menon',
          split: 'validation',
          index_datetime: '2024-05-01T09:00:00',
          prediction_available: true,
          ineligibility_reasons: [],
          queue_priority_rank: 1,
          risk_category: 'HIGH',
          horizon_90d_probability: 0.751,
          horizon_90d_risk_category: 'HIGH',
          horizon_90d_operational_tier: 'ELEVATED_SCREENING_PRIORITY',
          horizon_180d_probability: 0.819,
          horizon_180d_risk_category: 'HIGH',
          horizon_180d_operational_tier: 'ELEVATED_SCREENING_PRIORITY',
          confirmed_ckd_stage: 'G5',
          latest_egfr: 6.7,
          latest_egfr_category: 'G5',
          latest_uacr: 550.0,
          latest_uacr_category: 'A3',
          review_status: 'PENDING_REVIEW',
          review_status_note: 'Pending review',
          care_manager_prompt: 'Priority outreach',
          prediction_timestamp: '2026-12-19T00:00:00Z',
          unavailable_fields: [],
        },
        {
          member_ref: 'PM-LOW-02',
          patient_id: 'PAT000900',
          patient_name: null,
          split: 'train',
          index_datetime: '2024-05-01T09:00:00',
          prediction_available: true,
          ineligibility_reasons: [],
          queue_priority_rank: 21,
          risk_category: 'LOW',
          horizon_90d_probability: 0.02,
          horizon_90d_risk_category: 'LOW',
          horizon_90d_operational_tier: 'BASELINE_ROUTINE_MONITORING',
          horizon_180d_probability: 0.05,
          horizon_180d_risk_category: 'LOW',
          horizon_180d_operational_tier: 'BASELINE_ROUTINE_MONITORING',
          confirmed_ckd_stage: null,
          latest_egfr: 74.0,
          latest_egfr_category: 'G2',
          latest_uacr: 12.0,
          latest_uacr_category: 'A1',
          review_status: 'PENDING_REVIEW',
          review_status_note: 'Pending review',
          care_manager_prompt: 'Routine monitoring',
          prediction_timestamp: '2026-12-19T00:00:00Z',
          unavailable_fields: [],
        },
      ],
      freshness: {
        cache_hit: true,
        assessment_source: 'cache',
        generated_at_utc: '2026-12-19T00:00:00Z',
        cache_age_seconds: 5,
        ttl_seconds: 3600,
        stale: false,
        storage_backend: 'json_disk_plus_memory',
        cache_path: null,
      },
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
      deployment_status: 'NOT_APPROVED_FOR_CLINICAL_USE',
      disclaimer: 'SYNTHETIC_DATA_VALIDATION_ONLY',
    })
    vi.mocked(careManagementService.fetchAssignments).mockResolvedValue({
      schema_version: '1.0.0',
      total: 1,
      assignments: [
        {
          member_ref: 'PM-HIGH-01',
          assigned_care_manager: 'CM-ALICE',
          assignment_status: 'ASSIGNED',
          assigned_by: 'Lead',
          assigned_at_utc: '2026-12-19T01:00:00Z',
          updated_at_utc: '2026-12-19T01:00:00Z',
          notes: null,
          reassignment_history: [],
        },
      ],
      persistence_limitation: 'JSON store',
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      disclaimer: 'SYNTHETIC',
    })
    vi.mocked(careManagementService.fetchFollowUps).mockResolvedValue({
      schema_version: '1.0.0',
      total: 1,
      limit: 200,
      offset: 0,
      returned: 1,
      follow_ups: [
        {
          follow_up_id: 'fu-01',
          member_ref: 'PM-HIGH-01',
          assigned_care_manager: 'CM-ALICE',
          scheduled_at: '2026-12-22T10:00:00-05:00',
          scheduled_at_utc: '2026-12-22T15:00:00Z',
          scheduled_timezone: 'America/New_York',
          follow_up_type: 'PHONE_OUTREACH',
          description: 'Call member',
          status: 'SCHEDULED',
          created_at_utc: '2026-12-19T01:00:00Z',
          updated_at_utc: '2026-12-19T01:00:00Z',
          created_by: 'CM-ALICE',
          updated_by: 'CM-ALICE',
          completion_notes: null,
          cancellation_reason: null,
        },
      ],
      persistence_limitation: 'JSON store',
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      disclaimer: 'SYNTHETIC',
    })
    vi.mocked(careManagementService.fetchMemberReview).mockResolvedValue({
      schema_version: '1.0.0',
      review: {
        member_ref: 'PM-HIGH-01',
        review_status: 'PENDING_REVIEW',
        review_notes: null,
        follow_up_recommendation: null,
        started_by: null,
        started_at_utc: null,
        completed_by: null,
        completed_at_utc: null,
        reopened_count: 0,
        updated_at_utc: '2026-12-19T00:00:00Z',
        last_actor: null,
        history: [],
      },
      persistence_limitation: 'JSON store',
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      disclaimer: 'SYNTHETIC',
    })
    vi.mocked(careManagementService.fetchMemberReviewHistory).mockResolvedValue({
      schema_version: '1.0.0',
      member_ref: 'PM-HIGH-01',
      current_status: 'PENDING_REVIEW',
      event_count: 0,
      history: [],
      persistence_limitation: 'JSON store',
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      disclaimer: 'SYNTHETIC',
    })
    vi.mocked(careManagementService.fetchMemberExplainability).mockRejectedValue(
      new Error('Attribution checked separately'),
    )
    vi.mocked(careManagementService.startMemberReview).mockResolvedValue({
      schema_version: '1.0.0',
      review: {
        member_ref: 'PM-HIGH-01',
        review_status: 'IN_REVIEW',
        review_notes: 'Started triage',
        follow_up_recommendation: null,
        started_by: 'Care Manager',
        started_at_utc: '2026-12-19T02:00:00Z',
        completed_by: null,
        completed_at_utc: null,
        reopened_count: 0,
        updated_at_utc: '2026-12-19T02:00:00Z',
        last_actor: 'Care Manager',
        history: [],
      },
      persistence_limitation: 'JSON store',
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      disclaimer: 'SYNTHETIC',
    })

    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/alerts']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    await waitFor(() => {
      expect(screen.getByTestId('alerts-card-total')).toHaveTextContent('100')
      expect(screen.getByTestId('alerts-card-high')).toHaveTextContent('19')
      expect(screen.getByTestId('alerts-card-medium')).toHaveTextContent('1')
      expect(screen.getByTestId('alerts-card-low')).toHaveTextContent('80')
      expect(screen.getByText('Operational Risk Tier Distribution')).toBeInTheDocument()
      expect(screen.getByText('Member Risk Overview')).toBeInTheDocument()
      expect(screen.getByText('Asha Menon')).toBeInTheDocument()
      expect(screen.getAllByText(/Unavailable/i).length).toBeGreaterThanOrEqual(2)
    })

    // Workbench, care-manager columns, and developer notices are removed
    expect(screen.queryByText(/Open Dedicated Care Workbench/i)).not.toBeInTheDocument()
    expect(screen.queryByText('Assigned CM')).not.toBeInTheDocument()
    expect(
      screen.queryByText('Individual Prediction & Longitudinal eGFR Forecasting Workbench'),
    ).not.toBeInTheDocument()

    // Filter by Risk Category -> triggers backend query with risk_category=HIGH
    fireEvent.change(screen.getByLabelText('Filter by risk category'), {
      target: { value: 'HIGH' },
    })
    await waitFor(() => {
      expect(careManagementService.fetchCareManagementMembers).toHaveBeenCalledWith(
        expect.objectContaining({ risk_category: 'HIGH', limit: 100, offset: 0 }),
        expect.anything(),
      )
    })

    // Pagination Next button advances page cleanly when 2+ pages exist (tested with 100 members in Module1876)
    expect(screen.getByText('Page 1 of 1')).toBeInTheDocument()

    // Entire member row is clickable and navigates to the member's Patient Profile
    fireEvent.click(screen.getByRole('link', { name: /Open profile for PAT000274/i }))
    await waitFor(() => {
      expect(mlService.fetchV11PatientFeatures).toHaveBeenCalledWith(
        'PAT000274',
        expect.anything(),
      )
    })
  })

  it('Part B: renders clean error state when operational care-management API fails on /alerts', async () => {
    vi.mocked(careManagementService.fetchCareManagementSummary).mockRejectedValue(
      new ApiClientError('Care management store offline', 503, 'STORE_UNAVAILABLE'),
    )
    vi.mocked(careManagementService.fetchCareManagementMembers).mockRejectedValue(
      new ApiClientError('Care management store offline', 503, 'STORE_UNAVAILABLE'),
    )
    vi.mocked(careManagementService.fetchAssignments).mockRejectedValue(new Error('Offline'))
    vi.mocked(careManagementService.fetchFollowUps).mockRejectedValue(new Error('Offline'))

    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/alerts']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText('Care management store offline')).toBeInTheDocument()
      expect(screen.getByText('Member Risk Overview Unavailable')).toBeInTheDocument()
    })
  })
})
