# RevenuePilot

**A full-stack sales, marketing, finance, and HR-analytics platform for a fictional B2B automation company — with an AI layer that's built to admit what it doesn't know.**

🔗 **Live app:** https://revenue-pilot-6kax.vercel.app
🔗 **API docs:** https://revenue-pilot-s19u.onrender.com/docs

> The backend is on a free tier and sleeps after inactivity — the first request can take ~30-60 seconds to wake it up. That's normal, not a bug.

---

## What this actually is

Most portfolio dashboards stop at "here's a chart." This one is built around the question "how do you know that number is right?"

1. **A natural-language-to-SQL engine with a measured security layer.** An LLM writes SQL, but plain Python decides whether it runs: one read-only statement, only the tables the caller's division may read, only functions on an allowlist, a row cap, then a read-only database function. Measured offline on a local PostgreSQL 16 built from this schema: **90 of 90 hand-written attack queries refused** (95% CI 95.9 to 100%) and **37 of 37 legitimate queries accepted**. The validator this replaced refused 63 of 90, and 20 of the ones it let through returned rows. The full write-up, including what the database stops on its own, is in [`docs/NLQ_EVAL.md`](docs/NLQ_EVAL.md). A live-model evaluation (47 questions, 36 attack prompts) is written and cached but **has not been run yet**; its results will be added there.

2. **Real sign-in and roles, enforced on the server.** Supabase Auth issues the token, the API verifies it on every request and looks the person's role and department up in the `employees` table. One allowlist decides both which pages a division sees and which tables its questions may read. A table-driven test checks every route against every role.

3. **Analytics that show their own error.** The revenue bridge splits a revenue change into volume, mix and price with exact arithmetic, and a test proves the pieces sum to the total with no tolerance. The forecast page re-runs the model from past months and reports how wrong it was, next to a naive baseline, and says "not proven" when the sample is too small to tell.

4. **An employee performance score built to catch its own bias.** Rankings are weighted by how hard each account segment is to close, computed from the data, with a fairness audit that reports when it lacks the data to judge.

## Features

| Page | What it does |
|---|---|
| **Dashboard** | Headline KPIs, revenue trend, channel returns and rule-based insights, filtered to what your role may see |
| **Finance** | Revenue and cost breakdown, margins, cash flow, monthly ledger |
| **Revenue bridge** | Why revenue changed between two periods: volume, mix and price by region and product category, as a waterfall. Optional AI explanation that is discarded if it contains a number the code did not compute |
| **Forecast trust** | Rolling-origin backtest of the forecast against a naive baseline, error per horizon, a band built from past errors with measured coverage, and what-if sliders labelled as scenarios |
| **Customers** | RFM segmentation (K-Means), churn-risk scoring (Random Forest) |
| **Marketing** | Spend, leads, conversions, CAC and ROI by channel |
| **Simulator** | What-if on the forecast horizon and on retention, with the assumptions labelled |
| **CRM** | Deal leaderboard: raw next to difficulty-adjusted performance, plus the fairness audit |
| **Admin** | Employee management and the sign-in log (admins only) |
| **API keys / Developer API** | Create and revoke keys for the public `/v1` API; usage per key |
| **Chatbot** | Conversational Q&A on precomputed summaries, and the NL-to-SQL engine |
| **Audit Log** | Every insert, update and delete on employees, CRM data and API keys, with who did it |
| **Reports** | Preview and send an AI-written monthly report |

## Public API

`/v1` is a versioned API for other programs, separate from user logins. Keys are shown once and stored only as a SHA-256 hash; each key has scopes (`read:kpi`, `read:forecast`, `query`), one division, and its own per-minute rate limit. Interactive docs with examples are at `/docs`.

```
GET  /v1/key            describe the key you are using
GET  /v1/kpi/summary    headline KPIs for the latest month
GET  /v1/forecast       revenue forecast
POST /v1/query          ask a question in plain English
```

## Architecture

```
React + TypeScript + Vite + Tailwind + shadcn/ui   (Vercel)
              |  REST, with the user's Supabase token
FastAPI (Python)                                    (Render, 512 MB)
              |
Supabase (Postgres + Auth)
              |
Google Gemini API  (chat, NL-to-SQL, narratives)
Resend             (email delivery)
```

**Why this split:** FastAPI needs a persistent server process, which Vercel's serverless model doesn't suit, so the backend lives on Render and Vercel serves the frontend.

## Tech stack

**Backend:** Python, FastAPI, Supabase (Postgres, Auth), pandas, scikit-learn, Google Gemini API, Resend
**Frontend:** React, TypeScript, Vite, Tailwind CSS v4, shadcn/ui, Recharts, React Router, cmdk

## Machine learning, specifically

- **Revenue forecasting**: `RandomForestRegressor` on lagged and seasonal features. See "Measured" below for how well it does.
- **Customer segmentation**: K-Means on Recency/Frequency/Monetary values
- **Churn scoring**: `RandomForestClassifier`, with feature importances shown in the UI
- **Employee performance normalization**: difficulty weights from each segment's win rate, shrunk toward the overall mean to resist small samples, capped, and expressed per deal

## Measured

Every figure here came from a run in this repository. Nothing is estimated.

| What | Result | How |
|---|---|---|
| Attack SQL refused by the validator | 90 / 90 | `python scripts/eval_nlquery.py --offline`, local PostgreSQL 16 |
| Legitimate SQL accepted | 37 / 37 | same run |
| Table row counts unchanged after all attacks were sent straight to the database | yes | same run |
| Automated tests | 1,040 passed with a local PostgreSQL; 1,014 passed and 26 skipped without one | `python -m pytest` |
| Revenue bridge: effects sum to the change | exact, on 200 random cases and on the generated dataset to the cent | `tests/test_bridge.py` |
| Accessibility (axe-core, WCAG 2 A and AA) | 0 violations on 15 pages, light and dark, at 1280px and 390px | Chromium, against the offline demo server |
| JavaScript for the first screen | 555.8 kB (165.9 kB gzip), down from 874.1 kB (257.0 kB gzip) | `npm run build` |

**Forecast backtest**, on the synthetic dataset generated on 17 Nov 2026 (24 months, 12 forecast origins). The Forecast trust page recomputes this on whatever data is loaded, so the live figures will differ.

| Months ahead | Forecasts | Model error (MAPE) | Naive error | Model closer in | Sign test p |
|---|---|---|---|---|---|
| 1 | 12 | 12.9% | 13.4% | 7 of 12 | 0.77 |
| 2 | 11 | 12.1% | 17.2% | 6 of 11 | 1.00 |
| 3 | 10 | 9.0% | 17.7% | 7 of 10 | 0.34 |
| 4 | 9 | 7.0% | 13.2% | 6 of 9 | 0.51 |
| 5 | 8 | 11.1% | 12.0% | 3 of 8 | 0.73 |
| 6 | 7 | 11.9% | 17.5% | 4 of 7 | 1.00 |

Honest reading: the model's average error is lower than the baseline's at every horizon, but with 7 to 12 forecasts each, no horizon reaches p < 0.05. **The result is inconclusive**, not a win. The 80% band contained the actual value in 48 of 57 leave-one-out checks (84%).

## Known limitations

- **All data is synthetic.** There is no real company behind this, so every analytic result describes the generator, not a market.
- **The forecast is not shown to beat a naive baseline** (see above). Two years of monthly data is too little to tell.
- **The live NL-to-SQL evaluation has not been run.** The offline numbers measure the validator and the database, not how often the model writes correct SQL.
- **Security was tested on a local PostgreSQL, not on the hosted Supabase project.** The SQL migrations in `sql/` must be applied there for the measured protections to hold.
- **The API rate limiter is in memory**, which is correct for one server process and would need a shared store for more.
- **Revenue bridge conventions.** Price, volume and mix can be split in more than one standard way; this uses base-period average price for volume. The split changes with how finely the data is sliced.
- **Not tested:** a real screen reader, real phones, Safari or Firefox.
- **Email delivery is capped by Resend's free tier**, which only delivers to the account's verified address.

## Running it locally

Needs Python 3.11+, Node 18+, and your own Supabase project and API keys (Gemini, Resend). Step-by-step instructions for Windows PowerShell, including the SQL to run and every environment variable, are in [`MANUAL_STEPS.md`](MANUAL_STEPS.md).

```bash
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest
uvicorn api.api:app --port 8000

# second terminal
cd frontend
npm install
npm run dev
```

To look around without any accounts, `python scripts/offline_demo.py` runs the real API on generated data with a stand-in login (it needs a local PostgreSQL only for the NL query page).

## Author

Ashmit Sanjay Katale
