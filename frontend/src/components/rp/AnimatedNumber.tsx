import { useEffect, useRef, useState } from "react"

interface AnimatedNumberProps {
  value: number
  format: (value: number) => string
  durationMs?: number
}

/**
 * Counts up to `value` when it first appears or changes.
 *
 * No animation library: requestAnimationFrame calls us once per screen
 * refresh; each call works out how far through the duration we are and draws
 * the number for that moment. The easing (fast, then settling) is one line.
 *
 * People who ask their device for reduced motion get the final number at once.
 * Screen readers always get the final number (hidden text), never the count.
 */
export default function AnimatedNumber({ value, format, durationMs = 600 }: AnimatedNumberProps) {
  const [shown, setShown] = useState(value)
  const from = useRef(value)
  const first = useRef(true)

  useEffect(() => {
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches
    const start = first.current ? 0 : from.current   // first paint counts up from zero
    first.current = false
    if (reduceMotion || start === value) {
      from.current = value
      setShown(value)
      return
    }

    let frame = 0
    const startedAt = performance.now()
    const step = (now: number) => {
      const progress = Math.min(1, (now - startedAt) / durationMs)
      const eased = 1 - Math.pow(1 - progress, 3)        // ease-out cubic
      setShown(start + (value - start) * eased)
      if (progress < 1) frame = requestAnimationFrame(step)
      else from.current = value
    }
    frame = requestAnimationFrame(step)
    return () => cancelAnimationFrame(frame)             // stop if the value changes mid-count
  }, [value, durationMs])

  return (
    <span>
      <span aria-hidden="true">{format(shown)}</span>
      <span className="rp-sr-only">{format(value)}</span>
    </span>
  )
}
