import { Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Tooltip, XAxis, YAxis } from "recharts"
import { getFinanceRaw, type FinanceRow } from "@/lib/api"
import { useApi } from "@/lib/useApi"
import { compactCurrency, formatCurrency, formatMonth, formatPercent } from "@/lib/format"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import ChartBox, { AXIS, BAR_RADIUS, GRID, TOOLTIP } from "@/components/rp/ChartBox"
import DataTable, { type Column } from "@/components/rp/DataTable"
import PageHeader from "@/components/rp/PageHeader"
import { TableSkeleton } from "@/components/rp/Skeleton"
import StatCard from "@/components/rp/StatCard"
import { ErrorState } from "@/components/rp/States"

type Row = FinanceRow & { monthLabel: string }

const money = (key: keyof FinanceRow, header: string): Column<Row> => ({
  key, header, align: "right",
  value: (r) => r[key] as number,
  render: (r) => formatCurrency(r[key] as number),
})

const COLUMNS: Column<Row>[] = [
  { key: "month", header: "Month", value: (r) => r.month, render: (r) => <span className="font-medium">{r.monthLabel}</span> },
  money("revenue", "Revenue"),
  money("cogs", "Cost of goods"),
  money("marketing_spend", "Marketing"),
  money("other_opex", "Other opex"),
  money("operating_profit", "Operating profit"),
  {
    key: "cash_flow", header: "Cash flow", align: "right", value: (r) => r.cash_flow,
    // Negative months are marked with a word as well as colour.
    render: (r) => r.cash_flow < 0
      ? <span style={{ color: "var(--rp-signal-text)" }}>{formatCurrency(r.cash_flow)} <span className="rp-sr-only">(negative)</span></span>
      : formatCurrency(r.cash_flow),
  },
]

export default function FinancePage() {
  const { data, error, loading, reload } = useApi(getFinanceRaw)

  const rows: Row[] = [...(data?.rows ?? [])]
    .sort((a, b) => a.month.localeCompare(b.month))
    .map((r) => ({ ...r, monthLabel: formatMonth(r.month) }))
  const last6 = rows.slice(-6)
  const latest = rows[rows.length - 1]
  const margins = rows.map((r) => ({
    monthLabel: r.monthLabel,
    gross: r.revenue ? (r.gross_profit / r.revenue) * 100 : 0,
    operating: r.revenue ? (r.operating_profit / r.revenue) * 100 : 0,
  }))
  const negativeMonths = rows.filter((r) => r.cash_flow < 0).length

  /* ~24 monthly points would print every label on top of the next one.
     Showing every third keeps the axis readable without dropping data. */
  const tickInterval = Math.max(0, Math.floor(rows.length / 8))
  const chartState = { loading, error, onRetry: reload, empty: rows.length === 0 }

  return (
    <div className="rp-page">
      <PageHeader eyebrow="Analytics" title="Finance" />

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard feature label="Latest revenue" to="#costs" value={latest?.revenue} format={compactCurrency} loading={loading} />
        <StatCard label="Gross margin" to="#margins" value={latest && (latest.gross_profit / latest.revenue) * 100} format={(v) => formatPercent(v)} loading={loading} />
        <StatCard label="Operating margin" to="#margins" value={latest && (latest.operating_profit / latest.revenue) * 100} format={(v) => formatPercent(v)} loading={loading} />
        <StatCard label="Latest cash flow" to="#cash-flow" value={latest?.cash_flow} format={compactCurrency} loading={loading} />
      </div>

      <ChartBox id="costs" to="#months"
        title="Where the revenue goes" description="Revenue against each cost line, last six months"
        label="Grouped bar chart of revenue, cost of goods, marketing and other operating costs for the last six months"
        height={360} {...chartState}
      >
        <BarChart data={last6} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
          <CartesianGrid {...GRID} vertical={false} />
          <XAxis dataKey="monthLabel" {...AXIS} />
          <YAxis tickFormatter={compactCurrency} {...AXIS} width={56} />
          <Tooltip formatter={(v: any) => formatCurrency(Number(v))} {...TOOLTIP} />
          <Legend />
          <Bar dataKey="revenue" name="Revenue" fill="var(--rp-chart-1)" radius={BAR_RADIUS} />
          <Bar dataKey="cogs" name="Cost of goods" fill="var(--rp-chart-2)" radius={BAR_RADIUS} />
          <Bar dataKey="marketing_spend" name="Marketing" fill="var(--rp-chart-3)" radius={BAR_RADIUS} />
          <Bar dataKey="other_opex" name="Other opex" fill="var(--rp-chart-4)" radius={BAR_RADIUS} />
        </BarChart>
      </ChartBox>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <ChartBox id="margins" to="#months"
          title="Margins over time" description="Gross and operating margin, month by month"
          label="Line chart of gross margin and operating margin percentage for each month"
          height={300} {...chartState}
        >
          <LineChart data={margins} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
            <CartesianGrid {...GRID} vertical={false} />
            <XAxis dataKey="monthLabel" interval={tickInterval} {...AXIS} />
            <YAxis tickFormatter={(v) => `${v}%`} {...AXIS} width={44} />
            <Tooltip formatter={(v: any) => formatPercent(Number(v))} {...TOOLTIP} />
            <Legend />
            <Line type="monotone" dataKey="gross" name="Gross margin" stroke="var(--rp-chart-1)" strokeWidth={2.5} dot={false} />
            {/* Dashed as well as coloured, so the two lines differ without colour. */}
            <Line type="monotone" dataKey="operating" name="Operating margin" stroke="var(--rp-chart-2)" strokeWidth={2.5} strokeDasharray="6 4" dot={false} />
          </LineChart>
        </ChartBox>

        <ChartBox id="cash-flow" to="#months"
          title="Monthly cash flow"
          description={`Red marks a cash-negative month. ${negativeMonths} of ${rows.length} months were negative.`}
          label={`Bar chart of monthly cash flow. ${negativeMonths} of ${rows.length} months were negative.`}
          height={300} {...chartState}
        >
          <BarChart data={rows} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
            <CartesianGrid {...GRID} vertical={false} />
            <XAxis dataKey="monthLabel" interval={tickInterval} {...AXIS} />
            <YAxis tickFormatter={compactCurrency} {...AXIS} width={56} />
            <Tooltip formatter={(v: any) => [formatCurrency(Number(v)), "Cash flow"]} {...TOOLTIP} />
            <Bar dataKey="cash_flow" radius={BAR_RADIUS}>
              {rows.map((r) => (
                <Cell key={r.month} fill={r.cash_flow >= 0 ? "var(--rp-chart-1)" : "var(--rp-chart-2)"} />
              ))}
            </Bar>
          </BarChart>
        </ChartBox>
      </div>

      <Card id="months" className="rp-card">
        <CardHeader>
          <CardTitle className="text-lg">Month by month</CardTitle>
          <CardDescription>Click a column heading to sort.</CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? <TableSkeleton /> : error ? <ErrorState error={error} onRetry={reload} /> : (
            <DataTable rows={rows} columns={COLUMNS} rowKey={(r) => r.month} caption="Finance by month"
              csvName="finance-by-month" defaultSort={{ key: "month", dir: "desc" }} pageSize={12} />
          )}
        </CardContent>
      </Card>
    </div>
  )
}
