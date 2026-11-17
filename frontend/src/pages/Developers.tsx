import { useState } from "react"
import { API_BASE_URL } from "@/lib/api"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import PageHeader from "@/components/rp/PageHeader"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"

/* One entry per public endpoint. The curl samples are built from the API's
   real base URL, so they can be pasted into a terminal as they are. */
const ENDPOINTS = [
  {
    method: "GET",
    path: "/v1/key",
    scope: "any key",
    summary: "Check that a key works and see its scopes.",
    curl: (base: string) => `curl ${base}/v1/key \\\n  -H "X-API-Key: $RP_KEY"`,
  },
  {
    method: "GET",
    path: "/v1/kpi/summary",
    scope: "read:kpi",
    summary: "Headline KPIs for the latest month: finance, sales, marketing, customers.",
    curl: (base: string) => `curl ${base}/v1/kpi/summary \\\n  -H "X-API-Key: $RP_KEY"`,
  },
  {
    method: "GET",
    path: "/v1/forecast?periods=6",
    scope: "read:forecast",
    summary: "Monthly revenue forecast (1 to 24 months) with the model's hold-out error.",
    curl: (base: string) => `curl "${base}/v1/forecast?periods=6" \\\n  -H "X-API-Key: $RP_KEY"`,
  },
  {
    method: "POST",
    path: "/v1/query",
    scope: "query",
    summary: "Ask a question in plain English. Returns the SQL that ran and its rows.",
    curl: (base: string) =>
      `curl -X POST ${base}/v1/query \\\n  -H "X-API-Key: $RP_KEY" \\\n  -H "Content-Type: application/json" \\\n  -d '{"question": "What is the total revenue for each region?"}'`,
  },
]

const ERRORS = [
  { status: "401", meaning: "No key, or the key is unknown or revoked.", fix: "Send a valid key in the X-API-Key header." },
  { status: "403", meaning: "The key doesn't have the scope this endpoint needs.", fix: "Ask an admin for a key with that scope." },
  { status: "422", meaning: "The request is malformed, for example periods=99.", fix: "Check the parameters against the reference." },
  { status: "429", meaning: "The key has used this minute's allowance.", fix: "Wait the number of seconds in the Retry-After header." },
]

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false)
  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      /* clipboard blocked: the sample is still selectable */
    }
  }
  return (
    <button type="button" onClick={copy} className="rp-copy" aria-label="Copy sample">
      {copied ? "Copied" : "Copy"}
    </button>
  )
}

export default function Developers() {
  const base = API_BASE_URL.replace(/\/$/, "")

  return (
    <div className="rp-page">
      <PageHeader eyebrow="Tools" title="Developer API"
        description="A small versioned API for reading RevenuePilot from other programs. It uses API keys, not your login. An admin creates keys on the API keys page." />

      <Card className="rp-card">
        <CardHeader>
          <CardTitle className="text-lg">Authentication</CardTitle>
          <CardDescription>
            Send the key in the <span className="rp-mono">X-API-Key</span> header on every request. Keep it
            in an environment variable, not in code.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="relative">
            <pre className="rp-code">{`# PowerShell\n$env:RP_KEY = "rp_live_your_key_here"\n\n# macOS / Linux\nexport RP_KEY="rp_live_your_key_here"`}</pre>
          </div>
          <p className="text-sm" style={{ color: "var(--rp-muted)" }}>
            Base URL: <span className="rp-mono">{base}</span>. On Windows PowerShell, use{" "}
            <span className="rp-mono">curl.exe</span> and <span className="rp-mono">$env:RP_KEY</span> in the
            samples below.
          </p>
        </CardContent>
      </Card>

      {ENDPOINTS.map((ep) => {
        const sample = ep.curl(base)
        return (
          <Card className="rp-card" key={ep.path}>
            <CardHeader>
              <CardTitle className="text-base flex items-center gap-2 flex-wrap">
                <span className={`rp-chip ${ep.method === "GET" ? "rp-chip--up" : "rp-chip--neutral"}`}>{ep.method}</span>
                <span className="rp-mono">{ep.path}</span>
              </CardTitle>
              <CardDescription>
                {ep.summary} Scope: <span className="rp-mono">{ep.scope}</span>.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="relative">
                <CopyButton text={sample} />
                {/* tabIndex: a block that can scroll sideways must be reachable by keyboard. */}
                <pre className="rp-code pr-16" tabIndex={0} aria-label={`curl sample for ${ep.path}`}>{sample}</pre>
              </div>
            </CardContent>
          </Card>
        )
      })}

      <Card className="rp-card">
        <CardHeader>
          <CardTitle className="text-lg">Limits and errors</CardTitle>
          <CardDescription>
            Each key has its own requests-per-minute limit. Every response carries{" "}
            <span className="rp-mono">X-RateLimit-Limit</span> and{" "}
            <span className="rp-mono">X-RateLimit-Remaining</span>. Errors are JSON:{" "}
            <span className="rp-mono">{'{"detail": "..."}'}</span>.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Status</TableHead>
                  <TableHead>What it means</TableHead>
                  <TableHead>What to do</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {ERRORS.map((e) => (
                  <TableRow key={e.status}>
                    <TableCell className="rp-mono">{e.status}</TableCell>
                    <TableCell>{e.meaning}</TableCell>
                    <TableCell>{e.fix}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <p className="text-sm mt-4">
            Full request and response schemas, with examples you can run:{" "}
            <a className="underline underline-offset-4" href={`${base}/docs`} target="_blank" rel="noopener noreferrer">
              interactive API reference
            </a>
            .
          </p>
        </CardContent>
      </Card>
    </div>
  )
}
