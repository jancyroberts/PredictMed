import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { useState } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { CkdModelPredictionsSection } from '../components/CkdModelPredictionsSection'
import { LongitudinalEgfrForecastSection } from '../components/LongitudinalEgfrForecastSection'
import { CohortContext, type CohortContextValue } from '../hooks/cohortContext'
import { ApiClientError } from '../services/api'
import * as forecastService from '../services/forecastService'
import * as mlService from '../services/mlService'
import * as patientService from '../services/patientService'
import type {
  ForecastHealthResponse,
  ForecastHorizon,
  ForecastModelsResponse,
  ForecastResponse,
  V11PatientListResponse,
} from '../types/api'

vi.mock('../services/forecastService', () => ({
  fetchForecastHealth: vi.fn(),
  fetchForecastModels: vi.fn(),
  fetchEgfrForecast: vi.fn(),
}))

vi.mock('../services/mlService', () => ({
  fetchMlHealth: vi.fn(),
  fetchMlModels: vi.fn(),
  fetchPatientMlFeatures: vi.fn(),
  fetchV11Patients: vi.fn(),
  fetchV11PatientFeatures: vi.fn(),
  runSyntheticPrediction: vi.fn(),
}))

vi.mock('../services/patientService', () => ({
  fetchPatientDetail: vi.fn(),
}))

vi.mock('../services/careManagementService', () => ({
  fetchCareManagementSummary: vi.fn().mockRejectedValue(new Error('Not seeded in unit test')),
  fetchCareManagementMembers: vi.fn().mockRejectedValue(new Error('Not seeded in unit test')),
  fetchAssignments: vi.fn().mockRejectedValue(new Error('Not seeded in unit test')),
  fetchFollowUps: vi.fn().mockRejectedValue(new Error('Not seeded in unit test')),
  fetchMemberReview: vi.fn(),
  fetchMemberReviewHistory: vi.fn(),
  fetchMemberExplainability: vi.fn(),
}))

const MOCK_FORECAST_HEALTH: ForecastHealthResponse = {
  status: 'ok',
  models_ready: true,
  schema_version: 'module13_step6_v1',
  model_version: '1.0.0',
  horizons_available: [90, 180],
  calibrators_verified: true,
  artifact_integrity_verified: true,
  detail: 'Forecast models and calibrators verified',
  status_label: 'SYNTHETIC_DATA_VALIDATION_ONLY',
  clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
  clinical_approval_status: 'NOT_APPROVED_FOR_CLINICAL_USE',
}

const MOCK_FORECAST_MODELS: ForecastModelsResponse = {
  schema_version: 'module13_step6_v1',
  model_version: '1.0.0',
  dataset_version: 'PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1',
  feature_count: 67,
  feature_names: ['latest_egfr'],
  feature_list_sha256: 'manifest_sha',
  status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
  clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
  clinical_approval_status: 'NOT_APPROVED_FOR_CLINICAL_USE',
  disclaimer: 'SYNTHETIC_DATA_VALIDATION_ONLY disclaimer',
  models: {
    '180d': {
      horizon_days: 180,
      horizon_role: 'PRIMARY',
      model_family: 'HistGradientBoostingRegressor',
      inference_mode: 'persistence_anchored_residual_delta',
      clip_bounds: [0, 150],
      model_name: 'predictmed_egfr_forecast_180d_hgb_residual_delta',
      model_version: '1.0.0',
      model_artifact_path: 'models/module13/step6_packaging/forecast_180d_hgb.joblib',
      model_artifact_sha256: 'sha180',
      feature_manifest_sha256: 'manifest_sha',
      calibrator_artifact_sha256: 'cal180',
      supported_interval_levels: [80, 90, 95],
      calibration_strategy_primary: 'split_conformal_oof_residual',
      feature_count: 67,
      dataset_version: 'PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1',
      loaded_in_memory: true,
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
      clinical_approval_status: 'NOT_APPROVED_FOR_CLINICAL_USE',
    },
    '90d': {
      horizon_days: 90,
      horizon_role: 'SECONDARY',
      model_family: 'HistGradientBoostingRegressor',
      inference_mode: 'persistence_anchored_residual_delta',
      clip_bounds: [0, 150],
      model_name: 'predictmed_egfr_forecast_90d_hgb_residual_delta',
      model_version: '1.0.0',
      model_artifact_path: 'models/module13/step6_packaging/forecast_90d_hgb.joblib',
      model_artifact_sha256: 'sha90',
      feature_manifest_sha256: 'manifest_sha',
      calibrator_artifact_sha256: 'cal90',
      supported_interval_levels: [80, 90, 95],
      calibration_strategy_primary: 'split_conformal_oof_residual',
      feature_count: 67,
      dataset_version: 'PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1',
      loaded_in_memory: true,
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
      clinical_approval_status: 'NOT_APPROVED_FOR_CLINICAL_USE',
    },
  },
}

const MOCK_V11_LIST: V11PatientListResponse = {
  dataset_version: 'PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1',
  total: 3,
  patients: [
    {
      patient_id: 'PAT000005',
      patient_name: 'Kavita Iyer',
      split: 'validation',
      index_datetime: '2025-07-07T09:16:00',
      confirmed_ckd_stage: 'G4',
      latest_egfr: 28.6,
      eligible_90d: true,
      eligible_180d: true,
      eligible_both: true,
    },
    {
      patient_id: 'PAT000001',
      patient_name: 'Aarav Sharma',
      split: 'train',
      index_datetime: '2025-06-15T10:00:00',
      confirmed_ckd_stage: null,
      latest_egfr: 86.4,
      eligible_90d: true,
      eligible_180d: true,
      eligible_both: true,
    },
    {
      patient_id: 'PAT000032',
      patient_name: 'Rohan Nair',
      split: 'train',
      index_datetime: '2025-05-10T08:00:00',
      confirmed_ckd_stage: 'G3a',
      latest_egfr: 52.0,
      eligible_90d: false,
      eligible_180d: false,
      eligible_both: false,
    },
  ],
}

function makeForecastResponse(
  overrides: Partial<ForecastResponse> & { horizon?: ForecastHorizon } = {},
): ForecastResponse {
  const horizon: ForecastHorizon = overrides.horizon ?? '180d'
  return {
    schema_version: 'module13_step6_v1',
    patient_ref: 'PM-FA780AEC015A',
    dataset_version: 'PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1',
    index_date: '2025-07-07T09:16:00',
    horizon,
    horizon_days: horizon === '180d' ? 180 : 90,
    forecast_target_date: horizon === '180d' ? '2026-01-03T09:16:00' : '2025-10-05T09:16:00',
    latest_observed_egfr: 28.6,
    confirmed_persistent_ckd_stage: 'G4',
    predicted_egfr_change: horizon === '180d' ? -0.49 : 0.27,
    predicted_future_egfr: horizon === '180d' ? 28.11 : 28.87,
    predicted_ckd_g_category: 'G4',
    predicted_ckd_g_category_note:
      'Forecasted future G category derived strictly from predicted eGFR; NOT a confirmed persistent CKD diagnosis.',
    prediction_interval_nominal_level: 90,
    lower_prediction_bound: horizon === '180d' ? 25.43 : 26.82,
    upper_prediction_bound: horizon === '180d' ? 30.79 : 30.93,
    prediction_interval_width: horizon === '180d' ? 5.36 : 4.11,
    interval_calibration_metadata: {
      strategy: 'split_conformal_oof_residual',
      calibration_source: 'oof_residuals_v1.1',
      calibration_stratum: 'G4_G5',
      stratum_supported: true,
      stratum_calibration_examples: 180,
      stratum_calibration_patients: 42,
      coverage_interpretation:
        'Approximate patient-weighted marginal coverage across OOF calibration residuals.',
      half_width_unclipped: 2.68,
      bounds_constrained_to_physiological_range: true,
      bounds_constraint_note: null,
    },
    forecast_trend: 'stable',
    trend_stability_band_egfr: 3.0,
    trend_band_note: 'Change within +/- 3.0 mL/min/1.73m2 analytical stability band.',
    model_name:
      horizon === '180d'
        ? 'predictmed_egfr_forecast_180d_hgb_residual_delta'
        : 'predictmed_egfr_forecast_90d_hgb_residual_delta',
    model_version: '1.0.0',
    forecast_generated_at: '2026-12-17T08:00:00Z',
    data_quality_and_eligibility_status: 'ELIGIBLE',
    warning_codes: ['PRIOR_AKI_OR_FLUCTUATING_TRAJECTORY'],
    limitation_notes: ['Based on synthetic longitudinal dataset v1.1 only.'],
    status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
    clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
    clinical_approval_status: 'NOT_APPROVED_FOR_CLINICAL_USE',
    disclaimer: 'SYNTHETIC_DATA_VALIDATION_ONLY disclaimer',
    ...overrides,
  }
}

beforeEach(() => {
  vi.resetAllMocks()
  vi.mocked(forecastService.fetchForecastHealth).mockResolvedValue(MOCK_FORECAST_HEALTH)
  vi.mocked(forecastService.fetchForecastModels).mockResolvedValue(MOCK_FORECAST_MODELS)
  vi.mocked(forecastService.fetchEgfrForecast).mockImplementation(async (req) => {
    if (req.patient_ref === 'PAT000032') {
      throw new ApiClientError(
        'Patient PAT000032 has fewer than 2 pre-index outpatient eGFR observations.',
        422,
        'INSUFFICIENT_HISTORICAL_OBSERVATIONS',
        'PAT000032',
      )
    }
    if (req.patient_ref === 'PAT000001') {
      return makeForecastResponse({
        patient_ref: 'PM-93DB49238299',
        horizon: req.horizon,
        horizon_days: req.horizon === '180d' ? 180 : 90,
        latest_observed_egfr: 86.4,
        confirmed_persistent_ckd_stage: null,
        predicted_egfr_change: req.horizon === '90d' ? -1.4 : -2.1,
        predicted_future_egfr: req.horizon === '90d' ? 85.0 : 84.3,
        predicted_ckd_g_category: 'G2',
        prediction_interval_nominal_level: req.interval_level,
        lower_prediction_bound: 77.0,
        upper_prediction_bound: 93.0,
        prediction_interval_width: 16.0,
        warning_codes:
          req.horizon === '90d' ? ['EARLY_CKD_90D_LIMITED_SUPPORT_WIDE_INTERVAL'] : [],
      })
    }
    return makeForecastResponse({
      horizon: req.horizon,
      prediction_interval_nominal_level: req.interval_level,
      lower_prediction_bound:
        req.interval_level === 95 ? 24.5 : req.horizon === '180d' ? 25.43 : 26.82,
      upper_prediction_bound:
        req.interval_level === 95 ? 31.7 : req.horizon === '180d' ? 30.79 : 30.93,
      prediction_interval_width:
        req.interval_level === 95 ? 7.2 : req.horizon === '180d' ? 5.36 : 4.11,
      interval_calibration_metadata: {
        strategy: 'split_conformal_oof_residual',
        calibration_source: 'oof_residuals_v1.1',
        calibration_stratum: 'G4_G5',
        stratum_supported: true,
        stratum_calibration_examples: 180,
        stratum_calibration_patients: 42,
        half_width_unclipped: 2.68,
        bounds_constrained_to_physiological_range: true,
        bounds_constraint_note: null,
        coverage_interpretation:
          req.coverage_mode === 'patient_max_simultaneous'
            ? 'Conservative patient-max simultaneous trajectory coverage.'
            : 'Approximate patient-weighted marginal coverage across OOF calibration residuals.',
      },
    })
  })
})

describe('LongitudinalEgfrForecastSection (Module 13.8)', () => {
  it('loads 180d forecast for selected patient and separates observed vs predicted stage & disclaimers', async () => {
    render(
      <LongitudinalEgfrForecastSection
        selectedPatientId="PAT000005"
        patients={MOCK_V11_LIST.patients}
      />,
    )

    await waitFor(() => {
      expect(screen.getByText('28.11')).toBeInTheDocument()
    })

    expect(forecastService.fetchEgfrForecast).toHaveBeenCalledWith(
      {
        patient_ref: 'PAT000005',
        horizon: '180d',
        interval_level: 90,
        coverage_mode: 'patient_weighted_marginal',
      },
      expect.any(AbortSignal),
    )

    expect(screen.getByText(/Forecast Models Verified \(1\.0\.0\)/i)).toBeInTheDocument()
    expect(screen.getByText('28.6')).toBeInTheDocument()
    expect(screen.getByText('Latest Observed eGFR')).toBeInTheDocument()
    expect(screen.getByText('Confirmed Persistent CKD Stage')).toBeInTheDocument()
    expect(screen.getByText('Predicted Future G Category')).toBeInTheDocument()
    expect(screen.getByText(/\(Forecasted\)/i)).toBeInTheDocument()
    expect(screen.getByText(/PRIOR_AKI_OR_FLUCTUATING_TRAJECTORY/i)).toBeInTheDocument()
    expect(
      screen.getByText(
        /SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE/i,
      ),
    ).toBeInTheDocument()
    // Chart does not fabricate prior historical points when none are provided
    expect(screen.getByText(/multi-point prior labs are not fabricated or interpolated/i)).toBeInTheDocument()
  })

  it('switches horizon (180d -> 90d), prediction interval (90% -> 95%), and coverage mode via backend API', async () => {
    render(
      <LongitudinalEgfrForecastSection
        selectedPatientId="PAT000005"
        patients={MOCK_V11_LIST.patients}
      />,
    )

    await waitFor(() => {
      expect(screen.getByText('28.11')).toBeInTheDocument()
    })

    fireEvent.click(screen.getByRole('button', { name: '90 Days' }))
    await waitFor(() => {
      expect(screen.getByText('28.87')).toBeInTheDocument()
    })
    expect(forecastService.fetchEgfrForecast).toHaveBeenLastCalledWith(
      {
        patient_ref: 'PAT000005',
        horizon: '90d',
        interval_level: 90,
        coverage_mode: 'patient_weighted_marginal',
      },
      expect.any(AbortSignal),
    )

    fireEvent.change(screen.getByLabelText('Select prediction interval level'), {
      target: { value: '95' },
    })
    await waitFor(() => {
      expect(screen.getByText(/95% Conformal Prediction Interval/i)).toBeInTheDocument()
    })

    fireEvent.change(screen.getByLabelText('Select conformal coverage mode'), {
      target: { value: 'patient_max_simultaneous' },
    })
    await waitFor(() => {
      expect(forecastService.fetchEgfrForecast).toHaveBeenLastCalledWith(
        {
          patient_ref: 'PAT000005',
          horizon: '90d',
          interval_level: 95,
          coverage_mode: 'patient_max_simultaneous',
        },
        expect.any(AbortSignal),
      )
    })
  })

  it('displays warning codes on patient switch and clean blocked state for ineligible 422 responses', async () => {
    const onPatientChange = vi.fn()
    render(
      <LongitudinalEgfrForecastSection
        onSelectedPatientChange={onPatientChange}
        patients={MOCK_V11_LIST.patients}
      />,
    )

    await waitFor(() => {
      expect(screen.getByText('28.11')).toBeInTheDocument()
    })

    fireEvent.change(screen.getByLabelText('Select patient for eGFR forecast'), {
      target: { value: 'PAT000001' },
    })
    expect(onPatientChange).toHaveBeenCalledWith('PAT000001')
    await waitFor(() => {
      expect(screen.getByText('84.30')).toBeInTheDocument()
    })

    // Switch to blocked patient PAT000032
    fireEvent.change(screen.getByLabelText('Select patient for eGFR forecast'), {
      target: { value: 'PAT000032' },
    })
    await waitFor(() => {
      expect(
        screen.getByText(/Forecast Blocked \/ Ineligible \(INSUFFICIENT_HISTORICAL_OBSERVATIONS\)/i),
      ).toBeInTheDocument()
    })
    expect(screen.getByText('HTTP 422')).toBeInTheDocument()
  })

  it('shows service unavailable notice cleanly when forecast health fails', async () => {
    vi.mocked(forecastService.fetchForecastHealth).mockRejectedValueOnce(
      new ApiClientError('Forecast artifacts unavailable', 503, 'FORECAST_SERVICE_UNAVAILABLE'),
    )

    render(
      <LongitudinalEgfrForecastSection
        selectedPatientId="PAT000005"
        patients={MOCK_V11_LIST.patients}
      />,
    )

    await waitFor(() => {
      expect(screen.getByText('Forecasting Service Unavailable')).toBeInTheDocument()
    })
    expect(screen.getByText('Forecast artifacts unavailable')).toBeInTheDocument()
  })

  it('renders both Module 11 Risk Assessment and Module 13 eGFR Forecast cleanly with synced patient state', async () => {
    vi.mocked(mlService.fetchV11Patients).mockResolvedValue(MOCK_V11_LIST)
    vi.mocked(patientService.fetchPatientDetail).mockResolvedValue(null as never)

    const cohortValue: CohortContextValue = {
      patients: [],
      patientsLoading: false,
      patientsError: null,
      operationalPatients: [],
      operationalLoading: false,
      operationalError: null,
      health: null,
      healthLoading: false,
      selectedPatientId: '',
      setSelectedPatientId: vi.fn(),
      refreshCohort: vi.fn(),
    }

    function DualHarness() {
      const [patientId, setPatientId] = useState('')
      return (
        <div className="space-y-6">
          <CkdModelPredictionsSection
            selectedPatientId={patientId}
            onSelectedPatientChange={setPatientId}
          />
          <LongitudinalEgfrForecastSection
            selectedPatientId={patientId}
            onSelectedPatientChange={setPatientId}
            patients={MOCK_V11_LIST.patients}
          />
        </div>
      )
    }

    render(
      <MemoryRouter initialEntries={['/ckd-risk-insights']}>
        <CohortContext.Provider value={cohortValue}>
          <DualHarness />
        </CohortContext.Provider>
      </MemoryRouter>,
    )

    await waitFor(() => {
      expect(screen.getByText('CKD Deterioration Risk Assessment')).toBeInTheDocument()
      expect(screen.getByText('Longitudinal eGFR Forecast')).toBeInTheDocument()
    })

    // Default patient PAT000005 syncs from Module 11 patient list into Module 13 forecast section
    await waitFor(() => {
      expect(screen.getByText('28.11')).toBeInTheDocument()
    })

    // Switching patient in Module 13 forecast updates Module 11 dropdown too
    fireEvent.change(screen.getByLabelText('Select patient for eGFR forecast'), {
      target: { value: 'PAT000001' },
    })
    await waitFor(() => {
      expect(screen.getByLabelText('Select Dataset v1.1 patient')).toHaveValue('PAT000001')
      expect(screen.getByText('84.30')).toBeInTheDocument()
    })
  })
})
