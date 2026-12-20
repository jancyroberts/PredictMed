import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { CkdModelPredictionsSection } from '../components/CkdModelPredictionsSection'
import * as mlService from '../services/mlService'
import { mapTierToUserRiskCategory } from '../utils/riskMapping'

vi.mock('../services/mlService', () => ({
  fetchMlHealth: vi.fn(),
  fetchMlModels: vi.fn(),
  fetchPatientMlFeatures: vi.fn(),
  fetchV11Patients: vi.fn(),
  fetchV11PatientFeatures: vi.fn(),
  runSyntheticPrediction: vi.fn(),
}))

const MOCK_V11_LIST = {
  dataset_version: 'PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1',
  total: 2,
  patients: [
    {
      patient_id: 'PAT000406',
      patient_name: 'Deepak Verma',
      split: 'validation' as const,
      index_datetime: '2022-07-14T22:18:00',
      confirmed_ckd_stage: 'G3b',
      latest_egfr: 26.6,
      eligible_90d: true,
      eligible_180d: true,
      eligible_both: true,
    },
    {
      patient_id: 'PAT000017',
      patient_name: 'Ananya Rao',
      split: 'validation' as const,
      index_datetime: '2025-10-13T20:58:00',
      confirmed_ckd_stage: null,
      latest_egfr: 100.6,
      eligible_90d: false,
      eligible_180d: false,
      eligible_both: false,
    },
  ],
}

const MOCK_MODELS = {
  model_version: 'module11-v1.1.0',
  training_dataset_version: 'PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1',
  feature_count: 55,
  feature_names: [],
  feature_manifest_sha256: 'abc123',
  status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
  clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
  deployment_status: 'NOT_APPROVED_FOR_CLINICAL_USE',
  disclaimer: 'SYNTHETIC_DATA_VALIDATION_ONLY disclaimer',
  models: {
    '90d': {
      model_name: 'predictmed_ckd_deterioration_90d_xgboost_platt',
      model_version: 'module11-v1.1.0',
      prediction_horizon_days: 90,
      algorithm: 'XGBoost',
      calibration_method: 'platt',
      model_artifact_path: 'models/module11/horizon_90d/calibrated_xgboost.joblib',
      model_artifact_sha256: 'sha90',
      feature_count: 55,
      screening_threshold: 0.123298,
      max_f1_threshold: 0.240188,
      default_threshold: 0.5,
      training_dataset_version: 'PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1',
      loaded_in_memory: true,
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
      deployment_status: 'NOT_APPROVED_FOR_CLINICAL_USE',
    },
    '180d': {
      model_name: 'predictmed_ckd_deterioration_180d_xgboost_platt',
      model_version: 'module11-v1.1.0',
      prediction_horizon_days: 180,
      algorithm: 'XGBoost',
      calibration_method: 'platt',
      model_artifact_path: 'models/module11/horizon_180d/calibrated_xgboost.joblib',
      model_artifact_sha256: 'sha180',
      feature_count: 55,
      screening_threshold: 0.391906,
      max_f1_threshold: 0.432791,
      default_threshold: 0.5,
      training_dataset_version: 'PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1',
      loaded_in_memory: true,
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
      deployment_status: 'NOT_APPROVED_FOR_CLINICAL_USE',
    },
  },
}

describe('Clinical Alerts CKD Deterioration Risk Assessment & Visualization', () => {
  it('maps backend operational tiers cleanly to LOW, MEDIUM, and HIGH', () => {
    expect(mapTierToUserRiskCategory('BASELINE_ROUTINE_MONITORING')).toBe('LOW')
    expect(mapTierToUserRiskCategory('MODERATE_MONITORING_PRIORITY')).toBe('MEDIUM')
    expect(mapTierToUserRiskCategory('ELEVATED_SCREENING_PRIORITY')).toBe('HIGH')
  })

  it('displays 90-Day & 180-Day cards, LOW/MEDIUM/HIGH categories, Future Risk graph, and interpretation panel', async () => {
    vi.clearAllMocks()
    vi.mocked(mlService.fetchV11Patients).mockResolvedValue(MOCK_V11_LIST)
    vi.mocked(mlService.fetchMlModels).mockResolvedValue(MOCK_MODELS)
    vi.mocked(mlService.fetchV11PatientFeatures).mockResolvedValue({
      patient_id: 'PAT000406',
      patient_name: 'Deepak Verma',
      patient_ref: 'PM-REF406',
      index_datetime: '2022-07-14T22:18:00',
      lookback_days: 365,
      eligible: true,
      ineligibility_reasons: [],
      confirmed_ckd_stage: 'G3a',
      ckd_diagnosis_status: 'Confirmed',
      latest_egfr: 34.4,
      latest_egfr_category: 'G3b',
      dataset_version: 'PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1',
      split: 'validation',
      data_summary: {
        egfr_count_365d: 5,
        uacr_count_365d: 3,
        vitals_present: true,
        missing_optional_labs: [],
        excluded_future_count: 0,
        excluded_delayed_report_count: 0,
      },
      features: { age_years: 67, latest_egfr: 26.6 },
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
      deployment_status: 'NOT_APPROVED_FOR_CLINICAL_USE',
      disclaimer: 'Synthetic disclaimer',
    })
    vi.mocked(mlService.runSyntheticPrediction).mockResolvedValue({
      patient_ref: 'PM-REF406',
      prediction_timestamp: '2026-12-17T05:20:00Z',
      horizon_90d_probability: 0.168143,
      horizon_180d_probability: 0.670799,
      horizon_90d_screening_flag: true,
      horizon_180d_screening_flag: true,
      horizon_90d_threshold: 0.123298,
      horizon_180d_threshold: 0.391906,
      operating_mode: 'screening',
      horizon_90d: {
        horizon_days: 90,
        deterioration_probability: 0.168143,
        screening_flag: true,
        max_f1_flag: false,
        selected_threshold: 0.123298,
        screening_threshold: 0.123298,
        max_f1_threshold: 0.240188,
        operational_risk_tier: 'MODERATE_MONITORING_PRIORITY',
      },
      horizon_180d: {
        horizon_days: 180,
        deterioration_probability: 0.670799,
        screening_flag: true,
        max_f1_flag: true,
        selected_threshold: 0.391906,
        screening_threshold: 0.391906,
        max_f1_threshold: 0.432791,
        operational_risk_tier: 'ELEVATED_SCREENING_PRIORITY',
      },
      model_version: 'module11-v1.1.0',
      calibration_method: 'platt',
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
      deployment_status: 'NOT_APPROVED_FOR_CLINICAL_USE',
      disclaimer: 'Synthetic disclaimer',
    })

    render(<CkdModelPredictionsSection />)

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Run Prediction/i })).toBeEnabled()
    })

    fireEvent.click(screen.getByRole('button', { name: /Run Prediction/i }))

    await waitFor(() => {
      expect(screen.getByText('90-Day Risk Prediction')).toBeInTheDocument()
    })

    expect(mlService.fetchV11PatientFeatures).toHaveBeenCalledWith('PAT000406')
    expect(mlService.runSyntheticPrediction).toHaveBeenCalledWith({
      patient_ref: 'PM-REF406',
      operating_mode: 'screening',
      features: { age_years: 67, latest_egfr: 26.6 },
    })

    expect(screen.getAllByText('16.81%').length).toBeGreaterThanOrEqual(2)
    expect(screen.getAllByText('67.08%').length).toBeGreaterThanOrEqual(2)
    expect(screen.getAllByText('MEDIUM').length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText('HIGH').length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText('G3a').length).toBeGreaterThanOrEqual(2)
    expect(screen.getAllByText('G3b').length).toBeGreaterThanOrEqual(2)
    expect(screen.getByText('Confirmed CKD Stage')).toBeInTheDocument()
    expect(screen.getByText('Latest eGFR Category')).toBeInTheDocument()
    expect(screen.getByText('34.4 mL/min/1.73 m²')).toBeInTheDocument()
    expect(
      screen.getByText(/Why Confirmed CKD Stage \(G3a\) differs from Latest eGFR Category \(G3b\)/i),
    ).toBeInTheDocument()
    expect(screen.getByText('Future CKD Deterioration Risk')).toBeInTheDocument()
    expect(screen.getByText('What does this prediction mean?')).toBeInTheDocument()
    expect(screen.getByText('90-Day vs. 180-Day Outcome Probabilities')).toBeInTheDocument()
    expect(screen.getByText('Provisional LOW / MEDIUM / HIGH Meaning')).toBeInTheDocument()
    expect(screen.getByText(/Module 11 vs\. Module 13 Scope:/i)).toBeInTheDocument()
    expect(
      screen.getByText(
        /SYNTHETIC_DATA_VALIDATION_ONLY – NOT CLINICALLY VALIDATED – NOT APPROVED FOR CLINICAL USE/i,
      ),
    ).toBeInTheDocument()
  })

  it('shows clear ineligibility reason without calling /predict for ineligible v1.1 patient', async () => {
    vi.clearAllMocks()
    vi.mocked(mlService.fetchV11Patients).mockResolvedValue(MOCK_V11_LIST)
    vi.mocked(mlService.fetchMlModels).mockResolvedValue(MOCK_MODELS)
    vi.mocked(mlService.fetchV11PatientFeatures).mockResolvedValue({
      patient_id: 'PAT000017',
      patient_name: 'Ananya Rao',
      patient_ref: 'PM-REF017',
      index_datetime: '2025-10-13T20:58:00',
      lookback_days: 365,
      eligible: false,
      ineligibility_reasons: [
        'No confirmed CKD diagnosis stage (G1–G5) is recorded prior to this index date in Dataset v1.1.',
      ],
      confirmed_ckd_stage: null,
      ckd_diagnosis_status: 'None',
      latest_egfr: 100.6,
      dataset_version: 'PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1',
      split: 'validation',
      data_summary: {
        egfr_count_365d: 2,
        uacr_count_365d: 0,
        vitals_present: true,
        missing_optional_labs: ['UACR'],
        excluded_future_count: 0,
        excluded_delayed_report_count: 0,
      },
      features: null,
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
      deployment_status: 'NOT_APPROVED_FOR_CLINICAL_USE',
      disclaimer: '',
    })

    render(<CkdModelPredictionsSection />)

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Run Prediction/i })).toBeEnabled()
    })

    fireEvent.change(screen.getByLabelText(/Select Dataset v1.1 patient/i), {
      target: { value: 'PAT000017' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Run Prediction/i }))

    await waitFor(() => {
      expect(
        screen.getByText('Patient Not Eligible for CKD Deterioration Prediction'),
      ).toBeInTheDocument()
    })
    expect(mlService.runSyntheticPrediction).not.toHaveBeenCalled()
  })

  it('displays clear error alert when API fails', async () => {
    vi.clearAllMocks()
    vi.mocked(mlService.fetchV11Patients).mockResolvedValue(MOCK_V11_LIST)
    vi.mocked(mlService.fetchMlModels).mockRejectedValue(
      new Error('FastAPI ML inference offline'),
    )
    vi.mocked(mlService.fetchV11PatientFeatures).mockResolvedValue({
      patient_ref: 'PM-ERR',
      index_datetime: '2022-07-14T22:18:00',
      lookback_days: 365,
      eligible: false,
      ineligibility_reasons: [],
      confirmed_ckd_stage: null,
      ckd_diagnosis_status: 'None',
      data_summary: {
        egfr_count_365d: 0,
        uacr_count_365d: 0,
        vitals_present: false,
        missing_optional_labs: [],
        excluded_future_count: 0,
        excluded_delayed_report_count: 0,
      },
      features: null,
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
      deployment_status: 'NOT_APPROVED_FOR_CLINICAL_USE',
      disclaimer: '',
    })

    render(<CkdModelPredictionsSection />)

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Run Prediction/i })).toBeEnabled()
    })
    fireEvent.click(screen.getByRole('button', { name: /Run Prediction/i }))

    await waitFor(() => {
      expect(screen.getByText('CKD Risk Assessment Request Failed')).toBeInTheDocument()
    })
    expect(screen.getByText('FastAPI ML inference offline')).toBeInTheDocument()
  })
})
