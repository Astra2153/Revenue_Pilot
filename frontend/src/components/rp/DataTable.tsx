import { Fragment, useMemo, useState, type ReactNode } from "react"
import { ArrowDown, ArrowUp, ArrowUpDown, ChevronDown, ChevronRight, Download, Search } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { downloadCsv } from "@/lib/csv"
import { EmptyState } from "@/components/rp/States"

type Sortable = string | number | null | undefined

export interface Column<T> {
  key: string
  header: string
  /** The raw value: used for sorting, searching and CSV export. */
  value: (row: T) => Sortable
  /** How the cell looks. Defaults to the raw value. */
  render?: (row: T) => ReactNode
  align?: "right"
  sortable?: boolean
}

interface DataTableProps<T> {
  rows: T[]
  columns: Column<T>[]
  rowKey: (row: T) => string
  /** Describes the table to screen readers. */
  caption: string
  csvName?: string
  searchable?: boolean
  pageSize?: number
  defaultSort?: { key: string; dir: "asc" | "desc" }
  emptyTitle?: string
  emptyText?: string
  onRowClick?: (row: T) => void
  /** If given, clicking a row opens this detail underneath it. */
  renderExpanded?: (row: T) => ReactNode
  toolbar?: ReactNode
}

function compare(a: Sortable, b: Sortable): number {
  // Missing values always sort last, whichever direction is chosen.
  const aMissing = a === null || a === undefined || a === ""
  const bMissing = b === null || b === undefined || b === ""
  if (aMissing || bMissing) return aMissing === bMissing ? 0 : aMissing ? 1 : -1
  if (typeof a === "number" && typeof b === "number") return a - b
  return String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: "base" })
}

/**
 * One table component for the whole app: click a header to sort, type to
 * filter, export what you see as CSV, and page through long lists.
 *
 * Sorting and filtering happen in the browser on rows already loaded, which
 * is right for the sizes here (hundreds of rows). Paging keeps the page light:
 * only `pageSize` rows are in the document at once.
 */
export default function DataTable<T>({
  rows, columns, rowKey, caption, csvName, searchable = false, pageSize = 25, defaultSort,
  emptyTitle = "Nothing to show", emptyText, onRowClick, renderExpanded, toolbar,
}: DataTableProps<T>) {
  const [query, setQuery] = useState("")
  const [sort, setSort] = useState(defaultSort ?? null)
  const [page, setPage] = useState(0)
  const [expanded, setExpanded] = useState<string | null>(null)

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase()
    let out = rows
    if (needle) {
      out = out.filter((row) => columns.some((c) => String(c.value(row) ?? "").toLowerCase().includes(needle)))
    }
    if (sort) {
      const column = columns.find((c) => c.key === sort.key)
      if (column) {
        const direction = sort.dir === "asc" ? 1 : -1
        // Missing values stay last in both directions, so only the real comparison is flipped.
        out = [...out].sort((a, b) => {
          const va = column.value(a), vb = column.value(b)
          const missing = (v: Sortable) => v === null || v === undefined || v === ""
          if (missing(va) || missing(vb)) return compare(va, vb)
          return compare(va, vb) * direction
        })
      }
    }
    return out
  }, [rows, columns, query, sort])

  const pageCount = Math.max(1, Math.ceil(visible.length / pageSize))
  const current = Math.min(page, pageCount - 1)
  const pageRows = visible.slice(current * pageSize, (current + 1) * pageSize)
  const clickable = Boolean(onRowClick || renderExpanded)

  function toggleSort(key: string) {
    setPage(0)
    setSort((s) => (s?.key === key ? (s.dir === "asc" ? { key, dir: "desc" } : null) : { key, dir: "asc" }))
  }

  function activate(row: T) {
    if (renderExpanded) setExpanded((id) => (id === rowKey(row) ? null : rowKey(row)))
    onRowClick?.(row)
  }

  function exportCsv() {
    // Export everything that matches the filter, in the current order: not just this page.
    downloadCsv(csvName ?? "export", columns.map((c) => c.header), visible.map((row) => columns.map((c) => c.value(row))))
  }

  return (
    <div className="space-y-3">
      {(searchable || csvName || toolbar) && (
        <div className="flex items-center gap-2 flex-wrap">
          {searchable && (
            <div className="relative flex-1 min-w-40 max-w-xs">
              <Search size={15} className="absolute left-2.5 top-1/2 -translate-y-1/2" style={{ color: "var(--rp-muted)" }} aria-hidden="true" />
              <Input
                type="search" value={query} placeholder="Filter rows" aria-label={`Filter ${caption}`}
                className="pl-8"
                onChange={(e) => { setQuery(e.target.value); setPage(0) }}
              />
            </div>
          )}
          {toolbar}
          {csvName && (
            <Button variant="outline" size="sm" className="ml-auto" onClick={exportCsv} disabled={visible.length === 0}>
              <Download aria-hidden="true" /> Export CSV
            </Button>
          )}
        </div>
      )}

      {visible.length === 0 ? (
        <EmptyState title={query ? "No rows match your filter" : emptyTitle}>
          {query ? "Try a shorter or different search." : emptyText}
        </EmptyState>
      ) : (
        <div className="rp-table-wrap">
          <Table>
            <caption className="rp-sr-only">{caption}</caption>
            <TableHeader>
              <TableRow>
                {renderExpanded && <TableHead className="w-8"><span className="rp-sr-only">Details</span></TableHead>}
                {columns.map((c) => {
                  const active = sort?.key === c.key
                  const Icon = !active ? ArrowUpDown : sort.dir === "asc" ? ArrowUp : ArrowDown
                  return (
                    <TableHead
                      key={c.key}
                      className={c.align === "right" ? "text-right" : undefined}
                      aria-sort={active ? (sort.dir === "asc" ? "ascending" : "descending") : undefined}
                    >
                      {c.sortable === false ? c.header : (
                        <button type="button" className="rp-sortbtn" onClick={() => toggleSort(c.key)}>
                          {c.header}
                          <Icon size={13} aria-hidden="true" style={{ opacity: active ? 1 : 0.5 }} />
                        </button>
                      )}
                    </TableHead>
                  )
                })}
              </TableRow>
            </TableHeader>
            <TableBody>
              {pageRows.map((row) => {
                const id = rowKey(row)
                const open = expanded === id
                return (
                  <Fragment key={id}>
                    {/* Mouse users can click anywhere on the row. Keyboard users get a
                        real button (expandable rows) or a focusable row (clickable rows). */}
                    <TableRow
                      className={clickable ? "rp-row-click" : undefined}
                      tabIndex={onRowClick && !renderExpanded ? 0 : undefined}
                      onClick={clickable ? () => activate(row) : undefined}
                      onKeyDown={onRowClick && !renderExpanded ? (e) => {
                        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); activate(row) }
                      } : undefined}
                    >
                      {renderExpanded && (
                        <TableCell className="w-8 pr-0">
                          <button type="button" className="rp-sortbtn" aria-expanded={open}
                            aria-label={open ? "Hide details" : "Show details"}
                            onClick={(e) => { e.stopPropagation(); activate(row) }}>
                            {open ? <ChevronDown size={15} aria-hidden="true" /> : <ChevronRight size={15} aria-hidden="true" />}
                          </button>
                        </TableCell>
                      )}
                      {columns.map((c) => (
                        <TableCell key={c.key} className={c.align === "right" ? "text-right" : undefined}>
                          {c.render ? c.render(row) : (c.value(row) ?? "—")}
                        </TableCell>
                      ))}
                    </TableRow>
                    {open && renderExpanded && (
                      <TableRow>
                        <TableCell colSpan={columns.length + 1} className="rp-well whitespace-normal">
                          {renderExpanded(row)}
                        </TableCell>
                      </TableRow>
                    )}
                  </Fragment>
                )
              })}
            </TableBody>
          </Table>
        </div>
      )}

      {visible.length > pageSize && (
        <div className="flex items-center justify-between gap-3 text-sm" style={{ color: "var(--rp-muted)" }}>
          <span aria-live="polite">
            {current * pageSize + 1}{"–"}{Math.min(visible.length, (current + 1) * pageSize)} of {visible.length}
          </span>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" onClick={() => setPage(current - 1)} disabled={current === 0}>Previous</Button>
            <Button variant="outline" size="sm" onClick={() => setPage(current + 1)} disabled={current >= pageCount - 1}>Next</Button>
          </div>
        </div>
      )}
    </div>
  )
}
