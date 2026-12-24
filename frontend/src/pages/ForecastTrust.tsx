import { useEffect, useState } from "react"
import { Area, Bar, BarChart, CartesianGrid, ComposedChart, Legend, Line, Tooltip, XAxis, YAxis } from "recharts"
import { getForecastTrust, type TrustHorizon } from "@/lib/api"
import { useApi } from "@/lib/useApi"
import { compactCurrency, formatCurrency, formatMonth, formatPercent } from "@/lib/format"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import ChartBox, { AXIS, BAR_RADIUS, GRID, TOOLTIP } from "@/components/rp/ChartBox"
import DataTable, { type Column } from "@/components/rp/DataTable"
import LabelledSlider from "@/components/rp/LabelledSlider"
import PageHeader from "@/components/rp/PageHeader"
import { Skeleton, TableSkeleton } from "@/components/rp/Skeleton"
import StatCard from "@/components/rp/StatCard"
import { ErrorState } from "@/components/rp/States"

const VERDICT_CHIP: Record<TrustHorizon["verdict"], string> = {
  "lower error": "rp-chip--up", "higher error": "rp-chip--down",
  "about the same": "rp-chip--neutral", "too few forecasts": "rp-chip--warn",
}

/* "Lower error" on average is not proof with this few forecasts. Unless the
   sign test supports it (p < 0.05), the chip says so and stays neutral grey. */
function VerdictChip({ row }: { row: TrustHorizon }) {
  const directional = row.verdict === "lower error" || row.verdict === "higher error"
  const proven = row.sign_test_p < 0.05
  if (directional && !proven) return <span className="rp-chip rp-chip--neutral">{row.verdict}, not proven</span>
  return <span className={`rp-chip ${VERDICT_CHIP[row.verdict]}`}>{row.verdict}</span>
}

const COLUMNS: Column<TrustHorizon>[] = [
  { key: "horizon", header: "Months ahead", value: (r) => r.horizon, render: (r) => <span className="font-medium">{r.horizon}</span> },
  { key: "forecasts", header: "Scored", align: "right", value: (r) => r.forecasts },
  { key: "mape_model", header: "Model error", align: "right", value: (r) => r.mape_model, render: (r) => formatPercent(r.mape_model) },
  { key: "mape_naive", header: "Naive error", align: "right", value: (r) => r.mape_naive, render: (r) => formatPercent(r.mape_naive) },
  { key: "model_wins", header: "Model closer", align: "right", value: (r) => r.model_wins, render: (r) => `${r.model_wins} of ${r.forecasts}` },
  { key: "sign_test_p", header: "Sign test p", align: "right", value: (r) => r.sign_test_p, render: (r) => r.sign_test_p.toFixed(2) },
  { key: "verdict", header: "Model vs naive", value: (r) => r.verdict, render: (r) => <VerdictChip row={r} /> },
  {
    key: "coverage_pct", header: "Inside the band", align: "right", value: (r) => r.coverage_pct,
    render: (r) => r.coverage_pct === null ? "—" : `${r.coverage_inside} of ${r.coverage_judged} (${formatPercent(r.coverage_pct, 0)})`,
  },
]

/** Says whether a what-if input still equals what the data shows. */
function Origin({ measured }: { measured: boolean }) {
  return measured
    ? <span className="rp-chip rp-chip--neutral">Measured</span>
    : <span className="rp-chip rp-chip--warn">Your assumption</span>
}

function Figure({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div>
      <p className="text-sm" style={{ color: "var(--rp-muted)" }}>{label}</p>
      <p className="rp-stat text-2xl mt-1">{value}</p>
      {sub && <p className="text-xs mt-1" style={{ color: "var(--rp-muted)" }}>{sub}</p>}
    </div>
  )
}

export default function ForecastTrust() {
  const { data, error, loading, reload } = useApi(getForecastTrust)
  const horizons = data?.horizons ?? []
  const h1 = horizons[0]

  // Coverage across all horizons: actuals that landed inside the band / forecasts judged.
  const judged = horizons.reduce((n, h) => n + h.coverage_judged, 0)
  const inside = horizons.reduce((n, h) => n + h.coverage_inside, 0)
  const nominal = data?.method.nominal_coverage_pct ?? 80

  // History and forecast on one time axis. The last real month also starts the forecast line, so the two join.
  const history = data?.history ?? []
  const timeline = [
    ...history.map((r, i) => ({
      label: formatMonth(r.month), actual: r.revenue as number | null,
      forecast: i === history.length - 1 ? r.revenue : null as number | null, band: null as [number, number] | null,
    })),
    ...(data?.forecast ?? []).map((f) => ({
      label: formatMonth(f.month), actual: null, forecast: f.forecast,
      band: f.low !== null && f.high !== null ? [f.low, f.high] as [number, number] : null,
    })),
  ]

  /* ---- What-if panel ----
     Cost shares start at the values measured from the last 12 months.
     Revenue starts at the model's forecast. Anything moved is the user's
     assumption, and is labelled as one. */
  const measured = data?.costs.ratios
  const [months, setMonths] = useState(3)
  const [revenueAdj, setRevenueAdj] = useState(0)
  const [cogs, setCogs] = useState(0)
  const [marketing, setMarketing] = useState(0)
  const [opex, setOpex] = useState(0)
  const reset = () => {
    if (!measured) return
    setRevenueAdj(0); setCogs(measured.cogs.mean_pct); setMarketing(measured.marketing_spend.mean_pct); setOpex(measured.other_opex.mean_pct)
  }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(reset, [data])

  const window = (data?.forecast ?? []).slice(0, months)
  const sum = (pick: (f: (typeof window)[number]) => number) => window.reduce((n, f) => n + pick(f), 0)
  const factor = 1 + revenueAdj / 100
  const revenue = sum((f) => f.forecast) * factor
  const hasBand = window.length > 0 && window.every((f) => f.low !== null && f.high !== null)
  const revenueLow = sum((f) => f.low ?? f.forecast) * factor
  const revenueHigh = sum((f) => f.high ?? f.forecast) * factor
  const marginPct = 100 - cogs - marketing - opex
  const profit = (r: number) => r * marginPct / 100
  const baselineMargin = measured ? 100 - measured.cogs.mean_pct - measured.marketing_spend.mean_pct - measured.other_opex.mean_pct : 0
  const baselineProfit = sum((f) => f.forecast) * baselineMargin / 100
  const untouched = !!measured && revenueAdj === 0 && cogs === measured.cogs.mean_pct &&
    marketing === measured.marketing_spend.mean_pct && opex === measured.other_opex.mean_pct

  const share = (key: "cogs" | "marketing_spend" | "other_opex", label: string, value: number, set: (v: number) => void, max: number) => measured && (
    <div>
      <LabelledSlider label={label} display={formatPercent(value)} value={value} min={0} max={max} step={0.1} onChange={set}
        note={<Origin measured={value === measured[key].mean_pct} />} />
      <p className="text-xs mt-1" style={{ color: "var(--rp-muted)" }}>
        Measured: {formatPercent(measured[key].mean_pct)} of revenue over the last {data?.costs.months} months
        (monthly range {formatPercent(measured[key].min_pct)} to {formatPercent(measured[key].max_pct)}).
      </p>
    </div>
  )

  return (
    <div className="rp-page">
      <PageHeader
        eyebrow="Analytics" title="Forecast trust"
        description={data
          ? `The forecast was re-run from ${data.method.origins} past months, each time seeing only the data up to then, and scored against what actually happened. ${data.method.months_of_history} months of history.`
          : "How well the revenue forecast has actually performed, measured on past months it had not seen."}
      />

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard feature label="Model error, 1 month ahead" to="#error" value={h1?.mape_model} format={(v) => formatPercent(v)} loading={loading}
          hint={h1 ? `Average miss ${compactCurrency(h1.mae_model)} over ${h1.forecasts} forecasts` : undefined} />
        <StatCard label="Naive error, 1 month ahead" to="#error" value={h1?.mape_naive} format={(v) => formatPercent(v)} loading={loading}
          hint={'"Next month equals last month"'} />
        <StatCard label="Model vs naive, 1 month" to="#scorecard"
          value={h1 ? (h1.verdict.endsWith("error") && h1.sign_test_p >= 0.05 ? `${h1.verdict}, not proven` : h1.verdict) : null} loading={loading}
          hint={h1 ? `Closer in ${h1.model_wins} of ${h1.forecasts}; sign test p = ${h1.sign_test_p.toFixed(2)}` : undefined} />
        <StatCard label={`Inside the ${nominal}% band`} to="#band" value={judged ? (inside / judged) * 100 : null} format={(v) => formatPercent(v, 0)} loading={loading}
          hint={judged ? `${inside} of ${judged} past forecasts, all horizons` : "Not enough forecasts to measure"} />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <ChartBox id="error" to="#scorecard"
          title="Error by how far ahead" description="Average percentage miss. Lower is better. The naive baseline repeats the last known month."
          label={"Bar chart of average percentage error by months ahead. " + horizons.map((h) => `${h.horizon} months ahead: model ${h.mape_model}%, naive ${h.mape_naive}%`).join("; ")}
          height={300} loading={loading} error={error} onRetry={reload} empty={!!data && horizons.length === 0}
          emptyText={`A backtest needs more than ${data?.method.min_train_months} months of history.`}
        >
          <BarChart data={horizons} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
            <CartesianGrid {...GRID} vertical={false} />
            <XAxis dataKey="horizon" tickFormatter={(h) => `${h} mo`} {...AXIS} />
            <YAxis tickFormatter={(v) => `${v}%`} {...AXIS} width={44} />
            <Tooltip formatter={(v: any) => formatPercent(Number(v))} labelFormatter={(h) => `${h} months ahead`} {...TOOLTIP} />
            <Legend />
            <Bar dataKey="mape_model" name="Model" fill="var(--rp-chart-1)" radius={BAR_RADIUS} isAnimationActive={false} />
            <Bar dataKey="mape_naive" name="Naive baseline" fill="var(--rp-chart-4)" radius={BAR_RADIUS} isAnimationActive={false} />
          </BarChart>
        </ChartBox>

        <ChartBox id="band" to="#what-if"
          title="Forecast with its measured band"
          description={`The shaded band is the size of miss that ${nominal}% of past forecasts stayed within at that horizon. It comes from the backtest, not from a formula.`}
          label={"Line chart of the last 12 months of revenue and the forecast with its band. " + (data?.forecast ?? []).map((f) => `${formatMonth(f.month)}: ${compactCurrency(f.forecast)}${f.low !== null ? `, band ${compactCurrency(f.low)} to ${compactCurrency(f.high)}` : ""}`).join("; ")}
          height={300} loading={loading} error={error} onRetry={reload} empty={!!data && timeline.length === 0}
        >
          <ComposedChart data={timeline} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
            <CartesianGrid {...GRID} vertical={false} />
            <XAxis dataKey="label" interval="preserveStartEnd" minTickGap={28} {...AXIS} />
            <YAxis tickFormatter={compactCurrency} {...AXIS} width={56} domain={["auto", "auto"]} />
            <Tooltip {...TOOLTIP} formatter={(v: any, name: any) =>
              [Array.isArray(v) ? `${formatCurrency(v[0])} to ${formatCurrency(v[1])}` : formatCurrency(Number(v)), name]} />
            <Legend />
            <Area dataKey="band" name={`${nominal}% band`} stroke="none" fill="var(--rp-chart-3)" fillOpacity={0.25} isAnimationActive={false} />
            <Line dataKey="actual" name="Actual" stroke="var(--rp-chart-1)" strokeWidth={2.5} dot={false} isAnimationActive={false} />
            {/* Dashed as well as coloured, so forecast and actual differ without colour. */}
            <Line dataKey="forecast" name="Forecast" stroke="var(--rp-chart-2)" strokeWidth={2.5} strokeDasharray="6 4" dot={false} isAnimationActive={false} />
          </ComposedChart>
        </ChartBox>
      </div>

      <Card id="scorecard" className="rp-card">
        <CardHeader>
          <CardTitle className="text-lg">Scorecard by horizon</CardTitle>
          <CardDescription>
            "Error" is the average percentage miss. Each horizon has only a handful of forecasts, so read the verdicts with care. The sign test asks: if model and
            baseline were equally good, how often would a split this lopsided happen by chance? Only a p below 0.05 is real
            evidence of a difference. Errors within {data?.method.same_within_pct ?? 5}% of each other are called "about the
            same", and fewer than {data?.method.min_forecasts_to_judge ?? 8} forecasts get no verdict. "Inside the band" is
            checked leave-one-out: each forecast is judged against a band built from the other forecasts.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? <TableSkeleton /> : error ? <ErrorState error={error} onRetry={reload} /> : (
            <DataTable rows={horizons} columns={COLUMNS} rowKey={(r) => String(r.horizon)} caption="Backtest results by forecast horizon"
              csvName="forecast-backtest" searchable={false} pageSize={12} />
          )}
        </CardContent>
      </Card>

      <Card id="what-if" className="rp-card">
        <CardHeader>
          <div className="flex items-start justify-between gap-3 flex-wrap">
            <div>
              <CardTitle className="text-lg flex items-center gap-2 flex-wrap">
                What if <span className="rp-chip rp-chip--warn">Scenario, not a prediction</span>
              </CardTitle>
              <CardDescription className="mt-1 max-w-3xl">
                Revenue starts at the model's forecast and cost shares start at what the last {data?.costs.months ?? 12} months
                show. Move a slider and that input becomes your assumption: the data does not say it will happen. Costs are
                treated as a fixed share of revenue, which is a simplification.
              </CardDescription>
            </div>
            <Button size="sm" variant="outline" onClick={reset} disabled={untouched || !measured}>Reset to measured</Button>
          </div>
        </CardHeader>
        <CardContent className="space-y-6">
          {loading ? <Skeleton className="h-64 w-full" /> : error ? <ErrorState error={error} onRetry={reload} /> : measured && (
            <>
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-x-8 gap-y-6">
                <LabelledSlider label="Months ahead" display={`${months} month${months === 1 ? "" : "s"}`}
                  value={months} min={1} max={data?.forecast.length ?? 6} step={1} onChange={setMonths} />
                <LabelledSlider label="Revenue against the forecast" display={`${revenueAdj > 0 ? "+" : ""}${revenueAdj}%`}
                  value={revenueAdj} min={-30} max={30} step={1} onChange={setRevenueAdj}
                  note={revenueAdj === 0 ? <span className="rp-chip rp-chip--neutral">Model forecast</span> : <Origin measured={false} />} />
                {share("cogs", "Cost of goods, share of revenue", cogs, setCogs, 80)}
                {share("marketing_spend", "Marketing, share of revenue", marketing, setMarketing, 20)}
                {share("other_opex", "Other operating costs, share of revenue", opex, setOpex, 60)}
              </div>

              <div className="rp-well p-4 grid grid-cols-1 sm:grid-cols-3 gap-4" aria-live="polite">
                <Figure label={`Scenario revenue, ${months}-month total`} value={formatCurrency(revenue)}
                  sub={hasBand ? `Band ${compactCurrency(revenueLow)} to ${compactCurrency(revenueHigh)}` : "No band at this horizon"} />
                <Figure label="Scenario operating profit" value={formatCurrency(profit(revenue))}
                  sub={hasBand ? `Band ${compactCurrency(profit(revenueLow))} to ${compactCurrency(profit(revenueHigh))} · margin ${formatPercent(marginPct)}` : `Margin ${formatPercent(marginPct)}`} />
                <Figure label="Against forecast at measured costs"
                  value={`${profit(revenue) - baselineProfit >= 0 ? "+" : ""}${formatCurrency(profit(revenue) - baselineProfit)}`}
                  sub={untouched ? "Nothing changed yet" : "The effect of your assumptions"} />
              </div>
              <p className="text-xs" style={{ color: "var(--rp-muted)" }}>
                The band on a multi-month total adds up each month's band, which assumes every month misses in the same
                direction. That makes it a cautious outer range, wider than an {nominal}% band for the total would be.
              </p>
            </>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
