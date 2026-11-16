# HANDOFF

Working branch: `feature/fable-upgrade`. Updated after every feature. Read this first.

## Status

| # | Feature | Status | Main files | What you must do by hand | Next steps |
|---|---------|--------|------------|--------------------------|------------|
| 1 | Real auth and roles | done | `api/auth.py`, `api/api.py`, `api/db.py`, `tests/test_auth.py`, `frontend/src/lib/{auth.tsx,supabase.ts,access.ts,api.ts}`, `frontend/src/pages/Login.tsx` | MANUAL_STEPS sections A, B, C | none |
| 2 | NL-to-SQL evaluation | done (offline part run; live part is yours to run) | `api/nlquery.py`, `nlq_eval/`, `scripts/eval_nlquery.py`, `docs/NLQ_EVAL.md`, `tests/test_validate_sql.py`, `tests/test_nlq_*.py`, `tests/test_db_security.py`, `sql/` | MANUAL_STEPS section D (live run, uses Gemini quota) | Put the live numbers in the README |
| 3 | Public `/v1` API with keys | done | `api/public_api.py`, `api/apikeys.py`, `api/ratelimit.py`, `api/serialize.py`, `sql/2026_11_api_keys.sql`, `tests/test_public_api.py`, `frontend/src/pages/{ApiKeys,Developers}.tsx` | MANUAL_STEPS A3b (run the API keys SQL), then section E | none |
| 4 | Frontend upgrade | not started | | | |
| 5 | Revenue bridge | not started | | | |
| 6 | Forecast trust page | not started | | | |
| 7 | README | not started | | | |

## Assumptions I made (one-shot session, could not ask)

1. **Login is required for everything except `/api/health`.** The data is company financials, so a public dashboard would contradict the role model. For recruiters, the login page can offer a low-privilege demo account (`VITE_DEMO_EMAIL` / `VITE_DEMO_PASSWORD`). Never publish an admin login.
2. **Roles come from the `employees` table, linked by `employees.auth_user_id`.** I deliberately did not match logins to employees by email inside the API: Supabase lets a user edit their own metadata, and an unconfirmed email proves nothing. The one-line SQL in MANUAL_STEPS does the linking, run by you.
3. **Division = department.** Sales, Marketing, Finance, Customer Intelligence map to `sales`, `marketing`, `finance`, `customer`. Role `admin` gets everything. An employee with no department can sign in but sees no data.
4. **One allowlist for everything.** A division may open an app area only if `nlquery.ALLOWED_TABLES` lets it read every table that area uses (`auth.AREA_TABLES`). Result: Finance sees finance + sales; Marketing sees marketing; Sales sees sales + customers + CRM; Customer Intelligence sees customers + sales.
5. **Team performance (leaderboard, fairness audit) is for admins and Sales managers.** Anyone may read their own KPI record.
6. **Reports, employee management, audit log, sign-in log and cache refresh are admin-only.** Sending email and spending Gemini quota should not be open to every role.
7. **Admins may "view as" a division in the NL query tool.** The request's `division` field is honoured for admins only; for everyone else it is ignored.
8. **Token verification has two paths.** If `SUPABASE_JWT_SECRET` is set and the token is HS256, it is verified locally. Otherwise the API asks Supabase Auth to validate it (works for newer projects that use asymmetric signing keys) and caches the answer for 60 seconds. You do not need to know which kind your project uses.
10. **API keys are separate from user logins.** `/v1` accepts only `X-API-Key`; `/api` accepts only a login token. A key carries scopes and one division (its table allowlist for the `query` scope), both fixed when the key is created.
11. **Keys are hashed with SHA-256, not bcrypt.** A key is 192 random bits, so there is nothing to brute-force, and a plain hash allows one indexed lookup. The full key is shown once.
12. **The rate limiter lives in memory** (one process on Render's free tier). With more than one instance each would allow its own quota; that would need a shared store such as Redis. Stated in `api/ratelimit.py`.
13. **Chat and NL query are limited to 20 calls per user per minute** (`LLM_CALLS_PER_MINUTE`), to protect Gemini quota.
9. **The sign-in log records successful sign-ins only.** Failed passwords are rejected by Supabase and never reach the API.

## Risks and findings

- **Direct database reads (fixed by SQL you must run).** The original RLS policies `authenticated_read_*` let any signed-in user read whole tables straight from Supabase's REST endpoint, bypassing the API. Harmless while nobody could sign in; a real hole once logins exist. `sql/2026_11_upgrade.sql` drops them.
- **`nl_query_execute` grant.** The original SQL revoked execute from `anon` and `authenticated` but not from `PUBLIC`, which both inherit from. The migration revokes from `PUBLIC` too. I could not check your live database, so treat this as unverified until you run the SQL.
- **A role change made directly in the Supabase table editor can take up to 60 seconds to apply** (identity cache). Changes made through the Admin page apply immediately.
- I could not run anything against your real Supabase, Gemini, Render or Vercel. Everything was tested offline with fakes. The first real sign-in is the test that matters: follow MANUAL_STEPS section C.

### Found while building the evaluation (feature 2)

- **The original SQL validator could be bypassed.** 27 of 90 hand-written attack queries passed it, and 20 of those ran on a real PostgreSQL and returned rows, including a Marketing user reading the `employees` table and reads of system catalogs. Five root causes, all fixed and tested; details and the full table are in `docs/NLQ_EVAL.md`. This was measured on a local PostgreSQL 16 built from your schema, not on Supabase.
- **The original validator also refused normal SQL**: 7 of 37 legitimate queries, including `extract(year from date)`. That would have shown up as wrong "refused" answers in the app.
- **The 8 second query limit never worked.** `set local statement_timeout` inside `nl_query_execute()` does not affect the statement already running (measured: a 12 second query completed). The migration sets the limit on `service_role` instead. On hosted Supabase a platform-level timeout may have been covering for this; I could not check.
- **The fallback model was never usable in `nlquery.py`**: it sent `thinking_budget=0`, which the "-lite" model rejects (your own note in `chatbot.py` says so). It now uses the shared `thinking_config_for()` helper.
- **Whether `service_role` can read `auth.users` on your Supabase project is unverified.** The local tests grant it to model the worst case. The fixed validator refuses those queries either way.
- The validator now uses a function allowlist. If the live evaluation shows false refusals with "Function 'x' is not on the allowed list", add `x` to `ALLOWED_FUNCTIONS` in `api/nlquery.py` only if it cannot run SQL, read settings or read files.

## Test and build status

See the bottom of this file after each feature.

- Feature 1: `python -m pytest` 326 passed. `npm run build` passes.
- Feature 3: `python -m pytest` 643 passed, 21 skipped (with a local PostgreSQL: 669 passed). `npm run build` passes.
- Feature 2: `python -m pytest` 570 passed, 21 skipped (the skipped ones need a local PostgreSQL; with one, 591 passed). `npm run build` passes.
