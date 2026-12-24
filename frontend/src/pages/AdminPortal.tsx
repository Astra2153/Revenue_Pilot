import { useState } from "react"
import { Bar, BarChart, CartesianGrid, Legend, Tooltip, XAxis, YAxis } from "recharts"
import {
  createEmployee, deleteEmployee, getAdminSessions, getDepartments, getEmployees, getLeaderboard, updateEmployee,
  type AdminSessionEntry, type Employee,
} from "@/lib/api"
import { useAuth } from "@/lib/auth"
import { useApi } from "@/lib/useApi"
import { compactCurrency, formatDateTime } from "@/lib/format"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import ChartBox, { AXIS, GRID, TOOLTIP } from "@/components/rp/ChartBox"
import DataTable, { type Column } from "@/components/rp/DataTable"
import PageHeader from "@/components/rp/PageHeader"
import { TableSkeleton } from "@/components/rp/Skeleton"
import { ErrorState, InlineError } from "@/components/rp/States"
import { errorMessage, useToast } from "@/components/rp/toast"

const ROLES = ["admin", "manager", "employee"]
const NO_DEPARTMENT = "none"

interface FormState {
  fullName: string
  email: string
  role: string
  departmentId: string
}
const EMPTY_FORM: FormState = { fullName: "", email: "", role: "employee", departmentId: NO_DEPARTMENT }

const SESSION_COLUMNS: Column<AdminSessionEntry>[] = [
  { key: "when", header: "When", value: (s) => s.created_at, render: (s) => formatDateTime(s.created_at) },
  { key: "who", header: "Who", value: (s) => s.employee_name },
  {
    key: "result", header: "Result", value: (s) => s.action,
    render: (s) => (
      <span className={`rp-chip ${s.action === "login_success" ? "rp-chip--up" : "rp-chip--down"}`}>
        {s.action === "login_success" ? "Signed in" : "Denied"}
      </span>
    ),
  },
  { key: "device", header: "Device", value: (s) => s.new_data?.device },
  { key: "ip", header: "IP", value: (s) => s.new_data?.ip_address, render: (s) => <span className="rp-mono">{s.new_data?.ip_address ?? "—"}</span> },
]

/* Who may open this page is decided by the route guard (lib/access.ts) and,
   for real, by the API: every call below needs an admin's login token. */
export default function AdminPortal() {
  const { me } = useAuth()
  const toast = useToast()
  const employees = useApi(getEmployees)
  const departments = useApi(getDepartments)
  const leaderboard = useApi(getLeaderboard)
  const sessions = useApi(() => getAdminSessions(100))

  const [formOpen, setFormOpen] = useState(false)
  const [editing, setEditing] = useState<Employee | null>(null)
  const [form, setForm] = useState<FormState>(EMPTY_FORM)
  const [formError, setFormError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [removing, setRemoving] = useState<Employee | null>(null)

  function openCreate() {
    setEditing(null)
    setForm(EMPTY_FORM)
    setFormError(null)
    setFormOpen(true)
  }

  function openEdit(employee: Employee) {
    setEditing(employee)
    setForm({
      fullName: employee.full_name,
      email: employee.email,
      role: employee.role,
      departmentId: employee.department_id ?? NO_DEPARTMENT,
    })
    setFormError(null)
    setFormOpen(true)
  }

  const emailValid = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email.trim())

  async function handleSave() {
    setSaving(true)
    setFormError(null)
    const payload = {
      full_name: form.fullName.trim(),
      email: form.email.trim(),
      role: form.role,
      department_id: form.departmentId === NO_DEPARTMENT ? null : form.departmentId,
    }
    try {
      if (editing) await updateEmployee(editing.id, payload)
      else await createEmployee(payload)
      setFormOpen(false)
      toast.success(editing ? `${payload.full_name} updated.` : `${payload.full_name} added.`)
      employees.reload()
    } catch (err) {
      setFormError(errorMessage(err))   // keep the dialog open so nothing typed is lost
    } finally {
      setSaving(false)
    }
  }

  async function handleRemove() {
    if (!removing) return
    try {
      await deleteEmployee(removing.id)
      toast.success(`${removing.full_name} removed.`)
      employees.reload()
    } catch (err) {
      toast.error(errorMessage(err))
    } finally {
      setRemoving(null)
    }
  }

  const employeeColumns: Column<Employee>[] = [
    { key: "name", header: "Name", value: (e) => e.full_name, render: (e) => <span className="font-medium">{e.full_name}</span> },
    { key: "email", header: "Email", value: (e) => e.email, render: (e) => <span style={{ color: "var(--rp-muted)" }}>{e.email}</span> },
    { key: "role", header: "Role", value: (e) => e.role, render: (e) => <span className="rp-chip rp-chip--neutral">{e.role}</span> },
    { key: "department", header: "Department", value: (e) => e.department },
    {
      key: "actions", header: "Actions", align: "right", sortable: false, value: () => null,
      render: (e) => (
        <span className="inline-flex gap-2">
          <Button variant="secondary" size="sm" onClick={() => openEdit(e)}>Edit<span className="rp-sr-only"> {e.full_name}</span></Button>
          {/* The API also refuses this, but there is no point offering it. */}
          {e.id !== me?.employee_id && (
            <Button variant="destructive" size="sm" onClick={() => setRemoving(e)}>Remove<span className="rp-sr-only"> {e.full_name}</span></Button>
          )}
        </span>
      ),
    },
  ]

  /* Raw won value beside difficulty-adjusted value. Where the two bars
     disagree is exactly where naive "who closed the most" ranking would
     have misjudged someone. */
  const performance = (leaderboard.data?.employees ?? [])
    .filter((e) => e.raw.total_deals > 0)
    .map((e) => ({
      name: e.full_name.replace(/^Rep - /, ""),
      raw: Math.round(e.raw.total_won_value),
      adjusted: Math.round(e.normalized.difficulty_adjusted_value),
    }))

  return (
    <div className="rp-page">
      <PageHeader eyebrow="Operations" title="Admin" actions={<Button onClick={openCreate}>Add employee</Button>} />

      <ChartBox id="performance" to="/crm#leaderboard"
        title="Sales performance, raw against adjusted"
        description="Adjusted value weights each win by how hard that account segment is to close. Where the two bars diverge is where ranking on raw totals alone would have misread someone."
        label="Grouped bar chart comparing each sales rep's raw won value with their difficulty-adjusted value"
        height={Math.max(260, performance.length * 56 + 60)} loading={leaderboard.loading} error={leaderboard.error} onRetry={leaderboard.reload}
        empty={performance.length === 0} emptyText="Deals appear here once the CRM seed data is loaded."
      >
        {/* Names on the vertical axis: long names stay readable at any width. */}
        <BarChart data={performance} layout="vertical" margin={{ top: 8, right: 16, bottom: 0, left: 8 }}>
          <CartesianGrid {...GRID} horizontal={false} />
          <XAxis type="number" tickFormatter={compactCurrency} {...AXIS} />
          <YAxis type="category" dataKey="name" width={132} {...AXIS} />
          <Tooltip formatter={(v: any) => compactCurrency(Number(v))} {...TOOLTIP} />
          <Legend verticalAlign="top" height={32} />
          <Bar dataKey="raw" name="Raw won value" fill="var(--rp-chart-4)" radius={[0, 6, 6, 0]} />
          <Bar dataKey="adjusted" name="Difficulty-adjusted" fill="var(--rp-chart-2)" radius={[0, 6, 6, 0]} />
        </BarChart>
      </ChartBox>

      <Card id="employees" className="rp-card">
        <CardHeader>
          <CardTitle className="text-lg">Employees</CardTitle>
          <CardDescription>
            Add people, change their role, or move them between departments. A person can sign in once a
            login with the same email exists and has been linked (see MANUAL_STEPS).
          </CardDescription>
        </CardHeader>
        <CardContent>
          {employees.loading ? <TableSkeleton /> : employees.error ? <ErrorState error={employees.error} onRetry={employees.reload} /> : (
            <DataTable rows={employees.data ?? []} columns={employeeColumns} rowKey={(e) => e.id} searchable
              caption="Employees" csvName="employees" defaultSort={{ key: "name", dir: "asc" }} pageSize={15}
              emptyTitle="No employees yet" emptyText="Add the first one with the button above." />
          )}
        </CardContent>
      </Card>

      <Card id="sign-ins" className="rp-card">
        <CardHeader>
          <CardTitle className="text-lg">Sign-in log</CardTitle>
          <CardDescription>
            Each successful sign-in, with the person and the browser it came from. Failed password
            attempts are rejected by Supabase Auth and appear in its dashboard, not here.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {sessions.loading ? <TableSkeleton rows={3} /> : sessions.error ? <ErrorState error={sessions.error} onRetry={sessions.reload} /> : (
            <DataTable rows={sessions.data ?? []} columns={SESSION_COLUMNS} rowKey={(s) => s.id}
              caption="Sign-in log" csvName="sign-in-log" defaultSort={{ key: "when", dir: "desc" }} pageSize={10}
              emptyTitle="No sign-ins recorded yet" />
          )}
        </CardContent>
      </Card>

      <Dialog open={formOpen} onOpenChange={setFormOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{editing ? "Edit employee" : "Add employee"}</DialogTitle>
            <DialogDescription>Role and department decide what this person can see.</DialogDescription>
          </DialogHeader>
          <div className="space-y-4 py-2">
            <div className="space-y-2">
              <Label htmlFor="fullName">Full name</Label>
              <Input id="fullName" value={form.fullName} onChange={(e) => setForm({ ...form, fullName: e.target.value })} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="email">Email</Label>
              <Input id="email" type="email" value={form.email} aria-invalid={form.email !== "" && !emailValid}
                onChange={(e) => setForm({ ...form, email: e.target.value })} />
              {form.email !== "" && !emailValid && <InlineError>Enter an email like name@company.com.</InlineError>}
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="space-y-2">
                <Label id="role-label">Role</Label>
                <Select value={form.role} onValueChange={(value) => setForm({ ...form, role: value })}>
                  <SelectTrigger aria-labelledby="role-label" className="w-full"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {ROLES.map((role) => <SelectItem key={role} value={role}>{role}</SelectItem>)}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-2">
                <Label id="department-label">Department</Label>
                <Select value={form.departmentId} onValueChange={(value) => setForm({ ...form, departmentId: value })}>
                  <SelectTrigger aria-labelledby="department-label" className="w-full"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value={NO_DEPARTMENT}>None</SelectItem>
                    {(departments.data ?? []).map((d) => <SelectItem key={d.id} value={d.id}>{d.name}</SelectItem>)}
                  </SelectContent>
                </Select>
              </div>
            </div>
            <InlineError>{formError}</InlineError>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setFormOpen(false)}>Cancel</Button>
            <Button onClick={handleSave} disabled={saving || !form.fullName.trim() || !emailValid}>
              {saving ? "Saving…" : editing ? "Save changes" : "Add employee"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={removing !== null} onOpenChange={(open) => !open && setRemoving(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Remove {removing?.full_name}?</DialogTitle>
            <DialogDescription>
              They lose access immediately and their employee record is deleted. This can't be undone.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setRemoving(null)}>Keep employee</Button>
            <Button variant="destructive" onClick={handleRemove}>Remove employee</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
