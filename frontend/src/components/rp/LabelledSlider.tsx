import type { ReactNode } from "react"
import { Slider } from "@/components/ui/slider"

interface LabelledSliderProps {
  label: string
  display: string
  value: number
  min: number
  max: number
  step: number
  onChange: (value: number) => void
  note?: ReactNode          // e.g. a "Measured" / "Your assumption" chip
}

/** A slider that shows its current value and names itself to screen readers. */
export default function LabelledSlider({ label, display, value, min, max, step, onChange, note }: LabelledSliderProps) {
  return (
    <div className="space-y-2">
      <div className="flex justify-between items-center gap-3 text-sm flex-wrap">
        <span className="font-medium flex items-center gap-2 flex-wrap">{label}{note}</span>
        <span className="rp-num" style={{ color: "var(--rp-muted)" }}>{display}</span>
      </div>
      <Slider aria-label={label} value={[value]} min={min} max={max} step={step} onValueChange={(v) => onChange(v[0])} />
    </div>
  )
}
