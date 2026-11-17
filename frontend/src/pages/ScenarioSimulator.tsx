import { useState } from "react"
import { getChurn, getForecast } from "@/lib/api"
import { useApi } from "@/lib/useApi"
import { formatCurrency } from "@/lib/format"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Slider } from "@/components/ui/slider"
import PageHeader from "@/components/rp/PageHeader"
import { Skeleton } from "@/components/rp/Skeleton"
import { ErrorState } from "@/components/rp/States"

/** A labelled slider that shows its current value and names itself to screen readers. */
function LabelledSlider({ label, display, value, min, max, step, onChange }: {
  label: string; display: string; value: number; min: number; max: number; step: number; onChange: (v: number) => void
}) {
  return (
    <div className="space-y-2">
      <div className="flex justify-between gap-3 text-sm">
        <span className="font-medium">{label}</span>
        <span className="rp-num" style={{ color: "var(--rp-muted)" }}>{display}</span>
      </div>
      <Slider aria-label={label} value={[value]} min={min} max={max} step={step} onValueChange={(v) => onChange(v[0])} />
    </div>
  )
}

function Figure({ label, value, loading, strong }: { label: string; value: string; loading?: boolean; strong?: boolean }) {
  return (
    <div>
      <p className="text-sm" style={{ color: "var(--rp-muted)" }}>{label}</p>
      {loading ? <Skeleton className="h-8 w-36 mt-1" /> : (
        <p className="rp-stat text-2xl mt-1" style={strong ? { color: "var(--rp-up-text)" } : undefined}>{value}</p>
      )}
    </div>
  )
}

export default function ScenarioSimulator() {
  const [periods, setPeriods] = useState(6)
  const [growthPct, setGrowthPct] = useState(0)
  const [retentionPct, setRetentionPct] = useState(50)

  const forecast = useApi(() => getForecast(periods), [periods])
  const churn = useApi(getChurn)

  const baseline = (forecast.data?.forecast ?? []).reduce((sum, row) => sum + row.forecast_revenue, 0)
  const adjusted = baseline * (1 + growthPct / 100)

  const highRisk = (churn.data?.customers ?? []).filter((c) => c.churn_risk === "High Risk")
  const atRisk = highRisk.reduce((sum, c) => sum + (c.monetary ?? 0), 0)
  const protectedRevenue = atRisk * (retentionPct / 100)

  return (
    <div className="rp-page">
      <PageHeader eyebrow="Analytics" title="Simulator"
        description="Scenarios, not predictions: the sliders apply YOUR assumption on top of the model's output." />

      <Card className="rp-card">
        <CardHeader>
          <CardTitle className="text-lg">Revenue scenario</CardTitle>
          <CardDescription>
            The horizon slider re-runs the forecasting model. The adjustment slider is a plain multiplier on top
            of its output, for asking "what if we are off by this much?" It is an assumption you choose, not
            something the model learned.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-6">
          {forecast.error ? <ErrorState error={forecast.error} onRetry={forecast.reload} /> : (
            <>
              <LabelledSlider label="Forecast horizon" display={`${periods} month${periods === 1 ? "" : "s"}`}
                value={periods} min={1} max={24} step={1} onChange={setPeriods} />
              <LabelledSlider label="Your adjustment (assumption)" display={`${growthPct > 0 ? "+" : ""}${growthPct}%`}
                value={growthPct} min={-30} max={30} step={1} onChange={setGrowthPct} />
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-2">
                <Figure label={`Model forecast, ${periods}-month total`} value={formatCurrency(baseline)} loading={forecast.loading} />
                <Figure label="With your adjustment" value={formatCurrency(adjusted)} loading={forecast.loading} />
              </div>
            </>
          )}
        </CardContent>
      </Card>

      <Card className="rp-card">
        <CardHeader>
          <CardTitle className="text-lg">Retention scenario</CardTitle>
          <CardDescription>
            {churn.data
              ? `${highRisk.length} customers are flagged high risk by the churn model. Together they have spent ${formatCurrency(atRisk)} to date. `
              : ""}
            The retention rate is your assumption about how many an outreach effort would keep; the data
            does not measure it.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-6">
          {churn.error ? <ErrorState error={churn.error} onRetry={churn.reload} /> : (
            <>
              <LabelledSlider label="Assumed share retained" display={`${retentionPct}%`}
                value={retentionPct} min={0} max={100} step={5} onChange={setRetentionPct} />
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-2">
                <Figure label="Historical spend of high-risk customers" value={formatCurrency(atRisk)} loading={churn.loading} />
                <Figure label="Share kept under your assumption" value={formatCurrency(protectedRevenue)} loading={churn.loading} strong />
              </div>
            </>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
