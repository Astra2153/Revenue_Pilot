import { useState } from "react"
import { Bar, BarChart, CartesianGrid, Cell, LabelList, Tooltip, XAxis, YAxis } from "recharts"
import { Sparkles } from "lucide-react"
import { getBridgeNarrative, getRevenueBridge, type BridgeDimension, type BridgeSegment } from "@/lib/api"
import { useApi } from "@/lib/useApi"
import { compactCurrency, formatCurrency, formatPercent } from "@/lib/format"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import ChartBox, { AXIS, GRID, TOOLTIP } from "@/components/rp/ChartBox"
import Choice from "@/components/rp/Choice"
import DataTable, { type Column } from "@/components/rp/DataTable"
import PageHeader from "@/components/rp/PageHeader"
import { TableSkeleton } from "@/components/rp/Skeleton"
import StatCard from "@/components/rp/StatCard"
import { ErrorState, InlineError } from "@/components/rp/States"

const EFFECT_LABELS: Record<string, string> = {
  volume: "Volume", mix: "Mix", price: "Price", new: "New segments", discontinued: "Stopped selling",
}
const EFFECT_HELP: Record<string, string> = {
  volume: "More or fewer units overall, valued at the old average price.",
  mix: "Units shifting between dearer and cheaper segments.",
  price: "The average price inside each segment changing.",
}

const signed = (v: number) => `${v > 0 ? "+" : ""}${compactCurrency(v)}`

interface Step {
  name: string
  range: [number, number]   // where the floating bar starts and ends on the money axis
  amount: number            // the step's own figure
  label: string             // that figure as printed above the bar
  kind: "total" | "up" | "down"
}

/**
 * Turn the bridge into waterfall steps. Each effect bar floats: it starts
 * where the previous bar ended, so the last one lands exactly on the end total.
 */
function buildSteps(start: number, end: number, effects: Record<string, number>, floor: number): Step[] {
  const steps: Step[] = [{ name: "Before", range: [floor, start], amount: start, label: compactCurrency(start), kind: "total" }]
  let level = start
  for (const key of Object.keys(EFFECT_LABELS)) {
    const amount = effects[key] ?? 0
    // New / stopped segments are only drawn when they actually happened.
    if (amount === 0 && (key === "new" || key === "discontinued")) continue
    const next = level + amount
    steps.push({ name: EFFECT_LABELS[key], range: [Math.min(level, next), Math.max(level, next)], amount, label: signed(amount), kind: amount >= 0 ? "up" : "down" })
    level = next
  }
  steps.push({ name: "After", range: [floor, end], amount: end, label: compactCurrency(end), kind: "total" })
  return steps
}

/* If the change is small next to the totals, a zero-based axis would make every
   effect bar a sliver. The axis then starts higher, and the chart says so. */
function axisFloor(levels: number[]): number {
  const low = Math.min(...levels), high = Math.max(...levels)
  const floor = low - (high - low) * 1.5
  return floor < high * 0.3 ? 0 : Math.floor(floor / 1000) * 1000
}

const FILL = { total: "var(--rp-chart-1)", up: "var(--rp-chart-5)", down: "var(--rp-chart-2)" }

const money = (key: keyof BridgeSegment, header: string, withSign = true): Column<BridgeSegment> => ({
  key, header, align: "right",
  value: (r) => r[key] as number,
  render: (r) => {
    const v = r[key] as number
    if (!withSign) return formatCurrency(v)
    return <span style={v < 0 ? { color: "var(--rp-signal-text)" } : undefined}>{v > 0 ? "+" : ""}{formatCurrency(v)}</span>
  },
})

const COLUMNS: Column<BridgeSegment>[] = [
  { key: "segment", header: "Segment", value: (r) => r.segment, render: (r) => <span className="font-medium">{r.segment}</span> },
  money("start", "Before", false),
  money("end", "After", false),
  money("change", "Change"),
  money("volume", "Volume"),
  money("mix", "Mix"),
  money("price", "Price"),
]

export default function RevenueBridge() {
  const [months, setMonths] = useState(3)
  const [dimension, setDimension] = useState<BridgeDimension>("region_and_category")
  const { data, error, loading, reload } = useApi(() => getRevenueBridge(months, dimension), [months, dimension])

  // The AI explanation is only requested when the button is pressed (it costs an LLM call).
  const [story, setStory] = useState<{ key: string; text: string; source: string } | null>(null)
  const [storyBusy, setStoryBusy] = useState(false)
  const [storyError, setStoryError] = useState<Error | null>(null)
  const viewKey = `${months}-${dimension}`
  const explain = async () => {
    setStoryBusy(true); setStoryError(null)
    try {
      const r = await getBridgeNarrative(months, dimension)
      setStory({ key: viewKey, text: r.narrative, source: r.source })
    } catch (e) { setStoryError(e as Error) } finally { setStoryBusy(false) }
  }
  const shownStory = story?.key === viewKey ? story : null   // never show a story for a different view

  let steps: Step[] = [], floor = 0
  if (data) {
    let level = data.start
    const levels = [data.start, data.end, ...Object.keys(EFFECT_LABELS).map((k) => (level += data.effects[k] ?? 0))]
    floor = axisFloor(levels)
    steps = buildSteps(data.start, data.end, data.effects, floor)
  }
  const chartText = data
    ? `Waterfall from ${formatCurrency(data.start)} to ${formatCurrency(data.end)}: ` +
      steps.slice(1, -1).map((s) => `${s.name} ${signed(s.amount)}`).join(", ") + "."
    : "Revenue bridge waterfall"

  return (
    <div className="rp-page">
      <PageHeader
        eyebrow="Analytics" title="Revenue bridge"
        description="Why revenue changed between two periods, split into volume, mix and price. The pieces are calculated, not estimated, and always add up to the change exactly."
      />

      <div className="flex gap-x-6 gap-y-3 flex-wrap">
        <Choice label="Period" value={months} onChange={setMonths}
          options={[{ value: 1, label: "1 month" }, { value: 3, label: "3 months" }, { value: 6, label: "6 months" }, { value: 12, label: "12 months" }]} />
        <Choice label="Split by" value={dimension} onChange={setDimension}
          options={[{ value: "region", label: "Region" }, { value: "product_category", label: "Category" }, { value: "region_and_category", label: "Region and category" }]} />
      </div>

      {data?.caveats.map((c) => (
        <p key={c} role="note" className="rp-well text-sm px-4 py-3">
          <span className="rp-chip rp-chip--warn mr-2">Read with care</span>{c}
        </p>
      ))}

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard feature label="Change" to="#bridge" value={data?.change} format={signed} loading={loading}
          hint={data && data.change_pct !== null ? `${data.change_pct > 0 ? "+" : ""}${formatPercent(data.change_pct)} on the earlier period` : undefined} />
        {(["volume", "mix", "price"] as const).map((k) => (
          <StatCard key={k} label={`${EFFECT_LABELS[k]} effect`} to="#segments" value={data?.effects[k]} format={signed} loading={loading} hint={EFFECT_HELP[k]} />
        ))}
      </div>

      <ChartBox id="bridge" to="#segments"
        title={data ? `${data.base_period}  →  ${data.current_period}` : "Revenue bridge"}
        description={<>
          {data?.summary}{" "}
          {floor > 0 && <span>The money axis starts at {compactCurrency(floor)}, not zero, so the effects are visible; compare the printed figures, not bar heights, for the two totals.</span>}
        </>}
        label={chartText} height={380} loading={loading} error={error} onRetry={reload}
        empty={!!data && data.start === 0 && data.end === 0} emptyText="There were no sales in either period."
      >
        <BarChart data={steps} margin={{ top: 24, right: 8, left: 0, bottom: 0 }}>
          <CartesianGrid {...GRID} vertical={false} />
          <XAxis dataKey="name" {...AXIS} interval={0} tick={{ fontSize: 11 }} />
          <YAxis tickFormatter={compactCurrency} {...AXIS} width={60} domain={[floor, "auto"]} />
          <Tooltip cursor={{ fill: "var(--rp-sunken)" }} {...TOOLTIP}
            formatter={(_v: any, _n: any, item: any) => {
              const s: Step = item.payload
              return [s.kind === "total" ? formatCurrency(s.amount) : `${s.amount > 0 ? "+" : ""}${formatCurrency(s.amount)}`, s.kind === "total" ? "Revenue" : "Effect"]
            }} />
          <Bar dataKey="range" radius={4} isAnimationActive={false}>
            {steps.map((s) => <Cell key={s.name} fill={FILL[s.kind]} />)}
            {/* The signed figure is printed on every bar, so direction never depends on colour. */}
            <LabelList dataKey="label" position="top" fontSize={11} fill="var(--rp-ink)" />
          </Bar>
        </BarChart>
      </ChartBox>

      <Card className="rp-card">
        <CardHeader>
          <div className="flex items-start justify-between gap-3 flex-wrap">
            <div>
              <CardTitle className="text-lg">In words</CardTitle>
              <CardDescription className="mt-1">
                The AI is given only the calculated figures. If its text contains any other number, it is discarded and the rule-based sentence is shown.
              </CardDescription>
            </div>
            <Button size="sm" variant="outline" onClick={explain} disabled={storyBusy || loading || !data}>
              <Sparkles className="size-4" aria-hidden /> {storyBusy ? "Writing…" : "Explain with AI"}
            </Button>
          </div>
        </CardHeader>
        <CardContent className="space-y-2" aria-live="polite">
          <p className="text-sm">{shownStory?.text ?? data?.summary ?? "—"}</p>
          <p className="text-xs" style={{ color: "var(--rp-muted)" }}>
            {shownStory?.source === "llm" ? "Written by AI from the calculated figures, then checked against them."
              : shownStory ? "The AI text was unavailable or failed the number check, so this is the rule-based summary."
              : "Rule-based summary, written by code."}
          </p>
          {storyError && <InlineError>{storyError.message}</InlineError>}
        </CardContent>
      </Card>

      <Card id="segments" className="rp-card">
        <CardHeader>
          <CardTitle className="text-lg">By segment</CardTitle>
          <CardDescription>Each row's volume, mix and price add up to its change. New and stopped segments show their whole change in the Change column.</CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? <TableSkeleton /> : error ? <ErrorState error={error} onRetry={reload} /> : (
            <DataTable rows={data?.segments ?? []} columns={COLUMNS} rowKey={(r) => r.segment} caption="Revenue bridge by segment"
              csvName="revenue-bridge" pageSize={12} />
          )}
        </CardContent>
      </Card>
    </div>
  )
}
