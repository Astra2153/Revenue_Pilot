# HANDOFF

Working branch: `feature/fable-upgrade`. Updated after every feature. Read this first.

## Status

| # | Feature | Status | Main files | What you must do by hand | Next steps |
|---|---------|--------|------------|--------------------------|------------|
| 1 | Real auth and roles | done | `api/auth.py`, `api/api.py`, `api/db.py`, `tests/test_auth.py`, `frontend/src/lib/{auth.tsx,supabase.ts,access.ts,api.ts}`, `frontend/src/pages/Login.tsx` | MANUAL_STEPS sections A, B, C | none |
| 2 | NL-to-SQL evaluation | done (offline part run; live part is yours to run) | `api/nlquery.py`, `nlq_eval/`, `scripts/eval_nlquery.py`, `docs/NLQ_EVAL.md`, `tests/test_validate_sql.py`, `tests/test_nlq_*.py`, `tests/test_db_security.py`, `sql/` | MANUAL_STEPS section D (live run, uses Gemini quota) | Put the live numbers in the README |
| 3 | Public `/v1` API with keys | done | `api/public_api.py`, `api/apikeys.py`, `api/ratelimit.py`, `api/serialize.py`, `sql/2026_11_api_keys.sql`, `tests/test_public_api.py`, `frontend/src/pages/{ApiKeys,Developers}.tsx` | MANUAL_STEPS A3b (run the API keys SQL), then section E | none |
| 4 | Frontend upgrade | done | `frontend/src/index.css`, `frontend/src/components/rp/*`, `frontend/src/components/Layout.tsx`, `frontend/src/lib/{theme.tsx,useApi.ts,csv.ts,format.ts}`, every file in `frontend/src/pages/` | Look at each page yourself in light, dark and on a phone | Optional: add a unit-test runner for `lib/csv.ts` (needs a new dependency) |
| 5 | Revenue bridge | done | `api/bridge.py`, `api/api.py` (`/api/sales/bridge`, `/api/sales/bridge/narrative`), `tests/test_bridge.py`, `frontend/src/pages/RevenueBridge.tsx`, `frontend/src/components/rp/Choice.tsx` | Nothing to set up. Press "Explain with AI" once on the deployed site to see the live Gemini narrative (I never called it) | none |
| 6 | Forecast trust page | done | `api/forecast_trust.py`, `api/api.py` (`/api/forecast/trust`), `tests/test_forecast_trust.py`, `frontend/src/pages/ForecastTrust.tsx`, `frontend/src/components/rp/LabelledSlider.tsx` | Nothing to set up. The first load after a deploy or data refresh runs the backtest (about 4 s on my machine; expect longer on Render's shared CPU), then it is cached | none |
| 7 | README | done | `README.md` | After you run the live evaluation (MANUAL_STEPS D), add its numbers to the README's "Measured" table. After deploying, re-check the forecast table against the live Forecast trust page | none |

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
14. **Revenue bridge method.** Volume is valued at the earlier period's overall average price, mix at each segment's price minus that average, price at the later period's units. That is one standard convention; others (for example valuing price at the earlier units) give different splits of the same total. The split also depends on how finely you slice: "Region and category" shows more mix than "Region". Both facts are stated on the page or in `api/bridge.py`.
15. **The bridge compares complete months only.** The month holding the newest sale is treated as unfinished unless that sale is dated on the month's last day. A window that reaches before the first full month of data is allowed but flagged on the page.
16. **The AI narrative is checked by code.** The model receives only the computed figures; if its text contains any number that was not in them, the text is discarded and the rule-based sentence is shown. This check catches invented numbers, not wrong wording.
17. **Backtest design.** Rolling origin, at least 12 months of training, horizons 1 to 6, using the existing `RevenueForecaster` unchanged (same seed, so results repeat). Baseline: "every future month equals the last month seen".
18. **The interval is built from backtest errors**, not from the random forest. For each horizon it is the miss that 80% of past forecasts stayed within (rank `ceil((n+1) x 0.8)`). Coverage is measured leave-one-out. The existing forecaster had no interval at all, so this is new.
19. **Verdict rules.** Fewer than 8 forecasts: no verdict. Errors within 5% of each other: "about the same". Otherwise "lower/higher error", shown as "not proven" unless a two-sided sign test gives p < 0.05. These thresholds are my choices.
20. **What-if inputs.** The only relationships used are the three cost lines as a share of revenue, measured over the last 12 months. Revenue starts at the model forecast. I did NOT model "marketing spend drives revenue": the data cannot establish that, so there is no slider pretending it does. Any moved slider is labelled "Your assumption".
9. **The sign-in log records successful sign-ins only.** Failed passwords are rejected by Supabase and never reach the API.

## Design system (feature 4)

All of it lives in `frontend/src/index.css` as CSS variables, each with a light and a dark value. Components use the variable, never a raw colour, so dark mode is "swap the values".

| Part | Rule |
|---|---|
| Spacing | 4px base: 4, 8, 12, 16, 24, 32, 48 |
| Type | 11 eyebrow, 12, 14 body, 16, 18 card title, 24, 30 page title, 48 hero. Space Grotesk for headings and figures, IBM Plex Sans for text, IBM Plex Mono for code and labels |
| Colour roles | canvas, surface, sunken, ink, muted, signal (fills), signal-text (red as text), up / neutral / warn chips, feature card, six chart series |
| Dark mode | Class `dark` on `<html>`, set before first paint by a small script in `index.html`. Follows the device by default; the toggle saves a choice in localStorage |
| Radii | 8 controls, 12 inner blocks, 16 cards, pill for chips |
| Elevation | Two levels: cards, and menus/dialogs. In dark mode a hairline ring replaces the shadow |
| Motion | 120ms hover, 200ms enter, 600ms number count-up. Under `prefers-reduced-motion` all of it is off and counters show the final value at once |
| Focus | One 2px ring for keyboard focus everywhere (`:focus-visible`), never removed |
| Touch | 44px minimum for buttons, inputs, selects and nav links on touch devices |

Liquid glass: one rule set in `index.css` (`--rp-glass*`), mixed from the tokens above. It turns solid when the system asks for reduced transparency or the browser has no blur. Phones and tablets blur only the floating layers (top bar, drawer, dialogs), to keep scrolling light.

Clickable cards: pass `to="/finance#margins"` (page, section, or `#section` on the same page) to `StatCard` or `ChartBox`; other cards use `CardLink`. A card is not a link if the signed-in role can't open the page. `Layout.tsx` scrolls to the section.

Shared components (`frontend/src/components/rp/`): `PageHeader`, `StatCard`, `AnimatedNumber`, `Skeleton`, `ChartBox`, `DataTable` (sort, filter, paging, CSV export, expandable rows), `EmptyState` / `ErrorState`, `toast`, `CommandPalette` (Ctrl+K), `Logo`.

### Contrast, computed with the WCAG formula from the token values

| Pair | Light | Dark |
|---|---|---|
| Body text on page | 16.1:1 | 16.4:1 |
| Body text on card | 18.5:1 | 15.0:1 |
| Secondary text on page | 5.6:1 | 7.7:1 |
| Secondary text on card | 6.4:1 | 7.1:1 |
| Secondary text in a well | 5.7:1 | 6.4:1 |
| Secondary text on sidebar | 5.2:1 | 7.4:1 |
| Red text on card | 6.9:1 | 7.0:1 |
| Red text on page | 6.0:1 | 7.6:1 |
| White on primary button | 5.0:1 | 5.0:1 |
| Chip: positive | 6.2:1 | 8.2:1 |
| Chip: negative | 5.9:1 | 7.7:1 |
| Chip: neutral | 5.4:1 | 8.1:1 |
| Chip: warning | 5.2:1 | 8.2:1 |
| Text on feature card | 18.5:1 | 12.7:1 |
| Muted text on feature card | 7.6:1 | 6.0:1 |
| Destructive button text | 5.5:1 | 5.7:1 |
| Input border (needs 3:1) | 3.4:1 | 3.9:1 |

Lowest text pair: 5.0:1 (the requirement was 4.5:1).

### What I measured in a real browser (Chromium, against the offline demo server)

- **axe-core, WCAG 2 A and AA rules, all 12 pages plus login:** 0 violations in light mode at 1366px, 0 in dark mode at 1366px, 0 at 390px wide. The first run found 27 (count-up numbers using a prohibited `aria-label`, unnamed sliders, a scroll box unreachable by keyboard, `aria-expanded` on a table row); all were fixed and re-run.
- **No horizontal page scroll at 390px** on any of the 12 pages. Wide tables scroll inside their card.
- Keyboard: Ctrl+K opens the palette and Enter navigates; sorting sets `aria-sort`; CSV export downloads the filtered rows; dialogs, toasts, theme persistence and role-restricted navigation all checked by script.
- Not checked: a real screen reader, real phones, Safari or Firefox, and the Google Fonts (blocked in my sandbox, so my screenshots used fallback fonts).

### Bundle size (from `npm run build`)

| | Before | After |
|---|---|---|
| JavaScript needed to show the first screen | 874.1 kB (257.0 kB gzip), one file | 555.8 kB (165.9 kB gzip), across 6 files |
| CSS | 60.8 kB (11.4 kB gzip) | 64.9 kB (12.3 kB gzip) |
| Font files shipped | 3 (unused Geist) | 0 |

Pages are now separate files loaded on first visit, so the charting library is downloaded only when a page with a chart opens. Total JavaScript across all 36 files is 1,170.2 kB (361.9 kB gzip), which is UP (two new libraries and the new pages); what a visitor downloads first went down.

## Speed

Render's free plan gives 0.15 CPU and stops the server after 15 idle minutes, so start-up work is what people wait for.

- **Heavy libraries load on first use** (`api/lazy.py`). Do not add a top-level `import pandas`, `sklearn`, `supabase` or `google.genai` to anything under `api/` that `api.py` imports; `tests/test_startup.py` fails if you do.
- **The bundle is lazy** (`Bundle` and `PARTS` in `api/api.py`). Each table or model is worked out once, when first needed. A background thread warms everything after start-up.
- **Results are saved** in `analytics_snapshot` (`sql/2026_12_snapshot.sql`) under a fingerprint of all four tables plus the deployed commit. Different data or code means a different fingerprint, so an old result is never served. Without the table everything still works, but each wake-up retrains the models.
- **The browser** keeps answers in memory for 5 minutes per user (`lib/api.ts`), wakes the server from the login page and explains the wait (`lib/server.ts`, `rp/Loading.tsx`).
- **`requirements.txt` is the API only.** The old Streamlit app needs `requirements-streamlit.txt`.
- `frontend/vercel.json` sends every path to `index.html`; without it, reloading any page but the first gave a 404.

Measured on a bench: the real API limited to 0.15 CPU, with a stand-in database holding the live row counts. Seconds from start, before to after: port open 9.9-11.1 to 2.1-2.5; headline revenue data 25.4-27.1 to 4.5-5.0; whole dashboard 27.1-29.2 to 4.8-5.2 with saved results (about 31 without). These are not Render timings: there, the six starts logged from 18 to 24 December took 43 to 50 s to open the port with the old code.

## Risks and findings

- **Direct database reads (fixed by SQL you must run).** The original RLS policies `authenticated_read_*` let any signed-in user read whole tables straight from Supabase's REST endpoint, bypassing the API. Harmless while nobody could sign in; a real hole once logins exist. `sql/2026_11_upgrade.sql` drops them.
- **`nl_query_execute` grant.** The original SQL revoked execute from `anon` and `authenticated` but not from `PUBLIC`, which both inherit from. The migration revokes from `PUBLIC` too. I could not check your live database, so treat this as unverified until you run the SQL.
- **The newest month of sales is usually incomplete.** Found while building the revenue bridge: comparing it with full months showed a 16.5% "fall" that was only the calendar. The bridge now compares complete months only. The same trap exists for anything else that reads the latest month of `sales_transactions` directly; the `finance_records` table already excludes the current month.
- **The first month of data is partial too** (it starts on the 28th). It is the oldest training point for the forecaster and inflates any 12-month comparison; the bridge page flags that case.
- **The forecast is not shown to beat the naive baseline.** Lower average error at every horizon, but no horizon reaches p < 0.05 with 7 to 12 forecasts. Do not claim on a resume that the model "outperforms" a baseline; say it was backtested and report the numbers.
- **The backtest refits the model 12 times.** It now runs in the background after start-up and its result is saved (see "Speed"), so a page visit only waits for it on the first run after a data change or a deploy.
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
- Feature 6: `python -m pytest` 1014 passed, 26 skipped (with a local PostgreSQL: 1040 passed). `npm run build` passes. axe-core: 0 violations on 15 pages at 1280px light and dark and at 390px light and dark.
- Feature 5: `python -m pytest` 993 passed, 26 skipped (the skipped ones need a local PostgreSQL). `npm run build` passes. The exact-sum proof is `test_effects_sum_exactly_to_the_change` (200 random cases, exact fractions, no tolerance).
- Feature 3: `python -m pytest` 643 passed, 26 skipped (with a local PostgreSQL: 669 passed). `npm run build` passes.
- Feature 2: `python -m pytest` 570 passed, 26 skipped (the skipped ones need a local PostgreSQL; with one, 591 passed). `npm run build` passes.
