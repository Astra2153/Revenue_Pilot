import { useEffect, useMemo, useRef, useState, type FormEvent } from "react"
import { askQuery, sendChatMessage, type NLQueryResponse } from "@/lib/api"
import { useAuth } from "@/lib/auth"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import DataTable, { type Column } from "@/components/rp/DataTable"
import PageHeader from "@/components/rp/PageHeader"
import { Skeleton } from "@/components/rp/Skeleton"
import { EmptyState, InlineError } from "@/components/rp/States"
import { errorMessage } from "@/components/rp/toast"

const ALL_MODULES = "all"
const MODULES = [
  { value: "sales", label: "Sales" },
  { value: "marketing", label: "Marketing" },
  { value: "finance", label: "Finance" },
  { value: "customer", label: "Customers" },
]

/* "View as" is an ADMIN-ONLY preview. The server ignores it for everyone else
   and uses the division from their login. */
const DIVISIONS = [
  { value: "admin", label: "Admin (all tables)" },
  { value: "sales", label: "Sales" },
  { value: "marketing", label: "Marketing" },
  { value: "finance", label: "Finance" },
  { value: "customer", label: "Customers" },
]

const SAMPLE_QUESTIONS: Record<string, string[]> = {
  sales: ["What is the total revenue for each region?", "Who are the top 5 customers by total revenue?"],
  marketing: ["What is the total marketing spend for each channel?", "Which channel generated the most leads?"],
  finance: ["Which month had the highest operating profit?", "What is the total revenue for each calendar year?"],
  customer: ["How many customers are there in each segment?", "How many customers have never made a purchase?"],
  admin: ["How many employees are there in each role?", "What is the total revenue for each region?"],
}

interface ChatMessage {
  role: "user" | "assistant"
  content: string
}

function AskPanel() {
  const { me } = useAuth()
  // Only offer the modules this role includes; the server enforces the same rule.
  const modules = MODULES.filter((m) => me?.areas.includes(m.value))
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [input, setInput] = useState("")
  const [module, setModule] = useState(ALL_MODULES)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const endRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "nearest" })
  }, [messages, sending])

  async function handleSend(e: FormEvent) {
    e.preventDefault()
    const question = input.trim()
    if (!question || sending) return
    setMessages((prev) => [...prev, { role: "user", content: question }])
    setInput("")
    setSending(true)
    setError(null)
    try {
      const result = await sendChatMessage(question, module === ALL_MODULES ? null : module)
      setMessages((prev) => [...prev, { role: "assistant", content: result.response }])
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setSending(false)
    }
  }

  return (
    <Card className="rp-card">
      <CardHeader>
        <div className="flex items-start justify-between gap-3 flex-wrap">
          <div className="min-w-0">
            <CardTitle className="text-lg">Ask about the numbers</CardTitle>
            <CardDescription className="mt-1">
              Answers come from a short summary of figures already computed for your role. It can explain
              those figures; it cannot look anything else up.
            </CardDescription>
          </div>
          <Select value={module} onValueChange={setModule}>
            <SelectTrigger className="w-44" aria-label="Limit to one area"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL_MODULES}>All my areas</SelectItem>
              {modules.map((m) => <SelectItem key={m.value} value={m.value}>{m.label}</SelectItem>)}
            </SelectContent>
          </Select>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        {/* role="log": screen readers announce new messages as they arrive. */}
        <div className="rp-well p-4 space-y-3 min-h-64 max-h-[50vh] overflow-y-auto" role="log" aria-label="Conversation" aria-live="polite">
          {messages.length === 0 && !sending && (
            <EmptyState title="No messages yet">Try "How did revenue change last month?"</EmptyState>
          )}
          {messages.map((msg, i) => (
            <div key={i} className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}>
              <div
                className="max-w-[85%] rounded-xl px-4 py-2 text-sm whitespace-pre-wrap break-words"
                style={msg.role === "user"
                  ? { background: "var(--rp-signal)", color: "#FFFFFF" }
                  : { background: "var(--rp-surface)", color: "var(--rp-ink)", boxShadow: "var(--rp-shadow-1)" }}
              >
                <span className="rp-sr-only">{msg.role === "user" ? "You: " : "Assistant: "}</span>
                {msg.content}
              </div>
            </div>
          ))}
          {sending && <Skeleton className="h-9 w-40" />}
          <div ref={endRef} />
        </div>
        <InlineError>{error}</InlineError>
        <form onSubmit={handleSend} className="flex gap-2">
          <Input value={input} onChange={(e) => setInput(e.target.value)} disabled={sending}
            placeholder="Ask a question" aria-label="Your question" maxLength={500} />
          <Button type="submit" disabled={sending || !input.trim()}>{sending ? "Sending\u2026" : "Send"}</Button>
        </form>
      </CardContent>
    </Card>
  )
}

function QueryPanel() {
  const { me } = useAuth()
  const [division, setDivision] = useState("admin")
  const [question, setQuestion] = useState("")
  const [result, setResult] = useState<NLQueryResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const activeDivision = me?.is_admin ? division : me?.division ?? "admin"
  const samples = SAMPLE_QUESTIONS[activeDivision] ?? []

  async function run(text: string) {
    const trimmed = text.trim()
    if (!trimmed || loading) return
    setQuestion(trimmed)
    setLoading(true)
    setError(null)
    setResult(null)
    try {
      setResult(await askQuery(trimmed, me?.is_admin ? division : undefined))
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  // Columns come from whatever the query returned, so they are built per result.
  const columns: Column<Record<string, unknown>>[] = useMemo(() => {
    const first = result?.rows?.[0]
    if (!first) return []
    return Object.keys(first).map((key) => ({
      key,
      header: key,
      align: typeof first[key] === "number" ? ("right" as const) : undefined,
      value: (row: Record<string, unknown>) => {
        const cell = row[key]
        return typeof cell === "number" || typeof cell === "string" ? cell : cell === null || cell === undefined ? null : JSON.stringify(cell)
      },
      // Numbers get thousands separators; everything else is shown as returned.
      render: (row: Record<string, unknown>) => {
        const cell = row[key]
        if (typeof cell === "number") return cell.toLocaleString(undefined, { maximumFractionDigits: 2 })
        return cell === null || cell === undefined ? "\u2014" : typeof cell === "string" ? cell : JSON.stringify(cell)
      },
    }))
  }, [result])

  const STATUS: Record<string, { chip: string; label: string }> = {
    ok: { chip: "rp-chip--up", label: "Ran" },
    refused: { chip: "rp-chip--warn", label: "Refused" },
    error: { chip: "rp-chip--down", label: "Error" },
  }

  return (
    <Card className="rp-card">
      <CardHeader>
        <div className="flex items-start justify-between gap-3 flex-wrap">
          <div className="min-w-0">
            <CardTitle className="text-lg">Query the data</CardTitle>
            <CardDescription className="mt-1">
              A language model writes SQL for your question. Before it runs, plain code checks that it is a
              single read-only query on your own tables. You always see the SQL that ran.
            </CardDescription>
          </div>
          {me?.is_admin ? (
            <Select value={division} onValueChange={setDivision}>
              <SelectTrigger className="w-52" aria-label="View as division"><SelectValue /></SelectTrigger>
              <SelectContent>
                {DIVISIONS.map((d) => <SelectItem key={d.value} value={d.value}>View as: {d.label}</SelectItem>)}
              </SelectContent>
            </Select>
          ) : (
            <span className="rp-chip rp-chip--neutral">Your tables: {me?.division ?? "none"}</span>
          )}
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); run(question) }}>
          <Input value={question} onChange={(e) => setQuestion(e.target.value)} disabled={loading}
            placeholder="e.g. What is the total revenue for each region?" aria-label="Your question" maxLength={500} />
          <Button type="submit" disabled={loading || !question.trim()}>{loading ? "Running\u2026" : "Run"}</Button>
        </form>

        {samples.length > 0 && (
          <div className="flex gap-2 flex-wrap items-center">
            <span className="text-xs" style={{ color: "var(--rp-muted)" }}>Try:</span>
            {samples.map((s) => (
              <Button key={s} type="button" variant="outline" size="sm" disabled={loading} onClick={() => run(s)}
                className="h-auto py-1 whitespace-normal text-left">
                {s}
              </Button>
            ))}
          </div>
        )}

        <InlineError>{error}</InlineError>
        {loading && <div className="space-y-2" role="status" aria-label="Running query"><Skeleton className="h-16 w-full" /><Skeleton className="h-32 w-full" /></div>}

        {result && (
          <div className="space-y-4" aria-live="polite">
            <div className="flex items-center gap-2 flex-wrap">
              <span className={`rp-chip ${STATUS[result.status].chip}`}>{STATUS[result.status].label}</span>
              {result.row_count !== undefined && (
                <span className="text-sm" style={{ color: "var(--rp-muted)" }}>
                  {result.row_count} row{result.row_count === 1 ? "" : "s"}
                  {result.truncated ? " (capped at the row limit)" : ""}
                </span>
              )}
            </div>

            {result.status === "refused" && (
              <p className="text-sm rounded-xl p-3" style={{ background: "var(--rp-warn-bg)", color: "var(--rp-warn-text)" }}>
                {result.reason}
              </p>
            )}
            {result.status === "error" && (
              <p className="text-sm rounded-xl p-3" style={{ background: "var(--rp-signal-dim)", color: "var(--rp-on-signal-dim)" }}>
                {result.error}
              </p>
            )}

            {result.generated_sql && (
              <div>
                <p className="rp-eyebrow mb-1.5">{result.status === "refused" ? "SQL the model wrote (not run)" : "SQL that ran"}</p>
                <pre className="rp-code whitespace-pre-wrap break-words">{result.generated_sql}</pre>
              </div>
            )}

            {result.answer && <p className="text-sm leading-relaxed">{result.answer}</p>}

            {result.status === "ok" && (
              <DataTable rows={result.rows ?? []} columns={columns} rowKey={(row) => JSON.stringify(row)}
                caption="Query result" csvName="query-result" pageSize={15}
                emptyTitle="The query returned no rows" />
            )}
          </div>
        )}
      </CardContent>
    </Card>
  )
}

export default function Chatbot() {
  return (
    <div className="rp-page">
      <PageHeader eyebrow="Tools" title="Ask" description="Two ways to question the data in plain English." />
      <Tabs defaultValue="query">
        <TabsList>
          <TabsTrigger value="query">Query the data</TabsTrigger>
          <TabsTrigger value="ask">Ask about the numbers</TabsTrigger>
        </TabsList>
        <TabsContent value="query"><QueryPanel /></TabsContent>
        <TabsContent value="ask"><AskPanel /></TabsContent>
      </Tabs>
    </div>
  )
}
