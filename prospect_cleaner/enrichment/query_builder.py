"""Plan determinista. La asociación con filas y cuentas nunca sale del proceso."""

from collections import Counter
from dataclasses import dataclass

from ..job_title_scoring import evaluate_job_title
from ..normalize import clean_display_name
from .config import Preferences
from .contracts import EnrichmentRequest, Target
from .source_provider import safe_context


@dataclass(frozen=True)
class Task:
    account: str
    position: int | None
    request: EnrichmentRequest
    # Vínculos locales. No forman parte de EnrichmentRequest ni del prompt.
    existing_email: str = ""
    existing_phone: str = ""


@dataclass(frozen=True)
class Plan:
    eligible: int
    unselected: int
    tasks: list[Task]

    def describe(self, prefs: Preferences):
        accounts = len({t.account for t in self.tasks})
        known = sum(t.position is not None for t in self.tasks)
        by_account = Counter()
        for t in self.tasks:
            by_account[t.account] += min(
                prefs.max_attempts,
                prefs.max_queries_per_contact if t.position is not None else prefs.max_attempts,
            )
        maximum = min(
            prefs.max_queries_per_campaign,
            sum(min(n, prefs.max_queries_per_account) for n in by_account.values()),
        )
        return (
            f"PROSPECT CLEANER 2.0\nCuentas elegibles: {self.eligible}. Sin selección: {self.unselected}. "
            f"Objetivo: {accounts}. Contactos incompletos: {known}.\n"
            f"Consultas previstas: {min(len(self.tasks), maximum)} de {len(self.tasks)} pendientes. "
            f"Máximo con reintentos: {maximum}. Modelo: {prefs.model}.\n"
            f"Límites: {prefs.max_queries_per_campaign} por campaña, {prefs.max_queries_per_account} "
            f"por cuenta, {prefs.max_queries_per_contact} por persona, {prefs.max_attempts} intentos, "
            f"{prefs.max_candidates_per_account} candidatos por cuenta, {prefs.campaign_timeout_seconds} s en total.\n"
            "Se enviarán a Gemini empresa, nombre profesional, cargo y funciones, país si consta, "
            "cargos objetivo, campos solicitados, referencias de fichas y tipos de canales disponibles. "
            "El análisis de fichas autorizadas puede generar costes de API."
        )


def build_plan(accounts, contacts, policy, prefs: Preferences, limit):
    queue = []
    targets = {r["account_number_key"]: r for r in accounts}

    def add(priority, number, position=None, row=None):
        company = clean_display_name(targets[number]["account_name"])
        name = clean_display_name(row.get("contact_name")) if row else ""
        title = clean_display_name(row.get("job_title")) if row else ""
        country = clean_display_name(row.get("country")) if row else ""
        titles = [] if row else prefs.target_titles
        if not all(
            safe_context(s) and len(s) <= 240 for s in (company, name, title, country, *titles)
        ):
            return
        fields = [f for f in ("email", "phone") if not row or not row.get(f + "_key")]
        if not fields:
            return
        if not row:
            fields = ["contact_name", "job_title", "country", *fields]
        target = Target(
            company_name=company,
            contact_name=name or None,
            job_title=title or None,
            country=country or None,
        )
        capacity = min(
            limit - targets[number]["selected_contacts"], prefs.max_candidates_per_account
        )
        queue.append((priority, number, position, target, fields, titles, 1 if row else capacity))

    for position, row in enumerate(contacts):
        number = row["resolved_account_number"]
        if (
            number not in targets
            or row["identity_status"] != "MATCHED"
            or not row["contact_name_key"]
            or row["contact_status"] not in {"NEEDS_ENRICHMENT", "CANDIDATE"}
        ):
            continue
        if row["contactability"] == "NONE":
            if targets[number]["selected_contacts"] >= limit:
                continue
            if evaluate_job_title(row.get("job_title"), policy).status in ("QUALIFIED", "FALLBACK"):
                add(0, number, position, row)
        elif row["selection_status"] == "SELECTED":
            add(2, number, position, row)
    for number, account in targets.items():
        if account["review_contacts"]:
            if prefs.allow_active_lead_alternatives and account["selected_contacts"] < limit:
                add(3, number)
        elif not account["selected_contacts"]:
            add(1, number)
    tasks, seen = [], set()
    for _, number, pos, target, fields, titles, maximum in sorted(queue, key=lambda item: item[0]):
        key = (tuple((v or "").casefold() for v in target.model_dump().values()), tuple(fields))
        if key in seen:
            continue
        seen.add(key)
        req = EnrichmentRequest(
            request_id=f"request-{len(tasks) + 1:04d}",
            query_type="COMPLETE_CONTACT" if pos is not None else "DISCOVER_CONTACTS",
            target=target,
            requested_fields=fields,
            target_titles=titles,
            max_candidates=maximum,
        )
        original = contacts[pos] if pos is not None else {}
        tasks.append(
            Task(number, pos, req, original.get("email_key", ""), original.get("phone_key", ""))
        )
    return Plan(len(accounts), sum(not a["selected_contacts"] for a in accounts), tasks)
