import { render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'

import { AppRoutes } from '../App'
import { CohortProvider } from '../hooks/useCohort'
import * as careManagementService from '../services/careManagementService'
import * as forecastService from '../services/forecastService'
import * as mlService from '../services/mlService'
import * as patientService from '../services/patientService'

vi.mock('../services/careManagementService', () => ({
  fetchCareManagementSummary: vi.fn(),
  fetchCareManagementMembers: vi.fn(),
}))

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

vi.mock('../services/mlService', () => ({
  fetchMlHealth: vi.fn(),
  fetchMlModels: vi.fn(),
  fetchPatientMlFeatures: vi.fn(),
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

function seedBaseCohort() {
  vi.mocked(patientService.fetchHealth).mockResolvedValue({
    status: 'ok',
    catalog_reachable: true,
    namespace: 'predictmed',
    tables_available: ['patient_master'],
  })
  vi.mocked(patientService.fetchPatients).mockResolvedValue({
    total: 1,
    pagination: { total: 1, limit: 10, offset: 0, returned: 1 },
    patients: [
      {
        patient_id: 'HP00037',
        patient_name: 'Kumar Balaji',
        date_of_birth: '1965-02-10',
        gender: 'Male',
        phone_number: '0000100037',
        blood_group: 'A+',
        registration_date: '2024-02-01',
        insurance_member_id: null,
        insurance_provider: null,
        policy_number: null,
        clinical_event_count: 14,
        insurance_event_count: 0,
        undated_event_count: 0,
        first_event_date: '2025-01-01T00:00:00',
        last_event_date: '2026-08-12T00:00:00',
        data_quality_warnings_count: 0,
      },
    ],
  })
}

describe('Module 18.3 Patients, PatientDetails & KidneyHealth', () => {
  it('renders modernized 100-member operational Patients Directory without old 8248/Lakehouse cohort switchers', async () => {
    seedBaseCohort()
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
      review_status_note: '100-member operational cohort',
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
    vi.mocked(careManagementService.fetchCareManagementMembers).mockResolvedValue({
      schema_version: '1.1.0',
      total: 100,
      limit: 10,
      offset: 0,
      returned: 1,
      applied_filters: {},
      priority_rule_description: 'HIGH -> MEDIUM -> LOW',
      members: [
        {
          member_ref: 'PM-REF-0010',
          patient_id: 'PAT000010',
          patient_name: 'Revathi Examplar',
          split: 'validation',
          index_datetime: '2024-05-01T09:00:00',
          prediction_available: true,
          ineligibility_reasons: [],
          queue_priority_rank: 1,
          risk_category: 'HIGH',
          horizon_90d_probability: 0.42,
          horizon_90d_risk_category: 'HIGH',
          horizon_90d_operational_tier: 'ELEVATED_SCREENING_PRIORITY',
          horizon_180d_probability: 0.68,
          horizon_180d_risk_category: 'HIGH',
          horizon_180d_operational_tier: 'ELEVATED_SCREENING_PRIORITY',
          confirmed_ckd_stage: 'G3a',
          latest_egfr: 34.4,
          latest_egfr_category: 'G3b',
          latest_uacr: 112.5,
          latest_uacr_category: 'A2',
          review_status: 'PENDING_REVIEW',
          review_status_note: 'Pending review',
          care_manager_prompt: 'Priority outreach',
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
      disclaimer: 'Synthetic only',
    })

    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/patients']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    await waitFor(() => {
      expect(screen.getByTestId('patients-total-monitored')).toHaveTextContent('100')
      expect(screen.getAllByText('PAT000010').length).toBeGreaterThanOrEqual(1)
      expect(screen.getAllByText('Revathi Examplar').length).toBeGreaterThanOrEqual(1)
      expect(screen.getAllByText('34.4').length).toBeGreaterThanOrEqual(1)
      expect(screen.getAllByText('G3a').length).toBeGreaterThanOrEqual(1)
    })

    expect(screen.queryByText(/Lakehouse Clinical Cohort/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Dataset v1\.1 ML & Forecast Cohort/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/ML Eligibility/i)).not.toBeInTheDocument()
  })

  it('renders Dataset v1.1 PatientDetails separating Confirmed Stage from Latest eGFR Category plus Risk & Forecast links', async () => {
    seedBaseCohort()
    vi.mocked(mlService.fetchV11PatientFeatures).mockResolvedValue({
      patient_id: 'PAT000010',
      patient_name: 'Revathi Examplar',
      patient_ref: 'PM-REF-0010',
      index_datetime: '2024-05-01T09:00:00',
      lookback_days: 365,
      eligible: true,
      ineligibility_reasons: [],
      confirmed_ckd_stage: 'G3a',
      ckd_diagnosis_status: 'Confirmed',
      latest_egfr: 34.4,
      latest_egfr_category: 'G3b',
      dataset_version: 'v1.1',
      split: 'validation',
      data_summary: {
        egfr_count_365d: 4,
        uacr_count_365d: 2,
        vitals_present: true,
        missing_optional_labs: [],
        excluded_future_count: 0,
        excluded_delayed_report_count: 0,
      },
      features: {
        sex: 'F',
        age_years: 64,
        latest_uacr: 112.5,
      },
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
      deployment_status: 'NON_CLINICAL',
      disclaimer: 'Synthetic only',
    })

    vi.mocked(forecastService.fetchForecastPatientHistory).mockResolvedValue({
      schema_version: '1.0.0',
      patient_ref: 'PM-REF-0010',
      index_date: '2024-05-01T09:00:00',
      in_forecasting_cohort: true,
      history_available: true,
      observed_egfr: [
        {
          result_id: 'R1',
          lab_report_id: 'L1',
          encounter_id: 'E1',
          encounter_type: 'Outpatient',
          collection_datetime: '2023-11-01T09:00:00',
          report_datetime: '2023-11-01T14:00:00',
          test_code: 'EGFR',
          value: 41.2,
          unit: 'mL/min/1.73m2',
          reference_range: '>=60',
          result_flag: 'LOW',
          test_method: 'CKD-EPI',
        },
        {
          result_id: 'R2',
          lab_report_id: 'L2',
          encounter_id: 'E2',
          encounter_type: 'Outpatient',
          collection_datetime: '2024-05-01T09:00:00',
          report_datetime: '2024-05-01T14:00:00',
          test_code: 'EGFR',
          value: 34.4,
          unit: 'mL/min/1.73m2',
          reference_range: '>=60',
          result_flag: 'LOW',
          test_method: 'CKD-EPI',
        },
      ],
      observed_uacr: [],
      source_metadata: {
        dataset_version: 'PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1',
        source_tables: ['Hospital/lab_reports.csv', 'Hospital/lab_results.csv'],
        encounter_scope: 'all_encounters_report_datetime_lte_index_date',
        anchor_cutoff_index_date: '2024-05-01T09:00:00',
        excluded_future_after_index_count: 1,
      },
      data_quality: {
        total_egfr_points: 2,
        outpatient_egfr_points: 2,
        total_uacr_points: 0,
        missing_unit_count: 0,
        missing_reference_range_count: 0,
        undated_count: 0,
        quality_notes: [],
      },
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
      clinical_approval_status: 'NOT_APPROVED_FOR_CLINICAL_USE',
      disclaimer: 'Synthetic only',
    })

    vi.mocked(mlService.runSyntheticPrediction).mockResolvedValue({
      patient_ref: 'PM-REF-0010',
      prediction_timestamp: '2026-12-18T12:00:00Z',
      horizon_90d_probability: 0.19,
      horizon_180d_probability: 0.44,
      horizon_90d_screening_flag: true,
      horizon_180d_screening_flag: true,
      horizon_90d_threshold: 0.1233,
      horizon_180d_threshold: 0.3919,
      operating_mode: 'screening',
      horizon_90d: {
        horizon_days: 90,
        deterioration_probability: 0.19,
        screening_flag: true,
        max_f1_flag: false,
        selected_threshold: 0.1233,
        screening_threshold: 0.1233,
        max_f1_threshold: 0.2402,
        operational_risk_tier: 'MODERATE_MONITORING_PRIORITY',
      },
      horizon_180d: {
        horizon_days: 180,
        deterioration_probability: 0.44,
        screening_flag: true,
        max_f1_flag: true,
        selected_threshold: 0.3919,
        screening_threshold: 0.3919,
        max_f1_threshold: 0.4328,
        operational_risk_tier: 'ELEVATED_SCREENING_PRIORITY',
      },
      model_version: 'module11-v1.1.0',
      calibration_method: 'platt',
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
      deployment_status: 'NON_CLINICAL',
      disclaimer: 'Synthetic only',
    })

    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/patients/PAT000010']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText('Revathi Examplar')).toBeInTheDocument()
      expect(screen.getByText('Confirmed CKD G3a')).toBeInTheDocument()
      expect(screen.getByText('G3b')).toBeInTheDocument()
      expect(screen.getByText('34.4 mL/min/1.73m²')).toBeInTheDocument()
      expect(screen.getByText('112.5 mg/g')).toBeInTheDocument()
      expect(screen.getByText('19.00%')).toBeInTheDocument()
      expect(screen.getByText('44.00%')).toBeInTheDocument()
      expect(screen.getByText(/Open Observed eGFR & Forecast Chart/i)).toBeInTheDocument()
    })
  })

  it('renders redesigned HP Cohort Kidney Health page without forecast/telemetry banners', async () => {
    seedBaseCohort()
    vi.mocked(patientService.fetchKidneyObservations).mockResolvedValue({
      patient_id: 'HP00037',
      summary: {
        total_observations: 5,
        distinct_test_codes: ['CREAT', 'EGFR', 'NA', 'UACR', 'UPROT_DS'],
        qualitative_count: 1,
        missing_reference_range_count: 1,
        missing_result_flag_count: 1,
      },
      pagination: { total: 5, limit: 2000, offset: 0, returned: 5 },
      observations: [
        {
          result_id: 'R1',
          event_id: 'labres:R1',
          patient_id: 'HP00037',
          lab_report_id: 'L1',
          encounter_id: 'E1',
          observed_at: '2025-08-01T09:06:00',
          observed_at_raw: '2025-08-01 09:06:00',
          test_code: 'EGFR',
          test_name: 'Estimated GFR',
          result_value: 98.1,
          result_text: null,
          unit: 'mL/min/1.73 m2',
          unit_normalized: 'ml/min/1.73 m2',
          reference_range: '>=90',
          result_flag: 'Normal',
          test_method: 'CKD-EPI',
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
          lab_report_id: 'L1',
          encounter_id: 'E1',
          observed_at: '2025-08-01T09:06:00',
          observed_at_raw: '2025-08-01 09:06:00',
          test_code: 'CREAT',
          test_name: 'Serum Creatinine',
          result_value: 0.94,
          result_text: null,
          unit: 'mg/dL',
          unit_normalized: 'mg/dl',
          reference_range: '0.7-1.3',
          result_flag: 'Normal',
          test_method: 'Enzymatic',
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
          lab_report_id: 'L1',
          encounter_id: 'E1',
          observed_at: '2025-08-01T09:11:00',
          observed_at_raw: '2025-08-01 09:11:00',
          test_code: 'UACR',
          test_name: 'Urine Albumin-to-Creatinine Ratio',
          result_value: 8.7,
          result_text: null,
          unit: 'mg/g',
          unit_normalized: 'mg/g',
          reference_range: '<30',
          result_flag: 'Normal',
          test_method: 'Immunoturbidimetric',
          source_table: 'lab_results',
          source_file: 'lab_results.csv',
          source_row_number: 3,
          ingestion_source: 'phase3_batch',
          ingested_at: '2026-12-08T17:56:53Z',
        },
        {
          result_id: 'R4',
          event_id: 'labres:R4',
          patient_id: 'HP00037',
          lab_report_id: 'L1',
          encounter_id: 'E1',
          observed_at: '2025-08-01T09:06:00',
          observed_at_raw: '2025-08-01 09:06:00',
          test_code: 'NA',
          test_name: 'Serum Sodium',
          result_value: 140.0,
          result_text: null,
          unit: 'mmol/L',
          unit_normalized: 'mmol/l',
          reference_range: '135-145',
          result_flag: 'Normal',
          test_method: 'ISE',
          source_table: 'lab_results',
          source_file: 'lab_results.csv',
          source_row_number: 4,
          ingestion_source: 'phase3_batch',
          ingested_at: '2026-12-08T17:56:53Z',
        },
        {
          result_id: 'R5',
          event_id: 'labres:R5',
          patient_id: 'HP00037',
          lab_report_id: 'L1',
          encounter_id: 'E1',
          observed_at: '2025-08-01T09:11:00',
          observed_at_raw: '2025-08-01 09:11:00',
          test_code: 'UPROT_DS',
          test_name: 'Urine Protein (Dipstick)',
          result_value: null,
          result_text: '1+',
          unit: null,
          unit_normalized: null,
          reference_range: null,
          result_flag: null,
          test_method: 'Dipstick',
          source_table: 'lab_results',
          source_file: 'lab_results.csv',
          source_row_number: 5,
          ingestion_source: 'phase3_batch',
          ingested_at: '2026-12-08T17:56:53Z',
        },
      ],
    })

    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/kidney-health']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText('Selected Member')).toBeInTheDocument()
      expect(screen.getByText('Latest Measurements')).toBeInTheDocument()
      expect(screen.getByText('Kidney Health Trends')).toBeInTheDocument()
      expect(screen.getByText('All Kidney Observations')).toBeInTheDocument()
      expect(screen.getByTestId('latest-value-EGFR')).toHaveTextContent('98.1')
      expect(screen.getByTestId('latest-value-CREAT')).toHaveTextContent('0.94')
      expect(screen.getByTestId('latest-value-UACR')).toHaveTextContent('8.7')
      expect(screen.getByText('1+')).toBeInTheDocument()
    })

    expect(screen.queryByText(/Model-Generated Forecast Estimate/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Null Reference Ranges/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Null Result Flags/i)).not.toBeInTheDocument()
  })
})
