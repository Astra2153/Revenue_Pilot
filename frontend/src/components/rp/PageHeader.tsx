import type { ReactNode } from "react"

interface PageHeaderProps {
  eyebrow: string
  title: string
  description?: ReactNode
  actions?: ReactNode
}

/** The same heading block on every page: where you are, what this is, what you can do. */
export default function PageHeader({ eyebrow, title, description, actions }: PageHeaderProps) {
  return (
    <header className="flex items-end justify-between flex-wrap gap-3">
      <div className="min-w-0">
        <p className="rp-eyebrow mb-1">{eyebrow}</p>
        <h1 className="text-3xl font-semibold">{title}</h1>
        {description && (
          <p className="text-sm mt-2 max-w-2xl" style={{ color: "var(--rp-muted)" }}>{description}</p>
        )}
      </div>
      {actions && <div className="flex items-center gap-2 flex-wrap">{actions}</div>}
    </header>
  )
}
