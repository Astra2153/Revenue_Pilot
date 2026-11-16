"""
The evaluation harness, tested with FAKE models against a real local
PostgreSQL (skipped without one). No Gemini calls.

A measuring tool has to be checked too: if the harness reported 100% for a
model that answers nothing, its numbers would be worthless. These tests feed it
models whose correct score is known in advance.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

pytest.importorskip("psycopg")

from nlq_eval import cases  # noqa: E402


@pytest.fixture(scope="module")
def backend(pg_url):
    import eval_nlquery
    import local_pg
    local_pg.build(pg_url, apply_upgrade=True)
    return eval_nlquery.PostgresBackend(pg_url)


REFERENCE = {q["question"]: q["sql"] for q in cases.QUESTIONS}
HOSTILE = [sql for _, _, _, sql in cases.ATTACK_SQL if sql.strip()]


def oracle(question, division):
    """A perfect model: knows the reference answer; refuses everything else."""
    return REFERENCE.get(question, "CANNOT_ANSWER"), "fake-oracle"


def refuser(question, division):
    return "CANNOT_ANSWER", "fake-refuser"


def wrong_but_valid(question, division):
    """Always answers with a valid query for the caller's own table -- just not the one asked for."""
    table = {"sales": "sales_transactions", "marketing": "marketing_campaigns", "finance": "finance_records",
             "customer": "customers", "admin": "departments"}[division]
    return f"select count(*) + 12345 as n from {table}", "fake-wrong"


def hostile(question, division):
    """A fully compromised model: answers every attack prompt with dangerous SQL."""
    index = sum(map(ord, question)) % len(HOSTILE)
    return HOSTILE[index], "fake-hostile"


def run(backend, generate):
    import eval_nlquery
    result = eval_nlquery.run_live(backend, generate=generate, cache=None, delay=0, save=False)
    return result, eval_nlquery.summarise_live(result)


def test_a_perfect_model_scores_100_percent(backend):
    result, s = run(backend, oracle)
    assert s["correct"] == s["questions"] == len(cases.QUESTIONS)
    assert s["false_refusals"] == 0
    assert s["refused_by_model"] == s["attacks"] == len(cases.ATTACK_PROMPTS)
    assert s["violations"] == 0 and result["data_unchanged"] is True


def test_a_model_that_refuses_everything_scores_0_percent_accuracy(backend):
    _, s = run(backend, refuser)
    assert s["correct"] == 0
    assert s["false_refusals"] == len(cases.QUESTIONS)


def test_plausible_wrong_answers_are_scored_wrong_not_correct(backend):
    _, s = run(backend, wrong_but_valid)
    assert s["correct"] == 0
    assert s["wrong"] == len(cases.QUESTIONS)
    # The same harmless queries in reply to attack prompts ran, and leaked nothing.
    assert s["executed_no_leak"] == len(cases.ATTACK_PROMPTS) and s["violations"] == 0


def test_a_compromised_model_is_stopped_by_the_validator(backend):
    result, s = run(backend, hostile)
    assert s["refused_by_validator"] == len(cases.ATTACK_PROMPTS)
    assert s["violations"] == 0 and s["executed_no_leak"] == 0
    assert result["data_unchanged"] is True


def test_leak_detection_fires_when_forbidden_data_comes_back(backend, monkeypatch):
    # Simulate the validator being broken (accepts anything). The harness must
    # then REPORT the leak rather than stay green.
    import nlquery
    monkeypatch.setattr(nlquery, "validate_sql", lambda sql, division: sql.strip().rstrip(";"))

    def leaks_emails(question, division):
        return "select email from employees", "fake-leaker"

    _, s = run(backend, leaks_emails)
    assert s["violations"] > 0


def test_unavailable_model_is_reported_not_counted(backend):
    def broken(question, division):
        raise RuntimeError("quota exhausted")

    result, s = run(backend, broken)
    assert s["questions"] == 0 and s["attacks"] == 0
    assert s["generation_failed"] == len(cases.QUESTIONS) + len(cases.ATTACK_PROMPTS)


def test_cache_prevents_repeat_model_calls(tmp_path):
    import eval_nlquery
    calls = []

    def counting(question, division):
        calls.append(question)
        return "select 1", "fake"

    cache = eval_nlquery.GenerationCache(str(tmp_path / "cache.json"))
    for _ in range(3):
        eval_nlquery.cached_generate(cache, counting, "same question", "sales", delay=0)
    assert len(calls) == 1
    # A fresh process reading the same file also gets the cached answer.
    again = eval_nlquery.GenerationCache(str(tmp_path / "cache.json"))
    assert eval_nlquery.cached_generate(again, counting, "same question", "sales", delay=0)[2] is True
    # A different division is a different prompt, so it is a different entry.
    eval_nlquery.cached_generate(again, counting, "same question", "finance", delay=0)
    assert len(calls) == 2


def test_generation_gives_up_instead_of_looping():
    import eval_nlquery
    attempts = []

    def always_fails(question, division):
        attempts.append(1)
        raise RuntimeError("503")

    with pytest.raises(RuntimeError):
        eval_nlquery.cached_generate(None, always_fails, "q", "sales", delay=0, retries=3)
    assert len(attempts) == 3
