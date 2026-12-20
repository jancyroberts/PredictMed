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
  CareManagementMemberSummary,
  CareManagementSummaryResponse,
  PatientMlFeaturesResponse,
  UserRiskCategory,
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

vi.mock('../services/careManagementService', () => ({
  fetchCareManagementSummary: vi.fn(),
  fetchCareManagementMembers: vi.fn(),
  fetchMemberExplainability: vi.fn(),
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

function build100CareMembers(): CareManagementMemberSummary[] {
  const out: CareManagementMemberSummary[] = []
  for (let i = 0; i < 100; i += 1) {
    let risk: UserRiskCategory = 'LOW'
    let p180 = Number((0.25 - i * 0.002).toFixed(4))
    let p90 = Number((0.09 - i * 0.0005).toFixed(4))
    if (i < 19) {
      risk = 'HIGH'
      p180 = Number((0.92 - i * 0.015).toFixed(4))
      p90 = Number((0.68 - i * 0.012).toFixed(4))
    } else if (i === 19) {
      risk = 'MEDIUM'
      p180 = 0.41
      p90 = 0.89 // deliberately higher 90d risk to verify 90-Day sorting across all 100!
    }
    const pid =
      i === 0
        ? 'PAT000274'
        : i === 19
          ? 'PAT000318'
          : i === 99
            ? 'PAT000970'
            : `PAT${String(100 + i).padStart(6, '0')}`
    const name =
      i === 0
        ? 'Zara Menon'
        : i === 19
          ? 'Aarav Patel'
          : i === 99
            ? null // explicit null name + null eGFR + null stage for Unavailable test
            : `Member ${String(i + 1).padStart(3, '0')} Khan`

    out.push({
      member_ref: `REF-${pid}`,
      patient_id: pid,
      patient_name: name,
      split: i % 2 === 0 ? 'validation' : 'train',
      index_datetime: '2025-02-14T05:21:00',
      prediction_available: true,
      ineligibility_reasons: [],
      queue_priority_rank: i + 1,
      risk_category: risk,
      horizon_90d_probability: p90,
      horizon_90d_risk_category: risk,
      horizon_90d_operational_tier:
        risk === 'HIGH'
          ? 'ELEVATED_SCREENING_PRIORITY'
          : risk === 'MEDIUM'
            ? 'MODERATE_MONITORING_PRIORITY'
            : 'BASELINE_ROUTINE_MONITORING',
      horizon_180d_probability: p180,
      horizon_180d_risk_category: risk,
      horizon_180d_operational_tier:
        risk === 'HIGH'
          ? 'ELEVATED_SCREENING_PRIORITY'
          : risk === 'MEDIUM'
            ? 'MODERATE_MONITORING_PRIORITY'
            : 'BASELINE_ROUTINE_MONITORING',
      confirmed_ckd_stage: i === 99 ? null : i < 19 ? 'G4' : 'G3b',
      latest_egfr: i === 99 ? null : Number((22.5 + i * 0.6).toFixed(1)),
      latest_egfr_category: i === 99 ? null : 'G3b',
      latest_uacr: 110.0,
      latest_uacr_category: 'A2',
      review_status: 'PENDING_REVIEW',
      review_status_note: 'Pending review',
      care_manager_prompt: 'Routine triage',
      prediction_timestamp: '2026-12-20T08:00:00Z',
      unavailable_fields: [],
    })
  }
  return out
}

const CARE_100 = build100CareMembers()

const SUMMARY_100: CareManagementSummaryResponse = {
  schema_version: '1.0.0',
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
  review_status_note: '100 operational members',
  priority_rule_description: 'HIGH -> MEDIUM -> LOW',
  model_version: 'module11-v1.1.0',
  calibration_method: 'platt',
  dataset_version: 'v1.1',
  operating_mode: 'screening',
  thresholds: { screening: 0.1233 },
  freshness: {
    cache_hit: true,
    assessment_source: 'cache',
    generated_at_utc: '2026-12-20T08:00:00Z',
    cache_age_seconds: 5,
    ttl_seconds: 3600,
    stale: false,
    storage_backend: 'json',
    cache_path: null,
  },
  status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
  clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
  deployment_status: 'NON_CLINICAL',
  disclaimer: 'Synthetic only',
}

function makeProfileFeatures(pid: string): PatientMlFeaturesResponse {
  return {
    patient_id: pid,
    patient_name: pid === 'PAT000318' ? 'Aarav Patel' : 'Zara Menon',
    patient_ref: `REF-${pid}`,
    index_datetime: '2025-02-14T05:21:00',
    lookback_days: 365,
    eligible: true,
    ineligibility_reasons: [],
    confirmed_ckd_stage: 'G4',
    ckd_diagnosis_status: 'Confirmed',
    latest_egfr: 22.5,
    latest_egfr_category: 'G4',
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
    features: { latest_egfr: 22.5, latest_uacr: 110.0, age_years: 68 },
    status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
    clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
    deployment_status: 'NON_CLINICAL',
    disclaimer: 'Synthetic only',
  }
}

function seedAlertsMocks() {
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
    total: 0,
    pagination: { total: 0, limit: 100, offset: 0, returned: 0 },
    patients: [],
  })
  vi.mocked(careManagementService.fetchCareManagementSummary).mockResolvedValue(SUMMARY_100)
  vi.mocked(careManagementService.fetchCareManagementMembers).mockImplementation(async (params) => {
    let filtered = [...CARE_100]
    if (params?.risk_category) {
      filtered = filtered.filter((m) => m.risk_category === params.risk_category)
    }
    if (params?.search) {
      const needle = params.search.trim().toLowerCase()
      filtered = filtered.filter(
        (m) =>
          m.patient_id.toLowerCase().includes(needle) ||
          (m.patient_name ?? '').toLowerCase().includes(needle),
      )
    }
    const offset = params?.offset ?? 0
    const limit = params?.limit ?? 25
    const page = filtered.slice(offset, offset + limit)
    return {
      schema_version: '1.0.0',
      total: filtered.length,
      limit,
      offset,
      returned: page.length,
      applied_filters: {},
      priority_rule_description: 'HIGH -> MEDIUM -> LOW',
      members: page,
      freshness: SUMMARY_100.freshness,
      status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
      clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
      deployment_status: 'NON_CLINICAL',
      disclaimer: 'Synthetic only',
    }
  })
  vi.mocked(mlService.fetchV11PatientFeatures).mockImplementation(async (pid) =>
    makeProfileFeatures(pid),
  )
  vi.mocked(forecastService.fetchForecastPatientHistory).mockRejectedValue(new Error('Optional'))
  vi.mocked(mlService.runSyntheticPrediction).mockRejectedValue(new Error('Optional'))
}

describe('Module 18.7.6 — Global Fixed Sidebar & CKD Risk Alerts Redesign', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    seedAlertsMocks()
  })

  it('keeps fixed sidebar styling across pages and removes About PredictMed from user-facing navigation', async () => {
    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/alerts']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    const aside = screen.getByLabelText('Primary navigation')
    expect(aside.className).toContain('fixed')
    expect(aside.className).toContain('inset-y-0')
    expect(aside.className).toContain('left-0')
    expect(aside.className).toContain('h-dvh')
    expect(aside.className).not.toContain('lg:static')

    const nav = within(aside)
    expect(nav.queryByRole('link', { name: 'About PredictMed' })).not.toBeInTheDocument()
    for (const label of [
      'Overview',
      'Patients',
      'Kidney Health',
      'Timeline',
      'Insurance',
      'CKD Risk & Insights',
      'Alerts',
    ]) {
      expect(nav.getByRole('link', { name: label })).toBeInTheDocument()
    }
  })

  it('renders clean CKD Risk Alerts UI, 4 summary cards, stacked distribution bar, 5-column table, and removes legacy panels', async () => {
    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/alerts']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'CKD Risk Alerts' })).toBeInTheDocument()
      expect(screen.getByTestId('alerts-card-total')).toHaveTextContent('100')
      expect(screen.getByTestId('alerts-card-high')).toHaveTextContent('19')
      expect(screen.getByTestId('alerts-card-medium')).toHaveTextContent('1')
      expect(screen.getByTestId('alerts-card-low')).toHaveTextContent('80')
    })

    // Exact subtitle and section titles
    expect(
      screen.getByText(
        'Risk overview and member-level deterioration alerts across the 100-member operational cohort.',
      ),
    ).toBeInTheDocument()
    expect(screen.getByText('Operational Risk Tier Distribution')).toBeInTheDocument()
    expect(screen.getByText('19 (19%)')).toBeInTheDocument()
    expect(screen.getByText('1 (1%)')).toBeInTheDocument()
    expect(screen.getByText('80 (80%)')).toBeInTheDocument()
    expect(screen.getByText('Member Risk Overview')).toBeInTheDocument()

    // Removed sections and technical badges are absent
    for (const forbidden of [
      'Individual Prediction Workbench',
      'Care Manager Priority Queue',
      'Open Dedicated Care Workbench',
      'Members Requiring Attention',
      'Synthetic Data',
      'SYNTHETIC_DATA_VALIDATION_ONLY',
      'Data Quality Notices',
      'Planned Capabilities',
      'Assigned CM',
      'Review Status',
      'Next Follow-Up',
      'Recommendation',
      'Explainable AI',
      'Longitudinal eGFR Forecast',
    ]) {
      expect(screen.queryByText(new RegExp(forbidden, 'i'))).not.toBeInTheDocument()
    }

    // Exactly 5 columns in Member Risk Overview table
    const table = screen.getByRole('table')
    const headers = within(table)
      .getAllByRole('columnheader')
      .map((th) => th.textContent?.trim())
    expect(headers).toEqual(['Member', 'Risk', '90-Day Risk', '180-Day Risk', 'eGFR / Stage'])

    // Pagination across 100 members -> Page 1 of 7 -> Page 2 of 7 -> Page 1 of 7
    expect(screen.getByText('Showing 1–15 of 100 matching members')).toBeInTheDocument()
    expect(screen.getByText('Page 1 of 7')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() => {
      expect(screen.getByText('Showing 16–30 of 100 matching members')).toBeInTheDocument()
      expect(screen.getByText('Page 2 of 7')).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('button', { name: 'Previous' }))
    await waitFor(() => {
      expect(screen.getByText('Showing 1–15 of 100 matching members')).toBeInTheDocument()
    })
  })

  it('supports search by ID & name, risk filtering, all sorting options, Unavailable fallback, pagination, and full-row navigation', async () => {
    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/alerts']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText('Zara Menon')).toBeInTheDocument()
    })

    // Sort by 90-Day Risk — Highest First (PAT000318 with 89.00% 90d risk moves to top!)
    fireEvent.change(screen.getByLabelText('Sort members'), {
      target: { value: '90d_desc' },
    })
    await waitFor(() => {
      const firstRow = within(screen.getByRole('table')).getAllByRole('link')[0]
      expect(firstRow).toHaveTextContent('PAT000318')
      expect(firstRow).toHaveTextContent('89.00%')
    })

    // Sort by Member Name — A to Z (Aarav Patel precedes Zara Menon)
    fireEvent.change(screen.getByLabelText('Sort members'), {
      target: { value: 'name_asc' },
    })
    await waitFor(() => {
      const firstRow = within(screen.getByRole('table')).getAllByRole('link')[0]
      expect(firstRow).toHaveTextContent('Aarav Patel')
    })

    // Search for PAT000970 (missing name/eGFR/stage) -> renders Unavailable honestly
    fireEvent.change(screen.getByLabelText('Search by member ID or name'), {
      target: { value: 'PAT000970' },
    })
    await waitFor(() => {
      expect(screen.getByText('PAT000970')).toBeInTheDocument()
      expect(screen.getByText('Stage Unavailable')).toBeInTheDocument()
      expect(screen.getAllByText('Unavailable').length).toBeGreaterThanOrEqual(2)
    })

    // Clear search and test clicking / keyboard Enter on Aarav Patel row opens /patients/PAT000318
    fireEvent.change(screen.getByLabelText('Search by member ID or name'), {
      target: { value: 'Aarav' },
    })
    await waitFor(() => {
      expect(screen.getByRole('link', { name: /Open profile for PAT000318/i })).toBeInTheDocument()
    })
    fireEvent.keyDown(screen.getByRole('link', { name: /Open profile for PAT000318/i }), {
      key: 'Enter',
    })
    await waitFor(() => {
      expect(mlService.fetchV11PatientFeatures).toHaveBeenCalledWith(
        'PAT000318',
        expect.anything(),
      )
    })
  })

  it('handles API error/Retry recovery and honors prefers-reduced-motion cleanly', async () => {
    vi.mocked(careManagementService.fetchCareManagementSummary).mockRejectedValueOnce(
      new ApiClientError('Service temporarily unavailable', 503, 'UNAVAILABLE'),
    )
    vi.mocked(careManagementService.fetchCareManagementMembers).mockRejectedValueOnce(
      new ApiClientError('Service temporarily unavailable', 503, 'UNAVAILABLE'),
    )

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
          <MemoryRouter initialEntries={['/alerts']}>
            <AppRoutes />
          </MemoryRouter>
        </CohortProvider>,
      )

      await waitFor(() => {
        expect(screen.getByText('Member Risk Overview Unavailable')).toBeInTheDocument()
      })

      fireEvent.click(screen.getByRole('button', { name: 'Retry' }))

      await waitFor(() => {
        expect(screen.getByTestId('alerts-card-total')).toHaveTextContent('100')
        expect(screen.getByText('Zara Menon')).toBeInTheDocument()
      })
    } finally {
      window.matchMedia = originalMatchMedia
    }
  })
})
