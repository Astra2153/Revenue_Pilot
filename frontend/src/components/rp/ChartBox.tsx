import type { ReactElement, ReactNode } from "react"
import { ResponsiveContainer } from "recharts"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { cn } from "@/lib/utils"
import { CardLink, useCardLink } from "@/components/rp/CardLink"
import { Skeleton } from "@/components/rp/Skeleton"
import { EmptyState, ErrorState } from "@/components/rp/States"

/* Shared chart styling, so every chart in the app looks like one family.
   Colours are CSS variables, so charts follow light and dark mode. */
export const CHART_COLORS = [
  "var(--rp-chart-1)", "var(--rp-chart-2)", "var(--rp-chart-3)",
  "var(--rp-chart-4)", "var(--rp-chart-5)", "var(--rp-chart-6)",
]
export const GRID = { strokeDasharray: "3 3", stroke: "var(--rp-hairline)" }
export const AXIS = { tickLine: false, axisLine: false }
export const TOOLTIP = {
  contentStyle: {
    borderRadius: 12,
    border: "1px solid var(--rp-hairline)",
    background: "var(--rp-glass-strong)",
    color: "var(--rp-ink)",
    fontSize: 12,
    boxShadow: "var(--rp-glass-shadow)",
    backdropFilter: "var(--rp-glass-blur)",
    WebkitBackdropFilter: "var(--rp-glass-blur)",
  },
  labelStyle: { color: "var(--rp-muted)", marginBottom: 2 },
  itemStyle: { color: "var(--rp-ink)" },
}
export const BAR_RADIUS: [number, number, number, number] = [6, 6, 0, 0]

interface ChartBoxProps {
  title: string
  description?: ReactNode
  /** Read by screen readers instead of the drawing: say what the chart shows. */
  label: string
  height: number
  loading?: boolean
  error?: Error | null
  onRetry?: () => void
  empty?: boolean
  emptyText?: string
  className?: string
  /** Lets other cards link to this one ("/finance#margins"). */
  id?: string
  /** Where this card leads when clicked. */
  to?: string
  actions?: ReactNode
  children: ReactElement    // exactly one Recharts chart
}

/**
 * A card that holds one chart and handles everything around it: the title,
 * the loading skeleton, the error, the "no data" case, a text alternative for
 * screen readers, and the min-width fix that keeps a chart inside a grid cell.
 */
export default function ChartBox({
  title, description, label, height, loading, error, onRetry, empty, emptyText, className, actions, id, to, children,
}: ChartBoxProps) {
  const link = useCardLink(to)
  let body: ReactNode
  if (loading) body = <Skeleton className="w-full" style={{ height }} />
  else if (error) body = <ErrorState error={error} onRetry={onRetry} />
  else if (empty) body = <EmptyState title="No data yet">{emptyText}</EmptyState>
  else {
    body = (
      <div className="rp-chart" style={{ height }} role="img" aria-label={label}>
        <ResponsiveContainer width="100%" height="100%">
          {children}
        </ResponsiveContainer>
      </div>
    )
  }

  return (
    <Card id={id} className={cn("rp-card rp-chartbox", className)} {...link.cardProps}>
      <CardHeader>
        <div className="flex items-start justify-between gap-3 flex-wrap">
          <div className="min-w-0">
            <CardTitle className="text-lg"><CardLink to={link.to}>{title}</CardLink></CardTitle>
            {description && <CardDescription className="mt-1">{description}</CardDescription>}
          </div>
          {actions}
        </div>
      </CardHeader>
      <CardContent>{body}</CardContent>
    </Card>
  )
}
