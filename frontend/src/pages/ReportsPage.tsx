import { useState } from "react"
import { getReportPreview, sendReport, sendReportToAllAdmins, type ReportPreviewResponse } from "@/lib/api"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import PageHeader from "@/components/rp/PageHeader"
import { Skeleton } from "@/components/rp/Skeleton"
import { InlineError } from "@/components/rp/States"
import { errorMessage, useToast } from "@/components/rp/toast"

/** True when Resend's response has no error field -- Resend's own success
    shape varies, but every failure path in this app funnels into {error}. */
function wasAccepted(result: Record<string, unknown> | null | undefined): boolean {
  if (!result) return false
  if ("error" in result) return false
  if ("admin" in result) {
    const admin = result.admin as Record<string, unknown> | null
    return !!admin && !("error" in admin)
  }
  return true
}

function SendResult({ result }: { result: Record<string, unknown> }) {
  const ok = wasAccepted(result)
  return (
    <div className="space-y-2 pt-2">
      <span className={`rp-chip ${ok ? "rp-chip--up" : "rp-chip--down"}`}>{ok ? "Accepted by Resend" : "Not sent"}</span>
      <pre className="rp-well text-xs p-3 overflow-x-auto">{JSON.stringify(result, null, 2)}</pre>
    </div>
  )
}

export default function ReportsPage() {
  const toast = useToast()
  const [preview, setPreview] = useState<ReportPreviewResponse | null>(null)
  const [previewing, setPreviewing] = useState(false)
  const [previewError, setPreviewError] = useState<string | null>(null)

  const [emails, setEmails] = useState("")
  const [sending, setSending] = useState(false)
  const [sendResult, setSendResult] = useState<Record<string, unknown> | null>(null)
  const [sendingAll, setSendingAll] = useState(false)
  const [sendAllResult, setSendAllResult] = useState<Record<string, unknown> | null>(null)

  const recipients = emails.split(",").map((e) => e.trim()).filter(Boolean)
  const invalid = recipients.filter((e) => !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(e))

  async function loadPreview() {
    setPreviewing(true)
    setPreviewError(null)
    try {
      setPreview(await getReportPreview())
    } catch (err) {
      setPreviewError(errorMessage(err))
    } finally {
      setPreviewing(false)
    }
  }

  async function handleSend() {
    setSending(true)
    setSendResult(null)
    try {
      const response = await sendReport(recipients)
      setSendResult(response.send_result)
      if (wasAccepted(response.send_result)) toast.success(`Report sent to ${recipients.length} recipient${recipients.length === 1 ? "" : "s"}.`)
      else toast.error("The email service did not accept the report. Details are on the page.")
    } catch (err) {
      toast.error(errorMessage(err))
    } finally {
      setSending(false)
    }
  }

  async function handleSendAll() {
    setSendingAll(true)
    setSendAllResult(null)
    try {
      const response = await sendReportToAllAdmins()
      setSendAllResult(response)
      toast.success("Report run finished. Results are on the page.")
    } catch (err) {
      toast.error(errorMessage(err))
    } finally {
      setSendingAll(false)
    }
  }

  return (
    <div className="rp-page">
      <PageHeader eyebrow="Tools" title="Monthly reports"
        description="Preview the report, then email it. The narrative is written by the language model from the month's figures." />

      <Card className="rp-card">
        <CardContent className="text-sm" style={{ color: "var(--rp-muted)" }}>
          <strong style={{ color: "var(--rp-ink)" }}>About delivery:</strong> email goes through Resend's free
          tier, which delivers only to the one address verified on the account. Other recipients are accepted
          here but won't reach an inbox until a sending domain is verified. The preview below is real either way.
        </CardContent>
      </Card>

      <Card className="rp-card">
        <CardHeader>
          <CardTitle className="text-lg">Preview this month's report</CardTitle>
          <CardDescription>Builds the narrative and the email without sending anything. Uses two language-model calls.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <Button onClick={loadPreview} disabled={previewing}>
            {previewing ? "Generating…" : preview ? "Regenerate preview" : "Generate preview"}
          </Button>
          <InlineError>{previewError}</InlineError>
          {previewing && <div className="space-y-2" role="status" aria-label="Generating preview"><Skeleton className="h-4 w-full" /><Skeleton className="h-4 w-5/6" /><Skeleton className="h-64 w-full" /></div>}
          {preview && !previewing && (
            <div className="space-y-4">
              <section>
                <h2 className="rp-eyebrow mb-1.5">Narrative</h2>
                <p className="text-sm leading-relaxed">{preview.narrative}</p>
              </section>
              <section>
                <h2 className="rp-eyebrow mb-1.5">Why it happened</h2>
                <p className="text-sm leading-relaxed">{preview.causal_narrative}</p>
              </section>
              <section>
                <h2 className="rp-eyebrow mb-1.5">Rendered email</h2>
                {/* sandbox: the email HTML is shown but cannot run scripts or reach this page. */}
                <iframe title="Report email preview" srcDoc={preview.html} sandbox=""
                  className="w-full rounded-lg border bg-white" style={{ height: 520 }} />
              </section>
            </div>
          )}
        </CardContent>
      </Card>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card className="rp-card">
          <CardHeader>
            <CardTitle className="text-lg">Send to specific addresses</CardTitle>
            <CardDescription>Separate several addresses with commas.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="space-y-2">
              <Label htmlFor="emails">Recipients</Label>
              <Input id="emails" value={emails} placeholder="someone@example.com" disabled={sending}
                aria-invalid={invalid.length > 0} onChange={(e) => setEmails(e.target.value)} />
              {invalid.length > 0 && <InlineError>Not a valid address: {invalid.join(", ")}</InlineError>}
            </div>
            <Button onClick={handleSend} disabled={sending || recipients.length === 0 || invalid.length > 0}>
              {sending ? "Sending…" : "Send report"}
            </Button>
            {sendResult && <SendResult result={sendResult} />}
          </CardContent>
        </Card>

        <Card className="rp-card">
          <CardHeader>
            <CardTitle className="text-lg">Send to all admins</CardTitle>
            <CardDescription>Recipients are read from the employees table (role admin) when you press send.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <Button onClick={handleSendAll} disabled={sendingAll}>
              {sendingAll ? "Sending…" : "Send to all admins"}
            </Button>
            {sendAllResult && <SendResult result={sendAllResult} />}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
