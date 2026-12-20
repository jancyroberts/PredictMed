import { render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'

import { AppRoutes } from '../App'
import { CohortProvider } from '../hooks/useCohort'
import * as careManagementService from '../services/careManagementService'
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

const MOCK_PATIENTS = [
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
    data_quality_warnings_count: 1,
  },
  {
    patient_id: 'HP00048',
    patient_name: 'Meera Nair',
    date_of_birth: '1980-09-02',
    gender: 'Female',
    phone_number: '0000650947',
    blood_group: null,
    registration_date: '2023-06-01',
    insurance_member_id: null,
    insurance_provider: null,
    policy_number: null,
    clinical_event_count: 131,
    insurance_event_count: 0,
    undated_event_count: 0,
    first_event_date: '2024-02-01T08:15:00',
    last_event_date: '2024-02-01T08:15:00',
    data_quality_warnings_count: 5,
  },
]

function seedDefaultMocks() {
  vi.mocked(patientService.fetchHealth).mockResolvedValue({
    status: 'ok',
    catalog_reachable: true,
    namespace: 'predictmed',
    tables_available: ['patient_timeline', 'clinical_events', 'insurance_events', 'kidney_observations'],
  })
  vi.mocked(patientService.fetchPatients).mockResolvedValue({
    total: 2,
    pagination: { total: 2, limit: 100, offset: 0, returned: 2 },
    patients: MOCK_PATIENTS,
  })
  vi.mocked(patientService.fetchClinicalTimeline).mockResolvedValue({
    patient_id: 'HP00048',
    pagination: { total: 1, limit: 1000, offset: 0, returned: 1 },
    events: [
      {
        event_id: 'enc:ENC048',
        patient_id: 'HP00048',
        event_type: 'clinical',
        event_category: 'Encounter',
        event_date: '2024-02-01T08:15:00',
        event_date_raw: '2024-02-01 08:15:00',
        date_precision: 'datetime',
        source_table: 'encounters',
        source_record_id: 'ENC048',
        source_file: 'encounters.csv',
        source_row_number: 1,
        encounter_id: 'ENC048',
        title: 'Outpatient Visit',
        description: 'No dx or rx recorded',
        structured_data: {},
        original_values: {},
        ingestion_source: 'phase3_batch',
        ingested_at: '2026-12-08T17:56:50Z',
      },
    ],
  })
  vi.mocked(patientService.fetchKidneyObservations).mockResolvedValue({
    patient_id: 'HP00037',
    summary: {
      total_observations: 3,
      distinct_test_codes: ['EGFR', 'NA', 'UPROT_DS'],
      qualitative_count: 1,
      missing_reference_range_count: 1,
      missing_result_flag_count: 1,
    },
    pagination: { total: 3, limit: 2000, offset: 0, returned: 3 },
    observations: [
      {
        result_id: 'R1',
        event_id: 'labres:R1',
        patient_id: 'HP00037',
        lab_report_id: 'LABR1',
        encounter_id: 'ENC1',
        observed_at: '2025-08-01T09:11:00',
        observed_at_raw: '2025-08-01 09:11:00',
        test_code: 'NA',
        test_name: 'Serum Sodium',
        result_value: 138,
        result_text: null,
        unit: 'mmol/L',
        unit_normalized: 'mmol/l',
        reference_range: '135-145',
        result_flag: 'Normal',
        test_method: 'ISE',
        source_table: 'lab_results',
        source_file: 'lab_results.csv',
        source_row_number: 1,
        ingestion_source: 'phase3_batch',
        ingested_at: '2026-12-08T17:56:53Z',
      },
      {
        result_id: 'R2',
        event_id: 'labres:R2',
        patient_id: 'HP00037',
        lab_report_id: 'LABR1',
        encounter_id: 'ENC1',
        observed_at: '2025-08-01T09:11:00',
        observed_at_raw: '2025-08-01 09:11:00',
        test_code: 'UPROT_DS',
        test_name: 'Urine Protein (Dipstick)',
        result_value: null,
        result_text: 'Negative',
        unit: null,
        unit_normalized: null,
        reference_range: null,
        result_flag: null,
        test_method: 'Dipstick (qualitative)',
        source_table: 'lab_results',
        source_file: 'lab_results.csv',
        source_row_number: 2,
        ingestion_source: 'phase3_batch',
        ingested_at: '2026-12-08T17:56:53Z',
      },
      {
        result_id: 'R3',
        event_id: 'labres:R3',
        patient_id: 'HP00037',
        lab_report_id: 'LABR1',
        encounter_id: 'ENC1',
        observed_at: '2025-08-01T09:11:00',
        observed_at_raw: '2025-08-01 09:11:00',
        test_code: 'EGFR',
        test_name: 'Estimated GFR',
        result_value: 62,
        result_text: null,
        unit: 'mL/min/1.73 m2',
        unit_normalized: 'ml/min/1.73 m2',
        reference_range: '>=60',
        result_flag: 'Normal',
        test_method: 'CKD-EPI',
        source_table: 'lab_results',
        source_file: 'lab_results.csv',
        source_row_number: 3,
        ingestion_source: 'phase3_batch',
        ingested_at: '2026-12-08T17:56:53Z',
      },
    ],
  })
  vi.mocked(patientService.fetchPatientDetail).mockResolvedValue({
    ...MOCK_PATIENTS[1],
    address: 'Kochi',
    data_quality_warnings: [
      'No diagnosis records present for this patient.',
      'No prescription records present for this patient.',
    ],
    source_traceability: {},
    source_file: 'patients.csv',
    source_row_number: 19,
    updated_at: '2026-12-08T17:56:46Z',
  })
  vi.mocked(patientService.fetchInsurance).mockResolvedValue({
    patient_id: 'HP00048',
    has_insurance: false,
    insurance_member_id: null,
    insurance_provider: null,
    policy_number: null,
    pagination: { total: 0, limit: 200, offset: 0, returned: 0 },
    events: [],
  })
}

function renderRoute(initialEntry: string) {
  return render(
    <CohortProvider>
      <MemoryRouter initialEntries={[initialEntry]}>
        <AppRoutes />
      </MemoryRouter>
    </CohortProvider>,
  )
}

describe('PredictMed Frontend Stage 1', () => {
  it('renders PredictMed branding and all Module 18.7 sidebar navigation items', async () => {
    seedDefaultMocks()
    vi.mocked(careManagementService.fetchCareManagementSummary).mockResolvedValue({
      schema_version: '1.1.0',
      total_non_test_cohort_members: 100,
      total_eligible_members_assessed: 100,
      ineligible_or_unavailable_count: 0,
      high_risk_count: 19,
      medium_risk_count: 1,
      low_risk_count: 80,
      review_tracking_initialized: true,
      review_tracking_status: 'INITIALIZED',
      members_requiring_review_count: 100,
      members_under_review_count: 0,
      completed_reviews_count: 0,
      review_status_note: '100-member scope',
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
      disclaimer: 'Synthetic only',
    })
    renderRoute('/')

    expect(screen.getByText('PredictMed')).toBeInTheDocument()
    expect(screen.getByText('CKD Decision Support')).toBeInTheDocument()

    for (const label of [
      'Overview',
      'Patients',
      'Kidney Health',
      'Timeline',
      'Insurance',
      'CKD Risk & Insights',
      'Alerts',
    ]) {
      expect(screen.getByRole('link', { name: label })).toBeInTheDocument()
    }
    expect(screen.queryByRole('link', { name: 'Risk Assessment' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'AI Insights' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Agent Activity' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'About PredictMed' })).not.toBeInTheDocument()

    await waitFor(() => {
      expect(screen.getByText('Member Health Overview')).toBeInTheDocument()
      expect(screen.getByText('Total Monitored CKD Members')).toBeInTheDocument()
    })
  })

  it('renders new Module 18.2 bridge routes without 404', async () => {
    seedDefaultMocks()
    renderRoute('/about')

    await waitFor(() => {
      expect(
        screen.getByText('Validation & Non-Clinical Boundary'),
      ).toBeInTheDocument()
    })
  })

  it('preserves missing diagnoses, prescriptions, and unlinked insurance for HP00048', async () => {
    seedDefaultMocks()
    renderRoute('/patients/HP00048')

    await waitFor(() => {
      expect(screen.getByText('No diagnosis records present')).toBeInTheDocument()
    })
    expect(screen.getByText('No prescription records present')).toBeInTheDocument()
    expect(screen.getByText('No linked insurance coverage')).toBeInTheDocument()
    expect(screen.getByText('0000650947')).toBeInTheDocument()
  })

  it('renders qualitative UPROT_DS, literal NA, and verbatim eGFR units cleanly', async () => {
    seedDefaultMocks()
    renderRoute('/patients/HP00037/kidney')

    await waitFor(() => {
      expect(screen.getByText('Estimated GFR (eGFR)')).toBeInTheDocument()
    })
    expect(screen.getAllByText('Negative').length).toBeGreaterThan(0)
    expect(screen.getAllByText('mL/min/1.73 m2').length).toBeGreaterThan(0)
    expect(screen.getAllByText('NA').length).toBeGreaterThan(0)
  })

  it('keeps redesigned Alerts free of legacy notices and Care Manager Reviews free of fake risk scores or assignments', async () => {
    seedDefaultMocks()

    vi.mocked(careManagementService.fetchCareManagementSummary).mockResolvedValue({
      schema_version: '1.0.0',
      total_non_test_cohort_members: 100,
      total_eligible_members_assessed: 100,
      ineligible_or_unavailable_count: 0,
      high_risk_count: 0,
      medium_risk_count: 0,
      low_risk_count: 100,
      review_tracking_initialized: true,
      review_tracking_status: 'INITIALIZED',
      members_requiring_review_count: 100,
      members_under_review_count: 0,
      completed_reviews_count: 0,
      review_status_note: '100-member operational cohort',
      priority_rule_description: '180d probability',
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
        storage_backend: 'json_file',
        cache_path: null,
      },
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
      deployment_status: 'NOT_APPROVED_FOR_CLINICAL_USE',
      disclaimer: 'Synthetic only',
    })
    vi.mocked(careManagementService.fetchCareManagementMembers).mockResolvedValue({
      schema_version: '1.0.0',
      total: 1,
      limit: 100,
      offset: 0,
      returned: 1,
      applied_filters: {},
      priority_rule_description: '180d probability',
      members: [
        {
          member_ref: 'PAT000010',
          patient_id: 'PAT000010',
          patient_name: null,
          split: 'validation',
          index_datetime: '2024-05-01T09:00:00',
          prediction_available: true,
          ineligibility_reasons: [],
          queue_priority_rank: 1,
          risk_category: 'LOW',
          horizon_90d_probability: 0.05,
          horizon_90d_risk_category: 'LOW',
          horizon_90d_operational_tier: 'BASELINE_ROUTINE_MONITORING',
          horizon_180d_probability: 0.08,
          horizon_180d_risk_category: 'LOW',
          horizon_180d_operational_tier: 'BASELINE_ROUTINE_MONITORING',
          confirmed_ckd_stage: 'G3a',
          latest_egfr: 41.2,
          latest_egfr_category: 'G3b',
          latest_uacr: 112.5,
          latest_uacr_category: 'A2',
          review_status: 'PENDING_REVIEW',
          review_status_note: 'Awaiting initial review',
          care_manager_prompt: 'Standard monitoring',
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
        storage_backend: 'json_file',
        cache_path: null,
      },
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
      deployment_status: 'NOT_APPROVED_FOR_CLINICAL_USE',
      disclaimer: 'Synthetic only',
    })
    vi.mocked(careManagementService.fetchAssignments).mockResolvedValue({
      schema_version: '1.0.0',
      total: 0,
      assignments: [],
      persistence_limitation: 'JSON local store',
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      disclaimer: 'Synthetic only',
    })
    vi.mocked(careManagementService.fetchFollowUps).mockResolvedValue({
      schema_version: '1.0.0',
      total: 0,
      limit: 200,
      offset: 0,
      returned: 0,
      follow_ups: [],
      persistence_limitation: 'JSON local store',
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      disclaimer: 'Synthetic only',
    })
    vi.mocked(careManagementService.fetchMemberReview).mockResolvedValue({
      schema_version: '1.0.0',
      review: {
        member_ref: 'PAT000010',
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
      persistence_limitation: 'JSON local store',
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      disclaimer: 'Synthetic only',
    })
    vi.mocked(careManagementService.fetchMemberReviewHistory).mockResolvedValue({
      schema_version: '1.0.0',
      member_ref: 'PAT000010',
      current_status: 'PENDING_REVIEW',
      event_count: 0,
      history: [],
      persistence_limitation: 'JSON local store',
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      disclaimer: 'Synthetic only',
    })
    vi.mocked(careManagementService.fetchMemberExplainability).mockRejectedValue(
      new Error('Not requested'),
    )

    renderRoute('/alerts')
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'CKD Risk Alerts' })).toBeInTheDocument()
      expect(screen.getByText('Member Risk Overview')).toBeInTheDocument()
    })
    expect(screen.queryByText('Data Quality Notices')).not.toBeInTheDocument()
    expect(screen.queryByText('Planned Capabilities')).not.toBeInTheDocument()

    renderRoute('/reviews')
    await waitFor(() => {
      expect(screen.getByText('No review history recorded yet')).toBeInTheDocument()
      expect(screen.getByText('Assigned CM: Unassigned')).toBeInTheDocument()
    })
  })
})
