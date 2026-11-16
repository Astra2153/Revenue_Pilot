import { useEffect, useState } from "react"
import {
  getApiKeys,
  getApiKeyOptions,
  createApiKey,
  revokeApiKey,
  type ApiKeyRow,
  type ApiKeyOptions,
  type CreatedApiKey,
} from "@/lib/api"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"

function formatWhen(iso: string | null) {
  return iso ? new Date(iso).toLocaleString() : "Never"
}

interface FormState {
  name: string
  scopes: string[]
  division: string
  limit: string
}
const EMPTY_FORM: FormState = { name: "", scopes: ["read:kpi"], division: "admin", limit: "60" }

export default function ApiKeys() {
  const [keys, setKeys] = useState<ApiKeyRow[] | null>(null)
  const [options, setOptions] = useState<ApiKeyOptions | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [formOpen, setFormOpen] = useState(false)
  const [form, setForm] = useState<FormState>(EMPTY_FORM)
  const [saving, setSaving] = useState(false)
  const [created, setCreated] = useState<CreatedApiKey | null>(null)
  const [copied, setCopied] = useState(false)
  const [revoking, setRevoking] = useState<ApiKeyRow | null>(null)

  function load() {
    getApiKeys().then(setKeys).catch((e) => setError(e.message))
  }

  useEffect(() => {
    load()
    getApiKeyOptions().then(setOptions).catch((e) => setError(e.message))
  }, [])

  function toggleScope(scope: string) {
    setForm((f) => ({
      ...f,
      scopes: f.scopes.includes(scope) ? f.scopes.filter((s) => s !== scope) : [...f.scopes, scope],
    }))
  }

  async function handleCreate() {
    setSaving(true)
    setError(null)
    try {
      const result = await createApiKey({
        name: form.name.trim(),
        scopes: form.scopes,
        division: form.division,
        rate_limit_per_minute: Number(form.limit),
      })
      setFormOpen(false)
      setForm(EMPTY_FORM)
      setCopied(false)
      setCreated(result) // opens the "copy it now" dialog
      load()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setSaving(false)
    }
  }

  async function handleRevoke() {
    if (!revoking) return
    try {
      await revokeApiKey(revoking.id)
      load()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setRevoking(null)
    }
  }

  async function copyKey() {
    if (!created) return
    try {
      await navigator.clipboard.writeText(created.key)
      setCopied(true)
    } catch {
      setCopied(false) // clipboard blocked: the key is still selectable on screen
    }
  }

  const limitValid = Number(form.limit) >= 1 && Number(form.limit) <= 600
  const canCreate = form.name.trim().length > 0 && form.scopes.length > 0 && limitValid && !saving

  return (
    <div className="rp-page">
      <div className="flex items-end justify-between flex-wrap gap-3">
        <div>
          <p className="rp-eyebrow mb-1">Operations</p>
          <h1 className="text-3xl font-semibold">API keys</h1>
        </div>
        <Button onClick={() => setFormOpen(true)}>Create key</Button>
      </div>

      {error && <p role="alert" className="text-sm" style={{ color: "var(--rp-signal-text)" }}>{error}</p>}

      <Card className="rp-card">
        <CardHeader>
          <CardTitle className="text-lg">Issued keys</CardTitle>
          <CardDescription>
            Keys let other programs call the public API at /v1. Only a hash of each key is stored, so a key
            can be shown once, when it is created.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {keys === null ? (
            <p className="text-sm" style={{ color: "var(--rp-slate)" }}>{"Loading keys…"}</p>
          ) : keys.length === 0 ? (
            <p className="text-sm" style={{ color: "var(--rp-slate)" }}>No keys yet. Create one to try the public API.</p>
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Name</TableHead>
                    <TableHead>Key</TableHead>
                    <TableHead>Scopes</TableHead>
                    <TableHead>Division</TableHead>
                    <TableHead className="text-right">Limit / min</TableHead>
                    <TableHead className="text-right">Requests, 7 days</TableHead>
                    <TableHead>Last used</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead className="text-right">Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {keys.map((k) => (
                    <TableRow key={k.id}>
                      <TableCell className="font-medium">{k.name}</TableCell>
                      <TableCell className="rp-mono text-sm">{k.key_prefix}{"…"}</TableCell>
                      <TableCell className="text-sm">{k.scopes.join(", ")}</TableCell>
                      <TableCell className="text-sm">{k.division}</TableCell>
                      <TableCell className="text-right">{k.rate_limit_per_minute}</TableCell>
                      <TableCell className="text-right">
                        {k.requests_7d}
                        {k.errors_7d > 0 && (
                          <span style={{ color: "var(--rp-slate)" }}> ({k.errors_7d} errors)</span>
                        )}
                      </TableCell>
                      <TableCell className="text-sm">{formatWhen(k.last_used_at)}</TableCell>
                      <TableCell>
                        <span className={`rp-chip ${k.revoked_at ? "rp-chip--neutral" : "rp-chip--up"}`}>
                          {k.revoked_at ? "Revoked" : "Active"}
                        </span>
                      </TableCell>
                      <TableCell className="text-right">
                        {!k.revoked_at && (
                          <Button variant="destructive" size="sm" onClick={() => setRevoking(k)}>Revoke</Button>
                        )}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Create */}
      <Dialog open={formOpen} onOpenChange={setFormOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Create an API key</DialogTitle>
            <DialogDescription>Give the key only the scopes its user needs.</DialogDescription>
          </DialogHeader>
          <div className="space-y-4 py-2">
            <div className="space-y-2">
              <Label htmlFor="key-name">Name</Label>
              <Input id="key-name" placeholder="e.g. Finance BI dashboard" value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })} />
            </div>
            <fieldset className="space-y-2">
              <legend className="text-sm font-medium">Scopes</legend>
              {Object.entries(options?.scopes ?? {}).map(([scope, description]) => (
                <label key={scope} className="flex items-start gap-2 text-sm">
                  <input type="checkbox" className="mt-1" checked={form.scopes.includes(scope)}
                    onChange={() => toggleScope(scope)} />
                  <span>
                    <span className="rp-mono">{scope}</span>
                    <span style={{ color: "var(--rp-slate)" }}> {description}</span>
                  </span>
                </label>
              ))}
            </fieldset>
            <div className="grid grid-cols-2 gap-4">
              <div className="space-y-2">
                <Label>Division for queries</Label>
                <Select value={form.division} onValueChange={(v) => setForm({ ...form, division: v })}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {(options?.divisions ?? []).map((d) => <SelectItem key={d} value={d}>{d}</SelectItem>)}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-2">
                <Label htmlFor="key-limit">Requests per minute</Label>
                <Input id="key-limit" type="number" min={1} max={600} value={form.limit}
                  aria-invalid={!limitValid}
                  onChange={(e) => setForm({ ...form, limit: e.target.value })} />
              </div>
            </div>
            {!limitValid && (
              <p className="text-sm" style={{ color: "var(--rp-signal-text)" }}>Enter a limit from 1 to 600.</p>
            )}
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setFormOpen(false)}>Cancel</Button>
            <Button onClick={handleCreate} disabled={!canCreate}>{saving ? "Creating…" : "Create key"}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Shown once */}
      <Dialog open={created !== null} onOpenChange={(open) => !open && setCreated(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Copy your key now</DialogTitle>
            <DialogDescription>
              This is the only time the full key is shown. Only its hash is stored, so it can't be
              recovered later. If you lose it, revoke it and create another.
            </DialogDescription>
          </DialogHeader>
          <pre className="rp-code select-all whitespace-pre-wrap break-all">{created?.key}</pre>
          <DialogFooter>
            <Button variant="outline" onClick={copyKey}>{copied ? "Copied" : "Copy"}</Button>
            <Button onClick={() => setCreated(null)}>Done</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Revoke confirmation */}
      <Dialog open={revoking !== null} onOpenChange={(open) => !open && setRevoking(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Revoke "{revoking?.name}"?</DialogTitle>
            <DialogDescription>
              Anything using this key stops working straight away. A revoked key can't be restored.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setRevoking(null)}>Keep key</Button>
            <Button variant="destructive" onClick={handleRevoke}>Revoke key</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
