import { cn } from "@/lib/utils"

/** A grey placeholder the shape of the content that is loading. */
export function Skeleton({ className, style }: { className?: string; style?: React.CSSProperties }) {
  return <span className={cn("rp-skeleton", className)} style={style} aria-hidden="true" />
}

/** Placeholder for a table: a header line and a few rows. */
export function TableSkeleton({ rows = 5 }: { rows?: number }) {
  return (
    <div className="space-y-3" role="status" aria-label="Loading table">
      <Skeleton className="h-4 w-1/3" />
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className="h-8 w-full" />
      ))}
    </div>
  )
}
