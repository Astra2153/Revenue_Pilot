import {
  Bar, BarChart, CartesianGrid, Cell, Legend, Pie, PieChart, Scatter, ScatterChart, Tooltip, XAxis, YAxis, ZAxis,
} from "recharts"
import {
  getChurn, getSegments, getSegmentsSummary,
  type ChurnCustomerRow, type SegmentSummaryRow,
} from "@/lib/api"
import { useApi } from "@/lib/useApi"
import { compactCurrency, formatCurrency, formatNumber } from "@/lib/format"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import ChartBox, { AXIS, BAR_RADIUS, CHART_COLORS, GRID, TOOLTIP } from "@/components/rp/ChartBox"
import DataTable, { type Column } from "@/components/rp/DataTable"
import PageHeader from "@/components/rp/PageHeader"
import { TableSkeleton } from "@/components/rp/Skeleton"
import StatCard from "@/components/rp/StatCard"
import { ErrorState } from "@/components/rp/States"

/* Risk colours follow the same emphasis order as every other chart:
   the thing to act on (high risk) gets the signal colour. */
const RISK_ORDER = ["Low Risk", "Medium Risk", "High Risk"]
const RISK_COLORS: Record<string, string> = {
  "Low Risk": "var(--rp-chart-1)",
  "Medium Risk": "var(--rp-chart-4)",
  "High Risk": "var(--rp-chart-2)",
}

const SUMMARY_COLUMNS: Column<SegmentSummaryRow>[] = [
  { key: "segment", header: "Segment", value: (s) => s.segment_label, render: (s) => <span className="font-medium">{s.segment_label}</span> },
  { key: "customers", header: "Customers", align: "right", value: (s) => s.customers },
  { key: "recency", header: "Days since order", align: "right", value: (s) => s.avg_recency_days, render: (s) => s.avg_recency_days.toFixed(0) },
  { key: "frequency", header: "Orders", align: "right", value: (s) => s.avg_frequency, render: (s) => s.avg_frequency.toFixed(1) },
  { key: "value", header: "Value", align: "right", value: (s) => s.total_monetary, render: (s) => formatCurrency(s.total_monetary) },
]

const RISK_COLUMNS: Column<ChurnCustomerRow>[] = [
  { key: "customer", header: "Customer", value: (c) => c.customer_id ?? "", render: (c) => <span className="rp-mono font-medium">{c.customer_id}</span> },
  { key: "recency", header: "Days since order", align: "right", value: (c) => Number(c.recency_days ?? 0) },
  { key: "spend", header: "Lifetime spend", align: "right", value: (c) => c.monetary, render: (c) => formatCurrency(c.monetary) },
  {
    key: "probability", header: "Churn probability", align: "right", value: (c) => c.churn_probability * 100,
    render: (c) => <span className="rp-chip rp-chip--down">{(c.churn_probability * 100).toFixed(0)}%</span>,
  },
]

export default function CustomerIntelligence() {
  const segments = useApi(getSegments)
  const summary = useApi(getSegmentsSummary)
  const churn = useApi(getChurn)

  const rfm = segments.data?.customers ?? []
  const summaryRows = summary.data?.summary ?? []
  const churnRows = churn.data?.customers ?? []

  // Sorted, so a segment keeps the same colour in every chart on the page.
  const segmentNames = Array.from(new Set([...rfm.map((c) => c.segment_label), ...summaryRows.map((s) => s.segment_label)])).sort()
  const segmentColor = (name: string) => CHART_COLORS[segmentNames.indexOf(name) % CHART_COLORS.length]
  const pieData = summaryRows.map((s) => ({ name: s.segment_label, value: s.customers }))
  const riskCounts = RISK_ORDER.map((risk) => ({ risk, count: churnRows.filter((c) => c.churn_risk === risk).length }))
  const highRisk = churnRows.filter((c) => c.churn_risk === "High Risk")
  const atStake = highRisk.reduce((sum, c) => sum + c.monetary, 0)

  return (
    <div className="rp-page">
      <PageHeader eyebrow="Analytics" title="Customers"
        description="Customers grouped by how recently, how often and how much they buy, with a churn-risk score for each." />

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard label="Total customers" to="#value" value={segments.data ? rfm.length : null} format={formatNumber} loading={segments.loading} />
        <StatCard label="Segments found" to="#segments" value={segments.data ? segmentNames.length : null} loading={segments.loading} />
        <StatCard label="High churn risk" to="#high-risk" value={churn.data ? highRisk.length : null} format={formatNumber} loading={churn.loading} />
        <StatCard feature label="Revenue at stake" to="#high-risk" value={churn.data ? atStake : null} format={compactCurrency} loading={churn.loading}
          hint="Lifetime spend of high-risk customers" />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-5 gap-4">
        <ChartBox id="value" to="#segments"
          className="lg:col-span-3"
          title="Who's worth what, and who's drifting"
          description="Days since last purchase against lifetime spend. Bubble size is how often they buy. Anything far right has gone quiet."
          label={`Scatter chart of ${rfm.length} customers: days since last purchase against lifetime spend, coloured by segment`}
          height={400} loading={segments.loading} error={segments.error} onRetry={segments.reload} empty={rfm.length === 0}
        >
          <ScatterChart margin={{ top: 8, right: 16, bottom: 24, left: 8 }}>
            <CartesianGrid {...GRID} />
            <XAxis type="number" dataKey="recency_days" name="Days since last purchase" {...AXIS}
              label={{ value: "Days since last purchase", position: "insideBottom", offset: -14, fontSize: 11, fill: "var(--rp-muted)" }} />
            <YAxis type="number" dataKey="monetary" name="Lifetime spend" tickFormatter={compactCurrency} {...AXIS} width={56} />
            <ZAxis type="number" dataKey="frequency" range={[30, 260]} name="Orders" />
            <Tooltip cursor={{ strokeDasharray: "3 3" }} {...TOOLTIP}
              formatter={(value: any, name: any) => (name === "Lifetime spend" ? formatCurrency(Number(value)) : value)} />
            <Legend verticalAlign="top" height={30} />
            {segmentNames.map((segment) => (
              <Scatter key={segment} name={segment} data={rfm.filter((c) => c.segment_label === segment)}
                fill={segmentColor(segment)} fillOpacity={0.75} />
            ))}
          </ScatterChart>
        </ChartBox>

        <ChartBox id="mix" to="#segments"
          className="lg:col-span-2" title="Segment mix" description="Share of the customer base"
          label={`Donut chart of customers per segment: ${pieData.map((p) => `${p.name} ${p.value}`).join(", ")}`}
          height={400} loading={summary.loading} error={summary.error} onRetry={summary.reload} empty={pieData.length === 0}
        >
          <PieChart>
            <Pie data={pieData} dataKey="value" nameKey="name" innerRadius={64} outerRadius={112} paddingAngle={2} stroke="var(--rp-surface)">
              {pieData.map((p) => <Cell key={p.name} fill={segmentColor(p.name)} />)}
            </Pie>
            <Tooltip {...TOOLTIP} formatter={(v: any) => `${v} customers`} />
            <Legend verticalAlign="bottom" height={48} />
          </PieChart>
        </ChartBox>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-5 gap-4">
        <Card id="segments" className="rp-card lg:col-span-3 min-w-0">
          <CardHeader><CardTitle className="text-lg">Segment summary</CardTitle></CardHeader>
          <CardContent>
            {summary.loading ? <TableSkeleton rows={4} /> : summary.error ? <ErrorState error={summary.error} onRetry={summary.reload} /> : (
              <DataTable rows={summaryRows} columns={SUMMARY_COLUMNS} rowKey={(s) => s.segment_label}
                caption="Customer segment summary" csvName="customer-segments" defaultSort={{ key: "value", dir: "desc" }} />
            )}
          </CardContent>
        </Card>

        <ChartBox id="risk" to="#high-risk"
          className="lg:col-span-2" title="Churn risk spread"
          label={`Bar chart of customers by churn risk: ${riskCounts.map((r) => `${r.risk} ${r.count}`).join(", ")}`}
          height={260} loading={churn.loading} error={churn.error} onRetry={churn.reload} empty={churnRows.length === 0}
        >
          <BarChart data={riskCounts} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
            <CartesianGrid {...GRID} vertical={false} />
            <XAxis dataKey="risk" {...AXIS} />
            <YAxis {...AXIS} width={36} />
            <Tooltip {...TOOLTIP} formatter={(v: any) => [`${v} customers`, "Customers"]} />
            <Bar dataKey="count" radius={BAR_RADIUS}>
              {riskCounts.map((r) => <Cell key={r.risk} fill={RISK_COLORS[r.risk]} />)}
            </Bar>
          </BarChart>
        </ChartBox>
      </div>

      <Card id="high-risk" className="rp-card">
        <CardHeader>
          <CardTitle className="text-lg">Worth calling first</CardTitle>
          <CardDescription>Every customer currently flagged high risk, highest spenders first.</CardDescription>
        </CardHeader>
        <CardContent>
          {churn.loading ? <TableSkeleton /> : churn.error ? <ErrorState error={churn.error} onRetry={churn.reload} /> : (
            <DataTable rows={highRisk} columns={RISK_COLUMNS} rowKey={(c) => String(c.customer_id)} searchable
              caption="High churn risk customers" csvName="high-risk-customers" defaultSort={{ key: "spend", dir: "desc" }} pageSize={10}
              emptyTitle="No high-risk customers" emptyText="Nobody is currently flagged high risk." />
          )}
        </CardContent>
      </Card>
    </div>
  )
}
