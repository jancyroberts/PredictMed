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

export interface KidneyObservationsSummary {
  total_observations: number
  distinct_test_codes: string[]
  qualitative_count: number
  missing_reference_range_count: number
  missing_result_flag_count: number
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
