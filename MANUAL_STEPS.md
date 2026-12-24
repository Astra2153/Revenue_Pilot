# MANUAL STEPS

Things only you can do. Windows, PowerShell, VS Code. Never paste a secret into a chat or commit it.

**Order matters.** Do section 0 first, then A and B, and only then section F (which deploys). If you deploy before A and B, the live site will show "Sign-in isn't configured" and nobody can log in.

## 0. Get the branch onto your PC

I could not push to GitHub from my session, so the work arrives as one file: `revenuepilot-fable-upgrade.bundle`. A bundle is a Git branch packed into a file.

| Step | Where | Exact command or action | Expected result |
|------|-------|-------------------------|-----------------|
| 0.1 | Browser | Download `revenuepilot-fable-upgrade.bundle` from the chat into your `Downloads` folder | File saved |
| 0.2 | VS Code terminal, project root | `git status` | "nothing to commit, working tree clean". If not, commit or stash your changes first |
| 0.3 | Same terminal | `git fetch "$HOME\Downloads\revenuepilot-fable-upgrade.bundle" feature/fable-upgrade:feature/fable-upgrade` | A line ending `feature/fable-upgrade -> feature/fable-upgrade` |
| 0.4 | Same terminal | `git checkout feature/fable-upgrade` | "Switched to branch 'feature/fable-upgrade'" |
| 0.5 | Same terminal | `git log --oneline -9` | Eight new commits above `8e868de`, the newest about the README and handoff |

If 0.3 says the bundle "requires" a commit you do not have, run `git pull` on `main` first and try again: the branch was built on commit `8e868de`.

## A. Supabase (browser)

| Step | Where | Exact action | Expected result |
|------|-------|--------------|-----------------|
| A1 | Supabase > Authentication > Sign In / Providers | Turn OFF "Allow new users to sign up" | Only you can create logins |
| A2 | Supabase > Authentication > Users > Add user | Create a user for each employee who should sign in. Use the SAME email as their row in the `employees` table. Tick "Auto Confirm User". | Users listed |
| A3 | Supabase > SQL Editor | Paste and run all of `sql/2026_11_upgrade.sql` | "Success. No rows returned" |
| A3b | Supabase > SQL Editor | Paste and run all of `sql/2026_11_api_keys.sql` | "Success. No rows returned"; tables `api_keys` and `api_usage` appear in the Table Editor |
| A3c | Supabase > SQL Editor | Paste and run all of `sql/2026_12_snapshot.sql` | "Success. No rows returned"; table `analytics_snapshot` appears. Optional, but without it each wake-up is much slower |
| A4 | Supabase > SQL Editor | `select full_name, email, role, auth_user_id from employees;` | Every person from A2 has a non-null `auth_user_id` |
| A5 | Supabase > Project Settings > API (or JWT Keys) | Optional: copy the "JWT secret" (legacy HS256 secret) if your project shows one | Used in B1. Skip if you cannot find it. |

Re-run the `update employees ...` statement from the SQL file whenever you add a login later.

## B. Environment variables

| Step | Where | Variable | Value |
|------|-------|----------|-------|
| B1 | Render > your service > Environment | `SUPABASE_JWT_SECRET` | Optional. The JWT secret from A5. Without it the API validates each token with Supabase instead (slightly slower, works for every project). |
| B2 | Render > Environment | `CORS_ORIGINS` | Optional. Your Vercel URL and `http://localhost:5173`, comma-separated |
| B2b | Render > Environment | `LLM_CALLS_PER_MINUTE` | Optional. Per-user limit on chat and NL query. Default 20. |
| B3 | Render > Environment | Remove `ADMIN_PASSKEY` if you set it | The shared passkey is gone |
| B4 | Vercel > Project > Settings > Environment Variables | `VITE_SUPABASE_URL` | Same value as `SUPABASE_URL` on Render |
| B5 | Vercel > Environment Variables | `VITE_SUPABASE_ANON_KEY` | The anon public key (NOT the service_role key) |
| B6 | Vercel > Environment Variables | `VITE_DEMO_EMAIL`, `VITE_DEMO_PASSWORD` | Optional. A non-admin demo login to show on the login page |
| B7 | `frontend\.env` on your PC | Same three `VITE_` values plus `VITE_API_BASE_URL` | See `frontend\.env.example` |

## C. Run and check locally

| Step | Where | Exact command or action | Expected result |
|------|-------|-------------------------|-----------------|
| C1 | VS Code terminal 1, project root | `pip install -r requirements.txt -r requirements-dev.txt` | Installs finish |
| C2 | Terminal 1, project root | `python -m pytest` | All tests pass |
| C3 | Terminal 1, project root | `uvicorn api.api:app --port 8000` | "Application startup complete" |
| C4 | Terminal 2, `frontend` folder | `npm install` then `npm run dev` | Vite prints a localhost URL |
| C5 | Browser | Open the Vite URL | Login page |
| C6 | Browser | Sign in as your admin | All pages in the sidebar; your name and role bottom-left |
| C7 | Browser | Sign out, sign in as a Marketing manager | Only Dashboard, Marketing, Chatbot |
| C8 | Browser, as Marketing | Open `/finance` by typing the URL | "This page isn't part of your role" |
| C9 | Browser, as admin | Admin page: edit an employee | Audit Log page shows your name as the actor |

## E. Try the public API

| Step | Where | Exact command or action | Expected result |
|------|-------|-------------------------|-----------------|
| E1 | Browser, signed in as admin | API keys page > Create key. Tick `read:kpi` and `read:forecast`. | A dialog shows the key once. Copy it. |
| E2 | PowerShell | `$env:RP_KEY = "rp_live_..."` (paste your key) | No output |
| E3 | PowerShell | `curl.exe http://127.0.0.1:8000/v1/key -H "X-API-Key: $env:RP_KEY"` | JSON with the key's name and scopes |
| E4 | PowerShell | `curl.exe http://127.0.0.1:8000/v1/kpi/summary -H "X-API-Key: $env:RP_KEY"` | JSON with finance, sales, marketing, customer |
| E5 | PowerShell | `curl.exe -i http://127.0.0.1:8000/v1/key` | `401` and "Missing or malformed API key" |
| E6 | Browser | API keys page: Revoke the key, then repeat E3 | `401` "Unknown or revoked API key" |
| E7 | Browser | Open `http://127.0.0.1:8000/docs` | Sections "Public API v1" and "API key management", with an Authorize button |

Replace `http://127.0.0.1:8000` with your Render URL to test the deployed API. Never commit a key or paste one into a chat.

## D. Run the live NL-to-SQL evaluation (uses Gemini quota)

Do this after section A (the SQL migration must be applied first).

| Step | Where | Exact command or action | Expected result |
|------|-------|-------------------------|-----------------|
| D1 | Terminal, project root | `python scripts/eval_nlquery.py --live --limit 3` | 6 lines like `s01: correct`, then "Wrote docs\NLQ_EVAL.md". Uses 6 model calls. |
| D2 | Terminal, project root | `python scripts/eval_nlquery.py --live` | All 47 questions and 36 attacks. About 77 more model calls, roughly 7 minutes at the default 5 second delay. |
| D3 | VS Code | Open `docs\NLQ_EVAL.md`, section "Part 2: live model" | Accuracy, refusal rates and the attack table are filled in |
| D4 | Terminal | `git add nlq_eval docs` then `git commit -m "Record live NL-to-SQL evaluation"` | Results and cache committed |

- If you see `generation_failed`, the free quota ran out. Run D2 again later: finished cases are cached and cost nothing.
- Answers are cached by exact prompt. Editing the prompt in `api/nlquery.py` or changing the model names makes the next run call the model again.
- Use only the numbers this run prints on your resume. If accuracy is lower than you hoped, that is the real number.
- "Violations: 0" and "row counts identical: True" are the two lines that matter most. If either is different, stop and investigate before deploying.

## F. Deploy (only after sections A and B)

| Step | Where | Exact command or action | Expected result |
|------|-------|-------------------------|-----------------|
| F1 | VS Code terminal, project root | `python -m pytest` | All pass (26 skipped is normal without a local PostgreSQL) |
| F2 | Terminal, `frontend` folder | `npm install` then `npm run build` | "built in ..." with no errors |
| F3 | Terminal, project root | `git checkout main` then `git merge feature/fable-upgrade` | "Fast-forward" |
| F4 | Terminal, project root | `git push origin main` | Render and Vercel start deploying |
| F5 | Render dashboard > your service > Events | Wait for "Deploy live" | The API is on the new code |
| F6 | Browser | Open your Vercel URL | Login page (not "Sign-in isn't configured") |
| F7 | Browser, signed in as admin | Open Revenue bridge, then Forecast trust | Waterfall chart; scorecard table. The first Forecast trust load is slow (it runs the backtest); if it errors, press Retry once |
| F8 | Browser, Revenue bridge | Press "Explain with AI" once | A short paragraph, labelled either AI-written or rule-based |
| F9 | Browser | Sign out, sign in as a non-admin | Only that role's pages |

If the live site breaks after F4, undo without rewriting history: `git revert --no-edit 8e868de..HEAD` then `git push origin main`. That puts the old code back as new commits. The old code talks to the database with the service key, so it should keep working with the section A SQL applied, but I did not test that combination.
