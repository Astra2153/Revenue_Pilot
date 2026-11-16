# HANDOFF

Working branch: `feature/fable-upgrade`. Updated after every feature. Read this first.

## Status

| # | Feature | Status | Main files | What you must do by hand | Next steps |
|---|---------|--------|------------|--------------------------|------------|
| 1 | Real auth and roles | done | `api/auth.py`, `api/api.py`, `api/db.py`, `tests/test_auth.py`, `frontend/src/lib/{auth.tsx,supabase.ts,access.ts,api.ts}`, `frontend/src/pages/Login.tsx` | MANUAL_STEPS sections A, B, C | none |
| 2 | NL-to-SQL evaluation | not started | | | |
| 3 | Public `/v1` API with keys | not started | | | |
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
9. **The sign-in log records successful sign-ins only.** Failed passwords are rejected by Supabase and never reach the API.

## Risks and findings

- **Direct database reads (fixed by SQL you must run).** The original RLS policies `authenticated_read_*` let any signed-in user read whole tables straight from Supabase's REST endpoint, bypassing the API. Harmless while nobody could sign in; a real hole once logins exist. `sql/2026_11_upgrade.sql` drops them.
- **`nl_query_execute` grant.** The original SQL revoked execute from `anon` and `authenticated` but not from `PUBLIC`, which both inherit from. The migration revokes from `PUBLIC` too. I could not check your live database, so treat this as unverified until you run the SQL.
- **A role change made directly in the Supabase table editor can take up to 60 seconds to apply** (identity cache). Changes made through the Admin page apply immediately.
- I could not run anything against your real Supabase, Gemini, Render or Vercel. Everything was tested offline with fakes. The first real sign-in is the test that matters: follow MANUAL_STEPS section C.

## Test and build status

See the bottom of this file after each feature.

- Feature 1: `python -m pytest` 326 passed. `npm run build` passes.
