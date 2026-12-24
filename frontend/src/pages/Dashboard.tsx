import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"
import {
  getCompanyKPI,
  getFinanceRaw,
  getInsights,
  getMarketingROI,
} from "@/lib/api"
import { useAuth } from "@/lib/auth"
import { useApi } from "@/lib/useApi"
import { compactCurrency, formatMonth, formatNumber, formatPercent } from "@/lib/format"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import AnimatedNumber from "@/components/rp/AnimatedNumber"
import { CardLink, useCardLink } from "@/components/rp/CardLink"
import ChartBox, { AXIS, GRID, TOOLTIP } from "@/components/rp/ChartBox"
import PageHeader from "@/components/rp/PageHeader"
import { Skeleton } from "@/components/rp/Skeleton"
import StatCard from "@/components/rp/StatCard"
import { EmptyState, ErrorState } from "@/components/rp/States"

type Block = Record<string, unknown> | undefined
const num = (block: Block, key: string) => (typeof block?.[key] === "number" ? (block[key] as number) : null)
const text = (block: Block, key: string) => (typeof block?.[key] === "string" ? (block[key] as string) : null)

const INSIGHT_GROUPS = [
  { key: "sales", title: "Sales", to: "/revenue-bridge" },
  { key: "finance", title: "Finance", to: "/finance" },
  { key: "marketing", title: "Marketing", to: "/marketing" },
  { key: "customer", title: "Customers", to: "/customer-intelligence" },
]

/* The dashboard shows only the areas the signed-in role includes. The API
   already leaves the other areas out of its answers; `can()` just decides
   which cards to draw and which requests are worth making. */
export default function Dashboard() {
  const { me } = useAuth()
  const can = (area: string) => Boolean(me?.areas.includes(area))

  const revenueLink = useCardLink("/finance#costs")
  const marginLink = useCardLink("/finance#margins")

  const company = useApi(getCompanyKPI)
  const insights = useApi(getInsights)
  const finance = useApi(getFinanceRaw, [], can("finance"))
  const roi = useApi(getMarketingROI, [], can("marketing"))

  const kpi = company.data as Record<string, Block> | null

  /* The headline figures come from the finance table itself: it is the quickest
     answer to arrive, while the scorecard may still be waiting for the models. */
  const months = [...(finance.data?.rows ?? [])].sort((a, b) => a.month.localeCompare(b.month))
  const latest = months.at(-1)
  const previous = months.at(-2)
  const revenue = latest?.revenue ?? null
  const momPct = latest && previous?.revenue ? ((latest.revenue - previous.revenue) / previous.revenue) * 100 : null
  const grossMargin = latest?.revenue ? (latest.gross_profit / latest.revenue) * 100 : null
  const operatingProfit = latest?.operating_profit ?? null
  const operatingMargin = revenue && operatingProfit !== null ? (operatingProfit / revenue) * 100 : null

  const trend = months
    .slice(-12)
    .map((r) => ({ label: formatMonth(r.month), revenue: r.revenue }))

  const channels = [...(roi.data?.channels ?? [])]
    .sort((a, b) => b.roi_multiple - a.roi_multiple)
    .map((c) => ({ channel: c.channel, roi: Number(c.roi_multiple.toFixed(1)) }))

  // Secondary tiles: one entry per figure this role is allowed to see.
  const tiles = [
    can("customer") && { label: "Customers", to: "/customer-intelligence#value", value: num(kpi?.customer, "total_customers"), format: formatNumber },
    can("customer") && { label: "High churn risk", to: "/customer-intelligence#high-risk", value: num(kpi?.customer, "high_risk_churn_pct"), format: (v: number) => formatPercent(v) },
    can("crm") && { label: "Open deals", to: "/crm#leaderboard", value: num(kpi?.crm, "open_deals"), format: formatNumber },
    can("crm") && { label: "Deal win rate", to: "/crm#leaderboard", value: num(kpi?.crm, "win_rate_pct"), format: (v: number) => formatPercent(v) },
    can("sales") && { label: "Transactions this month", to: "/revenue-bridge#bridge", value: num(kpi?.sales, "transactions_this_month"), format: formatNumber },
    can("sales") && { label: "Top region this month", to: "/revenue-bridge#segments", value: text(kpi?.sales, "top_region_this_month") },
    can("marketing") && { label: "Marketing spend this month", to: "/marketing#spend", value: num(kpi?.marketing, "period_spend"), format: compactCurrency },
    can("marketing") && { label: "Best channel", to: "/marketing#channels", value: text(kpi?.marketing, "best_channel") },
  ].filter(Boolean) as { label: string; to: string; value: number | string | null; format?: (v: number) => string }[]

  const insightGroups = INSIGHT_GROUPS.filter(({ key }) => ((insights.data?.[key] as string[] | undefined) ?? []).length > 0)

  if (me && me.areas.length === 0) {
    return (
      <div className="rp-page">
        <PageHeader eyebrow="Overview" title="Business health" />
        <Card className="rp-card">
          <CardContent>
            <EmptyState title="No data areas yet">
              Your account isn't in a department, so there is nothing to show. Ask an admin to add you to one.
            </EmptyState>
          </CardContent>
        </Card>
      </div>
    )
  }

  return (
    <div className="rp-page">
      <PageHeader
        eyebrow="Overview"
        title="Business health"
        description={me && !me.is_admin ? `Showing the areas your role includes: ${me.areas.join(", ")}.` : undefined}
        actions={latest && <p className="text-sm" style={{ color: "var(--rp-muted)" }}>Period: {new Date(latest.month).toLocaleDateString(undefined, { month: "long", year: "numeric" })}</p>}
      />

      {company.error && (
        <Card className="rp-card"><CardContent><ErrorState error={company.error} onRetry={company.reload} /></CardContent></Card>
      )}

      {/* Hero: the one number that matters, plus its movement. Finance roles only. */}
      {can("finance") && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <Card className="rp-card rp-chartbox lg:col-span-2" {...revenueLink.cardProps}>
            <CardHeader>
              <CardDescription><CardLink to={revenueLink.to}>Monthly revenue</CardLink></CardDescription>
            </CardHeader>
            <CardContent>
              <div className="flex items-end gap-3 flex-wrap min-h-12">
                {finance.loading ? <Skeleton className="h-12 w-56" /> : (
                  <>
                    <span className="rp-stat text-4xl sm:text-5xl">
                      {revenue === null ? "—" : (
                        <AnimatedNumber value={revenue} format={(v) => `$${Math.round(v).toLocaleString()}`} />
                      )}
                    </span>
                    {momPct !== null && (
                      <span className={`rp-chip ${momPct >= 0 ? "rp-chip--up" : "rp-chip--down"} mb-1.5`}>
                        {momPct >= 0 ? "↑" : "↓"} {Math.abs(momPct).toFixed(1)}% vs last month
                      </span>
                    )}
                  </>
                )}
              </div>
              <div className="mt-5">
                {finance.loading ? <Skeleton className="w-full h-[190px]" /> : finance.error ? (
                  <ErrorState error={finance.error} onRetry={finance.reload} />
                ) : (
                  <div className="rp-chart" style={{ height: 190 }} role="img"
                    aria-label={`Monthly revenue for the last ${trend.length} months`}>
                    <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={trend} margin={{ top: 4, right: 4, bottom: 0, left: 0 }}>
                      <defs>
                        <linearGradient id="revFill" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0%" stopColor="var(--rp-chart-2)" stopOpacity={0.24} />
                          <stop offset="100%" stopColor="var(--rp-chart-2)" stopOpacity={0} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid {...GRID} vertical={false} />
                      <XAxis dataKey="label" {...AXIS} />
                      <YAxis tickFormatter={compactCurrency} {...AXIS} width={52} />
                      <Tooltip formatter={(v: any) => [compactCurrency(Number(v)), "Revenue"]} {...TOOLTIP} />
                      <Area type="monotone" dataKey="revenue" stroke="var(--rp-chart-2)" strokeWidth={2.5} fill="url(#revFill)" />
                    </AreaChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </div>
            </CardContent>
          </Card>

          {/* The single dark card: contrast anchor for the screen. */}
          <Card className="rp-card-dark flex flex-col justify-between" {...marginLink.cardProps}>
            <CardHeader>
              <p className="rp-eyebrow"><CardLink to={marginLink.to}>Operating margin</CardLink></p>
            </CardHeader>
            <CardContent className="space-y-6">
              {finance.loading ? <Skeleton className="h-12 w-32" /> : (
                <p className="rp-stat text-4xl sm:text-5xl">
                  {operatingMargin === null ? "—" : <AnimatedNumber value={operatingMargin} format={(v) => formatPercent(v)} />}
                </p>
              )}
              <dl className="space-y-3 text-sm">
                {[
                  ["Gross margin", grossMargin === null ? "—" : formatPercent(grossMargin)],
                  ["Operating profit", compactCurrency(operatingProfit)],
                  ["Cash flow", compactCurrency(latest?.cash_flow ?? null)],
                ].map(([label, value]) => (
                  <div className="flex justify-between gap-3" key={label}>
                    <dt className="rp-on-feature-muted">{label}</dt>
                    <dd className="rp-num font-medium">{finance.loading ? <Skeleton className="h-4 w-16" /> : value}</dd>
                  </div>
                ))}
              </dl>
            </CardContent>
          </Card>
        </div>
      )}

      {tiles.length > 0 && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          {tiles.map((t) => (
            <StatCard key={t.label} label={t.label} to={t.to} value={t.value} format={t.format} loading={company.loading} />
          ))}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-5 gap-4">
        {can("marketing") && (
          <ChartBox
            className="lg:col-span-3" to="/marketing#channels"
            title="Return by marketing channel"
            description="Estimated revenue returned per dollar spent"
            label={`Bar chart of return per marketing channel. Highest: ${channels[0]?.channel ?? "none"} at ${channels[0]?.roi ?? 0} times spend.`}
            height={300} loading={roi.loading} error={roi.error} onRetry={roi.reload} empty={channels.length === 0}
          >
            <BarChart data={channels} layout="vertical" margin={{ left: 8, right: 16 }}>
              <CartesianGrid {...GRID} horizontal={false} />
              <XAxis type="number" {...AXIS} tickFormatter={(v) => `${v}x`} />
              <YAxis type="category" dataKey="channel" width={116} {...AXIS} />
              <Tooltip formatter={(v: any) => [`${v}x return`, "Return"]} {...TOOLTIP} />
              <Bar dataKey="roi" radius={[0, 6, 6, 0]}>
                {channels.map((c, i) => (
                  <Cell key={c.channel} fill={i === 0 ? "var(--rp-chart-2)" : "var(--rp-chart-quiet)"} />
                ))}
              </Bar>
            </BarChart>
          </ChartBox>
        )}

        <Card className={`rp-card ${can("marketing") ? "lg:col-span-2" : "lg:col-span-5"}`}>
          <CardHeader>
            <CardTitle className="text-lg">What the numbers say</CardTitle>
            <CardDescription>Written by rules from the data, not by a language model</CardDescription>
          </CardHeader>
          {/* A scrolling box must be reachable by keyboard, hence tabIndex and a name. */}
          <CardContent className="space-y-4 max-h-[320px] overflow-y-auto" tabIndex={0} role="region" aria-label="Insights">
            {insights.loading && <div className="space-y-2"><Skeleton className="h-4 w-full" /><Skeleton className="h-4 w-5/6" /><Skeleton className="h-4 w-2/3" /></div>}
            {insights.error && <ErrorState error={insights.error} onRetry={insights.reload} />}
            {!insights.loading && !insights.error && insightGroups.length === 0 && (
              <EmptyState title="No insights yet">They appear once there is data for your areas.</EmptyState>
            )}
            {insightGroups.map(({ key, title, to }) => (
              <section key={key}>
                <h2 className="rp-eyebrow mb-1.5"><CardLink to={to}>{title}</CardLink></h2>
                <ul className="space-y-1.5">
                  {(insights.data?.[key] as string[]).map((line, i) => (
                    <li key={i} className="text-sm leading-relaxed flex gap-2">
                      <span style={{ color: "var(--rp-signal-text)" }} aria-hidden="true">&bull;</span>
                      <span>{line}</span>
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
