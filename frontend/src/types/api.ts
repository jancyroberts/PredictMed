export interface ErrorDetail {
  code: string
  message: string
  patient_id: string | null
}

export interface ErrorResponse {
  error: ErrorDetail
}

export interface PaginationMeta {
  total: number
  limit: number
  offset: number
  returned: number
}

export interface HealthResponse {
  status: 'ok' | 'degraded'
  catalog_reachable: boolean
  namespace: string
  tables_available: string[]
}

export interface PatientSummary {
  patient_id: string
  patient_name: string
  date_of_birth: string
  gender: string
  phone_number: string
  blood_group: string | null
  registration_date: string
  insurance_member_id: string | null
  insurance_provider: string | null
  policy_number: string | null
  clinical_event_count: number
  insurance_event_count: number
  undated_event_count: number
  first_event_date: string | null
  last_event_date: string | null
  data_quality_warnings_count: number
}

export interface PatientListResponse {
  total: number
  pagination: PaginationMeta
  patients: PatientSummary[]
}

export interface PatientDetailResponse {
  patient_id: string
  insurance_member_id: string | null
  patient_name: string
  date_of_birth: string
  gender: string
  phone_number: string
  address: string
  blood_group: string | null
  registration_date: string
  insurance_provider: string | null
  policy_number: string | null
  clinical_event_count: number
  insurance_event_count: number
  undated_event_count: number
  first_event_date: string | null
  last_event_date: string | null
  data_quality_warnings: string[]
  source_traceability: Record<string, string[]>
  source_file: string
  source_row_number: number | null
  updated_at: string
}

export interface ClinicalEventItem {
  event_id: string
  patient_id: string
  event_type: 'clinical'
  event_category: string
  event_date: string | null
  event_date_raw: string | null
  date_precision: string
  source_table: string
  source_record_id: string
  source_file: string
  source_row_number: number | null
  encounter_id: string | null
  title: string
  description: string
  structured_data: Record<string, unknown>
  original_values: Record<string, unknown>
  ingestion_source: string
  ingested_at: string
}

export interface ClinicalTimelineResponse {
  patient_id: string
  pagination: PaginationMeta
  events: ClinicalEventItem[]
}

export interface KidneyObservationItem {
  result_id: string
  event_id: string
  patient_id: string
  lab_report_id: string
  encounter_id: string | null
  observed_at: string | null
  observed_at_raw: string | null
  test_code: string
  test_name: string
  result_value: number | null
  result_text: string | null
  unit: string | null
  unit_normalized: string | null
  reference_range: string | null
  result_flag: string | null
  test_method: string | null
  source_table: string
  source_file: string
  source_row_number: number | null
  ingestion_source: string
  ingested_at: string
}

export interface LatestBiomarkerMeasurement {
  test_code: string
  label: string
  available: boolean
  result_value: number | null
  unit: string | null
  observed_at: string | null
  observed_at_raw: string | null
}

export type KidneyDateRangeOption = 'ALL' | '3M' | '6M' | '12M'

export interface KidneyHistoryCoverage {
  earliest_observed_at: string | null
  latest_observed_at: string | null
  dated_observation_count: number
  span_days: number
  span_months: number
  available_ranges: KidneyDateRangeOption[]
}

export interface KidneyObservationsSummary {
  total_observations: number
  distinct_test_codes: string[]
  qualitative_count: number
  missing_reference_range_count: number
  missing_result_flag_count: number
  latest_measurements?: LatestBiomarkerMeasurement[] | null
  history_coverage?: KidneyHistoryCoverage | null
}

export interface KidneyObservationsResponse {
  patient_id: string
  summary: KidneyObservationsSummary
  pagination: PaginationMeta
  observations: KidneyObservationItem[]
}

export interface InsuranceEventItem {
  event_id: string
  patient_id: string
  event_type: 'insurance'
  event_category: string
  event_date: string | null
  event_date_raw: string | null
  date_precision: string
  source_table: string
  source_record_id: string
  source_file: string
  source_row_number: number | null
  encounter_id: null
  insurance_member_id: string | null
  policy_id: string | null
  claim_id: string | null
  claim_status: string | null
  currency: string | null
  bill_amount: string | null
  approved_amount: string | null
  rejected_amount: string | null
  title: string
  description: string
  structured_data: Record<string, unknown>
  original_values: Record<string, unknown>
  ingestion_source: string
  ingested_at: string
}

export interface InsuranceResponse {
  patient_id: string
  has_insurance: boolean
  insurance_member_id: string | null
  insurance_provider: string | null
  policy_number: string | null
  pagination: PaginationMeta
  events: InsuranceEventItem[]
}

export type OperationalRiskTier =
  | 'ELEVATED_SCREENING_PRIORITY'
  | 'MODERATE_MONITORING_PRIORITY'
  | 'BASELINE_ROUTINE_MONITORING'

export interface MlHealthResponse {
  status: 'ok' | 'degraded'
  models_ready: boolean
  model_version: string
  horizons_available: number[]
  cold_load_ms: number | null
  artifact_integrity_verified: boolean
  clinical_validation_status: string
  deployment_status: string
  detail: string | null
}

export interface HorizonModelMetadata {
  model_name: string
  model_version: string
  prediction_horizon_days: number
  algorithm: string
  calibration_method: string
  model_artifact_path: string
  model_artifact_sha256: string
  feature_count: number
  screening_threshold: number
  max_f1_threshold: number
  default_threshold: number
  training_dataset_version: string
  loaded_in_memory: boolean
  status: string
  clinical_validation_status: string
  deployment_status: string
}

export interface MlModelsResponse {
  model_version: string
  training_dataset_version: string
  feature_count: number
  feature_names: string[]
  feature_manifest_sha256: string
  status: string
  clinical_validation_status: string
  deployment_status: string
  disclaimer: string
  models: Record<string, HorizonModelMetadata>
}

export interface HorizonPredictionDetail {
  horizon_days: number
  deterioration_probability: number
  screening_flag: boolean
  max_f1_flag: boolean
  selected_threshold: number
  screening_threshold: number
  max_f1_threshold: number
  operational_risk_tier: OperationalRiskTier
}

export interface PredictionRequestPayload {
  patient_ref: string
  operating_mode: 'screening' | 'max_f1'
  features: Record<string, number | string | null>
}

export interface PredictionResponse {
  patient_ref: string
  prediction_timestamp: string
  horizon_90d_probability: number
  horizon_180d_probability: number
  horizon_90d_screening_flag: boolean
  horizon_180d_screening_flag: boolean
  horizon_90d_threshold: number
  horizon_180d_threshold: number
  operating_mode: 'screening' | 'max_f1'
  horizon_90d: HorizonPredictionDetail
  horizon_180d: HorizonPredictionDetail
  model_version: string
  calibration_method: string
  status: string
  clinical_validation_status: string
  deployment_status: string
  disclaimer: string
}

export interface PatientMlFeatureSummary {
  egfr_count_365d: number
  uacr_count_365d: number
  vitals_present: boolean
  missing_optional_labs: string[]
  excluded_future_count: number
  excluded_delayed_report_count: number
}

export interface PatientMlFeaturesResponse {
  patient_id?: string | null
  patient_name?: string | null
  patient_ref: string
  index_datetime: string
  lookback_days: number
  eligible: boolean
  ineligibility_reasons: string[]
  confirmed_ckd_stage: string | null
  ckd_diagnosis_status: 'Confirmed' | 'Suspected' | 'Ruled Out' | 'None'
  latest_egfr?: number | null
  latest_egfr_category?: string | null
  dataset_version?: string | null
  split?: 'train' | 'validation' | null
  data_summary: PatientMlFeatureSummary
  features: Record<string, number | string | null> | null
  status: string
  clinical_validation_status: string
  deployment_status: string
  disclaimer: string
}

export interface V11PatientSummary {
  patient_id: string
  patient_ref?: string | null
  patient_name: string | null
  split: 'train' | 'validation'
  index_datetime: string
  confirmed_ckd_stage: string | null
  latest_egfr: number | null
  latest_egfr_category?: string | null
  latest_uacr?: number | null
  eligible_90d: boolean
  eligible_180d: boolean
  eligible_both: boolean
}

export interface V11PatientListResponse {
  dataset_version: string
  total: number
  limit?: number | null
  offset?: number | null
  returned?: number | null
  patients: V11PatientSummary[]
}

export type UserRiskCategory = 'LOW' | 'MEDIUM' | 'HIGH'

export type ForecastHorizon = '90d' | '180d'
export type ForecastIntervalLevel = 80 | 90 | 95
export type ForecastCoverageMode = 'patient_weighted_marginal' | 'patient_max_simultaneous'
export type ForecastTrendDirection = 'worsening' | 'stable' | 'improving'

export interface EgfrForecastApiRequestPayload {
  patient_ref: string
  horizon: ForecastHorizon
  interval_level: ForecastIntervalLevel
  coverage_mode?: ForecastCoverageMode
  index_datetime?: string | null
}

export interface ForecastHealthResponse {
  status: 'ok' | 'degraded'
  models_ready: boolean
  schema_version: string
  model_version: string
  horizons_available: number[]
  calibrators_verified: boolean
  artifact_integrity_verified: boolean
  detail: string
  status_label: string
  clinical_validation_status: string
  clinical_approval_status: string
}

export interface ForecastModelDescriptor {
  model_name: string
  model_version: string
  horizon_days: number
  horizon_role: 'PRIMARY' | 'SECONDARY'
  model_family: string
  inference_mode: string
  clip_bounds: number[]
  model_artifact_path: string
  model_artifact_sha256: string
  feature_manifest_sha256: string
  calibrator_artifact_sha256: string
  supported_interval_levels: number[]
  calibration_strategy_primary: string
  feature_count: number
  dataset_version: string
  loaded_in_memory: boolean
  status: string
  clinical_validation_status: string
  clinical_approval_status: string
}

export interface ForecastModelsResponse {
  schema_version: string
  model_version: string
  dataset_version: string
  feature_count: number
  feature_names: string[]
  feature_list_sha256: string
  models: Record<string, ForecastModelDescriptor>
  status: string
  clinical_validation_status: string
  clinical_approval_status: string
  disclaimer: string
}

export interface PredictionIntervalMetadata {
  strategy: string
  calibration_source: string
  calibration_stratum: string
  stratum_supported: boolean
  stratum_calibration_examples: number | null
  stratum_calibration_patients: number | null
  coverage_interpretation: string
  half_width_unclipped: number | null
  bounds_constrained_to_physiological_range: boolean
  bounds_constraint_note: string | null
}

export interface ForecastResponse {
  schema_version: string
  patient_ref: string
  model_version: string
  dataset_version: string
  forecast_generated_at: string
  index_date: string
  forecast_target_date: string
  horizon: ForecastHorizon
  horizon_days: 90 | 180
  model_name: string
  latest_observed_egfr: number
  confirmed_persistent_ckd_stage: string | null
  predicted_future_egfr: number
  predicted_egfr_change: number
  predicted_ckd_g_category: string
  predicted_ckd_g_category_note: string
  forecast_trend: ForecastTrendDirection
  trend_stability_band_egfr: number
  trend_band_note: string
  lower_prediction_bound: number | null
  upper_prediction_bound: number | null
  prediction_interval_width: number | null
  prediction_interval_nominal_level: ForecastIntervalLevel
  interval_calibration_metadata: PredictionIntervalMetadata
  data_quality_and_eligibility_status: string
  warning_codes: string[]
  limitation_notes: string[]
  status: string
  clinical_validation_status: string
  clinical_approval_status: string
  disclaimer: string
}

export interface HistoricalLabObservation {
  result_id: string
  lab_report_id: string
  encounter_id: string | null
  encounter_type: string | null
  collection_datetime: string | null
  report_datetime: string | null
  test_code: string
  test_name?: string | null
  value: number | null
  result_text?: string | null
  unit: string | null
  reference_range: string | null
  result_flag: string | null
  test_method: string | null
}

export interface HistoricalSourceMetadata {
  dataset_version: string
  source_tables: string[]
  encounter_scope: string
  anchor_cutoff_index_date: string | null
  excluded_future_after_index_count: number
}

export interface HistoricalDataQualityInfo {
  total_egfr_points: number
  outpatient_egfr_points: number
  total_uacr_points: number
  total_creatinine_points?: number
  total_additional_points?: number
  total_qualitative_points?: number
  missing_unit_count: number
  missing_reference_range_count: number
  undated_count: number
  quality_notes: string[]
}

export interface ForecastPatientHistoryResponse {
  schema_version: string
  patient_ref: string
  index_date: string | null
  in_forecasting_cohort: boolean
  history_available: boolean
  observed_egfr: HistoricalLabObservation[]
  observed_uacr: HistoricalLabObservation[]
  observed_creatinine?: HistoricalLabObservation[]
  observed_additional_labs?: HistoricalLabObservation[]
  qualitative_observations?: HistoricalLabObservation[]
  available_additional_test_codes?: string[]
  source_metadata: HistoricalSourceMetadata
  data_quality: HistoricalDataQualityInfo
  status: string
  clinical_validation_status: string
  clinical_approval_status: string
  disclaimer: string
}

export type WorkflowExecutionStatus =
  | 'ACTIVE'
  | 'AWAITING_HUMAN_REVIEW'
  | 'INTERRUPTED'
  | 'COMPLETED'
  | 'FAILED'
  | 'CANCELLED'

export type WorkflowReviewStatus =
  | 'HUMAN_REVIEW_PENDING'
  | 'REVIEW_ACKNOWLEDGED_PENDING_APPROVAL'
  | 'APPROVED_FOR_EXPERIMENT'
  | 'REJECTED'

export interface HumanReviewSummary {
  review_id: string
  workflow_id: string
  review_status: WorkflowReviewStatus
  recommended_candidate_id: string | null
  recommended_feature_count: number | null
  recommended_subset_sha256: string | null
  candidate_approval_status: string
  requires_explicit_human_approval: true
  auto_promoted_to_serving: false
  reviewer_id: string | null
  reviewer_notes: string | null
  created_at_utc: string
  reviewed_at_utc: string | null
}

export interface RankedCandidateSummary {
  rank: number
  candidate_id: string
  candidate_version: string
  strategy: string
  feature_count: number
  feature_subset_sha256: string
  composite_score: number
  validation_primary_metric_name: string
  validation_primary_metric_value: number | null
  cv_primary_metric_name: string
  cv_primary_metric_value: number | null
  leakage_audit_passed: boolean
  approval_status: string
  auto_promoted_to_serving: false
  ranking_reason: string
}

export interface StateTransitionEntry {
  execution_id: string | null
  from_state: string | null
  to_state: string
  timestamp_utc: string
  reason: string
}

export interface WorkflowStatusResponse {
  workflow_id: string
  execution_id: string | null
  execution_attempt: number
  execution_status: WorkflowExecutionStatus
  idempotency_key: string | null
  deduplicated_from_idempotency_key: boolean
  target_module: 'module11' | 'module13'
  target_horizon_days: 90 | 180
  task_type: 'classification' | 'regression'
  model_family: string
  current_state: string
  is_terminal: boolean
  interrupted: boolean
  interrupted_from_state: string | null
  resume_eligible: boolean
  resume_ineligible_reason: string | null
  created_at_utc: string
  updated_at_utc: string
  completed_at_utc: string | null
  state_history: StateTransitionEntry[]
  feature_contract_sha256: string
  dataset_manifest_sha256: string | null
  split_manifest_sha256: string | null
  recommended_candidate_id: string | null
  recommended_candidate_score: number | null
  candidate_count: number
  ranked_candidates: RankedCandidateSummary[]
  recommendation_explanation: string | null
  human_review: HumanReviewSummary | null
  mlflow_experiment_name: string
  mlflow_orchestration_run_id: string | null
  mlflow_agent_workflow_run_id: string | null
  mlflow_degraded_reason: string | null
  warnings: string[]
  errors: string[]
  validation_limitations: string[]
  storage_backend: string
  persistence_mode: string
  governance_disclaimer: string
}

export interface WorkflowListResponse {
  total: number
  limit: number
  offset: number
  returned: number
  workflows: WorkflowStatusResponse[]
  storage_backend: string
  persistence_mode: string
  governance_disclaimer: string
}

export interface WorkflowHealthResponse {
  status: 'ok' | 'degraded'
  orchestrator_ready: boolean
  supported_modules: ('module11' | 'module13')[]
  supported_horizons: number[]
  mlflow_experiment_name: string
  mlflow_available: boolean
  mlflow_degraded_reason: string | null
  storage_backend: string
  storage_healthy: boolean
  storage_location: string | null
  storage_error: string | null
  persistence_mode: string
  persistence_limitation: string
  active_workflows: number
  interrupted_workflows: number
  recovered_workflows_count: number
  total_workflows: number
  governance_disclaimer: string
}

export interface WorkflowEventItem {
  event_id: string
  workflow_id: string
  execution_id: string | null
  event_type: string
  stage: string
  timestamp_utc: string
  message: string
  details?: Record<string, unknown>
}

export interface WorkflowEventsResponse {
  workflow_id: string
  execution_id: string | null
  current_state: string
  event_count: number
  events: WorkflowEventItem[]
  storage_backend: string
  persistence_mode: string
  governance_disclaimer: string
}

export interface ModelRunMetricsBundle {
  run_role: 'baseline_full' | 'candidate_experimental'
  feature_count: number
  feature_names: string[]
  feature_subset_sha256: string
  cv_metrics: Record<string, number>
  validation_metrics: Record<string, number>
  duration_seconds: number
}

export interface CandidateExperimentResult {
  experiment_schema_version: string
  experiment_id: string
  workflow_id: string
  target_module: 'module11' | 'module13'
  target_horizon_days: 90 | 180
  task_type: 'classification' | 'regression'
  model_family: string
  baseline_results: ModelRunMetricsBundle | null
  experimental_results: ModelRunMetricsBundle | null
  metric_deltas: Record<string, number>
  feature_reduction: Record<string, unknown>
  decision: string
  decision_rationale: string
  recommendation: string
  mlflow_experiment_name: string | null
  mlflow_run_id: string | null
  created_at_utc: string
  completed_at_utc: string
  auto_approved: false
  auto_registered_for_serving: false
  governance_disclaimer: string
}

export interface ExperimentListResponse {
  total: number
  limit: number
  offset: number
  returned?: number
  experiments: CandidateExperimentResult[]
  governance_disclaimer?: string
}

export interface AgentStrategiesResponse {
  strategies: string[]
  default_strategies: string[]
  supported_modules: Record<
    string,
    {
      horizons: number[]
      default_model_family: string
      allowed_model_families: string[]
    }
  >
  governance_disclaimer: string
}

export interface WorkflowRunRequestPayload {
  target_module: 'module11' | 'module13'
  target_horizon_days: 90 | 180
  model_family?: string
  strategies?: string[]
  workflow_id?: string
  n_splits?: number
  track_mlflow?: boolean
}

export interface WorkflowHumanReviewActionPayload {
  reviewer_id: string
  decision: 'acknowledged_pending' | 'approved_for_experiment' | 'rejected'
  notes: string
}

export interface MlflowExperimentOverviewItem {
  experiment_id: string
  name: string
  lifecycle_stage: string
  run_count: number
}

export interface MlflowRegisteredModelItem {
  name: string
  latest_versions: {
    version: string
    current_stage: string | null
    status: string | null
    run_id: string | null
  }[]
}

export interface MlflowRunOverviewItem {
  run_id: string
  experiment_id: string
  experiment_name: string
  run_name: string | null
  status: string
  start_time_utc: string | null
  parent_run_id: string | null
  workflow_id: string | null
  candidate_id: string | null
  predictmed_module: string | null
  horizon_days: number | null
  selection_method: string | null
  feature_count: number | null
  original_feature_count: number | null
  feature_subset_sha256: string | null
  leakage_audit_passed: string | null
  approval_status: string | null
  reviewer_decision: string | null
  auto_promotion: string | null
  metrics: Record<string, number>
}

export interface MlflowOverviewResponse {
  mlflow_available: boolean
  tracking_uri: string | null
  degraded_reason: string | null
  experiments: MlflowExperimentOverviewItem[]
  registered_models: MlflowRegisteredModelItem[]
  feature_selection_runs: MlflowRunOverviewItem[]
  recent_runs: MlflowRunOverviewItem[]
  governance_disclaimer: string
}

// --- Module 18.4 & 18.5 Care Management Types ---

export type CareReviewStatus = 'NOT_INITIALIZED' | 'PENDING_REVIEW' | 'IN_REVIEW' | 'COMPLETED'
export type CareAssignmentStatus = 'ASSIGNED' | 'UNASSIGNED'
export type FollowUpStatus = 'SCHEDULED' | 'COMPLETED' | 'CANCELLED'
export type FollowUpType =
  | 'PHONE_OUTREACH'
  | 'LAB_COORDINATION'
  | 'CARE_PLAN_REVIEW'
  | 'CLINICIAN_REFERRAL'
  | 'OTHER'

export interface CacheFreshnessMetadata {
  cache_hit: boolean
  assessment_source: string
  generated_at_utc: string
  cache_age_seconds: number
  ttl_seconds: number
  stale: boolean
  storage_backend: string
  cache_path: string | null
}

export interface CareManagementMemberSummary {
  member_ref: string
  patient_id: string
  patient_name: string | null
  split: 'train' | 'validation'
  index_datetime: string
  prediction_available: boolean
  ineligibility_reasons: string[]
  queue_priority_rank: number | null
  risk_category: UserRiskCategory | null
  horizon_90d_probability: number | null
  horizon_90d_risk_category: UserRiskCategory | null
  horizon_90d_operational_tier: OperationalRiskTier | null
  horizon_180d_probability: number | null
  horizon_180d_risk_category: UserRiskCategory | null
  horizon_180d_operational_tier: OperationalRiskTier | null
  confirmed_ckd_stage: string | null
  latest_egfr: number | null
  latest_egfr_category: string | null
  latest_uacr: number | null
  latest_uacr_category: string | null
  review_status: CareReviewStatus
  review_status_note: string
  care_manager_prompt: string
  prediction_timestamp: string | null
  unavailable_fields: string[]
}

export interface CareManagementSummaryResponse {
  schema_version: string
  total_non_test_cohort_members: number
  total_eligible_members_assessed: number
  ineligible_or_unavailable_count: number
  high_risk_count: number
  medium_risk_count: number
  low_risk_count: number
  review_tracking_initialized: boolean
  review_tracking_status: 'NOT_YET_INITIALIZED' | 'INITIALIZED'
  members_requiring_review_count: number | null
  members_under_review_count: number | null
  completed_reviews_count: number | null
  review_status_note: string
  priority_rule_description: string
  model_version: string
  calibration_method: string
  dataset_version: string
  operating_mode: string
  thresholds: Record<string, number>
  freshness: CacheFreshnessMetadata
  status: string
  clinical_validation_status: string
  deployment_status: string
  disclaimer: string
}

export interface CareManagementMemberListResponse {
  schema_version: string
  total: number
  limit: number
  offset: number
  returned: number
  applied_filters: Record<string, string | null>
  priority_rule_description: string
  members: CareManagementMemberSummary[]
  freshness: CacheFreshnessMetadata
  status: string
  clinical_validation_status: string
  deployment_status: string
  disclaimer: string
}

export interface OperationalCohortResponse {
  schema_version: string
  selection_rule: string
  operational_cohort_limit: number
  cohort_size: number
  cohort_sha256: string
  preserved_full_cache_present: boolean
  member_refs: string[]
  patient_ids: string[]
  freshness: CacheFreshnessMetadata
  status: string
  clinical_validation_status: string
  deployment_status: string
  disclaimer: string
}

export interface AssignmentHistoryEntry {
  event_id: string
  previous_care_manager: string | null
  new_care_manager: string | null
  previous_status: CareAssignmentStatus | null
  new_status: CareAssignmentStatus
  changed_by: string
  changed_at_utc: string
  reason: string | null
}

export interface MemberAssignmentRecord {
  member_ref: string
  assigned_care_manager: string | null
  assignment_status: CareAssignmentStatus
  assigned_by: string
  assigned_at_utc: string
  updated_at_utc: string
  notes: string | null
  reassignment_history: AssignmentHistoryEntry[]
}

export interface MemberAssignmentResponse {
  schema_version: string
  assignment: MemberAssignmentRecord | null
  assigned: boolean
  persistence_limitation: string
  status: string
  disclaimer: string
}

export interface AssignmentListResponse {
  schema_version: string
  total: number
  assignments: MemberAssignmentRecord[]
  persistence_limitation: string
  status: string
  disclaimer: string
}

export interface ReviewAuditEntry {
  event_id: string
  action: 'START_REVIEW' | 'UPDATE_NOTES' | 'COMPLETE_REVIEW' | 'REOPEN_REVIEW'
  actor: string
  timestamp_utc: string
  previous_status: CareReviewStatus
  new_status: CareReviewStatus
  review_notes: string | null
  follow_up_recommendation: string | null
  reason: string | null
}

export interface MemberReviewRecord {
  member_ref: string
  review_status: CareReviewStatus
  review_notes: string | null
  follow_up_recommendation: string | null
  started_by: string | null
  started_at_utc: string | null
  completed_by: string | null
  completed_at_utc: string | null
  reopened_count: number
  updated_at_utc: string
  last_actor: string | null
  history: ReviewAuditEntry[]
}

export interface MemberReviewResponse {
  schema_version: string
  review: MemberReviewRecord
  persistence_limitation: string
  status: string
  disclaimer: string
}

export interface MemberReviewHistoryResponse {
  schema_version: string
  member_ref: string
  current_status: CareReviewStatus
  event_count: number
  history: ReviewAuditEntry[]
  persistence_limitation: string
  status: string
  disclaimer: string
}

export interface FollowUpRecord {
  follow_up_id: string
  member_ref: string
  assigned_care_manager: string
  scheduled_at: string
  scheduled_at_utc: string
  scheduled_timezone: string
  follow_up_type: FollowUpType
  description: string
  status: FollowUpStatus
  created_at_utc: string
  updated_at_utc: string
  created_by: string
  updated_by: string
  completion_notes: string | null
  cancellation_reason: string | null
}

export interface FollowUpResponse {
  schema_version: string
  follow_up: FollowUpRecord
  persistence_limitation: string
  status: string
  disclaimer: string
}

export interface FollowUpListResponse {
  schema_version: string
  total: number
  limit: number
  offset: number
  returned: number
  follow_ups: FollowUpRecord[]
  persistence_limitation: string
  status: string
  disclaimer: string
}

export interface FeatureAttributionItem {
  feature_name: string
  display_label: string
  observed_value: number | string | null
  missingness_flag: boolean
  log_odds_contribution: number
  direction: 'increases_raw_risk' | 'reduces_raw_risk' | 'neutral'
}

export interface HorizonExplainabilityEvidence {
  horizon_days: 90 | 180
  calibrated_probability: number | null
  risk_category: UserRiskCategory | null
  operational_tier: OperationalRiskTier | null
  screening_threshold: number | null
  max_f1_threshold: number | null
  attribution_available: boolean
  attribution_method: string | null
  attribution_unavailable_reason: string | null
  base_margin_log_odds: number | null
  calibration_mapping_note: string
  top_risk_increasing_factors: FeatureAttributionItem[]
  top_risk_reducing_factors: FeatureAttributionItem[]
}

export interface ObservedMeasurementsEvidence {
  confirmed_ckd_stage: string | null
  ckd_diagnosis_status: 'Confirmed' | 'None'
  latest_egfr: number | null
  latest_egfr_category: string | null
  latest_uacr: number | null
  latest_uacr_category: string | null
  egfr_slope_per_year_365d: number | null
  egfr_count_365d: number
  uacr_count_365d: number
  aki_history: boolean | null
  index_datetime: string | null
}

export interface FollowUpGuidance {
  priority_level: 'HIGH_PRIORITY' | 'MEDIUM_PRIORITY' | 'LOW_PRIORITY' | 'DATA_REVIEW'
  recommended_actions: string[]
  non_autonomous_notice: string
}

export interface DataFreshnessAndAvailability {
  prediction_timestamp: string | null
  model_version: string
  dataset_version: string
  calibration_method: string
  cache_age_seconds: number
  unavailable_fields: string[]
  missing_optional_labs: string[]
}

export interface MemberExplainabilityResponse {
  schema_version: string
  member_ref: string
  patient_id: string
  patient_name: string | null
  plain_language_summary: string
  observed_measurements: ObservedMeasurementsEvidence
  horizon_90d_explanation: HorizonExplainabilityEvidence
  horizon_180d_explanation: HorizonExplainabilityEvidence
  care_manager_guidance: FollowUpGuidance
  data_freshness: DataFreshnessAndAvailability
  causal_and_clinical_caveat: string
  status: string
  clinical_validation_status: string
  deployment_status: string
  disclaimer: string
}


