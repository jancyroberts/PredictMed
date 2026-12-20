import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { AppRoutes } from '../App'
import { CohortProvider } from '../hooks/useCohort'
import { ApiClientError } from '../services/api'
import * as careManagementService from '../services/careManagementService'
import * as patientService from '../services/patientService'
import type { CareManagementSummaryResponse } from '../types/api'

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
}))

function makeSummary(overrides: Partial<CareManagementSummaryResponse> = {}): CareManagementSummaryResponse {
  return {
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
    disclaimer: 'SYNTHETIC_DATA_VALIDATION_ONLY',
    ...overrides,
  }
}

function seedCohort() {
  vi.mocked(patientService.fetchHealth).mockResolvedValue({
    status: 'ok',
    catalog_reachable: true,
    namespace: 'predictmed',
    tables_available: ['patient_master'],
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
}

describe('Executive Member Health Overview Redesign (Module 18.7.1)', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    seedCohort()
  })

  it('renders approved executive hierarchy, live API population/risk values, and removes developer telemetry', async () => {
    vi.mocked(careManagementService.fetchCareManagementSummary).mockResolvedValue(makeSummary())

    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    // Section A: Header
    expect(screen.getByText('Member Health Overview')).toBeInTheDocument()
    expect(screen.getByText('Welcome to PredictMed · CKD Risk Intelligence')).toBeInTheDocument()

    // Section B: Monitored Population
    await waitFor(() => {
      expect(screen.getByTestId('overview-total-members')).toHaveTextContent('100')
    })
    expect(screen.getByText('Total Monitored CKD Members')).toBeInTheDocument()
    expect(screen.getByText('Current operational cohort')).toBeInTheDocument()

    // Section C: CKD Risk Distribution + Percentages + Distribution Bar
    expect(screen.getByText('CKD Risk Distribution')).toBeInTheDocument()
    expect(screen.getByText('Deterioration risk across the monitored population')).toBeInTheDocument()
    expect(screen.getByTestId('overview-high-count')).toHaveTextContent('19')
    expect(screen.getByTestId('overview-medium-count')).toHaveTextContent('1')
    expect(screen.getByTestId('overview-low-count')).toHaveTextContent('80')
    expect(screen.getByText('19% of the operational cohort')).toBeInTheDocument()
    expect(screen.getByText('1% of the operational cohort')).toBeInTheDocument()
    expect(screen.getByText('80% of the operational cohort')).toBeInTheDocument()
    expect(
      screen.getByRole('img', { name: 'Risk distribution: 19 HIGH, 1 MEDIUM, 80 LOW' }),
    ).toBeInTheDocument()

    // Section D: Kidney Health at a Glance
    expect(screen.getByText('Kidney Health at a Glance')).toBeInTheDocument()
    expect(
      screen.getByText('Population-level indicators from recorded clinical measurements'),
    ).toBeInTheDocument()
    expect(screen.getByText('Kidney Function')).toBeInTheDocument()
    expect(screen.getByText('eGFR trends across members.')).toBeInTheDocument()
    expect(screen.getByText('Kidney Biomarkers')).toBeInTheDocument()
    expect(screen.getByText('Creatinine and UACR measurements.')).toBeInTheDocument()

    // Section E: AI-Powered CKD Insights
    expect(screen.getByText('AI-Powered CKD Insights')).toBeInTheDocument()
    expect(
      screen.getByText(
        'PredictMed analyses kidney-health patterns to estimate deterioration risk and forecast future kidney function.',
      ),
    ).toBeInTheDocument()
    expect(screen.getByText('90-Day Risk')).toBeInTheDocument()
    expect(screen.getByText('180-Day Risk')).toBeInTheDocument()
    expect(screen.getByText('eGFR Forecasting')).toBeInTheDocument()

    // Section F: Explore PredictMed 4 Navigation Cards
    const exploreSection = screen.getByLabelText('Explore PredictMed')
    const exploreWithin = within(exploreSection)
    expect(exploreWithin.getByRole('link', { name: /Patients/i })).toHaveAttribute('href', '/patients')
    expect(exploreWithin.getByRole('link', { name: /Kidney Health/i })).toHaveAttribute(
      'href',
      '/kidney-health',
    )
    expect(exploreWithin.getByRole('link', { name: /Timeline/i })).toHaveAttribute(
      'href',
      '/patients/HP00037/timeline',
    )
    expect(exploreWithin.getByRole('link', { name: /Insurance/i })).toHaveAttribute(
      'href',
      '/patients/HP00037/insurance',
    )

    // Verify developer-oriented clutter is completely absent on Overview
    expect(screen.queryByText(/Iceberg \+ API Telemetry/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Backend & Iceberg Online/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/SYNTHETIC_DATA_VALIDATION_ONLY/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Data Quality Notices/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Recent Agent Workflow/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/module11-v1\.1\.0/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/XGBoost/i)).not.toBeInTheDocument()
  })

  it('refreshes live summary values dynamically without hardcoding counts and navigates via Explore cards', async () => {
    vi.mocked(careManagementService.fetchCareManagementSummary)
      .mockResolvedValueOnce(makeSummary())
      .mockResolvedValueOnce(
        makeSummary({
          total_non_test_cohort_members: 95,
          total_eligible_members_assessed: 95,
          high_risk_count: 12,
          medium_risk_count: 8,
          low_risk_count: 75,
        }),
      )

    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    await waitFor(() => {
      expect(screen.getByTestId('overview-total-members')).toHaveTextContent('100')
    })

    const refreshBtn = screen.getByRole('button', { name: 'Refresh member health overview' })
    fireEvent.click(refreshBtn)

    await waitFor(() => {
      expect(screen.getByTestId('overview-total-members')).toHaveTextContent('95')
      expect(screen.getByTestId('overview-high-count')).toHaveTextContent('12')
      expect(screen.getByTestId('overview-medium-count')).toHaveTextContent('8')
      expect(screen.getByTestId('overview-low-count')).toHaveTextContent('75')
      expect(screen.getByText('Updated')).toBeInTheDocument()
    })
  })

  it('displays honest unavailable state instead of zero when care-management summary fails and supports reduced motion', async () => {
    Object.defineProperty(window, 'matchMedia', {
      writable: true,
      value: vi.fn().mockImplementation((query: string) => ({
        matches: query === '(prefers-reduced-motion: reduce)',
        media: query,
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn(),
      })),
    })

    vi.mocked(careManagementService.fetchCareManagementSummary).mockRejectedValue(
      new ApiClientError('Care management service unavailable', 503, 'CM_UNAVAILABLE'),
    )

    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    await waitFor(() => {
      expect(screen.getByTestId('overview-total-members')).toHaveTextContent('Unavailable')
      expect(screen.getByTestId('overview-high-count')).toHaveTextContent('Unavailable')
      expect(screen.getByTestId('overview-medium-count')).toHaveTextContent('Unavailable')
      expect(screen.getByTestId('overview-low-count')).toHaveTextContent('Unavailable')
      expect(screen.getByText('Care management service unavailable')).toBeInTheDocument()
    })
  })
})
