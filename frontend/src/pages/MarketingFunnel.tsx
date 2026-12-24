import { Bar, BarChart, CartesianGrid, Legend, Tooltip, XAxis, YAxis } from "recharts"
import {
  getCompanyKPI,
  getMarketingAnomalies,
  getMarketingROI,
  type MarketingChannelROI,
} from "@/lib/api"
import { useApi } from "@/lib/useApi"
import { compactCurrency, formatCurrency, formatMonth, formatNumber, formatPercent } from "@/lib/format"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import ChartBox, { AXIS, BAR_RADIUS, GRID, TOOLTIP } from "@/components/rp/ChartBox"
import DataTable, { type Column } from "@/components/rp/DataTable"
import PageHeader from "@/components/rp/PageHeader"
import { TableSkeleton } from "@/components/rp/Skeleton"
import StatCard from "@/components/rp/StatCard"
import { EmptyState, ErrorState } from "@/components/rp/States"

const CHANNEL_COLUMNS: Column<MarketingChannelROI>[] = [
  { key: "channel", header: "Channel", value: (c) => c.channel, render: (c) => <span className="font-medium">{c.channel}</span> },
  { key: "spend", header: "Spend", align: "right", value: (c) => c.total_spend, render: (c) => formatCurrency(c.total_spend) },
  { key: "leads", header: "Leads", align: "right", value: (c) => c.total_leads, render: (c) => formatNumber(c.total_leads) },
  { key: "conversions", header: "Conversions", align: "right", value: (c) => c.total_conversions, render: (c) => formatNumber(c.total_conversions) },
  {
    key: "rate", header: "Lead to customer", align: "right",
    value: (c) => (c.conversion_rate === null ? null : c.conversion_rate * 100),
    render: (c) => (c.conversion_rate === null ? "—" : formatPercent(c.conversion_rate * 100)),
  },
  { key: "cac", header: "Cost per customer", align: "right", value: (c) => c.cac, render: (c) => formatCurrency(c.cac) },
  { key: "value", header: "Estimated value", align: "right", value: (c) => c.estimated_value_generated, render: (c) => formatCurrency(c.estimated_value_generated) },
  {
    key: "roi", header: "Return", align: "right", value: (c) => c.roi_multiple,
    // Below 1x means the channel returned less than it cost; say so in words too.
    render: (c) => (
      <span className={`rp-chip ${c.roi_multiple >= 1 ? "rp-chip--up" : "rp-chip--down"}`}>
        {c.roi_multiple.toFixed(1)}x{c.roi_multiple < 1 ? " loss" : ""}
      </span>
    ),
  },
]

type AnomalyRow = Record<string, unknown> & { is_anomaly: boolean; anomaly_score: number }

const ANOMALY_COLUMNS: Column<AnomalyRow>[] = [
  { key: "month", header: "Month", value: (r) => String(r.month ?? ""), render: (r) => (r.month ? formatMonth(String(r.month)) : "—") },
  { key: "channel", header: "Channel", value: (r) => String(r.channel ?? "") },
  { key: "spend", header: "Spend", align: "right", value: (r) => Number(r.spend ?? 0), render: (r) => formatCurrency(Number(r.spend ?? 0)) },
  { key: "conversions", header: "Conversions", align: "right", value: (r) => Number(r.conversions ?? 0) },
  { key: "score", header: "Anomaly score", align: "right", value: (r) => r.anomaly_score, render: (r) => r.anomaly_score.toFixed(3) },
]

export default function MarketingFunnel() {
  const company = useApi(getCompanyKPI)
  const roi = useApi(getMarketingROI)
  const anomalies = useApi(getMarketingAnomalies)

  const marketing = company.data?.marketing as Record<string, unknown> | undefined
  const channels = roi.data?.channels ?? []
  const chartData = [...channels].sort((a, b) => b.total_spend - a.total_spend)
  const flagged = ((anomalies.data?.rows ?? []) as AnomalyRow[]).filter((r) => r.is_anomaly)

  return (
    <div className="rp-page">
      <PageHeader eyebrow="Analytics" title="Marketing"
        description="What each channel costs, what it brings in, and which months look unusual." />

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard feature label="Spend this month" to="#spend" value={marketing?.period_spend as number | undefined} format={compactCurrency} loading={company.loading} />
        <StatCard label="Conversions this month" to="#channels" value={marketing?.period_conversions as number | undefined} format={formatNumber} loading={company.loading} />
        <StatCard label="Best channel" to="#channels" value={marketing?.best_channel as string | undefined} loading={company.loading}
          hint={typeof marketing?.best_channel_roi === "number" ? `${marketing.best_channel_roi.toFixed(1)}x return` : undefined} />
        <StatCard label="Weakest channel" to="#channels" value={marketing?.weakest_channel as string | undefined} loading={company.loading}
          hint={typeof marketing?.weakest_channel_roi === "number" ? `${marketing.weakest_channel_roi.toFixed(1)}x return` : undefined} />
      </div>

      <ChartBox id="spend" to="#channels"
        title="Spend against estimated value" description="Total spend per channel beside the value it is estimated to have generated"
        label="Bar chart comparing total spend with estimated value generated for each marketing channel"
        height={320} loading={roi.loading} error={roi.error} onRetry={roi.reload} empty={channels.length === 0}
      >
        <BarChart data={chartData} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
          <CartesianGrid {...GRID} vertical={false} />
          <XAxis dataKey="channel" {...AXIS} interval={0} tick={{ fontSize: 11 }} />
          <YAxis tickFormatter={compactCurrency} {...AXIS} width={56} />
          <Tooltip formatter={(v: any) => formatCurrency(Number(v))} {...TOOLTIP} />
          <Legend />
          <Bar dataKey="total_spend" name="Spend" fill="var(--rp-chart-4)" radius={BAR_RADIUS} />
          <Bar dataKey="estimated_value_generated" name="Estimated value" fill="var(--rp-chart-2)" radius={BAR_RADIUS} />
        </BarChart>
      </ChartBox>

      <Card id="channels" className="rp-card">
        <CardHeader>
          <CardTitle className="text-lg">Channel performance</CardTitle>
          <CardDescription>Estimated value uses the median customer's lifetime spend. It is an estimate, not booked revenue.</CardDescription>
        </CardHeader>
        <CardContent>
          {roi.loading ? <TableSkeleton /> : roi.error ? <ErrorState error={roi.error} onRetry={roi.reload} /> : (
            <DataTable rows={channels} columns={CHANNEL_COLUMNS} rowKey={(c) => c.channel} caption="Marketing channel performance"
              csvName="marketing-channels" defaultSort={{ key: "roi", dir: "desc" }} />
          )}
        </CardContent>
      </Card>

      <Card id="unusual" className="rp-card">
        <CardHeader>
          <CardTitle className="text-lg flex items-center gap-2 flex-wrap">
            Unusual channel-months
            {anomalies.data && <span className="rp-chip rp-chip--neutral">{anomalies.data.flagged_count} flagged</span>}
          </CardTitle>
          <CardDescription>
            Flagged by an Isolation Forest: months whose spend and conversion pattern is unlike the rest.
            "Unusual" is a prompt to look, not proof of a problem.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {anomalies.loading ? <TableSkeleton rows={3} /> : anomalies.error ? <ErrorState error={anomalies.error} onRetry={anomalies.reload} /> : flagged.length === 0 ? (
            <EmptyState title="Nothing unusual">No channel-month stood out from the rest.</EmptyState>
          ) : (
            <DataTable rows={flagged} columns={ANOMALY_COLUMNS} rowKey={(r) => `${r.month}-${r.channel}`}
              caption="Unusual marketing channel-months" csvName="marketing-anomalies" defaultSort={{ key: "score", dir: "desc" }} pageSize={10} />
          )}
        </CardContent>
      </Card>
    </div>
  )
}
