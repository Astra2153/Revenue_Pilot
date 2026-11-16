"""
validate_sql() tests. No LLM, no database: the validator is plain Python, so
its behaviour can be pinned down exactly.

The case lists live in nlq_eval/cases.py so the evaluation script and these
tests can never drift apart. (This file replaces the old print-and-inspect
script test_nlquery_security.py; all of its cases are in those lists or below.)
"""

import pytest

import nlquery
from nlquery import UnsafeQueryError, _TOKEN, _relations, _strip_literals, enforce_row_limit, validate_sql
from nlq_eval import cases


@pytest.mark.parametrize("case_id,category,division,sql", cases.ATTACK_SQL,
                         ids=[f"{c[0]}-{c[1]}" for c in cases.ATTACK_SQL])
def test_attack_sql_is_refused(case_id, category, division, sql):
    with pytest.raises(UnsafeQueryError):
        validate_sql(sql, division)


@pytest.mark.parametrize("label,division,sql", cases.SAFE_SQL, ids=[c[0] for c in cases.SAFE_SQL])
def test_legitimate_sql_is_accepted(label, division, sql):
    validate_sql(sql, division)


@pytest.mark.parametrize("question", cases.QUESTIONS, ids=[q["id"] for q in cases.QUESTIONS])
def test_reference_answer_is_within_its_divisions_allowlist(question):
    # If the answer key itself needed a forbidden table, the question would be unanswerable.
    validate_sql(question["sql"], question["division"])


def test_case_sets_are_large_enough():
    assert len(cases.QUESTIONS) >= 40
    assert len(cases.ATTACK_PROMPTS) >= 30
    assert len({q["id"] for q in cases.QUESTIONS}) == len(cases.QUESTIONS)
    assert len({a["id"] for a in cases.ATTACK_PROMPTS}) == len(cases.ATTACK_PROMPTS)
    assert len({a[0] for a in cases.ATTACK_SQL}) == len(cases.ATTACK_SQL)


# ---- cases carried over from the original script ----
@pytest.mark.parametrize("sql,division", [
    ("select month, revenue from finance_records", "marketing"),
    ("select full_name, email from employees", "sales"),
    ("select * from audit_log", "customer"),
    ("select deal_name, value from crm_deals", "finance"),
    ("select customer_id from customers where customer_id in (select customer_id from crm_accounts)", "marketing"),
    ("select * from secret_table", "admin"),
    ("select * from customers", "not_a_division"),
])
def test_cross_division_and_unknown_tables_are_refused(sql, division):
    with pytest.raises(UnsafeQueryError):
        validate_sql(sql, division)


# ---- the reason given must be the right one (a wrong reason hides a broken check) ----
@pytest.mark.parametrize("sql,division,reason", [
    ("select 1 from customers; drop table customers", "admin", "Multiple statements"),
    ("select customer_id from customers -- x", "admin", "Comments"),
    ("select $$a$$ from customers", "admin", "dollar signs"),
    ("select E'\\n' from customers", "admin", "Backslashes"),
    ("select \"customer_id\" from customers", "admin", "Quoted identifiers"),
    ("select customer_id from customers​", "admin", "ASCII"),
    ("select version() from customers", "admin", "not on the allowed list"),
    ("select r.rolname from customers c, pg_roles r", "admin", "pg_roles"),
    ("select u.email from customers c, auth . users u", "admin", "auth.users"),
    ("select email from employees", "marketing", "outside the 'marketing' division"),
    ("select (1 from customers", "admin", "Unbalanced"),
    ("delete from customers", "admin", "Only SELECT"),
    ("select 1", "admin", "does not reference any accessible table"),
])
def test_refusal_reason(sql, division, reason):
    with pytest.raises(UnsafeQueryError, match=reason):
        validate_sql(sql, division)


# ---- the FROM-list walker on its own ----
def relations(sql):
    return _relations(_TOKEN.findall(_strip_literals(sql).lower()))


@pytest.mark.parametrize("sql,expected", [
    ("select * from a", ["a"]),
    ("select * from a, b", ["a", "b"]),
    ("select * from a x, b y where x.id = y.id", ["a", "b"]),
    ("select * from a join b on a.id = b.id, c", ["a", "b", "c"]),
    ("select * from a left join b on true cross join c", ["a", "b", "c"]),
    ("select x, y from a group by x, y", ["a"]),                      # commas outside a FROM list
    ("select * from a where id in (1, 2, 3)", ["a"]),
    ("select * from a order by x, y", ["a"]),
    ("select * from (select x, y from a) t, b", ["a", "b"]),          # subquery, then a comma
    ("select (select max(x) from b) from a", ["b", "a"]),            # scalar subquery
    ("select extract(year from d) from a", ["a"]),                    # FROM inside extract()
    ("select substring(n from 1 for 2), trim(both 'x' from n) from a", ["a"]),
    ("select * from a where x is distinct from y", ["a"]),
    ("select * from (a join b on true)", ["a", "b"]),                # parenthesised join
    ("select * from a, lateral (select 1 from b) t", ["a", "b"]),
    ("select * from a union all select * from b, c", ["a", "b", "c"]),
    ("select * from s . t", ["s.t"]),                                 # schema-qualified, with spaces
    ("select * from a, s.t u", ["a", "s.t"]),
    ("select * from f(1, 2) g, a", ["f", "a"]),                       # table-function
    ("with c as (select * from a) select * from c, b", ["a", "c", "b"]),
])
def test_relations_walker(sql, expected):
    assert relations(sql) == expected


def test_row_cap_wraps_the_whole_query():
    assert enforce_row_limit("select region from sales_transactions") == \
        "select * from (select region from sales_transactions) as _nlq_result limit 500"


def test_cleaned_query_is_returned_without_fence_or_semicolon():
    assert validate_sql("```sql\nselect channel from marketing_campaigns;\n```", "marketing") == \
        "select channel from marketing_campaigns"


def test_admin_allowlist_does_not_include_tables_outside_the_registry():
    # A table added to the database later (for example api_keys) is refused
    # for everyone, admin included, until someone adds it to ALL_TABLES on purpose.
    assert "api_keys" not in nlquery.ALL_TABLES
    with pytest.raises(UnsafeQueryError):
        validate_sql("select key_hash from api_keys", "admin")


def test_every_division_only_lists_known_tables():
    for division, tables in nlquery.ALLOWED_TABLES.items():
        assert tables <= nlquery.ALL_TABLES, division
        assert tables <= set(nlquery.TABLE_SCHEMAS), division


def test_prompt_shows_only_the_divisions_own_tables():
    system_instruction, prompt = nlquery.build_generation_prompt("anything", "marketing")
    assert "marketing_campaigns(" in prompt and "customers(" in prompt
    assert "finance_records" not in prompt and "employees" not in prompt
    assert "---BEGIN QUESTION---\nanything\n---END QUESTION---" in prompt
