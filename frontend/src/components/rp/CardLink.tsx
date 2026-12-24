import type { MouseEvent, ReactNode } from "react"
import { Link, useNavigate } from "react-router-dom"
import { ArrowUpRight } from "lucide-react"
import { APP_ROUTES } from "@/lib/access"
import { useAuth } from "@/lib/auth"

/** The real link inside a clickable card: what keyboards and screen readers use. */
export function CardLink({ to, children }: { to?: string; children: ReactNode }) {
  if (!to) return <>{children}</>
  return (
    <Link to={to} className="rp-cardlink">
      {children}
      {/* The word joiner keeps the arrow on the same line as the last word. */}
      <span className="whitespace-nowrap" aria-hidden="true">{"\u2060"}<ArrowUpRight size={14} /></span>
    </Link>
  )
}

/**
 * Makes a whole card lead to `to`: a page ("/finance"), a section of a page
 * ("/finance#margins") or a section of this page ("#margins").
 * Returns no link when the signed-in role can't open that page.
 */
export function useCardLink(to?: string) {
  const { me } = useAuth()
  const navigate = useNavigate()
  const route = APP_ROUTES.find((r) => r.path === to?.split("#")[0])
  const allowed = to && (to.startsWith("#") || (me && route?.canAccess(me)))
  if (!allowed) return { to: undefined, cardProps: {} }

  const onClick = (e: MouseEvent) => {
    const target = e.target as HTMLElement
    if (target.closest("a, button, input")) return
    if (window.getSelection()?.toString()) return // selecting text is not a click
    // On a touch screen, tapping the drawing shows its figures, as hovering does with a mouse.
    if ((e.nativeEvent as PointerEvent).pointerType === "touch" && target.closest(".rp-chart")) return
    navigate(to)
  }
  return { to, cardProps: { onClick, "data-clickable": "" } }
}
