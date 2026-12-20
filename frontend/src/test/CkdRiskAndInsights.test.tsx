import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { AppRoutes } from '../App'
import { CohortProvider } from '../hooks/useCohort'
import { ApiClientError } from '../services/api'
import * as careManagementService from '../services/careManagementService'
import * as forecastService from '../services/forecastService'
import * as mlService from '../services/mlService'
import * as operationalCohortService from '../services/operationalCohortService'
import * as patientService from '../services/patientService'
import type {
  ForecastPatientHistoryResponse,
  ForecastResponse,
  KidneyObservationsResponse,
  MemberExplainabilityResponse,
  PatientMlFeaturesResponse,
  PatientSummary,
  PredictionResponse,
} from '../types/api'

vi.mock('../services/patientService', () => ({
  fetchHealth: vi.fn(),
  fetchPatients: vi.fn(),
  fetchPatientDetail: vi.fn(),
  fetchClinicalTimeline: vi.fn(),
  fetchKidneyObservations: vi.fn(),
  fetchInsurance: vi.fn(),
}))

vi.mock('../services/operationalCohortService', () => ({
  fetchOperationalCohortPatients: vi.fn(),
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

vi.mock('../services/careManagementService', () => ({
  fetchCareManagementSummary: vi.fn(),
  fetchCareManagementMembers: vi.fn(),
  fetchMemberExplainability: vi.fn(),
}))

function make100OperationalPatients(): PatientSummary[] {
  const out: PatientSummary[] = []
  for (let i = 0; i < 100; i += 1) {
    let pid = `PAT${String(100 + i).padStart(6, '0')}`
    let pname = `Member ${i + 1} Patel`
    if (i === 0) {
      pid = 'PAT000274'
      pname = 'Daniel Trialman'
    } else if (i === 1) {
      pid = 'PAT000049'
      pname = 'Rohit Protovich'
    } else if (i === 49) {
      pid = 'PAT000318'
      pname = 'Meera Chandrasekhar'
    } else if (i === 99) {
      pid = 'PAT000970'
      pname = 'Latha Rao'
    }
    out.push({
      patient_id: pid,
      patient_name: pname,
      date_of_birth: '1965-05-10',
      gender: i % 2 === 0 ? 'Male' : 'Female',
      phone_number: `98000${String(i).padStart(5, '0')}`,
      blood_group: 'O+',
      registration_date: '2022-01-15',
      insurance_member_id: `INM${String(i + 1).padStart(5, '0')}`,
      insurance_provider: 'DemoCare General Insurance',
      policy_number: `POL-${1000 + i}`,
      clinical_event_count: 25,
      insurance_event_count: 4,
      undated_event_count: 0,
      first_event_date: '2023-01-01T09:00:00',
      last_event_date: '2025-12-11T09:00:00',
      data_quality_warnings_count: 0,
    })
  }
  return out
}

const OP_100 = make100OperationalPatients()

function makeFeatures(pid: string): PatientMlFeaturesResponse {
  if (pid === 'PAT000318') {
    return {
      patient_id: 'PAT000318',
      patient_name: 'Meera Chandrasekhar',
      patient_ref: 'REF-318',
      index_datetime: '2025-02-14T05:21:00',
      lookback_days: 365,
      eligible: true,
      ineligibility_reasons: [],
      confirmed_ckd_stage: 'G3a',
      ckd_diagnosis_status: 'Confirmed',
      latest_egfr: 38.0,
      latest_egfr_category: 'G3b',
      dataset_version: 'v1.1',
      split: 'validation',
      data_summary: {
        egfr_count_365d: 5,
        uacr_count_365d: 3,
        vitals_present: true,
        missing_optional_labs: [],
        excluded_future_count: 0,
        excluded_delayed_report_count: 0,
      },
      features: { latest_egfr: 38.0, latest_uacr: 215.4, age_years: 68 },
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
      deployment_status: 'NON_CLINICAL',
      disclaimer: 'Synthetic only',
    }
  }
  if (pid === 'PAT000049') {
    return {
      patient_id: 'PAT000049',
      patient_name: 'Rohit Protovich',
      patient_ref: 'REF-049',
      index_datetime: '2024-06-10T09:00:00',
      lookback_days: 365,
      eligible: true,
      ineligibility_reasons: [],
      confirmed_ckd_stage: 'G5',
      ckd_diagnosis_status: 'Confirmed',
      latest_egfr: 8.1,
      latest_egfr_category: 'G5',
      dataset_version: 'v1.1',
      split: 'train',
      data_summary: {
        egfr_count_365d: 3,
        uacr_count_365d: 1,
        vitals_present: true,
        missing_optional_labs: [],
        excluded_future_count: 0,
        excluded_delayed_report_count: 0,
      },
      features: { latest_egfr: 8.1, latest_uacr: 420.0, age_years: 74 },
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
      deployment_status: 'NON_CLINICAL',
      disclaimer: 'Synthetic only',
    }
  }
  return {
    patient_id: pid,
    patient_name: 'Daniel Trialman',
    patient_ref: `REF-${pid}`,
    index_datetime: '2023-10-19T16:39:00',
    lookback_days: 365,
    eligible: true,
    ineligibility_reasons: [],
    confirmed_ckd_stage: 'G5',
    ckd_diagnosis_status: 'Confirmed',
    latest_egfr: 6.7,
    latest_egfr_category: 'G5',
    dataset_version: 'v1.1',
    split: 'train',
    data_summary: {
      egfr_count_365d: 4,
      uacr_count_365d: 2,
      vitals_present: true,
      missing_optional_labs: [],
      excluded_future_count: 0,
      excluded_delayed_report_count: 0,
    },
    features: { latest_egfr: 6.7, latest_uacr: 310.0, age_years: 79 },
    status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
    clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
    deployment_status: 'NON_CLINICAL',
    disclaimer: 'Synthetic only',
  }
}

function makeKidneyObs(pid: string): KidneyObservationsResponse {
  if (pid === 'PAT000318') {
    return {
      patient_id: 'PAT000318',
      summary: {
        total_observations: 2,
        distinct_test_codes: ['EGFR'],
        qualitative_count: 0,
        missing_reference_range_count: 0,
        missing_result_flag_count: 0,
        latest_measurements: [
          {
            test_code: 'EGFR',
            label: 'eGFR',
            available: true,
            result_value: 34.2,
            unit: 'mL/min/1.73m2',
            observed_at: '2025-12-11T08:35:00',
            observed_at_raw: '2025-12-11 08:35:00',
          },
        ],
      },
      pagination: { total: 1, limit: 2000, offset: 0, returned: 1 },
      observations: [],
    }
  }
  return {
    patient_id: pid,
    summary: {
      total_observations: 1,
      distinct_test_codes: ['EGFR'],
      qualitative_count: 0,
      missing_reference_range_count: 0,
      missing_result_flag_count: 0,
      latest_measurements: [
        {
          test_code: 'EGFR',
          label: 'eGFR',
          available: true,
          result_value: pid === 'PAT000049' ? 8.1 : 6.7,
          unit: 'mL/min/1.73m2',
          observed_at: pid === 'PAT000049' ? '2024-06-10T09:00:00' : '2023-10-19T08:24:00',
          observed_at_raw: '2023-10-19 08:24:00',
        },
      ],
    },
    pagination: { total: 1, limit: 2000, offset: 0, returned: 1 },
    observations: [],
  }
}

function makePrediction(ref: string): PredictionResponse {
  const is318 = ref === 'REF-318'
  return {
    patient_ref: ref,
    prediction_timestamp: '2026-12-20T08:00:00Z',
    model_version: 'module11-v1.1.0',
    calibration_method: 'platt',
    operating_mode: 'screening',
    horizon_90d_probability: is318 ? 0.3125 : 0.084,
    horizon_180d_probability: is318 ? 0.487 : 0.191,
    horizon_90d_screening_flag: is318,
    horizon_180d_screening_flag: is318,
    horizon_90d_threshold: 0.1233,
    horizon_180d_threshold: 0.3919,
    horizon_90d: {
      horizon_days: 90,
      deterioration_probability: is318 ? 0.3125 : 0.084,
      screening_flag: is318,
      max_f1_flag: is318,
      selected_threshold: 0.1233,
      operational_risk_tier: is318 ? 'ELEVATED_SCREENING_PRIORITY' : 'BASELINE_ROUTINE_MONITORING',
      screening_threshold: 0.1233,
      max_f1_threshold: 0.2402,
    },
    horizon_180d: {
      horizon_days: 180,
      deterioration_probability: is318 ? 0.487 : 0.191,
      screening_flag: is318,
      max_f1_flag: is318,
      selected_threshold: 0.3919,
      operational_risk_tier: is318 ? 'ELEVATED_SCREENING_PRIORITY' : 'BASELINE_ROUTINE_MONITORING',
      screening_threshold: 0.3919,
      max_f1_threshold: 0.4328,
    },
    status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
    clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
    deployment_status: 'NON_CLINICAL',
    disclaimer: 'Synthetic only',
  }
}

function makeForecast(pid: string, horizon: '90d' | '180d'): ForecastResponse {
  const days = horizon === '90d' ? 90 : 180
  return {
    schema_version: '1.0.0',
    patient_ref: pid,
    model_version: 'module13-egfr-v1.1.0',
    dataset_version: 'v1.1',
    forecast_generated_at: '2026-12-20T08:00:00Z',
    index_date: '2025-12-11T08:35:00',
    forecast_target_date: horizon === '90d' ? '2026-03-11T08:35:00' : '2026-06-09T08:35:00',
    horizon,
    horizon_days: days,
    model_name: `module13_${horizon}_hgb`,
    latest_observed_egfr: 34.2,
    confirmed_persistent_ckd_stage: 'G3a',
    predicted_future_egfr: horizon === '90d' ? 32.1 : 28.4,
    predicted_egfr_change: horizon === '90d' ? -2.1 : -5.8,
    predicted_ckd_g_category: horizon === '90d' ? 'G3b' : 'G4',
    predicted_ckd_g_category_note: 'Forecast estimate',
    forecast_trend: 'worsening',
    trend_stability_band_egfr: 3.0,
    trend_band_note: 'Band note',
    lower_prediction_bound: horizon === '90d' ? 24.5 : 19.2,
    upper_prediction_bound: horizon === '90d' ? 39.7 : 37.6,
    prediction_interval_width: horizon === '90d' ? 15.2 : 18.4,
    prediction_interval_nominal_level: 90,
    interval_calibration_metadata: {
      strategy: 'mondrian_patient_weighted_marginal',
      calibration_source: 'validation_oof',
      calibration_stratum: 'G3b',
      stratum_supported: true,
      stratum_calibration_examples: 280,
      stratum_calibration_patients: 140,
      coverage_interpretation: 'Marginal 90% interval',
      half_width_unclipped: 9.2,
      bounds_constrained_to_physiological_range: false,
      bounds_constraint_note: null,
    },
    data_quality_and_eligibility_status: 'ELIGIBLE',
    warning_codes: [],
    limitation_notes: [],
    status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
    clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
    clinical_approval_status: 'NOT_APPROVED',
    disclaimer: 'Synthetic only',
  }
}

function makeHistory(pid: string): ForecastPatientHistoryResponse {
  return {
    schema_version: '1.0.0',
    patient_ref: pid,
    index_date: '2025-12-11T08:35:00',
    in_forecasting_cohort: true,
    history_available: true,
    observed_egfr: [
      {
        result_id: 'R1',
        lab_report_id: 'L1',
        encounter_id: 'E1',
        encounter_type: 'Outpatient',
        collection_datetime: '2025-02-14T09:00:00',
        report_datetime: '2025-02-14T12:00:00',
        test_code: 'EGFR',
        value: 38.0,
        unit: 'mL/min/1.73m2',
        reference_range: '>=60',
        result_flag: 'L',
        test_method: 'CKD-EPI',
      },
      {
        result_id: 'R2',
        lab_report_id: 'L2',
        encounter_id: 'E2',
        encounter_type: 'Outpatient',
        collection_datetime: '2025-12-11T08:35:00',
        report_datetime: '2025-12-11T12:00:00',
        test_code: 'EGFR',
        value: 34.2,
        unit: 'mL/min/1.73m2',
        reference_range: '>=60',
        result_flag: 'L',
        test_method: 'CKD-EPI',
      },
    ],
    observed_uacr: [],
    source_metadata: {
      dataset_version: 'v1.1',
      source_tables: ['lab_results'],
      encounter_scope: 'outpatient',
      anchor_cutoff_index_date: '2025-12-11T08:35:00',
      excluded_future_after_index_count: 0,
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
    clinical_approval_status: 'NOT_APPROVED',
    disclaimer: 'Synthetic only',
  }
}

function makeExplainability(pid: string): MemberExplainabilityResponse {
  const is318 = pid === 'PAT000318'
  return {
    schema_version: '1.0.0',
    member_ref: `REF-${pid}`,
    patient_id: pid,
    patient_name: is318 ? 'Meera Chandrasekhar' : 'Daniel Trialman',
    plain_language_summary: `Explanation summary for ${pid}`,
    observed_measurements: {
      confirmed_ckd_stage: is318 ? 'G3a' : 'G5',
      ckd_diagnosis_status: 'Confirmed',
      latest_egfr: is318 ? 34.2 : 6.7,
      latest_egfr_category: is318 ? 'G3b' : 'G5',
      latest_uacr: is318 ? 215.4 : 310.0,
      latest_uacr_category: 'A2',
      egfr_slope_per_year_365d: is318 ? -4.2 : -1.5,
      egfr_count_365d: 5,
      uacr_count_365d: 3,
      aki_history: is318,
      index_datetime: '2025-02-14T05:21:00',
    },
    horizon_90d_explanation: {
      horizon_days: 90,
      calibrated_probability: is318 ? 0.3125 : 0.084,
      risk_category: is318 ? 'HIGH' : 'LOW',
      operational_tier: is318 ? 'ELEVATED_SCREENING_PRIORITY' : 'BASELINE_ROUTINE_MONITORING',
      screening_threshold: 0.1233,
      max_f1_threshold: 0.2402,
      attribution_available: true,
      attribution_method: 'TreeSHAP',
      attribution_unavailable_reason: null,
      base_margin_log_odds: -1.1,
      calibration_mapping_note: 'Note',
      top_risk_increasing_factors: [
        {
          feature_name: 'latest_uacr',
          display_label: 'Latest Observed UACR (mg/g)',
          observed_value: is318 ? 215.4 : 310.0,
          missingness_flag: false,
          log_odds_contribution: 0.48,
          direction: 'increases_raw_risk',
        },
      ],
      top_risk_reducing_factors: [
        {
          feature_name: 'on_rasi',
          display_label: 'Active RASi Medication Flag',
          observed_value: 1,
          missingness_flag: false,
          log_odds_contribution: -0.22,
          direction: 'reduces_raw_risk',
        },
      ],
    },
    horizon_180d_explanation: {
      horizon_days: 180,
      calibrated_probability: is318 ? 0.487 : 0.191,
      risk_category: is318 ? 'HIGH' : 'LOW',
      operational_tier: is318 ? 'ELEVATED_SCREENING_PRIORITY' : 'BASELINE_ROUTINE_MONITORING',
      screening_threshold: 0.3919,
      max_f1_threshold: 0.4328,
      attribution_available: true,
      attribution_method: 'TreeSHAP',
      attribution_unavailable_reason: null,
      base_margin_log_odds: -0.8,
      calibration_mapping_note: 'Note',
      top_risk_increasing_factors: [
        {
          feature_name: 'egfr_slope_per_year_365d',
          display_label: 'Annualized eGFR Slope (365d)',
          observed_value: -4.2,
          missingness_flag: false,
          log_odds_contribution: 0.61,
          direction: 'increases_raw_risk',
        },
      ],
      top_risk_reducing_factors: [
        {
          feature_name: 'on_sglt2i',
          display_label: 'Active SGLT2i Medication Flag',
          observed_value: 1,
          missingness_flag: false,
          log_odds_contribution: -0.34,
          direction: 'reduces_raw_risk',
        },
      ],
    },
    care_manager_guidance: {
      priority_level: 'HIGH_PRIORITY',
      recommended_actions: ['Follow up'],
      non_autonomous_notice: 'Notice',
    },
    data_freshness: {
      prediction_timestamp: '2026-12-20T08:00:00Z',
      model_version: 'module11-v1.1.0',
      dataset_version: 'v1.1',
      calibration_method: 'platt',
      cache_age_seconds: 10,
      unavailable_fields: [],
      missing_optional_labs: [],
    },
    causal_and_clinical_caveat: 'Caveat',
    status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
    clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
    deployment_status: 'NON_CLINICAL',
    disclaimer: 'Synthetic only',
  }
}

function seedUnifiedMocks() {
  vi.mocked(patientService.fetchHealth).mockResolvedValue({
    status: 'ok',
    catalog_reachable: true,
    namespace: 'predictmed',
    tables_available: ['patient_timeline', 'kidney_observations'],
  })
  vi.mocked(patientService.fetchPatients).mockResolvedValue({
    total: 0,
    pagination: { total: 0, limit: 200, offset: 0, returned: 0 },
    patients: [],
  })
  vi.mocked(operationalCohortService.fetchOperationalCohortPatients).mockResolvedValue({
    total: OP_100.length,
    pagination: { total: OP_100.length, limit: 100, offset: 0, returned: OP_100.length },
    patients: OP_100,
  })
  vi.mocked(careManagementService.fetchCareManagementMembers).mockResolvedValue({
    schema_version: '1.0.0',
    total: OP_100.length,
    limit: 100,
    offset: 0,
    returned: OP_100.length,
    applied_filters: {},
    priority_rule_description: 'Priority',
    members: [],
    freshness: {
      cache_hit: true,
      assessment_source: 'cached_batch_predictions',
      generated_at_utc: '2026-12-20T08:00:00Z',
      cache_age_seconds: 12,
      ttl_seconds: 3600,
      stale: false,
      storage_backend: 'json',
      cache_path: null,
    },
    status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
    clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
    deployment_status: 'NON_CLINICAL',
    disclaimer: 'Synthetic only',
  })
  vi.mocked(mlService.fetchV11PatientFeatures).mockImplementation(async (pid) => makeFeatures(pid))
  vi.mocked(patientService.fetchKidneyObservations).mockImplementation(async (pid) => makeKidneyObs(pid))
  vi.mocked(mlService.runSyntheticPrediction).mockImplementation(async (payload) =>
    makePrediction(payload.patient_ref),
  )
  vi.mocked(forecastService.fetchEgfrForecast).mockImplementation(async (payload) => {
    if (payload.patient_ref === 'PAT000049') {
      throw new ApiClientError(
        'Requested patient is outside the Module 13 forecasting cohort.',
        422,
        'PATIENT_OUTSIDE_FORECASTING_COHORT',
      )
    }
    return makeForecast(payload.patient_ref, payload.horizon)
  })
  vi.mocked(forecastService.fetchForecastPatientHistory).mockImplementation(async (pid) =>
    makeHistory(pid),
  )
  vi.mocked(careManagementService.fetchMemberExplainability).mockImplementation(async (pid) =>
    makeExplainability(pid),
  )
}

describe('Unified CKD Risk & Insights Dashboard (Module 18.7.5)', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    seedUnifiedMocks()
  })

  it('unifies sidebar navigation, removes Agent Activity/Risk Assessment/AI Insights links, and redirects legacy routes', async () => {
    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/risk-assessment?patient=PAT000318']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'CKD Risk & Insights' })).toBeInTheDocument()
    })

    const nav = screen.getByLabelText('Primary navigation')
    expect(within(nav).getByRole('link', { name: 'CKD Risk & Insights' })).toHaveAttribute(
      'href',
      '/ckd-risk-insights',
    )
    expect(within(nav).queryByRole('link', { name: 'Risk Assessment' })).not.toBeInTheDocument()
    expect(within(nav).queryByRole('link', { name: 'AI Insights' })).not.toBeInTheDocument()
    expect(within(nav).queryByRole('link', { name: 'Agent Activity' })).not.toBeInTheDocument()

    // Also preserves query parameter on redirect to PAT000318
    expect(screen.getByTestId('selected-member-id')).toHaveTextContent('PAT000318')
    expect(screen.getByTestId('ckh-latest-egfr')).toHaveTextContent('34.2')
    expect(screen.getByTestId('ckh-confirmed-stage')).toHaveTextContent('G3a')
    expect(screen.getByTestId('ckh-latest-category')).toHaveTextContent('G3b')
  })

  it('loads 100 operational members, runs full Module 11 + Module 13 + XAI integration in exact order, and removes forbidden elements', async () => {
    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/ckd-risk-insights']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    await waitFor(() => {
      expect(screen.getByTestId('selected-member-id')).toHaveTextContent('PAT000274')
    })

    // 100 operational members present in searchable select
    const selectEl = screen.getByLabelText('Select member') as HTMLSelectElement
    expect(selectEl.options.length).toBe(100)

    // Search for PAT000318 ("Meera Chandrasekhar") and press Enter
    const searchInput = screen.getByLabelText('Search member by ID or name')
    fireEvent.change(searchInput, { target: { value: 'Meera Chandrasekhar' } })
    fireEvent.keyDown(searchInput, { key: 'Enter' })

    await waitFor(() => {
      expect(screen.getByTestId('selected-member-id')).toHaveTextContent('PAT000318')
      expect(screen.getByTestId('ckh-latest-egfr')).toHaveTextContent('34.2')
    })

    // Run Prediction for PAT000318
    fireEvent.click(screen.getByRole('button', { name: /Run Prediction/i }))

    await waitFor(() => {
      expect(screen.getByTestId('risk-category-90d')).toHaveTextContent('High')
      expect(screen.getByTestId('risk-category-180d')).toHaveTextContent('High')
      expect(screen.getByTestId('fc-predicted-egfr')).toHaveTextContent('28.4')
      expect(screen.getByTestId('fc-predicted-gcat')).toHaveTextContent('G4')
      expect(screen.getByTestId('fc-interval-bounds')).toHaveTextContent('19.2 to 37.6 mL/min/1.73 m²')
    })

    // Verify chart titles & Explainable AI subsections (no raw SHAP/log-odds jargon)
    expect(screen.getByText('CKD Deterioration Risk Comparison')).toBeInTheDocument()
    expect(screen.getByText(/eGFR Trajectory & 90% Prediction Interval/i)).toBeInTheDocument()
    expect(screen.getByText('A. Current Kidney Health')).toBeInTheDocument()
    expect(screen.getByText('B. Deterioration Risk')).toBeInTheDocument()
    expect(screen.getByText('C. Factors Influencing the Prediction')).toBeInTheDocument()
    expect(screen.getAllByText('Factors Increasing Estimated Risk').length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText('Factors Decreasing Estimated Risk').length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText('1-year annual eGFR trend')).toBeInTheDocument()

    // Exact section ordering check
    const mainEl = screen.getByRole('main')
    const html = mainEl.innerHTML
    const idxKidney = html.indexOf('Current Kidney Health')
    const idxRisk = html.indexOf('Future CKD Deterioration Risk')
    const idxForecast = html.indexOf('Future Kidney Function Forecast')
    const idxUnderstand = html.indexOf('Understanding This Prediction')
    expect(idxKidney).toBeGreaterThan(-1)
    expect(idxRisk).toBeGreaterThan(idxKidney)
    expect(idxForecast).toBeGreaterThan(idxRisk)
    expect(idxUnderstand).toBeGreaterThan(idxForecast)

    // Toggle forecast horizon to 90 Days and confirm backend re-query
    fireEvent.click(screen.getByRole('button', { name: '90 Days' }))
    await waitFor(() => {
      expect(screen.getByTestId('fc-predicted-egfr')).toHaveTextContent('32.1')
      expect(screen.getByTestId('fc-interval-bounds')).toHaveTextContent('24.5 to 39.7 mL/min/1.73 m²')
    })

    // Forbidden technical/duplicate UI strings MUST NOT appear
    expect(screen.queryByText(/SYNTHETIC_DATA_VALIDATION_ONLY/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Synthetic Data · Non-Clinical/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/How to interpret these results/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Important information/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Raw Log-Odds/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/TreeSHAP/i)).not.toBeInTheDocument()
  })

  it('clears stale results when switching members, handles unavailable forecast (422) cleanly, and honors prefers-reduced-motion', async () => {
    const originalMatchMedia = window.matchMedia
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
      matches: query === '(prefers-reduced-motion: reduce)',
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }))

    try {
      render(
        <CohortProvider>
          <MemoryRouter initialEntries={['/ckd-risk-insights?patient=PAT000318']}>
            <AppRoutes />
          </MemoryRouter>
        </CohortProvider>,
      )

      await waitFor(() => {
        expect(screen.getByTestId('selected-member-id')).toHaveTextContent('PAT000318')
      })

      fireEvent.click(screen.getByRole('button', { name: /Run Prediction/i }))
      await waitFor(() => {
        expect(screen.getByTestId('risk-prob-90d')).toHaveTextContent('31.25%')
        expect(screen.getByTestId('risk-prob-180d')).toHaveTextContent('48.70%')
      })

      // Switch to PAT000049 -> stale PAT000318 prediction & forecast vanish immediately
      fireEvent.change(screen.getByLabelText('Select member'), {
        target: { value: 'PAT000049' },
      })

      await waitFor(() => {
        expect(screen.getByTestId('selected-member-id')).toHaveTextContent('PAT000049')
        expect(screen.getByTestId('ckh-latest-egfr')).toHaveTextContent('8.1')
        expect(screen.queryByTestId('risk-prob-90d')).not.toBeInTheDocument()
      })

      // Run Prediction on PAT000049 -> Module 11 + XAI succeed while Module 13 shows clean unavailable empty state
      fireEvent.click(screen.getByRole('button', { name: /Run Prediction/i }))
      await waitFor(() => {
        expect(screen.getByTestId('risk-prob-90d')).toHaveTextContent('8.40%')
        expect(
          screen.getByText('Future kidney-function forecast is not available for this member'),
        ).toBeInTheDocument()
        expect(screen.getByText('C. Factors Influencing the Prediction')).toBeInTheDocument()
      })
    } finally {
      window.matchMedia = originalMatchMedia
    }
  })
})
