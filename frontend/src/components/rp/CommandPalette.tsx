import { useEffect } from "react"
import { useNavigate } from "react-router-dom"
import { Command } from "cmdk"
import { BookOpen, LogOut, Moon, RefreshCw, Sun } from "lucide-react"
import { API_BASE_URL, refreshData } from "@/lib/api"
import { APP_ROUTES } from "@/lib/access"
import { useAuth } from "@/lib/auth"
import { useTheme } from "@/lib/theme"
import { errorMessage, useToast } from "@/components/rp/toast"

interface CommandPaletteProps {
  open: boolean
  onOpenChange: (open: boolean) => void
}

/**
 * Ctrl+K (Cmd+K on a Mac): jump to any page or run an action by typing.
 * cmdk supplies the filtering, the arrow-key handling and the dialog; this
 * file only decides WHAT is listed -- and lists only pages this role may open.
 */
export default function CommandPalette({ open, onOpenChange }: CommandPaletteProps) {
  const navigate = useNavigate()
  const { me, signOut } = useAuth()
  const { isDark, toggle } = useTheme()
  const toast = useToast()

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault()          // the browser uses Ctrl+K for its own search box
        onOpenChange(!open)
      }
    }
    window.addEventListener("keydown", onKeyDown)
    return () => window.removeEventListener("keydown", onKeyDown)
  }, [open, onOpenChange])

  /** Close first, then act, so focus returns to the page before anything changes. */
  function run(action: () => void) {
    onOpenChange(false)
    action()
  }

  async function refresh() {
    try {
      await refreshData()
      toast.success("Data reloaded and models refitted.")
    } catch (err) {
      toast.error(errorMessage(err))
    }
  }

  const pages = APP_ROUTES.filter((r) => me && r.canAccess(me))

  return (
    <Command.Dialog open={open} onOpenChange={onOpenChange} label="Command palette"
      overlayClassName="rp-cmdk-overlay" contentClassName="rp-cmdk">
      <Command.Input placeholder="Go to a page or run an action" />
      <Command.List>
        <Command.Empty>Nothing matches.</Command.Empty>
        <Command.Group heading="Pages">
          {pages.map(({ path, label, Icon }) => (
            <Command.Item key={path} value={`go ${label}`} onSelect={() => run(() => navigate(path))}>
              <Icon size={16} aria-hidden="true" /> {label}
            </Command.Item>
          ))}
        </Command.Group>
        <Command.Group heading="Actions">
          <Command.Item value="theme dark light mode" onSelect={() => run(toggle)}>
            {isDark ? <Sun size={16} aria-hidden="true" /> : <Moon size={16} aria-hidden="true" />}
            Switch to {isDark ? "light" : "dark"} mode
          </Command.Item>
          <Command.Item value="api reference docs swagger"
            onSelect={() => run(() => window.open(`${API_BASE_URL}/docs`, "_blank", "noopener"))}>
            <BookOpen size={16} aria-hidden="true" /> Open the API reference
          </Command.Item>
          {me?.is_admin && (
            <Command.Item value="refresh reload data models" onSelect={() => run(refresh)}>
              <RefreshCw size={16} aria-hidden="true" /> Reload data and refit models
            </Command.Item>
          )}
          <Command.Item value="sign out log out" onSelect={() => run(signOut)}>
            <LogOut size={16} aria-hidden="true" /> Sign out
          </Command.Item>
        </Command.Group>
      </Command.List>
    </Command.Dialog>
  )
}
