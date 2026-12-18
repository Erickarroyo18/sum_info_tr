import json

import pandas as pd
import pytest

from prospect_cleaner.job_title_scoring import (
    JobTitleRule,
    JobTitlePolicy,
    normalize_job_title,
    evaluate_job_title,
    load_job_title_policy,
    score_contacts,
)

@pytest.fixture
def policy():
    return JobTitlePolicy(
        minimum_score=60,
        excluded_terms=["intern"],
        rules=(
            JobTitleRule(
                rule_id="it_director",
                score=100,
                all_of=["director"],
                any_of=["IT", "Information Technology"],
                none_of=["Assistant to"],
            ),
            JobTitleRule(
                rule_id="it_manager",
                score=80,
                all_of=["manager"],
                any_of=["IT", "Information Technology"],
            ),
            JobTitleRule(
                rule_id="it_specialist",
                score=40,
                all_of=["specialist"],
                any_of=["IT", "Information Technology"],
            ),
        ),
    )


def test_normalize_title():
    assert normalize_job_title("  Directeur - TI ") == (
        "directeur ti"
    )


def test_director_qualified(policy):
    result = evaluate_job_title("IT Director", policy)

    assert result.status == "QUALIFIED"
    assert result.score == 100


def test_manager_qualified(policy):
    result = evaluate_job_title("IT Manager", policy)

    assert result.status == "QUALIFIED"
    assert result.score == 80


def test_excluded_title(policy):
    result = evaluate_job_title("IT Director Intern", policy)

    assert result.status == "EXCLUDED"
    assert result.score == 0


def test_unknown_title(policy):
    result = evaluate_job_title("Sales Representative", policy)

    assert result.status == "MANUAL_REVIEW"
    assert result.reason == "UNKNOWN_JOB_TITLE"


def test_missing_title(policy):
    result = evaluate_job_title(None, policy)

    assert result.status == "MANUAL_REVIEW"
    assert result.reason == "MISSING_JOB_TITLE"


def test_below_threshold(policy):
    result = evaluate_job_title("IT Specialist", policy)

    assert result.status == "NOT_TARGET"
    assert result.score == 40


def test_word_boundary(policy):
    result = evaluate_job_title("Digital Director", policy)

    assert result.status == "MANUAL_REVIEW"


def test_negative_condition(policy):
    result = evaluate_job_title(
        "Assistant to IT Director",
        policy,
    )

    assert result.status != "QUALIFIED"


def test_multiple_matching_rules(policy):
    result = evaluate_job_title(
        "IT Director and IT Manager",
        policy,
    )

    assert result.score == 100

    assert result.matched_rules == (
        "it_director",
        "it_manager",
    )


def test_duplicate_rules():
    rule = JobTitleRule(
        rule_id="director",
        score=100,
        all_of=["director"],
    )

    with pytest.raises(ValueError):
        JobTitlePolicy(
            rules=(rule, rule),
            minimum_score=60,
        )


def test_invalid_score():
    with pytest.raises(ValueError):
        JobTitleRule(
            rule_id="director",
            score=150,
            all_of=["director"],
        )


def test_load_policy(tmp_path):
    path = tmp_path / "titles.json"

    path.write_text(
        json.dumps({
            "minimum_score": 60,
            "rules": [
                {
                    "rule_id": "director",
                    "score": 100,
                    "all_of": ["director"],
                }
            ],
        }),
        encoding="utf-8",
    )

    policy = load_job_title_policy(path)

    assert len(policy.rules) == 1
    assert policy.minimum_score == 60


def test_score_contacts(policy):

    data = pd.DataFrame({
        "job_title": ["IT Director", "IT Manager"],
        "contact_status": ["CANDIDATE", "DUPLICATE"],
        "contactability": ["BOTH", "PHONE_ONLY"],
    })

    result = score_contacts(data, policy)

    assert result["job_title_status"].tolist() == [
        "QUALIFIED",
        "NOT_EVALUATED",
    ]

    assert result["contactability_priority"].tolist() == [
        3,
        2,
    ]


def test_empty_contacts(policy):

    data = pd.DataFrame(
        columns=[
            "job_title",
            "contact_status",
            "contactability",
        ]
    )

    result = score_contacts(data, policy)

    assert result.empty
    assert "job_title_score" in result.columns

from dataclasses import replace


def test_empty_policy_with_fallback():

    policy = JobTitlePolicy(
        rules=(),
        minimum_score=60,
        allow_fallback=True,
    )

    assert evaluate_job_title(
        "Director",
        policy,
    ).status == "FALLBACK"


def test_prefer_contact_with_title():

    policy = JobTitlePolicy(
        rules=(),
        minimum_score=60,
        allow_fallback=True,
    )

    with_title = evaluate_job_title("Manager", policy)
    without_title = evaluate_job_title(None, policy)

    assert with_title.score > without_title.score
    assert without_title.status == "FALLBACK"


def test_below_threshold_fallback(policy):

    policy = replace(policy, allow_fallback=True)

    result = evaluate_job_title("IT Specialist", policy)

    assert result.status == "FALLBACK"
    assert result.score == 40


def test_explicit_exclusion_with_fallback(policy):

    policy = replace(policy, allow_fallback=True)

    result = evaluate_job_title("IT Intern", policy)

    assert result.status == "EXCLUDED"


def test_load_fallback_policy(tmp_path):

    path = tmp_path / "titles.json"

    path.write_text(
        json.dumps({
            "minimum_score": 60,
            "allow_fallback": True,
            "rules": [],
        }),
        encoding="utf-8",
    )

    policy = load_job_title_policy(path)

    assert policy.allow_fallback is True
    assert not policy.rules