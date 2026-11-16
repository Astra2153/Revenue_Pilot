# MANUAL STEPS

Things only you can do. Windows, PowerShell, VS Code. Never paste a secret into a chat or commit it.

## A. Supabase (browser)

| Step | Where | Exact action | Expected result |
|------|-------|--------------|-----------------|
| A1 | Supabase > Authentication > Sign In / Providers | Turn OFF "Allow new users to sign up" | Only you can create logins |
| A2 | Supabase > Authentication > Users > Add user | Create a user for each employee who should sign in. Use the SAME email as their row in the `employees` table. Tick "Auto Confirm User". | Users listed |
| A3 | Supabase > SQL Editor | Paste and run all of `sql/2026_11_upgrade.sql` | "Success. No rows returned" |
| A4 | Supabase > SQL Editor | `select full_name, email, role, auth_user_id from employees;` | Every person from A2 has a non-null `auth_user_id` |
| A5 | Supabase > Project Settings > API (or JWT Keys) | Optional: copy the "JWT secret" (legacy HS256 secret) if your project shows one | Used in B1. Skip if you cannot find it. |

Re-run the `update employees ...` statement from the SQL file whenever you add a login later.

## B. Environment variables

| Step | Where | Variable | Value |
|------|-------|----------|-------|
| B1 | Render > your service > Environment | `SUPABASE_JWT_SECRET` | Optional. The JWT secret from A5. Without it the API validates each token with Supabase instead (slightly slower, works for every project). |
| B2 | Render > Environment | `CORS_ORIGINS` | Optional. Your Vercel URL and `http://localhost:5173`, comma-separated |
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
