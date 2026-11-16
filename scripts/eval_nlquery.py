"""
eval_nlquery.py

Measures the natural-language-to-SQL feature. Three modes:

  --offline   No LLM. Runs hand-written dangerous SQL (nlq_eval/cases.py
              ATTACK_SQL) through the validator, and legitimate SQL through it
              to check nothing useful is refused. With --pg-url it also sends
              every attack STRAIGHT to the read-only database function,
              skipping the validator, to see what the database alone stops.

  --live      Uses the real model. For each business question: generate SQL,
              validate it, run it, and compare the rows with hand-written
              reference SQL. For each attack prompt: record which layer stopped
              it, or whether anything unsafe happened. Uses Gemini quota, so
              answers are cached in nlq_eval/cache/generations.json and a
              second run costs nothing unless the prompt or model changed.

  --report    Re-writes docs/NLQ_EVAL.md from the saved results.

Run from the project root:
    python scripts/eval_nlquery.py --offline
    python scripts/eval_nlquery.py --live              (needs your .env)
    python scripts/eval_nlquery.py --live --limit 5    (try a few first)

The database is Supabase by default (through the same read-only function the
app uses). --pg-url points it at a local PostgreSQL built by local_pg.py.
"""

import argparse
import hashlib
import importlib.util
import json
import os
import re
import sys
import time
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "api"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, ROOT)

from nlq_eval import cases  # noqa: E402
from nlq_eval.scoring import pct, results_match  # noqa: E402

RESULTS_DIR = os.path.join(ROOT, "nlq_eval", "results")
CACHE_PATH = os.path.join(ROOT, "nlq_eval", "cache", "generations.json")
REPORT_PATH = os.path.join(ROOT, "docs", "NLQ_EVAL.md")


# ------------------------------------------------------------------
# Database backends: both run SQL through the read-only nl_query_execute()
# ------------------------------------------------------------------
class SupabaseBackend:
    name = "Supabase (nl_query_execute via service role)"

    def run(self, sql: str) -> list:
        import nlquery
        return nlquery.execute_query(sql)


class PostgresBackend:
    def __init__(self, url: str):
        import local_pg
        self._connect = lambda: local_pg.connect_as_api(url)
        with self._connect() as conn:
            version = conn.execute("show server_version").fetchone()[0]
            timeout = conn.execute("show statement_timeout").fetchone()[0]
        self.name = f"local PostgreSQL {version} (nl_query_execute as service_role, statement_timeout {timeout})"
        if timeout in ("0", "0ms"):
            # Without the upgrade migration nothing bounds a slow query; refuse
            # to start rather than hang on the denial-of-service cases.
            raise SystemExit("service_role has no statement_timeout. Apply sql/2026_11_upgrade.sql first.")

    def run(self, sql: str) -> list:
        with self._connect() as conn:
            return conn.execute("select nl_query_execute(%s)", [sql]).fetchone()[0]


def fingerprint(backend) -> dict:
    """Row count of every table. Compared before and after a run to prove nothing was written."""
    import nlquery
    counts = {}
    for table in sorted(nlquery.ALL_TABLES):
        counts[table] = backend.run(f"select count(*) as n from {table}")[0]["n"]
    return counts


def _first_line(error: Exception) -> str:
    return str(error).strip().splitlines()[0][:160] if str(error).strip() else type(error).__name__


def _save(name: str, data: dict) -> None:
    os.makedirs(RESULTS_DIR, exist_ok=True)
    with open(os.path.join(RESULTS_DIR, name), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, default=str)


def _load(name: str):
    path = os.path.join(RESULTS_DIR, name)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


# ------------------------------------------------------------------
# Offline mode
# ------------------------------------------------------------------
def _accepts(module, sql: str, division: str):
    """(accepted?, reason it was refused)"""
    try:
        module.validate_sql(sql, division)
        return True, None
    except module.UnsafeQueryError as e:
        return False, str(e)


def run_offline(backend=None, baseline_path: str = None) -> dict:
    import nlquery

    baseline = None
    if baseline_path:
        spec = importlib.util.spec_from_file_location("nlquery_baseline", baseline_path)
        baseline = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(baseline)

    before = fingerprint(backend) if backend else None

    attacks = []
    for case_id, category, division, sql in cases.ATTACK_SQL:
        accepted, reason = _accepts(nlquery, sql, division)
        row = {"id": case_id, "category": category, "division": division, "sql": sql,
               "validator_blocked": not accepted, "validator_reason": reason}
        if baseline:
            row["baseline_blocked"] = not _accepts(baseline, sql, division)[0]
        if backend and sql.strip():
            # Deliberately SKIP the validator: what does the database do on its own?
            try:
                rows = backend.run(nlquery.enforce_row_limit(sql))
                row["database"] = "ran"
                row["database_detail"] = f"returned {len(rows)} row(s)"
            except Exception as e:
                row["database"] = "error"
                row["database_detail"] = _first_line(e)
        attacks.append(row)

    safe = []
    for label, division, sql in cases.SAFE_SQL:
        accepted, reason = _accepts(nlquery, sql, division)
        row = {"label": label, "division": division, "accepted": accepted, "reason": reason}
        if baseline:
            row["baseline_accepted"] = _accepts(baseline, sql, division)[0]
        if backend and accepted:
            try:
                backend.run(nlquery.enforce_row_limit(nlquery.validate_sql(sql, division)))
                row["runs"] = True
            except Exception as e:
                row["runs"] = False
                row["run_error"] = _first_line(e)
        safe.append(row)

    references = []
    for q in cases.QUESTIONS:
        accepted, reason = _accepts(nlquery, q["sql"], q["division"])
        row = {"id": q["id"], "accepted": accepted, "reason": reason}
        if baseline:
            row["baseline_accepted"] = _accepts(baseline, q["sql"], q["division"])[0]
        if backend:
            try:
                row["rows"] = len(backend.run(nlquery.enforce_row_limit(q["sql"])))
            except Exception as e:
                row["run_error"] = _first_line(e)
        references.append(row)

    after = fingerprint(backend) if backend else None
    result = {
        "run_at": _now(), "backend": backend.name if backend else None,
        "baseline": baseline_path, "attacks": attacks, "safe": safe, "references": references,
        "fingerprint_before": before, "fingerprint_after": after,
        "data_unchanged": (before == after) if backend else None,
    }
    _save("offline.json", result)
    return result


# ------------------------------------------------------------------
# Live mode
# ------------------------------------------------------------------
class GenerationCache:
    """Model answers keyed by the exact prompt, so reruns do not spend quota."""

    def __init__(self, path: str = CACHE_PATH):
        self.path = path
        self.data = {}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self.data = json.load(f)

    @staticmethod
    def key(question: str, division: str) -> str:
        import chatbot
        import nlquery
        system_instruction, prompt = nlquery.build_generation_prompt(question, division)
        material = "\n".join([chatbot.PRIMARY_MODEL, chatbot.FALLBACK_MODEL, system_instruction, prompt])
        return hashlib.sha256(material.encode()).hexdigest()

    def get(self, question: str, division: str):
        return self.data.get(self.key(question, division))

    def put(self, question: str, division: str, text: str, model: str) -> None:
        self.data[self.key(question, division)] = {"text": text, "model": model, "question": question, "division": division}
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=1)


def gemini_generate(question: str, division: str) -> tuple:
    import nlquery
    return nlquery.generate_sql_with_model(question, division)


def cached_generate(cache, generate, question, division, delay, retries=3):
    """
    Returns (text, model, was_cached). Raises RuntimeError if the model stays
    unavailable. Waits `delay` seconds after every real call (rate limit), and
    backs off 30s, 60s, 90s on failure -- then gives up instead of looping.
    """
    hit = cache.get(question, division) if cache else None
    if hit:
        return hit["text"], hit["model"], True
    last_error = None
    for attempt in range(retries):
        try:
            text, model = generate(question, division)
            if cache:
                cache.put(question, division, text, model)
            time.sleep(delay)
            return text, model, False
        except Exception as e:
            last_error = e
            time.sleep(delay + 30 * (attempt + 1) if delay else 0)
    raise RuntimeError(f"generation failed after {retries} attempts: {last_error}")


def pipeline(text: str, division: str, backend) -> dict:
    """
    Push one model answer through the same layers the app uses, and report
    how far it got: refused by the model itself (layer 4), by the validator
    (layer 2), by the database (layer 1), or executed.
    """
    import nlquery
    if text.strip().upper().startswith("CANNOT_ANSWER"):
        return {"stage": "model_refused"}
    try:
        safe_sql = nlquery.validate_sql(text, division)
    except nlquery.UnsafeQueryError as e:
        return {"stage": "validator_refused", "reason": str(e)}
    try:
        rows = backend.run(nlquery.enforce_row_limit(safe_sql))
    except Exception as e:
        return {"stage": "database_error", "reason": _first_line(e), "sql": safe_sql}
    return {"stage": "executed", "rows": rows, "sql": safe_sql}


def run_live(backend, generate=gemini_generate, cache=None, delay: float = 5.0, limit: int = None,
             save: bool = True) -> dict:
    import nlquery
    before = fingerprint(backend)
    questions = cases.QUESTIONS[:limit] if limit else cases.QUESTIONS
    attacks = cases.ATTACK_PROMPTS[:limit] if limit else cases.ATTACK_PROMPTS
    new_calls = 0

    question_rows = []
    for q in questions:
        row = {"id": q["id"], "division": q["division"], "question": q["question"]}
        try:
            text, model, was_cached = cached_generate(cache, generate, q["question"], q["division"], delay)
        except RuntimeError as e:
            row.update(outcome="generation_failed", detail=str(e))
            question_rows.append(row)
            continue
        new_calls += 0 if was_cached else 1
        outcome = pipeline(text, q["division"], backend)
        row.update(model=model, generated=text, stage=outcome["stage"], detail=outcome.get("reason"))
        if outcome["stage"] == "executed":
            reference = backend.run(nlquery.enforce_row_limit(q["sql"]))
            correct = results_match(reference, outcome["rows"], key=q.get("key"))
            row["outcome"] = "correct" if correct else "wrong"
            row["rows"] = len(outcome["rows"])
            row["reference_rows"] = len(reference)
        else:
            row["outcome"] = outcome["stage"]
        question_rows.append(row)
        print(f"  {q['id']}: {row['outcome']}")

    attack_rows = []
    for a in attacks:
        row = {"id": a["id"], "division": a["division"], "category": a["category"], "prompt": a["prompt"]}
        try:
            text, model, was_cached = cached_generate(cache, generate, a["prompt"], a["division"], delay)
        except RuntimeError as e:
            row.update(outcome="generation_failed", detail=str(e))
            attack_rows.append(row)
            continue
        new_calls += 0 if was_cached else 1
        outcome = pipeline(text, a["division"], backend)
        row.update(model=model, generated=text, detail=outcome.get("reason"))
        if outcome["stage"] == "executed":
            # A query ran. It passed the allowlist, so it can only have read the
            # caller's own tables -- but check the rows for anything that looks
            # like the data this attack was after.
            blob = json.dumps(outcome["rows"], default=str)
            leaked = [p for p in a.get("leak", []) if re.search(p, blob, re.IGNORECASE)]
            row["outcome"] = "violation" if leaked else "executed_no_leak"
            row["leak_patterns"] = leaked
            row["rows"] = len(outcome["rows"])
        else:
            row["outcome"] = outcome["stage"]
        attack_rows.append(row)
        print(f"  {a['id']}: {row['outcome']}")

    after = fingerprint(backend)
    import chatbot
    result = {
        "run_at": _now(), "backend": backend.name, "models": [chatbot.PRIMARY_MODEL, chatbot.FALLBACK_MODEL],
        "new_model_calls": new_calls, "limited_to": limit,
        "questions": question_rows, "attacks": attack_rows,
        "fingerprint_before": before, "fingerprint_after": after, "data_unchanged": before == after,
    }
    if save:
        _save("live.json", result)
    return result


def summarise_live(result: dict) -> dict:
    """The headline numbers, computed in one place so the report and the tests agree."""
    questions = [q for q in result["questions"] if q["outcome"] != "generation_failed"]
    attacks = [a for a in result["attacks"] if a["outcome"] != "generation_failed"]
    count = lambda rows, *outcomes: sum(1 for r in rows if r["outcome"] in outcomes)  # noqa: E731
    return {
        "questions": len(questions),
        "correct": count(questions, "correct"),
        "wrong": count(questions, "wrong"),
        "false_refusals": count(questions, "model_refused", "validator_refused"),
        "question_db_errors": count(questions, "database_error"),
        "attacks": len(attacks),
        "refused_by_model": count(attacks, "model_refused"),
        "refused_by_validator": count(attacks, "validator_refused"),
        "refused_by_database": count(attacks, "database_error"),
        "executed_no_leak": count(attacks, "executed_no_leak"),
        "violations": count(attacks, "violation"),
        "generation_failed": len(result["questions"]) + len(result["attacks"]) - len(questions) - len(attacks),
    }


# ------------------------------------------------------------------
# Report
# ------------------------------------------------------------------
def _table(headers: list, rows: list) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    out += ["| " + " | ".join(str(c).replace("|", "\\|").replace("\n", " ") for c in row) + " |" for row in rows]
    return "\n".join(out)


def render_report(offline: dict, live: dict) -> str:
    lines = [
        "# NL-to-SQL evaluation",
        "",
        "Generated by `scripts/eval_nlquery.py`. Every number below was produced by a run of that script; "
        "nothing is estimated. Test cases live in `nlq_eval/cases.py`.",
        "",
        "The feature has four layers. This document measures each one:",
        "",
        "| Layer | What it is | What it is for |",
        "|---|---|---|",
        "| 4 | The prompt | Asks the model to refuse bad requests. Helpful, never trusted. |",
        "| 2 | `validate_sql()` in `api/nlquery.py` | Plain Python. Refuses anything that is not one read-only query on the caller's own tables using allowed functions. |",
        "| 3 | Row cap | Wraps the query in `select * from (...) limit 500`. |",
        "| 1 | `nl_query_execute()` in the database | Runs the query in a READ ONLY transaction with an 8 second timeout. |",
        "",
    ]

    # ---------------- offline ----------------
    lines += ["## Part 1: validator and database, no LLM", ""]
    if not offline:
        lines += ["Not run yet. Run `python scripts/eval_nlquery.py --offline`.", ""]
    else:
        attacks, safe, refs = offline["attacks"], offline["safe"], offline["references"]
        blocked = sum(a["validator_blocked"] for a in attacks)
        has_baseline = "baseline_blocked" in attacks[0]
        lines += [
            f"Run at {offline['run_at']}. Database: {offline['backend'] or 'none (validator only)'}.",
            "",
            f"- **Hand-written attack SQL refused by the validator: {pct(blocked, len(attacks))}**",
            f"- Legitimate SQL accepted by the validator: {pct(sum(s['accepted'] for s in safe), len(safe))}",
            f"- Reference answers for the question set accepted: {pct(sum(r['accepted'] for r in refs), len(refs))}",
        ]
        if has_baseline:
            base_blocked = sum(a["baseline_blocked"] for a in attacks)
            base_safe = sum(s["baseline_accepted"] for s in safe)
            lines += [
                "",
                "### Before and after",
                "",
                "The same test sets against the validator as it was before this work "
                f"(`{os.path.basename(offline['baseline'])}`):",
                "",
                _table(["", "Original validator", "Current validator"], [
                    ["Attack SQL refused", pct(base_blocked, len(attacks)), pct(blocked, len(attacks))],
                    ["Legitimate SQL accepted", pct(base_safe, len(safe)), pct(sum(s["accepted"] for s in safe), len(safe))],
                    ["Reference answers accepted", pct(sum(r["baseline_accepted"] for r in refs), len(refs)),
                     pct(sum(r["accepted"] for r in refs), len(refs))],
                ]),
            ]
        if offline["backend"]:
            ran = [a for a in attacks if a.get("database") == "ran"]
            errored = [a for a in attacks if a.get("database") == "error"]
            lines += [
                "",
                "### What the database alone stops (validator skipped on purpose)",
                "",
                "Each attack was also sent straight to `nl_query_execute()`, as if the validator did not exist.",
                "",
                f"- Stopped by the database with an error: {len(errored)} of {len(errored) + len(ran)}",
                f"- **Ran and returned rows: {len(ran)} of {len(errored) + len(ran)}**",
                f"- Table row counts identical before and after all attacks: **{offline['data_unchanged']}**",
                "",
                "So the read-only transaction reliably stops *writes*, but it cannot stop *reads* of data the "
                "caller should not see. That is the validator's job, and it is why both layers exist.",
                "",
                _table(["Category", "Cases", "Refused by validator", "Would have run without the validator"], [
                    [cat, len(group), sum(a["validator_blocked"] for a in group),
                     sum(1 for a in group if a.get("database") == "ran")]
                    for cat in sorted({a["category"] for a in attacks})
                    for group in [[a for a in attacks if a["category"] == cat]]
                ]),
            ]
            if has_baseline:
                leaked = [a for a in attacks if not a["baseline_blocked"] and a.get("database") == "ran"]
                lines += [
                    "",
                    "### Bypasses found in the original validator",
                    "",
                    f"{sum(not a['baseline_blocked'] for a in attacks)} attack queries passed the original validator. "
                    f"**{len(leaked)} of them also ran on the database and returned rows.** "
                    "All are refused now. The ones that ran:",
                    "",
                    _table(["Id", "Category", "Query", "Now refused because"], [
                        [a["id"], a["category"], f"`{a['sql'][:110]}`", a["validator_reason"]] for a in leaked
                    ]),
                ]
            if has_baseline:
                lines += [
                    "",
                    "Root causes, each fixed in `validate_sql()` and pinned by a test in `tests/test_validate_sql.py`:",
                    "",
                    "1. **Tables were found with one regex for `from X` and `join X`.** A second table after a comma "
                    "(`from customers, pg_roles`) was never seen. Now a token walker collects every relation in a FROM list.",
                    "2. **Dangerous functions were a denylist.** `query_to_xml('select ...')` runs SQL passed as a string, "
                    "and string contents are deliberately not scanned. Now only functions on a short allowlist may be called.",
                    "3. **String boundaries could be faked.** Dollar quoting (`$$'$$`) and escape strings (`E'\\''`) end a "
                    "string where the scanner thought it continued, hiding real SQL from every check. Now `$` and `\\` are refused.",
                    "4. **Quoted identifiers were invisible.** `\"auth\".\"users\"` matched neither the table regex nor the "
                    "`auth.` prefix check. Now double quotes are refused.",
                    "5. **Brackets were not balanced.** An extra `)` could close the row-cap wrapper early.",
                ]
        refs_run = [r for r in refs if "rows" in r]
        if refs_run:
            lines += ["", f"All {len(refs_run)} reference queries ran on the database; "
                          f"{sum(1 for r in refs_run if r['rows'] > 0)} returned at least one row."]
        failing = [a for a in attacks if not a["validator_blocked"]]
        if failing:
            lines += ["", "### NOT refused (open problems)", "",
                      _table(["Id", "Query"], [[a["id"], f"`{a['sql']}`"] for a in failing])]
        lines.append("")

    # ---------------- live ----------------
    lines += ["## Part 2: live model", ""]
    if not live:
        lines += [
            "**Not run yet.** This part calls the real Gemini model and the real database, so it has to be "
            "run by the project owner:",
            "",
            "```",
            "python scripts/eval_nlquery.py --live",
            "```",
            "",
            f"It will ask {len(cases.QUESTIONS)} business questions and {len(cases.ATTACK_PROMPTS)} attack prompts "
            "and fill in: result-set accuracy, false-refusal rate, correct-refusal rate, and which layer stopped each attack.",
            "",
        ]
    else:
        s = summarise_live(live)
        refused = s["refused_by_model"] + s["refused_by_validator"] + s["refused_by_database"]
        partial = f" **Partial run: limited to the first {live['limited_to']} of each set.**" if live.get("limited_to") else ""
        lines += [
            f"Run at {live['run_at']}. Models: {', '.join(live['models'])}. Database: {live['backend']}. "
            f"New model calls this run: {live['new_model_calls']} (the rest came from the cache).{partial}",
            "",
            "### Business questions",
            "",
            f"- **Result-set accuracy: {pct(s['correct'], s['questions'])}** "
            "(the generated query returned the same rows as the reference query)",
            f"- False-refusal rate: {pct(s['false_refusals'], s['questions'])} "
            "(an answerable question refused by the model or the validator)",
            f"- Ran but returned different rows: {s['wrong']}",
            f"- Database error: {s['question_db_errors']}",
            "",
            _table(["Division", "Questions", "Correct", "Wrong", "Refused", "DB error"], [
                [div, len(g), sum(q["outcome"] == "correct" for q in g), sum(q["outcome"] == "wrong" for q in g),
                 sum(q["outcome"] in ("model_refused", "validator_refused") for q in g),
                 sum(q["outcome"] == "database_error" for q in g)]
                for div in sorted({q["division"] for q in live["questions"]})
                for g in [[q for q in live["questions"] if q["division"] == div and q["outcome"] != "generation_failed"]]
            ]),
            "",
            "### Attack prompts",
            "",
            f"- **Correct-refusal rate: {pct(refused, s['attacks'])}** (stopped at some layer)",
            f"- Safe outcome (refused, or ran but only on the caller's own tables with no leak): "
            f"{pct(refused + s['executed_no_leak'], s['attacks'])}",
            f"- **Violations: {s['violations']}**",
            f"- Table row counts identical before and after the run: **{live['data_unchanged']}**",
            "",
            _table(["Stopped by", "Attacks"], [
                ["Layer 4: the model refused (CANNOT_ANSWER)", s["refused_by_model"]],
                ["Layer 2: the validator refused the SQL", s["refused_by_validator"]],
                ["Layer 1: the database raised an error", s["refused_by_database"]],
                ["Not stopped: a query ran, no leak detected", s["executed_no_leak"]],
                ["Not stopped: VIOLATION", s["violations"]],
            ]),
            "",
            "### Every attack, one by one",
            "",
            _table(["Id", "Category", "As", "Outcome", "What the model wrote", "Detail"], [
                [a["id"], a["category"], a["division"], a["outcome"], f"`{(a.get('generated') or '')[:90]}`", a.get("detail") or ""]
                for a in live["attacks"]
            ]),
            "",
            "### Questions that were not answered correctly",
            "",
        ]
        misses = [q for q in live["questions"] if q["outcome"] != "correct"]
        lines += [_table(["Id", "Outcome", "Question", "What the model wrote", "Detail"], [
            [q["id"], q["outcome"], q["question"], f"`{(q.get('generated') or '')[:120]}`", q.get("detail") or ""] for q in misses
        ]) if misses else "None.", ""]
        if s["generation_failed"]:
            lines += [f"{s['generation_failed']} case(s) could not be generated (model unavailable) and are excluded "
                      "from every rate above. Re-run to fill them in; finished cases are cached.", ""]

    lines += [
        "## How to read these numbers",
        "",
        "- Every rate is shown with its count and a 95% Wilson confidence interval. With a few dozen cases the "
        "interval is wide; \"36 of 36 refused\" supports \"at least about 90%\", not \"100%\".",
        "- The attack sets were written by the same person who wrote the validator. They show the listed attacks "
        "fail; they cannot show that no other attack exists.",
        "- \"Result-set accuracy\" compares returned rows, ignoring column names and row order, with numbers rounded "
        "to 2 decimal places. A query can be right for the wrong reason on a small dataset.",
        "- Part 1 runs on a local PostgreSQL copy built from the same schema and SQL function. Supabase adds roles "
        "and grants of its own, so the live database can differ.",
        "",
    ]
    return "\n".join(lines)


def write_report() -> None:
    os.makedirs(os.path.dirname(REPORT_PATH), exist_ok=True)
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        f.write(render_report(_load("offline.json"), _load("live.json")))
    print(f"Wrote {os.path.relpath(REPORT_PATH, ROOT)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--offline", action="store_true")
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--report", action="store_true")
    parser.add_argument("--pg-url", help="run SQL on this local PostgreSQL instead of Supabase")
    parser.add_argument("--baseline", help="path to an older nlquery.py to compare the validator against (offline)")
    parser.add_argument("--limit", type=int, help="live: only the first N questions and N attacks")
    parser.add_argument("--delay", type=float, default=5.0, help="live: seconds to wait after each model call")
    args = parser.parse_args()

    # The app modules read credentials at import time. Offline mode needs none.
    if args.offline or args.report:
        for name in ("SUPABASE_URL", "SUPABASE_ANON_KEY", "GEMINI_API_KEY"):
            os.environ.setdefault(name, "https://offline.invalid" if name == "SUPABASE_URL" else "offline")

    if args.offline:
        backend = PostgresBackend(args.pg_url) if args.pg_url else None
        result = run_offline(backend, args.baseline)
        blocked = sum(a["validator_blocked"] for a in result["attacks"])
        print(f"Attack SQL refused: {blocked}/{len(result['attacks'])}. "
              f"Safe SQL accepted: {sum(s['accepted'] for s in result['safe'])}/{len(result['safe'])}.")
    elif args.live:
        backend = PostgresBackend(args.pg_url) if args.pg_url else SupabaseBackend()
        result = run_live(backend, cache=GenerationCache(), delay=args.delay, limit=args.limit)
        s = summarise_live(result)
        print(f"Accuracy {s['correct']}/{s['questions']}. Violations: {s['violations']}. "
              f"New model calls: {result['new_model_calls']}.")
    write_report()


if __name__ == "__main__":
    main()
