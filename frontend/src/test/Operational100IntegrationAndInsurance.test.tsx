import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { AppRoutes } from '../App'
import { CohortProvider } from '../hooks/useCohort'
import { ApiClientError } from '../services/api'
import * as operationalCohortService from '../services/operationalCohortService'
import * as patientService from '../services/patientService'
import type {
  ClinicalEventItem,
  InsuranceEventItem,
  InsuranceResponse,
  KidneyObservationItem,
  KidneyObservationsResponse,
  PatientSummary,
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

function buildOperational100Patients(): PatientSummary[] {
  const names = [
    'Ananya Sharma', // index 0 -> PAT000274 (first)
    'Meera Nair',
    'Karthik Subramanian',
    'Priya Deshmukh',
    'Raghavendra Rao',
  ]
  const out: PatientSummary[] = []
  for (let i = 0; i < 100; i += 1) {
    let pid = `PAT${String(100 + i).padStart(6, '0')}`
    let pname = `Member ${i + 1} ${names[i % names.length]}`
    let provider: string | null = 'Star Health Insurance'
    let memberId: string | null = `INM${String(200 + i).padStart(5, '0')}`
    let policy: string | null = `POL-${9000 + i}`
    if (i === 0) {
      pid = 'PAT000274'
      pname = 'Ananya Sharma'
    } else if (i === 49) {
      pid = 'PAT000318'
      pname = 'Meera Chandrasekhar'
      provider = 'HDFC ERGO Health'
      memberId = 'INM00318'
      policy = 'POL-HDFC-318'
    } else if (i === 62) {
      pid = 'PAT000393'
      pname = 'Vikram Kulkarni'
      provider = 'Synthetic Administrative Supplement'
      memberId = 'SYN-INM-PAT000393'
      policy = 'SYN-POL-PAT000393-01'
    } else if (i === 99) {
      pid = 'PAT000970'
      pname = 'Raghavendra Rao'
      provider = 'ICICI Lombard'
      memberId = 'INM00970'
      policy = 'POL-ICICI-970'
    }
    out.push({
      patient_id: pid,
      patient_name: pname,
      date_of_birth: '1968-04-12',
      gender: i % 2 === 0 ? 'Female' : 'Male',
      phone_number: `90000${String(i).padStart(5, '0')}`,
      blood_group: 'O+',
      registration_date: '2023-02-01',
      insurance_member_id: memberId,
      insurance_provider: provider,
      policy_number: policy,
      clinical_event_count: 14,
      insurance_event_count: 5,
      undated_event_count: 0,
      first_event_date: '2024-01-10T09:00:00',
      last_event_date: '2025-11-15T10:30:00',
      data_quality_warnings_count: 0,
    })
  }
  return out
}

const OPERATIONAL_100 = buildOperational100Patients()

const LEGACY_20_PATIENTS: PatientSummary[] = Array.from({ length: 20 }, (_, i) => ({
  patient_id: `HP${String(i + 1).padStart(5, '0')}`,
  patient_name: `Legacy Patient ${i + 1}`,
  date_of_birth: '1970-01-01',
  gender: 'Male',
  phone_number: '9999999999',
  blood_group: 'A+',
  registration_date: '2023-01-01',
  insurance_member_id: null,
  insurance_provider: null,
  policy_number: null,
  clinical_event_count: 1,
  insurance_event_count: 0,
  undated_event_count: 0,
  first_event_date: '2025-01-01T00:00:00',
  last_event_date: '2025-01-01T00:00:00',
  data_quality_warnings_count: 0,
}))

function makeKidneyResponse(pid: string, egfr: number, creat: number, uacr: number): KidneyObservationsResponse {
  const obs: KidneyObservationItem[] = [
    {
      result_id: `RES-${pid}-1`,
      event_id: `labres:${pid}-1`,
      patient_id: pid,
      lab_report_id: `LR-${pid}`,
      encounter_id: `ENC-${pid}`,
      observed_at: '2025-01-10T09:00:00',
      observed_at_raw: '2025-01-10 09:00:00',
      test_code: 'EGFR',
      test_name: 'Estimated GFR (eGFR)',
      result_value: egfr + 5,
      result_text: String(egfr + 5),
      unit: 'mL/min/1.73m2',
      unit_normalized: 'mL/min/1.73m2',
      reference_range: '>=60',
      result_flag: 'L',
      test_method: 'CKD-EPI',
      source_table: 'lab_results',
      source_file: 'lab_results.csv',
      source_row_number: 1,
      ingestion_source: 'dataset_v1_1',
      ingested_at: '2025-01-10T09:00:00',
    },
    {
      result_id: `RES-${pid}-2`,
      event_id: `labres:${pid}-2`,
      patient_id: pid,
      lab_report_id: `LR-${pid}`,
      encounter_id: `ENC-${pid}`,
      observed_at: '2025-11-10T09:00:00',
      observed_at_raw: '2025-11-10 09:00:00',
      test_code: 'EGFR',
      test_name: 'Estimated GFR (eGFR)',
      result_value: egfr,
      result_text: String(egfr),
      unit: 'mL/min/1.73m2',
      unit_normalized: 'mL/min/1.73m2',
      reference_range: '>=60',
      result_flag: 'L',
      test_method: 'CKD-EPI',
      source_table: 'lab_results',
      source_file: 'lab_results.csv',
      source_row_number: 2,
      ingestion_source: 'dataset_v1_1',
      ingested_at: '2025-11-10T09:00:00',
    },
    {
      result_id: `RES-${pid}-3`,
      event_id: `labres:${pid}-3`,
      patient_id: pid,
      lab_report_id: `LR-${pid}`,
      encounter_id: `ENC-${pid}`,
      observed_at: '2025-11-10T09:00:00',
      observed_at_raw: '2025-11-10 09:00:00',
      test_code: 'CREAT',
      test_name: 'Serum Creatinine',
      result_value: creat,
      result_text: String(creat),
      unit: 'mg/dL',
      unit_normalized: 'mg/dL',
      reference_range: '0.7-1.3',
      result_flag: 'H',
      test_method: 'Enzymatic',
      source_table: 'lab_results',
      source_file: 'lab_results.csv',
      source_row_number: 3,
      ingestion_source: 'dataset_v1_1',
      ingested_at: '2025-11-10T09:00:00',
    },
    {
      result_id: `RES-${pid}-4`,
      event_id: `labres:${pid}-4`,
      patient_id: pid,
      lab_report_id: `LR-${pid}`,
      encounter_id: `ENC-${pid}`,
      observed_at: '2025-11-10T09:00:00',
      observed_at_raw: '2025-11-10 09:00:00',
      test_code: 'UACR',
      test_name: 'Urine Albumin-to-Creatinine Ratio',
      result_value: uacr,
      result_text: String(uacr),
      unit: 'mg/g',
      unit_normalized: 'mg/g',
      reference_range: '<30',
      result_flag: 'H',
      test_method: 'Immunoassay',
      source_table: 'lab_results',
      source_file: 'lab_results.csv',
      source_row_number: 4,
      ingestion_source: 'dataset_v1_1',
      ingested_at: '2025-11-10T09:00:00',
    },
  ]
  return {
    patient_id: pid,
    summary: {
      total_observations: obs.length,
      distinct_test_codes: ['CREAT', 'EGFR', 'UACR'],
      qualitative_count: 0,
      missing_reference_range_count: 0,
      missing_result_flag_count: 0,
    },
    pagination: { total: obs.length, limit: 2000, offset: 0, returned: obs.length },
    observations: obs,
  }
}

function makeTimelineEvents(pid: string): ClinicalEventItem[] {
  const base: ClinicalEventItem[] = [
    {
      event_id: `enc:${pid}-1`,
      patient_id: pid,
      event_type: 'clinical',
      event_category: 'Encounter',
      event_date: '2025-10-12T10:15:00',
      event_date_raw: '2025-10-12 10:15:00',
      date_precision: 'datetime',
      source_table: 'encounters',
      source_record_id: `ENC-${pid}`,
      source_file: 'encounters.csv',
      source_row_number: 1,
      encounter_id: `ENC-${pid}`,
      title: `Outpatient Review (${pid})`,
      description: `Follow-up nephrology encounter for ${pid}`,
      structured_data: { department: 'Nephrology' },
      original_values: {},
      ingestion_source: 'dataset_v1_1',
      ingested_at: '2025-10-12T10:15:00',
    },
  ]
  if (pid !== 'PAT000393') {
    base.push({
      event_id: `rx:${pid}-1`,
      patient_id: pid,
      event_type: 'clinical',
      event_category: 'Prescription',
      event_date: '2025-10-12T10:30:00',
      event_date_raw: '2025-10-12 10:30:00',
      date_precision: 'datetime',
      source_table: 'prescriptions',
      source_record_id: `RX-${pid}`,
      source_file: 'prescriptions.csv',
      source_row_number: 2,
      encounter_id: `ENC-${pid}`,
      title: `Prescription (${pid})`,
      description: 'ACE inhibitor therapy',
      structured_data: { dose: '5 mg' },
      original_values: {},
      ingestion_source: 'dataset_v1_1',
      ingested_at: '2025-10-12T10:30:00',
    })
  }
  return base
}

function makeInsuranceResponse(
  pid: string,
  countEvents = 3,
  options: { hasInsurance?: boolean; includeClaims?: boolean } = {},
): InsuranceResponse {
  const { hasInsurance = true, includeClaims = true } = options
  if (!hasInsurance) {
    return {
      patient_id: pid,
      has_insurance: false,
      insurance_member_id: null,
      insurance_provider: null,
      policy_number: null,
      pagination: { total: 0, limit: 500, offset: 0, returned: 0 },
      events: [],
    }
  }
  const summary = OPERATIONAL_100.find((p) => p.patient_id === pid) ?? OPERATIONAL_100[0]
  const events: InsuranceEventItem[] = [
    {
      event_id: `insmem:${pid}`,
      patient_id: pid,
      event_type: 'insurance',
      event_category: 'Insurance Membership',
      event_date: '2024-01-01T00:00:00',
      event_date_raw: '2024-01-01',
      date_precision: 'date',
      source_table: 'insurance_members',
      source_record_id: summary.insurance_member_id ?? `INM-${pid}`,
      source_file: 'insurance_members.csv',
      source_row_number: 1,
      encounter_id: null,
      insurance_member_id: summary.insurance_member_id,
      policy_id: null,
      claim_id: null,
      claim_status: null,
      currency: null,
      bill_amount: null,
      approved_amount: null,
      rejected_amount: null,
      title: `Active Insurance Membership (${pid})`,
      description: `Enrolled with ${summary.insurance_provider}`,
      structured_data: {},
      original_values: {},
      ingestion_source: 'dataset_v1_1',
      ingested_at: '2024-01-01T00:00:00',
    },
    {
      event_id: `pol:${pid}`,
      patient_id: pid,
      event_type: 'insurance',
      event_category: 'Policy',
      event_date: '2025-01-01T00:00:00',
      event_date_raw: '2025-01-01',
      date_precision: 'date',
      source_table: 'insurance_policies',
      source_record_id: summary.policy_number ?? `POL-${pid}`,
      source_file: 'insurance_policies.csv',
      source_row_number: 2,
      encounter_id: null,
      insurance_member_id: summary.insurance_member_id,
      policy_id: summary.policy_number,
      claim_id: null,
      claim_status: null,
      currency: null,
      bill_amount: null,
      approved_amount: null,
      rejected_amount: null,
      title: `Policy Renewal (${summary.policy_number})`,
      description: 'Annual CKD coverage policy term',
      structured_data: {},
      original_values: {},
      ingestion_source: 'dataset_v1_1',
      ingested_at: '2025-01-01T00:00:00',
    },
  ]
  if (includeClaims) {
    const totalNeeded = Math.max(1, countEvents - 2)
    for (let idx = 0; idx < totalNeeded; idx += 1) {
      events.push({
        event_id: `clm:${pid}-${idx}`,
        patient_id: pid,
        event_type: 'insurance',
        event_category: 'Claim',
        event_date: `2025-10-${String(Math.min(28, idx + 1)).padStart(2, '0')}T00:00:00`,
        event_date_raw: `2025-10-${String(Math.min(28, idx + 1)).padStart(2, '0')}`,
        date_precision: 'date',
        source_table: 'insurance_claims',
        source_record_id: `CLM-${pid}-${idx + 1}`,
        source_file: 'insurance_claims.csv',
        source_row_number: 10 + idx,
        encounter_id: null,
        insurance_member_id: summary.insurance_member_id,
        policy_id: summary.policy_number,
        claim_id: `CLM-${pid}-${idx + 1}`,
        claim_status: idx % 3 === 0 ? 'Approved' : idx % 3 === 1 ? 'Partially Approved' : 'Pending',
        currency: 'INR',
        bill_amount: '12500.50',
        approved_amount: idx % 3 === 2 ? null : '10000.00',
        rejected_amount: idx % 3 === 2 ? null : '2500.50',
        title: `Nephrology Outpatient Claim #${idx + 1} (${pid})`,
        description: 'Renal panel and nephrology consultation billing',
        structured_data: {},
        original_values: {},
        ingestion_source: 'dataset_v1_1',
        ingested_at: '2025-10-12T00:00:00',
      })
    }
  }
  return {
    patient_id: pid,
    has_insurance: true,
    insurance_member_id: summary.insurance_member_id,
    insurance_provider: summary.insurance_provider,
    policy_number: summary.policy_number,
    pagination: { total: events.length, limit: 500, offset: 0, returned: events.length },
    events,
  }
}

function seedOperationalMocks() {
  vi.mocked(patientService.fetchHealth).mockResolvedValue({
    status: 'ok',
    catalog_reachable: true,
    namespace: 'predictmed',
    tables_available: ['patient_timeline', 'kidney_observations'],
  })
  vi.mocked(patientService.fetchPatients).mockResolvedValue({
    total: LEGACY_20_PATIENTS.length,
    pagination: {
      total: LEGACY_20_PATIENTS.length,
      limit: 200,
      offset: 0,
      returned: LEGACY_20_PATIENTS.length,
    },
    patients: LEGACY_20_PATIENTS,
  })
  vi.mocked(operationalCohortService.fetchOperationalCohortPatients).mockResolvedValue({
    total: OPERATIONAL_100.length,
    pagination: {
      total: OPERATIONAL_100.length,
      limit: 100,
      offset: 0,
      returned: OPERATIONAL_100.length,
    },
    patients: OPERATIONAL_100,
  })

  vi.mocked(patientService.fetchKidneyObservations).mockImplementation(async (patientId) => {
    if (patientId === 'PAT000318') return makeKidneyResponse('PAT000318', 38.6, 1.92, 412.0)
    if (patientId === 'PAT000970') return makeKidneyResponse('PAT000970', 64.0, 1.15, 45.5)
    if (patientId === 'PAT000393') return makeKidneyResponse('PAT000393', 51.2, 1.48, 88.0)
    return makeKidneyResponse(patientId || 'PAT000274', 28.4, 2.45, 780.0)
  })

  vi.mocked(patientService.fetchClinicalTimeline).mockImplementation(async (patientId, params) => {
    let events = makeTimelineEvents(patientId || 'PAT000274')
    if (params?.event_category) {
      events = events.filter((e) => e.event_category === params.event_category)
    }
    return {
      patient_id: patientId || 'PAT000274',
      pagination: { total: events.length, limit: 500, offset: 0, returned: events.length },
      events,
    }
  })

  vi.mocked(patientService.fetchInsurance).mockImplementation(async (patientId, params) => {
    const base =
      patientId === 'PAT000318'
        ? makeInsuranceResponse('PAT000318', 19) // >15 events for pagination verification
        : patientId === 'PAT000970'
          ? makeInsuranceResponse('PAT000970', 2, { includeClaims: false })
          : makeInsuranceResponse(patientId || 'PAT000274', 3)
    const filtered = params?.event_category
      ? base.events.filter((ev) => ev.event_category === params.event_category)
      : base.events
    return {
      ...base,
      pagination: {
        total: filtered.length,
        limit: 500,
        offset: 0,
        returned: filtered.length,
      },
      events: filtered,
    }
  })
}

describe('Module 18.7.5 — 100-Member Integration & Refined Insurance UI', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    seedOperationalMocks()
  })

  it('uses canonical 100-member cohort across Kidney Health, Timeline & Insurance with searchable selector and synced navigation', async () => {
    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/kidney-health']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    // First operational member (PAT000274) loads with 100 selector options (never 20 HP options)
    await waitFor(() => {
      expect(screen.getByTestId('latest-value-EGFR')).toHaveTextContent('28.4')
    })

    const selectEl = screen.getByLabelText('Select member') as HTMLSelectElement
    expect(selectEl.options.length).toBe(100)
    expect(selectEl.value).toBe('PAT000274')
    expect(selectEl.innerHTML).not.toContain('HP00001')

    // Search by unique patient name ("Meera Chandrasekhar") and press Enter on single match to switch to PAT000318
    const searchInput = screen.getByLabelText('Search member by ID or name')
    fireEvent.change(searchInput, { target: { value: 'Meera Chandrasekhar' } })
    expect(screen.getByText('Select match (1 of 100)...')).toBeInTheDocument()
    fireEvent.keyDown(searchInput, { key: 'Enter' })

    await waitFor(() => {
      expect(screen.getByTestId('latest-value-EGFR')).toHaveTextContent('38.6')
      expect(screen.getByTestId('latest-value-CREAT')).toHaveTextContent('1.92')
    })

    // Navigate from Kidney Health -> Timeline via Member sections bar -> patient stays PAT000318
    const memberNav = screen.getByRole('navigation', { name: /Member sections/i })
    fireEvent.click(within(memberNav).getByRole('link', { name: 'Timeline' }))

    await waitFor(() => {
      expect(screen.getByText('Outpatient Review (PAT000318)')).toBeInTheDocument()
      expect(screen.queryByText('Outpatient Review (PAT000274)')).not.toBeInTheDocument()
    })
    const timelineSelect = screen.getByLabelText('Select patient') as HTMLSelectElement
    expect(timelineSelect.options.length).toBe(100)
    expect(timelineSelect.value).toBe('PAT000318')

    // Navigate Timeline -> Insurance -> patient stays PAT000318 and displays HDFC ERGO Health
    const tlNav = screen.getByRole('navigation', { name: /Patient sub-navigation/i })
    fireEvent.click(within(tlNav).getByRole('link', { name: 'Insurance' }))

    await waitFor(() => {
      expect(screen.getByTestId('ins-member-id')).toHaveTextContent('INM00318')
      expect(screen.getByTestId('ins-provider')).toHaveTextContent('HDFC ERGO Health')
      expect(screen.getByTestId('ins-policy-number')).toHaveTextContent('POL-HDFC-318')
      expect(screen.getByTestId('ins-total-events')).toHaveTextContent('19')
    })

    // Navigate back to Kidney Health via sidebar link -> PAT000318 remains synced
    const sidebarNav = screen.getByLabelText('Primary navigation')
    fireEvent.click(within(sidebarNav).getByRole('link', { name: 'Kidney Health' }))

    await waitFor(() => {
      expect(screen.getByTestId('latest-value-EGFR')).toHaveTextContent('38.6')
    })
  })

  it('supports direct member deep links, search by PAT ID, and clears filter cleanly', async () => {
    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/patients/PAT000970/timeline']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText('Outpatient Review (PAT000970)')).toBeInTheDocument()
    })

    // Search by PAT000393 on Timeline and check empty Prescription filter state
    const tlSearch = screen.getByLabelText('Search member by ID or name')
    fireEvent.change(tlSearch, { target: { value: 'PAT000393' } })
    fireEvent.keyDown(tlSearch, { key: 'Enter' })

    await waitFor(() => {
      expect(screen.getByText('Outpatient Review (PAT000393)')).toBeInTheDocument()
    })
    fireEvent.click(screen.getByRole('button', { name: 'Prescription' }))
    await waitFor(() => {
      expect(
        screen.getByText('No timeline events found for the selected filters.'),
      ).toBeInTheDocument()
    })

    // Clear search button restores 100 options
    fireEvent.click(screen.getByLabelText('Clear member search'))
    const selectAfterClear = screen.getByLabelText('Select patient') as HTMLSelectElement
    expect(selectAfterClear.options.length).toBe(100)
  })

  it('renders refined Insurance UI without telemetry notices, enforces 4 cards, 8-column table, currency formatting, pagination, filter, and refresh', async () => {
    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/patients/PAT000318/insurance']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    await waitFor(() => {
      expect(screen.getByTestId('ins-member-id')).toHaveTextContent('INM00318')
    })

    // Legacy telemetry & Domain Separation Enforced notice must be completely removed
    expect(screen.queryByText(/Domain Separation Enforced/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Synthetic Data • Non-Clinical/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Backend & Iceberg Online/i)).not.toBeInTheDocument()

    // Exact 4 summary cards
    const summarySection = screen.getByLabelText('Insurance summary')
    expect(within(summarySection).getByText('Member ID')).toBeInTheDocument()
    expect(within(summarySection).getByText('Insurance Provider')).toBeInTheDocument()
    expect(within(summarySection).getByText('Latest Policy Number')).toBeInTheDocument()
    expect(within(summarySection).getByText('Total Insurance Events')).toBeInTheDocument()

    // Exact 8-column table headers & Indian rupee formatting
    const table = screen.getByRole('table')
    const headers = within(table)
      .getAllByRole('columnheader')
      .map((th) => th.textContent?.trim())
    expect(headers).toEqual([
      'DATE',
      'CATEGORY',
      'RECORD / POLICY / CLAIM',
      'SUMMARY',
      'CLAIM STATUS',
      'BILLED',
      'APPROVED',
      'REJECTED',
    ])
    expect(screen.getAllByText('INR 12,500.50').length).toBeGreaterThan(0)

    // Pagination (>15 rows -> 2 pages for 19 events)
    expect(screen.getByText(/Page 1 of 2/i)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() => {
      expect(screen.getByText(/Page 2 of 2/i)).toBeInTheDocument()
    })

    // Category filter switches cleanly & shows Claim rows
    const catSelect = screen.getByLabelText('Filter insurance events by category')
    fireEvent.change(catSelect, { target: { value: 'Policy' } })
    await waitFor(() => {
      expect(screen.getByText('Policy Renewal (POL-HDFC-318)')).toBeInTheDocument()
    })

    // Refresh button triggers fresh backend fetch
    const callsBefore = vi.mocked(patientService.fetchInsurance).mock.calls.length
    fireEvent.click(screen.getByLabelText('Refresh insurance data'))
    await waitFor(() => {
      expect(vi.mocked(patientService.fetchInsurance).mock.calls.length).toBeGreaterThan(
        callsBefore,
      )
    })
  })

  it('handles loading skeletons, empty insurance state, error/Retry recovery, and prefers-reduced-motion cleanly', async () => {
    // 1. Loading skeleton check while promise is pending
    let resolvePending!: (value: InsuranceResponse) => void
    vi.mocked(patientService.fetchInsurance).mockImplementationOnce(
      () =>
        new Promise<InsuranceResponse>((resolve) => {
          resolvePending = resolve
        }),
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
          <MemoryRouter initialEntries={['/patients/PAT000970/insurance']}>
            <AppRoutes />
          </MemoryRouter>
        </CohortProvider>,
      )

      await waitFor(() => {
        expect(screen.getByLabelText('Loading insurance history')).toBeInTheDocument()
      })

      // 2. Resolve with empty has_insurance=false
      resolvePending(makeInsuranceResponse('PAT000970', 0, { hasInsurance: false }))
      await waitFor(() => {
        expect(
          screen.getByText('No insurance records available for this member.'),
        ).toBeInTheDocument()
      })

      // 3. Error + Retry recovery
      vi.mocked(patientService.fetchInsurance).mockRejectedValueOnce(
        new ApiClientError('Upstream timeout', 503, 'SERVICE_UNAVAILABLE'),
      )
      fireEvent.click(screen.getByLabelText('Refresh insurance data'))
      await waitFor(() => {
        expect(
          screen.getByText('Insurance information is temporarily unavailable.'),
        ).toBeInTheDocument()
        expect(screen.getByText('Upstream timeout')).toBeInTheDocument()
      })

      vi.mocked(patientService.fetchInsurance).mockResolvedValueOnce(
        makeInsuranceResponse('PAT000970', 2, { includeClaims: false }),
      )
      fireEvent.click(screen.getByRole('button', { name: /Retry/i }))

      await waitFor(() => {
        expect(screen.getByTestId('ins-member-id')).toHaveTextContent('INM00970')
        expect(screen.getByTestId('ins-total-events')).toHaveTextContent('2')
      })

      // Filtered empty category -> Claim on PAT000970 with 0 claims
      fireEvent.change(screen.getByLabelText('Filter insurance events by category'), {
        target: { value: 'Claim' },
      })
      await waitFor(() => {
        expect(
          screen.getByText('No insurance records match the selected category.'),
        ).toBeInTheDocument()
      })
    } finally {
      window.matchMedia = originalMatchMedia
    }
  })
})
