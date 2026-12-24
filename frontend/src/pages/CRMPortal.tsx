import { useState } from "react"
import {
  getCompanyKPI, getEmployeeKPI, getFairnessAudit, getLeaderboard,
  type EmployeeDetailResponse, type EmployeeMetrics,
} from "@/lib/api"
import { useApi } from "@/lib/useApi"
import { formatCurrency, formatNumber, formatPercent } from "@/lib/format"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import DataTable, { type Column } from "@/components/rp/DataTable"
import PageHeader from "@/components/rp/PageHeader"
import { Skeleton, TableSkeleton } from "@/components/rp/Skeleton"
import StatCard from "@/components/rp/StatCard"
import { ErrorState } from "@/components/rp/States"
import { errorMessage, useToast } from "@/components/rp/toast"

const FAIRNESS: Record<string, { chip: string; label: string }> = {
  passed: { chip: "rp-chip--up", label: "Passed" },
  flagged: { chip: "rp-chip--down", label: "Flagged" },
  flagged_low_confidence: { chip: "rp-chip--warn", label: "Flagged, low confidence" },
  inconclusive: { chip: "rp-chip--neutral", label: "Inconclusive" },
}

const COLUMNS: Column<EmployeeMetrics>[] = [
  { key: "name", header: "Name", value: (e) => e.full_name, render: (e) => <span className="font-medium">{e.full_name}</span> },
  { key: "deals", header: "Deals", align: "right", value: (e) => e.raw.total_deals },
  { key: "win", header: "Win rate", align: "right", value: (e) => e.raw.win_rate_pct, render: (e) => (e.raw.win_rate_pct === null ? "—" : formatPercent(e.raw.win_rate_pct)) },
  { key: "raw", header: "Raw won value", align: "right", value: (e) => e.raw.total_won_value, render: (e) => formatCurrency(e.raw.total_won_value) },
  { key: "adjusted", header: "Adjusted value", align: "right", value: (e) => e.normalized.difficulty_adjusted_value, render: (e) => formatCurrency(e.normalized.difficulty_adjusted_value) },
  { key: "index", header: "Relative index", align: "right", value: (e) => e.normalized.relative_contribution_index, render: (e) => e.normalized.relative_contribution_index.toFixed(2) },
]

export default function CRMPortal() {
  const company = useApi(getCompanyKPI)
  const leaderboard = useApi(getLeaderboard)
  const fairness = useApi(getFairnessAudit)
  const [detail, setDetail] = useState<EmployeeDetailResponse | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const toast = useToast()

  const crm = company.data?.crm as Record<string, unknown> | undefined
  const stat = (key: string) => (typeof crm?.[key] === "number" ? (crm[key] as number) : null)
  const verdict = fairness.data ? FAIRNESS[fairness.data.status] ?? { chip: "rp-chip--neutral", label: fairness.data.status } : null

  async function openDetail(employee: EmployeeMetrics) {
    setDetailLoading(true)
    setDetail(null)
    try {
      setDetail(await getEmployeeKPI(employee.employee_id))
    } catch (err) {
      toast.error(errorMessage(err))
    } finally {
      setDetailLoading(false)
    }
  }

  return (
    <div className="rp-page">
      <PageHeader eyebrow="Operations" title="CRM"
        description="Team performance, with each win weighted by how hard that kind of account is to close." />

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard label="Total deals" to="#leaderboard" value={stat("total_deals")} format={formatNumber} loading={company.loading} />
        <StatCard label="Win rate" to="#leaderboard" value={stat("win_rate_pct")} format={(v) => formatPercent(v)} loading={company.loading} />
        <StatCard feature label="Total won value" to="#leaderboard" value={stat("total_won_value")} format={formatCurrency} loading={company.loading} />
        <StatCard label="Open deals" to="#leaderboard" value={stat("open_deals")} format={formatNumber} loading={company.loading} />
      </div>

      <Card id="fairness" className="rp-card">
        <CardHeader>
          <CardTitle className="text-lg flex items-center gap-2 flex-wrap">
            Fairness audit
            {verdict && <span className={`rp-chip ${verdict.chip}`}>{verdict.label}</span>}
          </CardTitle>
          <CardDescription>
            A statistical check, not a language model's opinion: after weighting for difficulty, does any
            group of reps still score systematically higher or lower?
          </CardDescription>
        </CardHeader>
        <CardContent>
          {fairness.loading ? <Skeleton className="h-4 w-2/3" /> : fairness.error ? (
            <ErrorState error={fairness.error} onRetry={fairness.reload} />
          ) : (
            <p className="text-sm leading-relaxed">
              {fairness.data?.interpretation ?? fairness.data?.reason ?? "No further detail available."}
            </p>
          )}
        </CardContent>
      </Card>

      <Card id="leaderboard" className="rp-card">
        <CardHeader>
          <CardTitle className="text-lg">Sales leaderboard</CardTitle>
          <CardDescription>
            Raw and difficulty-adjusted figures side by side. Select a row for that person's summary.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {leaderboard.loading ? <TableSkeleton /> : leaderboard.error ? (
            <ErrorState error={leaderboard.error} onRetry={leaderboard.reload} />
          ) : (
            <DataTable rows={leaderboard.data?.employees ?? []} columns={COLUMNS} rowKey={(e) => e.employee_id}
              caption="Sales leaderboard" csvName="sales-leaderboard" defaultSort={{ key: "adjusted", dir: "desc" }}
              onRowClick={openDetail} emptyTitle="No deal data yet"
              emptyText={leaderboard.data?.note ?? "Run the CRM seed script to load deals."} />
          )}
        </CardContent>
      </Card>

      {(detail || detailLoading) && (
        <Card className="rp-card" aria-live="polite">
          <CardHeader>
            <CardTitle className="text-lg">{detail?.full_name ?? "Loading summary…"}</CardTitle>
            {detail && (
              <CardDescription>
                {detail.sufficient_data ? "Enough deals on record to assess." : "Too few deals on record to say much."}
              </CardDescription>
            )}
          </CardHeader>
          <CardContent>
            {detailLoading ? <div className="space-y-2"><Skeleton className="h-4 w-full" /><Skeleton className="h-4 w-4/5" /></div> : (
              <p className="text-sm leading-relaxed">{detail?.narrative}</p>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  )
}
