import { createClient } from "@supabase/supabase-js"

const url = import.meta.env.VITE_SUPABASE_URL as string | undefined
const anonKey = import.meta.env.VITE_SUPABASE_ANON_KEY as string | undefined

/** False when the two env vars are missing; the app then shows a setup message. */
export const supabaseConfigured = Boolean(url && anonKey)

/* The anon key is public by design: it only lets the browser talk to Supabase
   Auth to sign in. Every data request goes to our own API, which checks the
   signed-in user's token and role on the server. Placeholders keep the import
   from crashing when the env vars are missing. */
export const supabase = createClient(url ?? "https://missing.supabase.co", anonKey ?? "missing")
