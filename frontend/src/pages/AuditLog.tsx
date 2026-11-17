import { useState } from "react"
import { getAuditLog, type AuditLogEntry } from "@/lib/api"
import { useApi } from "@/lib/useApi"
import { formatDateTime } from "@/lib/format"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import DataTable, { type Column } from "@/components/rp/DataTable"
import PageHeader from "@/components/rp/PageHeader"
import { TableSkeleton } from "@/components/rp/Skeleton"
import { ErrorState } from "@/components/rp/States"

const ALL_TABLES = "all"
const TABLE_OPTIONS = [
  { value: ALL_TABLES, label: "All tables" },
  { value: "employees", label: "Employees" },
  { value: "api_keys", label: "API keys" },
  { value: "crm_deals", label: "CRM deals" },
  { value: "crm_accounts", label: "CRM accounts" },
]

const ACTION_CHIP: Record<string, string> = {
  insert: "rp-chip--up",
  update: "rp-chip--neutral",
  delete: "rp-chip--down",
}

/** Only the fields that differ between the old and the new row. */
function changedFields(oldData: Record<string, unknown> | null, newData: Record<string, unknown> | null) {
  if (!oldData || !newData) return []
  const keys = new Set([...Object.keys(oldData), ...Object.keys(newData)])
  return [...keys]
    .filter((key) => key !== "updated_at" && key !== "created_at")
    .filter((key) => JSON.stringify(oldData[key]) !== JSON.stringify(newData[key]))
    .map((key) => ({ field: key, from: oldData[key], to: newData[key] }))
}

const COLUMNS: Column<AuditLogEntry>[] = [
  { key: "when", header: "When", value: (e) => e.created_at, render: (e) => formatDateTime(e.created_at) },
  { key: "table", header: "Table", value: (e) => e.table_name, render: (e) => <span className="rp-mono">{e.table_name}</span> },
  { key: "action", header: "Action", value: (e) => e.action, render: (e) => <span className={`rp-chip ${ACTION_CHIP[e.action] ?? "rp-chip--neutral"}`}>{e.action}</span> },
  { key: "who", header: "By", value: (e) => e.employee_name },
]

function Detail({ entry }: { entry: AuditLogEntry }) {
  const changes = changedFields(entry.old_data, entry.new_data)
  if (entry.action === "update" && changes.length > 0) {
    return (
      <dl className="space-y-1 py-1 text-sm">
        {changes.map((c) => (
          <div key={c.field} className="rp-mono break-words">
            <dt className="inline" style={{ color: "var(--rp-muted)" }}>{c.field}: </dt>
            <dd className="inline">
              <span style={{ color: "var(--rp-signal-text)" }}>{JSON.stringify(c.from)}</span>
              <span aria-hidden="true">{" → "}</span>
              <span className="rp-sr-only"> changed to </span>
              <span style={{ color: "var(--rp-up-text)" }}>{JSON.stringify(c.to)}</span>
            </dd>
          </div>
        ))}
      </dl>
    )
  }
  const snapshot = entry.action === "delete" ? entry.old_data : entry.new_data
  return <pre className="text-xs overflow-auto max-h-48 py-1 whitespace-pre-wrap break-words">{JSON.stringify(snapshot, null, 2)}</pre>
}

export default function AuditLog() {
  const [tableFilter, setTableFilter] = useState(ALL_TABLES)
  const { data, error, loading, reload } = useApi(
    () => getAuditLog(tableFilter === ALL_TABLES ? undefined : tableFilter),
    [tableFilter],
  )

  return (
    <div className="rp-page">
      <PageHeader eyebrow="Tools" title="Audit log"
        description="Who changed what, and when. Select a row to see exactly what changed." />

      <Card className="rp-card">
        <CardHeader>
          <CardTitle className="text-lg">Recent changes</CardTitle>
          <CardDescription>
            Changes made in the Admin and API keys pages record the signed-in admin who made them. CRM deal
            and account changes are captured by a database trigger, which records the deal's owner instead.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? <TableSkeleton /> : error ? <ErrorState error={error} onRetry={reload} /> : (
            <DataTable
              rows={data ?? []} columns={COLUMNS} rowKey={(e) => e.id} caption="Audit log" searchable
              csvName="audit-log" defaultSort={{ key: "when", dir: "desc" }} pageSize={20}
              renderExpanded={(entry) => <Detail entry={entry} />}
              emptyTitle="No changes recorded" emptyText="Nothing has been changed in this table yet."
              toolbar={
                <Select value={tableFilter} onValueChange={setTableFilter}>
                  <SelectTrigger className="w-44" aria-label="Filter by table"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {TABLE_OPTIONS.map((o) => <SelectItem key={o.value} value={o.value}>{o.label}</SelectItem>)}
                  </SelectContent>
                </Select>
              }
            />
          )}
        </CardContent>
      </Card>
    </div>
  )
}
