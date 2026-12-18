import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
import pandas as pd
from .normalize import clean_display_name

allow_fallback: bool = False

def normalize_job_title(value):
    text = clean_display_name(value).casefold()

    text = unicodedata.normalize("NFKD", text)

    text = "".join(
        character
        for character in text
        if not unicodedata.combining(character)
    )

    text = re.sub(r"[\W_]+", " ", text)

    return " ".join(text.split())


def normalize_terms(values):

    if not isinstance(values, (list, tuple)):
        raise ValueError(
            "Los términos deben proporcionarse como una lista"
        )

    if not all(isinstance(value, str) for value in values):
        raise ValueError("Los términos deben ser cadenas")

    terms = tuple(
        normalize_job_title(value)
        for value in values
    )

    if any(not term for term in terms):
        raise ValueError("No se admiten términos vacíos")

    return terms


def contains_phrase(title, phrase):
    return f" {phrase} " in f" {title} "


@dataclass(frozen=True)
class JobTitleRule:
    rule_id: str
    score: int
    all_of: tuple[str, ...] = ()
    any_of: tuple[str, ...] = ()
    none_of: tuple[str, ...] = ()

    def __post_init__(self):

        if not isinstance(self.rule_id, str) or not self.rule_id.strip():
            raise ValueError("La regla necesita un identificador")

        if type(self.score) is not int or not 1 <= self.score <= 100:
            raise ValueError("La puntuación debe estar entre 1 y 100")

        for field in ("all_of", "any_of", "none_of"):

            object.__setattr__(
                self,
                field,
                normalize_terms(getattr(self, field)),
            )

        if not self.all_of and not self.any_of:
            raise ValueError(
                "La regla necesita al menos un criterio positivo"
            )

    def matches(self, title):

        if any(
            contains_phrase(title, term)
            for term in self.none_of
        ):
            return False

        if not all(
            contains_phrase(title, term)
            for term in self.all_of
        ):
            return False

        if self.any_of and not any(
            contains_phrase(title, term)
            for term in self.any_of
        ):
            return False

        return True

@dataclass(frozen=True)
class JobTitlePolicy:
    rules: tuple[JobTitleRule, ...]
    minimum_score: int
    excluded_terms: tuple[str, ...] = ()
    allow_fallback: bool = False

    def __post_init__(self):

        object.__setattr__(
            self,
            "rules",
            tuple(self.rules),
        )

        object.__setattr__(
            self,
            "excluded_terms",
            normalize_terms(self.excluded_terms),
        )

        if type(self.allow_fallback) is not bool:
            raise ValueError(
                "allow_fallback debe ser booleano"
            )

        if not self.rules and not self.allow_fallback:
            raise ValueError(
                "El catálogo de cargos está vacío"
            )

        if (
            type(self.minimum_score) is not int
            or not 1 <= self.minimum_score <= 100
        ):
            raise ValueError(
                "Umbral de puntuación inválido"
            )

        identifiers = [
            rule.rule_id for rule in self.rules
        ]

        if len(identifiers) != len(set(identifiers)):
            raise ValueError(
                "Existen reglas duplicadas"
            )

@dataclass(frozen=True)
class JobTitleEvaluation:
    title_key: str
    score: int
    status: str
    reason: str
    matched_rules: tuple[str, ...] = ()

def load_job_title_policy(path):

    with Path(path).open(encoding="utf-8") as file:
        data = json.load(file)

    rules = tuple(
        JobTitleRule(**rule)
        for rule in data["rules"]
    )

    return JobTitlePolicy(
        rules=rules,
        minimum_score=data["minimum_score"],
        excluded_terms=data.get("excluded_terms", ()),
        allow_fallback=data.get("allow_fallback", False),
    )

def evaluate_job_title(value, policy):

    title = normalize_job_title(value)

    fallback = (
        "FALLBACK"
        if policy.allow_fallback
        else "MANUAL_REVIEW"
    )

    if not title:
        return JobTitleEvaluation(
            title_key="",
            score=0,
            status=fallback,
            reason="MISSING_JOB_TITLE",
        )

    excluded = sorted(
        term
        for term in policy.excluded_terms
        if contains_phrase(title, term)
    )

    if excluded:
        return JobTitleEvaluation(
            title_key=title,
            score=0,
            status="EXCLUDED",
            reason="EXCLUDED_TERMS: " + ", ".join(excluded),
        )

    matched = sorted(
        [
            rule for rule in policy.rules
            if rule.matches(title)
        ],
        key=lambda rule: (-rule.score, rule.rule_id),
    )

    if not matched:
        return JobTitleEvaluation(
            title_key=title,
            score=1 if policy.allow_fallback else 0,
            status=fallback,
            reason="UNKNOWN_JOB_TITLE",
        )

    best = matched[0]

    qualified = best.score >= policy.minimum_score

    if qualified:
        status = "QUALIFIED"
        reason = "MATCHED_RULE: " + best.rule_id

    else:
        status = (
            "FALLBACK"
            if policy.allow_fallback
            else "NOT_TARGET"
        )

        reason = "BELOW_MINIMUM_SCORE"

    return JobTitleEvaluation(
        title_key=title,
        score=best.score,
        status=status,
        reason=reason,
        matched_rules=tuple(
            rule.rule_id for rule in matched
        ),
    )


def score_contacts(contacts, policy):

    result = contacts.copy()

    evaluations = []

    for row in result.to_dict("records"):

        if row["contact_status"] != "CANDIDATE":

            evaluation = JobTitleEvaluation(
                title_key=normalize_job_title(
                    row.get("job_title")
                ),
                score=0,
                status="NOT_EVALUATED",
                reason="CONTACT_NOT_CANDIDATE",
            )

        else:
            evaluation = evaluate_job_title(
                row.get("job_title"),
                policy,
            )

        evaluations.append(evaluation)

    result["job_title_key"] = [
        evaluation.title_key for evaluation in evaluations
    ]

    result["job_title_score"] = [
        evaluation.score for evaluation in evaluations
    ]

    result["job_title_status"] = [
        evaluation.status for evaluation in evaluations
    ]

    result["job_title_reason"] = [
        evaluation.reason for evaluation in evaluations
    ]

    result["job_title_matched_rules"] = [
        evaluation.matched_rules for evaluation in evaluations
    ]

    priorities = {
        "BOTH": 3,
        "PHONE_ONLY": 2,
        "EMAIL_ONLY": 1,
        "NONE": 0,
    }

    result["contactability_priority"] = (
        result["contactability"]
        .map(priorities)
        .fillna(0)
        .astype(int)
    )

    return result