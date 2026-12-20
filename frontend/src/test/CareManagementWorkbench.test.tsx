import { fireEvent, render, screen, waitFor } from '@testing-library/react'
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

describe('Module 18.6 Care Manager Workbench (/reviews)', () => {
  it('renders 100-member operational queue, TreeSHAP XAI, assignment, review workflow, and timezone follow-up creation', async () => {
    vi.mocked(patientService.fetchHealth).mockResolvedValue({
      status: 'ok',
      catalog_reachable: true,
      namespace: 'predictmed',
      tables_available: ['patient_master'],
    })
    vi.mocked(patientService.fetchPatients).mockResolvedValue({
      total: 0,
      pagination: { total: 0, limit: 100, offset: 0, returned: 0 },
      patients: [],
    })

    vi.mocked(careManagementService.fetchCareManagementSummary).mockResolvedValue({
      schema_version: '1.0.0',
      total_non_test_cohort_members: 100,
      total_eligible_members_assessed: 100,
      ineligible_or_unavailable_count: 0,
      high_risk_count: 28,
      medium_risk_count: 34,
      low_risk_count: 38,
      review_tracking_initialized: true,
      review_tracking_status: 'INITIALIZED',
      members_requiring_review_count: 90,
      members_under_review_count: 6,
      completed_reviews_count: 4,
      review_status_note: '100-member operational scope active',
      priority_rule_description: '180d risk tier descending',
      model_version: 'module11-v1.1.0',
      calibration_method: 'platt',
      dataset_version: 'v1.1',
      operating_mode: 'screening',
      thresholds: { screening: 0.1233 },
      freshness: {
        cache_hit: true,
        assessment_source: 'cache',
        generated_at_utc: '2026-12-19T00:00:00Z',
        cache_age_seconds: 12,
        ttl_seconds: 3600,
        stale: false,
        storage_backend: 'json_file',
        cache_path: null,
      },
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
      deployment_status: 'NOT_APPROVED_FOR_CLINICAL_USE',
      disclaimer: 'Synthetic validation only',
    })

    vi.mocked(careManagementService.fetchCareManagementMembers).mockResolvedValue({
      schema_version: '1.0.0',
      total: 1,
      limit: 100,
      offset: 0,
      returned: 1,
      applied_filters: {},
      priority_rule_description: '180d probability descending',
      members: [
        {
          member_ref: 'PAT000014',
          patient_id: 'PAT000014',
          patient_name: 'Sample Operational Member',
          split: 'train',
          index_datetime: '2024-06-01T09:00:00',
          prediction_available: true,
          ineligibility_reasons: [],
          queue_priority_rank: 1,
          risk_category: 'HIGH',
          horizon_90d_probability: 0.34,
          horizon_90d_risk_category: 'HIGH',
          horizon_90d_operational_tier: 'ELEVATED_SCREENING_PRIORITY',
          horizon_180d_probability: 0.62,
          horizon_180d_risk_category: 'HIGH',
          horizon_180d_operational_tier: 'ELEVATED_SCREENING_PRIORITY',
          confirmed_ckd_stage: 'G3b',
          latest_egfr: 33.8,
          latest_egfr_category: 'G3b',
          latest_uacr: 420.0,
          latest_uacr_category: 'A3',
          review_status: 'PENDING_REVIEW',
          review_status_note: 'Awaiting initial review',
          care_manager_prompt: 'High-priority review recommended',
          prediction_timestamp: '2026-12-19T00:00:00Z',
          unavailable_fields: [],
        },
      ],
      freshness: {
        cache_hit: true,
        assessment_source: 'cache',
        generated_at_utc: '2026-12-19T00:00:00Z',
        cache_age_seconds: 12,
        ttl_seconds: 3600,
        stale: false,
        storage_backend: 'json_file',
        cache_path: null,
      },
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
      deployment_status: 'NOT_APPROVED_FOR_CLINICAL_USE',
      disclaimer: 'Synthetic validation only',
    })

    vi.mocked(careManagementService.fetchAssignments).mockResolvedValue({
      schema_version: '1.0.0',
      total: 0,
      assignments: [],
      persistence_limitation: 'JSON store',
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
      persistence_limitation: 'JSON store',
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      disclaimer: 'Synthetic only',
    })

    vi.mocked(careManagementService.fetchMemberReview).mockResolvedValue({
      schema_version: '1.0.0',
      review: {
        member_ref: 'PAT000014',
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
      disclaimer: 'Synthetic only',
    })

    vi.mocked(careManagementService.fetchMemberReviewHistory).mockResolvedValue({
      schema_version: '1.0.0',
      member_ref: 'PAT000014',
      current_status: 'PENDING_REVIEW',
      event_count: 0,
      history: [],
      persistence_limitation: 'JSON store',
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      disclaimer: 'Synthetic only',
    })

    vi.mocked(careManagementService.fetchMemberExplainability).mockResolvedValue({
      schema_version: '1.0.0',
      member_ref: 'PAT000014',
      patient_id: 'PAT000014',
      patient_name: 'Sample Operational Member',
      plain_language_summary:
        'PAT000014 shows elevated 180-day risk driven by declining eGFR and elevated UACR.',
      observed_measurements: {
        confirmed_ckd_stage: 'G3b',
        ckd_diagnosis_status: 'Confirmed',
        latest_egfr: 33.8,
        latest_egfr_category: 'G3b',
        latest_uacr: 420.0,
        latest_uacr_category: 'A3',
        egfr_slope_per_year_365d: -5.4,
        egfr_count_365d: 4,
        uacr_count_365d: 3,
        aki_history: false,
        index_datetime: '2024-06-01T09:00:00',
      },
      horizon_90d_explanation: {
        horizon_days: 90,
        calibrated_probability: 0.34,
        risk_category: 'HIGH',
        operational_tier: 'ELEVATED_SCREENING_PRIORITY',
        screening_threshold: 0.1233,
        max_f1_threshold: 0.2402,
        attribution_available: true,
        attribution_method: 'xgboost_pred_contribs_exact_treeshap',
        attribution_unavailable_reason: null,
        base_margin_log_odds: -1.4,
        calibration_mapping_note: 'Platt calibrated',
        top_risk_increasing_factors: [
          {
            feature_name: 'latest_uacr',
            display_label: 'Latest UACR (mg/g)',
            observed_value: 420,
            missingness_flag: false,
            log_odds_contribution: 0.72,
            direction: 'increases_raw_risk',
          },
        ],
        top_risk_reducing_factors: [
          {
            feature_name: 'egfr_slope_per_year_365d',
            display_label: '365d eGFR Slope',
            observed_value: -5.4,
            missingness_flag: false,
            log_odds_contribution: -0.15,
            direction: 'reduces_raw_risk',
          },
        ],
      },
      horizon_180d_explanation: {
        horizon_days: 180,
        calibrated_probability: 0.62,
        risk_category: 'HIGH',
        operational_tier: 'ELEVATED_SCREENING_PRIORITY',
        screening_threshold: 0.3919,
        max_f1_threshold: 0.4328,
        attribution_available: true,
        attribution_method: 'xgboost_pred_contribs_exact_treeshap',
        attribution_unavailable_reason: null,
        base_margin_log_odds: -0.9,
        calibration_mapping_note: 'Platt calibrated',
        top_risk_increasing_factors: [
          {
            feature_name: 'latest_uacr',
            display_label: 'Latest UACR (mg/g)',
            observed_value: 420,
            missingness_flag: false,
            log_odds_contribution: 0.94,
            direction: 'increases_raw_risk',
          },
        ],
        top_risk_reducing_factors: [],
      },
      care_manager_guidance: {
        priority_level: 'HIGH_PRIORITY',
        recommended_actions: ['Schedule outreach for repeat BMP and UACR'],
        non_autonomous_notice: 'Support tool only; clinician judgment required.',
      },
      data_freshness: {
        prediction_timestamp: '2026-12-19T00:00:00Z',
        model_version: 'module11-v1.1.0',
        dataset_version: 'v1.1',
        calibration_method: 'platt',
        cache_age_seconds: 12,
        unavailable_fields: [],
        missing_optional_labs: [],
      },
      causal_and_clinical_caveat: 'TreeSHAP attributions reflect associations, not causal effects.',
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
      deployment_status: 'NOT_APPROVED_FOR_CLINICAL_USE',
      disclaimer: 'Synthetic only',
    })

    vi.mocked(careManagementService.assignMemberCareManager).mockResolvedValue({
      schema_version: '1.0.0',
      assigned: true,
      assignment: {
        member_ref: 'PAT000014',
        assigned_care_manager: 'CM-ALICE',
        assignment_status: 'ASSIGNED',
        assigned_by: 'Lead Care Manager',
        assigned_at_utc: '2026-12-19T01:00:00Z',
        updated_at_utc: '2026-12-19T01:00:00Z',
        notes: 'Assigned for high-risk outreach',
        reassignment_history: [],
      },
      persistence_limitation: 'JSON store',
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      disclaimer: 'Synthetic only',
    })

    vi.mocked(careManagementService.startMemberReview).mockResolvedValue({
      schema_version: '1.0.0',
      review: {
        member_ref: 'PAT000014',
        review_status: 'IN_REVIEW',
        review_notes: null,
        follow_up_recommendation: null,
        started_by: 'Care Manager',
        started_at_utc: '2026-12-19T01:05:00Z',
        completed_by: null,
        completed_at_utc: null,
        reopened_count: 0,
        updated_at_utc: '2026-12-19T01:05:00Z',
        last_actor: 'Care Manager',
        history: [],
      },
      persistence_limitation: 'JSON store',
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      disclaimer: 'Synthetic only',
    })

    vi.mocked(careManagementService.createFollowUp).mockResolvedValue({
      schema_version: '1.0.0',
      follow_up: {
        follow_up_id: 'FU-001',
        member_ref: 'PAT000014',
        assigned_care_manager: 'CM-ALICE',
        scheduled_at: '2026-12-22T10:00:00',
        scheduled_at_utc: '2026-12-22T15:00:00Z',
        scheduled_timezone: 'America/New_York',
        follow_up_type: 'PHONE_OUTREACH',
        description: 'Outreach for repeat kidney labs and CKD care coordination',
        status: 'SCHEDULED',
        created_at_utc: '2026-12-19T01:10:00Z',
        updated_at_utc: '2026-12-19T01:10:00Z',
        created_by: 'Care Manager',
        updated_by: 'Care Manager',
        completion_notes: null,
        cancellation_reason: null,
      },
      persistence_limitation: 'JSON store',
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      disclaimer: 'Synthetic only',
    })

    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/reviews']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText('Operational Cohort')).toBeInTheDocument()
      expect(screen.getByText('100')).toBeInTheDocument()
      expect(screen.getAllByText('PAT000014').length).toBeGreaterThanOrEqual(2)
      expect(
        screen.getByText('Explainable AI — Contributing Factors & Evidence (PAT000014)'),
      ).toBeInTheDocument()
      expect(screen.getAllByText('Latest UACR (mg/g)').length).toBeGreaterThanOrEqual(2)
    })

    fireEvent.click(screen.getByRole('button', { name: /Assign Care Manager/i }))
    await waitFor(() => {
      expect(careManagementService.assignMemberCareManager).toHaveBeenCalledWith(
        'PAT000014',
        expect.objectContaining({ care_manager_id: 'CM-ALICE' }),
      )
    })

    fireEvent.click(screen.getByRole('button', { name: /Start Review/i }))
    await waitFor(() => {
      expect(careManagementService.startMemberReview).toHaveBeenCalledWith(
        'PAT000014',
        expect.objectContaining({ actor: 'Care Manager' }),
      )
    })

    fireEvent.click(screen.getByRole('button', { name: /Schedule Follow-Up/i }))
    await waitFor(() => {
      expect(careManagementService.createFollowUp).toHaveBeenCalledWith(
        expect.objectContaining({
          member_ref: 'PAT000014',
          scheduled_at: '2026-12-22T10:00:00-05:00',
          timezone_name: 'America/New_York',
          follow_up_type: 'PHONE_OUTREACH',
        }),
      )
    })
  })
})
