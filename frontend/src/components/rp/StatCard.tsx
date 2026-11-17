import type { ReactNode } from "react"
import { Card, CardContent } from "@/components/ui/card"
import AnimatedNumber from "@/components/rp/AnimatedNumber"
import { Skeleton } from "@/components/rp/Skeleton"

interface StatCardProps {
  label: string
  /** A number counts up; a string (a name, a label) is shown as it is. */
  value: number | string | null | undefined
  format?: (value: number) => string
  hint?: ReactNode
  loading?: boolean
  feature?: boolean          // the one near-black card on a screen
}

/** One headline figure. Shows a skeleton while loading and a dash when there is no value. */
export default function StatCard({ label, value, format = String, hint, loading, feature }: StatCardProps) {
  return (
    <Card className={feature ? "rp-card-dark" : "rp-card"}>
      <CardContent className="space-y-2">
        <p className={feature ? "rp-eyebrow" : "text-sm"} style={feature ? undefined : { color: "var(--rp-muted)" }}>
          {label}
        </p>
        {loading ? (
          <Skeleton className="h-8 w-24" />
        ) : (
          <p className={`rp-stat break-words ${typeof value === "string" ? "text-2xl" : "text-3xl"}`}>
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
