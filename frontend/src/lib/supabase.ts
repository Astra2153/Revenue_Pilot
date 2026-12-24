import { AuthClient } from "@supabase/supabase-js"

const url = import.meta.env.VITE_SUPABASE_URL as string | undefined
const anonKey = import.meta.env.VITE_SUPABASE_ANON_KEY as string | undefined

/** False when the two env vars are missing; the app then shows a setup message. */
export const supabaseConfigured = Boolean(url && anonKey)

/* The anon key is public by design: it only lets the browser talk to Supabase
   Auth to sign in. Every data request goes to our own API, which checks the
   signed-in user's token and role on the server. Placeholders keep the import
   from crashing when the env vars are missing.

   Only the sign-in part of supabase-js is used, so only that part is created:
   the database, storage and realtime clients then stay out of the download.
   The storage key is the one createClient() uses, so existing logins carry on. */
const base = (url ?? "https://missing.supabase.co").replace(/\/$/, "")
const key = anonKey ?? "missing"

export const supabase = {
  auth: new AuthClient({
    url: `${base}/auth/v1`,
    headers: { apikey: key, Authorization: `Bearer ${key}` },
    storageKey: `sb-${new URL(base).hostname.split(".")[0]}-auth-token`,
  }),
}
