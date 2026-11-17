import { Button } from "@/components/ui/button"

interface ChoiceProps<T extends string | number> {
  label: string
  value: T
  options: { value: T; label: string }[]
  onChange: (value: T) => void
}

/** A small "pick one" row of buttons. aria-pressed tells screen readers which is chosen. */
export default function Choice<T extends string | number>({ label, value, options, onChange }: ChoiceProps<T>) {
  return (
    <div role="group" aria-label={label} className="flex items-center gap-1.5 flex-wrap">
      <span className="text-xs mr-1" style={{ color: "var(--rp-muted)" }}>{label}</span>
      {options.map((o) => (
        <Button key={String(o.value)} size="sm" variant={o.value === value ? "default" : "outline"}
          aria-pressed={o.value === value} onClick={() => onChange(o.value)}>
          {o.label}
        </Button>
      ))}
    </div>
  )
}
