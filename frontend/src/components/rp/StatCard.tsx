import type { ReactNode } from "react"
import { Card, CardContent } from "@/components/ui/card"
import AnimatedNumber from "@/components/rp/AnimatedNumber"
import { CardLink, useCardLink } from "@/components/rp/CardLink"
import { Skeleton } from "@/components/rp/Skeleton"

interface StatCardProps {
  label: string
  /** A number counts up; a string (a name, a label) is shown as it is. */
  value: number | string | null | undefined
  format?: (value: number) => string
  hint?: ReactNode
  loading?: boolean
  /** Where the card leads: a page, or a section such as "#margins". */
  to?: string
  feature?: boolean          // the one near-black card on a screen
}

/** One headline figure. Shows a skeleton while loading and a dash when there is no value. */
export default function StatCard({ label, value, format = String, hint, loading, feature, to }: StatCardProps) {
  const link = useCardLink(to)
  return (
    <Card className={feature ? "rp-card-dark" : "rp-card"} {...link.cardProps}>
      <CardContent className="space-y-2">
        <p className={feature ? "rp-eyebrow" : "text-sm"} style={feature ? undefined : { color: "var(--rp-muted)" }}>
          <CardLink to={link.to}>{label}</CardLink>
        </p>
        {loading ? (
          <Skeleton className="h-8 w-24" />
        ) : (
          <p className={`rp-stat break-words ${typeof value === "string" ? "text-xl sm:text-2xl" : "text-2xl sm:text-3xl"}`}>
            {typeof value === "number" ? <AnimatedNumber value={value} format={format} /> : value ?? "—"}
          </p>
        )}
        {hint && !loading && (
          <p className={feature ? "text-xs rp-on-feature-muted" : "text-xs"} style={feature ? undefined : { color: "var(--rp-muted)" }}>
            {hint}
          </p>
        )}
      </CardContent>
    </Card>
  )
}
