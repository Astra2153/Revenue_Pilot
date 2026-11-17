/* CSV export for tables. */

type Cell = string | number | null | undefined

/** One CSV cell, quoted only when it has to be. */
function escapeCell(value: Cell): string {
  if (value === null || value === undefined) return ""
  let text = String(value)
  /* Spreadsheet apps run a TEXT cell that starts with = + - or @ as a formula.
     Data here can come from users (a customer or employee name), so such text
     gets a leading apostrophe, which makes the app treat it as plain text.
     Real numbers are left alone so negative figures still sum. */
  if (typeof value === "string" && /^[=+\-@]/.test(text)) text = `'${text}`
  return /[",\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
}

export function toCsv(headers: string[], rows: Cell[][]): string {
  return [headers, ...rows].map((row) => row.map(escapeCell).join(",")).join("\r\n")
}

/** Hand a CSV to the browser as a file download. */
export function downloadCsv(filename: string, headers: string[], rows: Cell[][]): void {
  // The BOM (﻿) makes Excel read the file as UTF-8, so names with accents survive.
  const blob = new Blob(["﻿" + toCsv(headers, rows)], { type: "text/csv;charset=utf-8" })
  const url = URL.createObjectURL(blob)
  const link = document.createElement("a")
  link.href = url
  link.download = filename.endsWith(".csv") ? filename : `${filename}.csv`
  link.click()
  URL.revokeObjectURL(url)
}
