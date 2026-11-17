import { useEffect, useState } from "react"

interface ApiState<T> {
  data: T | null
  error: Error | null
  loading: boolean
}

/**
 * Load data for a page and track the three states every page must show:
 * loading, error, loaded. `reload()` runs the request again (the Retry button).
 * `enabled: false` skips the request, for data the user's role does not include.
 */
export function useApi<T>(fetcher: () => Promise<T>, deps: unknown[] = [], enabled = true) {
  const [state, setState] = useState<ApiState<T>>({ data: null, error: null, loading: enabled })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    if (!enabled) {
      setState({ data: null, error: null, loading: false })
      return
    }
    // If the component unmounts or the inputs change first, ignore this response.
    let cancelled = false
    setState((s) => ({ ...s, loading: true, error: null }))
    fetcher()
      .then((data) => !cancelled && setState({ data, error: null, loading: false }))
      .catch((error) => !cancelled && setState((s) => ({ data: s.data, error, loading: false })))
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, attempt, enabled])

  return { ...state, reload: () => setAttempt((n) => n + 1) }
}
