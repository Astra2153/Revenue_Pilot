import { wakeServer, watchRequest } from "@/lib/server"
import { supabase } from "@/lib/supabase"

const BASE_URL = import.meta.env.VITE_API_BASE_URL

/** An API failure that keeps the HTTP status, so pages can tell 403 from 500. */
export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

/* Answers are kept for a few minutes, so going back to a page is instant and two
   cards that need the same data share one request. Kept in memory only, per user,
   and dropped after any change. Lists people expect to be current are not kept. */
const KEEP_FOR = 5 * 60_000
const ALWAYS_FRESH = /^\/api\/(me$|admin|audit-log|reports)/
const kept = new Map<string, { at: number; answer: Promise<unknown> }>()

export function forgetAnswers() {
  kept.clear()
}

async function apiFetch<T>(path: string, options?: RequestInit): Promise<T> {
  /* Every request carries the signed-in user's access token. getSession()
     also refreshes the token when it is close to expiring. */
  const { data } = await supabase.auth.getSession()
  const token = data.session?.access_token
  if (options?.method) {
    return send<T>(path, token, options).finally(forgetAnswers)
  }
  if (ALWAYS_FRESH.test(path)) return send<T>(path, token)

  const key = `${data.session?.user.id} ${path}`
  const hit = kept.get(key)
  if (hit && Date.now() - hit.at < KEEP_FOR) return hit.answer as Promise<T>
  const answer = send<T>(path, token)
  kept.set(key, { at: Date.now(), answer })
  answer.catch(() => kept.get(key)?.answer === answer && kept.delete(key)) // never keep a failure
  return answer
}

/** Reads wait for a sleeping server and try again. Writes never do: they could happen twice. */
async function send<T>(path: string, token?: string, options?: RequestInit): Promise<T> {
  const done = watchRequest()
  try {
    for (let triesLeft = options?.method ? 0 : 2; ; triesLeft--) {
      try {
        return await request<T>(path, token, options)
      } catch (error) {
        // No status = no connection. 502 and 504 come from the host, not from our API.
        const asleep = !(error instanceof ApiError) || error.status === 502 || error.status === 504
        if (!asleep || triesLeft === 0 || !(await wakeServer())) throw error
      }
    }
  } finally {
    done()
  }
}

async function request<T>(path: string, token?: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE_URL}${path}`, {
    ...options,
    headers: {
      ...(options?.body ? { "Content-Type": "application/json" } : {}),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
  })
  if (!response.ok) {
    // FastAPI errors look like {"detail": "..."}; show that sentence, not raw JSON.
    const text = await response.text()
    let message = text
    try {
      const detail = JSON.parse(text).detail
      if (typeof detail === "string") message = detail
    } catch {
      /* not JSON: keep the raw text */
    }
    // 401 = the token is missing or no longer valid: send the user back to the login page.
    if (response.status === 401 && token) await supabase.auth.signOut()
    throw new ApiError(response.status, message || `Request failed (${response.status})`)
  }
  return response.json() as Promise<T>
}

/** Who the signed-in user is, as decided by the server. */
export interface Me {
  employee_id: string
  full_name: string
  email: string
  role: "admin" | "manager" | "employee"
  department: string | null
  division: string | null
  areas: string[]
  is_admin: boolean
  is_team_lead: boolean
}

export function getMe() {
  return apiFetch<Me>("/api/me")
}

export function logSession(device: string) {
  return apiFetch<{ logged: boolean }>("/api/auth/session", {
    method: "POST",
    body: JSON.stringify({ device }),
  })
}

export interface InsightsResponse {
  [key: string]: unknown
}

export function getInsights() {
  return apiFetch<InsightsResponse>("/api/insights")
}

export interface CompanyKPIResponse {
  finance: Record<string, unknown>
  sales: Record<string, unknown>
  marketing: Record<string, unknown>
  customer: Record<string, unknown>
  finance_anomalies_total?: number
  crm: Record<string, unknown>
}

export interface EmployeeMetrics {
  employee_id: string
  full_name: string
  role: string
  raw: {
    total_deals: number
    closed_deals?: number
    won_deals: number
    win_rate_pct: number | null
    total_won_value: number
    avg_deal_value_won?: number | null
    segment_mix?: Record<string, number>
  }
  normalized: {
    difficulty_adjusted_value: number
    value_per_deal_worked: number
    relative_contribution_index: number
  }
  activity_count: number
  sufficient_data: boolean
}

export interface LeaderboardResponse {
  note?: string
  difficulty_weights: Record<string, number>
  segment_avg_deal_values: Record<string, number>
  employees: EmployeeMetrics[]
}

export interface EmployeeDetailResponse extends EmployeeMetrics {
  difficulty_weights_used: Record<string, number>
  narrative: string
}

export interface FairnessAuditResponse {
  status: string
  reason?: string
  group_sizes?: Record<string, number>
  group_means_by_dominant_segment?: Record<string, number>
  overall_mean?: number
  difficulty_weights_used?: Record<string, number>
  won_deal_counts_by_group?: Record<string, number>
  flagged_groups_undercorrected?: Record<string, number>
  flagged_groups_overcorrected?: Record<string, number>
  groups_excluded_too_small?: Record<string, number>
  interpretation?: string
}

export function getCompanyKPI() {
  return apiFetch<CompanyKPIResponse>("/api/kpi/company")
}

export function getLeaderboard() {
  return apiFetch<LeaderboardResponse>("/api/kpi/leaderboard")
}

export function getEmployeeKPI(employeeId: string) {
  return apiFetch<EmployeeDetailResponse>(`/api/kpi/employee/${employeeId}`)
}

export function getFairnessAudit() {
  return apiFetch<FairnessAuditResponse>("/api/kpi/fairness-audit")
}

export interface Department {
  id: string
  name: string
}

export interface Employee {
  id: string
  full_name: string
  email: string
  role: string
  department_id: string | null
  manager_id: string | null
  department: string | null
}

export interface EmployeeCreatePayload {
  full_name: string
  email: string
  role: string
  department_id?: string | null
  manager_id?: string | null
}

export type EmployeeUpdatePayload = Partial<EmployeeCreatePayload>

export function getDepartments() {
  return apiFetch<Department[]>("/api/departments")
}

export function getEmployees() {
  return apiFetch<Employee[]>("/api/employees")
}

export function createEmployee(payload: EmployeeCreatePayload) {
  return apiFetch<Employee>("/api/employees", {
    method: "POST",
    body: JSON.stringify(payload),
  })
}

export function updateEmployee(employeeId: string, payload: EmployeeUpdatePayload) {
  return apiFetch<Employee>(`/api/employees/${employeeId}`, {
    method: "PUT",
    body: JSON.stringify(payload),
  })
}

export function deleteEmployee(employeeId: string) {
  return apiFetch<{ deleted: boolean; employee_id: string }>(`/api/employees/${employeeId}`, {
    method: "DELETE",
  })
}

export interface MarketingChannelROI {
  channel: string
  total_spend: number
  total_leads: number
  total_conversions: number
  cac: number | null
  estimated_value_generated: number
  roi_multiple: number
  conversion_rate: number | null
}

export interface MarketingROIResponse {
  channels: MarketingChannelROI[]
}

export interface MarketingAnomalyRow {
  [key: string]: unknown
  is_anomaly: boolean
  anomaly_score: number
}

export interface MarketingAnomaliesResponse {
  rows: MarketingAnomalyRow[]
  flagged_count: number
}

export function getMarketingROI() {
  return apiFetch<MarketingROIResponse>("/api/marketing/roi")
}

export function getMarketingAnomalies() {
  return apiFetch<MarketingAnomaliesResponse>("/api/anomalies/marketing")
}

export interface ForecastRow {
  month: string
  forecast_revenue: number
}

export interface ForecastResponse {
  metrics: { mae: number | null; r2: number | null; test_size: number }
  forecast: ForecastRow[]
  feature_importances: Record<string, unknown>[]
}

export interface TrustHorizon {
  horizon: number
  forecasts: number
  mae_model: number
  mae_naive: number
  mape_model: number
  mape_naive: number
  skill_pct: number | null
  model_wins: number
  sign_test_p: number
  verdict: "lower error" | "higher error" | "about the same" | "too few forecasts"
  band: number | null
  coverage_judged: number
  coverage_inside: number
  coverage_pct: number | null
}

export interface CostRatio {
  mean_pct: number
  min_pct: number
  max_pct: number
}

export interface ForecastTrustResponse {
  method: {
    max_horizon: number
    min_train_months: number
    nominal_coverage_pct: number
    months_of_history: number
    origins: number
    min_forecasts_to_judge: number
    same_within_pct: number
  }
  horizons: TrustHorizon[]
  backtest: { origin: string; month: string; horizon: number; actual: number; model: number; naive: number }[]
  history: { month: string; revenue: number }[]
  forecast: { month: string; horizon: number; forecast: number; low: number | null; high: number | null }[]
  costs: { months: number; ratios: Record<"cogs" | "marketing_spend" | "other_opex", CostRatio> }
}

export function getForecastTrust() {
  return apiFetch<ForecastTrustResponse>("/api/forecast/trust")
}

export interface ChurnCustomerRow {
  customer_id?: string
  monetary: number
  churn_probability: number
  churn_risk: string
  [key: string]: unknown
}

export interface ChurnResponse {
  metrics: Record<string, unknown>
  customers: ChurnCustomerRow[]
  feature_importances: Record<string, unknown>[]
}

export function getForecast(periods: number) {
  return apiFetch<ForecastResponse>(`/api/forecast?periods=${periods}`)
}

export function getChurn() {
  return apiFetch<ChurnResponse>("/api/churn")
}

export interface ChatResponse {
  response: string
  model_used: string | null
}

export function sendChatMessage(message: string, module: string | null) {
  return apiFetch<ChatResponse>("/api/chat", {
    method: "POST",
    body: JSON.stringify({ message, module }),
  })
}

export interface AuditLogEntry {
  id: string
  employee_id: string | null
  table_name: string
  record_id: string
  action: string
  old_data: Record<string, unknown> | null
  new_data: Record<string, unknown> | null
  created_at: string
  employee_name: string | null
}

export function getAuditLog(tableName?: string, limit = 200) {
  const params = new URLSearchParams()
  if (tableName) params.set("table_name", tableName)
  params.set("limit", String(limit))
  return apiFetch<AuditLogEntry[]>(`/api/audit-log?${params.toString()}`)
}

export interface NLQueryResponse {
  status: "ok" | "refused" | "error"
  question: string
  division?: string
  generated_sql?: string
  row_count?: number
  rows?: Record<string, unknown>[]
  truncated?: boolean
  answer?: string
  reason?: string
  error?: string
}

export interface QuerySchemaResponse {
  division: string
  tables: Record<string, unknown>
  max_rows: number
}

/** `previewDivision` is honoured by the server for admins only ("view as"). */
export function askQuery(question: string, previewDivision?: string) {
  return apiFetch<NLQueryResponse>("/api/query", {
    method: "POST",
    body: JSON.stringify({ question, division: previewDivision ?? null, explain: true }),
  })
}

export function getQuerySchema(previewDivision?: string) {
  const suffix = previewDivision ? `?division=${previewDivision}` : ""
  return apiFetch<QuerySchemaResponse>(`/api/query/schema${suffix}`)
}

export interface FinanceRow {
  month: string
  revenue: number
  marketing_spend: number
  cogs: number
  gross_profit: number
  other_opex: number
  operating_profit: number
  cash_flow: number
}

export function getFinanceRaw() {
  return apiFetch<{ rows: FinanceRow[] }>("/api/finance/raw")
}

export interface SalesRow {
  transaction_id: string
  customer_id: string
  segment: string
  region: string
  date: string
  product_category: string
  sales_channel: string
  revenue: number
  units_sold: number
}

export function getSalesRaw() {
  return apiFetch<{ rows: SalesRow[] }>("/api/sales/raw?limit=5000")
}

export type BridgeDimension = "region" | "product_category" | "region_and_category"

export interface BridgeSegment {
  segment: string
  start: number
  end: number
  change: number
  volume: number
  mix: number
  price: number
  new: number
  discontinued: number
}

export interface BridgeResponse {
  dimension: BridgeDimension
  months: number
  base_period: string
  current_period: string
  start: number
  end: number
  change: number
  change_pct: number | null
  effects: Record<string, number>
  segments: BridgeSegment[]
  caveats: string[]
  summary: string
}

export function getRevenueBridge(months: number, dimension: BridgeDimension) {
  return apiFetch<BridgeResponse>(`/api/sales/bridge?months=${months}&dimension=${dimension}`)
}

export function getBridgeNarrative(months: number, dimension: BridgeDimension) {
  return apiFetch<{ narrative: string; source: "llm" | "rules" }>(
    `/api/sales/bridge/narrative?months=${months}&dimension=${dimension}`,
  )
}

export interface RFMCustomer {
  customer_id: string
  recency_days: number
  frequency: number
  monetary: number
  segment_label: string
  segment: string
  region: string
}

export function getSegments() {
  return apiFetch<{ customers: RFMCustomer[] }>("/api/segments")
}

export interface SegmentSummaryRow {
  segment_label: string
  customers: number
  avg_recency_days: number
  avg_frequency: number
  avg_monetary: number
  total_monetary: number
}

export function getSegmentsSummary() {
  return apiFetch<{ summary: SegmentSummaryRow[] }>("/api/segments/summary")
}

export interface AdminSessionEntry {
  id: string
  table_name: string
  record_id: string
  action: string
  new_data: { device?: string | null; ip_address?: string | null } | null
  created_at: string
  employee_name: string | null
}

export function getAdminSessions(limit = 50) {
  return apiFetch<AdminSessionEntry[]>(`/api/admin/sessions?limit=${limit}`)
}

export interface ReportPreviewResponse {
  report_data: Record<string, unknown>
  narrative: string
  causal_narrative: string
  html: string
}

export interface ReportSendResponse {
  narrative: string
  send_result: Record<string, unknown>
}

export function getReportPreview() {
  return apiFetch<ReportPreviewResponse>("/api/reports/monthly/preview")
}

export function sendReport(toEmails: string[]) {
  return apiFetch<ReportSendResponse>("/api/reports/monthly/send", {
    method: "POST",
    body: JSON.stringify({ to_emails: toEmails }),
  })
}

export function sendReportToAllAdmins() {
  return apiFetch<Record<string, unknown>>("/api/reports/monthly/send-all", { method: "POST" })
}

/** Base URL of the API, for pages that show curl samples or link to /docs. */
export const API_BASE_URL: string = BASE_URL

export interface ApiKeyRow {
  id: string
  name: string
  key_prefix: string
  scopes: string[]
  division: string
  rate_limit_per_minute: number
  created_at: string
  revoked_at: string | null
  requests_7d: number
  errors_7d: number
  last_used_at: string | null
}

/** The response to creating a key: the only time the full key is ever sent. */
export interface CreatedApiKey extends ApiKeyRow {
  key: string
}

export interface ApiKeyOptions {
  scopes: Record<string, string>
  divisions: string[]
}

export interface ApiKeyCreatePayload {
  name: string
  scopes: string[]
  division: string
  rate_limit_per_minute: number
}

export function getApiKeys() {
  return apiFetch<ApiKeyRow[]>("/api/admin/api-keys")
}

export function getApiKeyOptions() {
  return apiFetch<ApiKeyOptions>("/api/admin/api-keys/scopes")
}

export function createApiKey(payload: ApiKeyCreatePayload) {
  return apiFetch<CreatedApiKey>("/api/admin/api-keys", { method: "POST", body: JSON.stringify(payload) })
}

export function revokeApiKey(keyId: string) {
  return apiFetch<{ revoked: boolean }>(`/api/admin/api-keys/${keyId}`, { method: "DELETE" })
}

/** Admin only: reload data from the database and refit the models now. */
export function refreshData() {
  return apiFetch<{ status: string }>("/api/refresh", { method: "POST" })
}
