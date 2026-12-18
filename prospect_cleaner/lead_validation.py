from collections import defaultdict
from dataclasses import dataclass

import pandas as pd

from .normalize import (
    clean_display_name,
    normalize_account_name,
)


@dataclass
class LeadValidationResult:
    contacts: pd.DataFrame
    active_leads: pd.DataFrame
    evidence: pd.DataFrame

    def _select(self, status):
        return self.contacts[
            self.contacts["lead_validation_status"] == status
        ].copy()

    @property
    def available(self):
        return self._select("AVAILABLE")

    @property
    def existing(self):
        return self._select("ACTIVE_LEAD")

    @property
    def review(self):
        return self._select("POSSIBLE_ACTIVE_LEAD")

    @property
    def incomplete_active_leads(self):
        return self.active_leads[
            self.active_leads["reference_status"] != "COMPLETE"
        ].copy()


def _lead_name_key(first_name, last_name):

    first = clean_display_name(first_name)
    last = clean_display_name(last_name)

    if not first or not last:
        return ""

    return f"{first} {last}".casefold()


def prepare_active_leads(active_leads):

    result = active_leads.copy()

    result["lead_name_key"] = [
        _lead_name_key(first, last)
        for first, last in zip(
            result["first_name"],
            result["last_name"],
        )
    ]

    statuses = []

    for row in result.to_dict("records"):

        email = row["email_key"]
        number = row["account_number_key"]
        name = row["lead_name_key"]

        if email and number and name:
            status = "COMPLETE"

        elif email or name:
            status = "PARTIAL"

        else:
            status = "UNVERIFIABLE"

        statuses.append(status)

    result["reference_status"] = statuses

    return result


class ActiveLeadIndex:

    def __init__(self, active_leads):

        self.records = active_leads.to_dict("records")

        self.by_email = defaultdict(list)
        self.by_account_person = defaultdict(list)
        self.by_company_person = defaultdict(list)
        self.by_unassigned_person = defaultdict(list)

        for position, row in enumerate(self.records):

            email = row["email_key"]
            number = row["account_number_key"]
            name = row["lead_name_key"]
            company = row.get("account_name_key", "")

            if email:
                self.by_email[email].append(position)

            if name and number:

                self.by_account_person[
                    (number, name)
                ].append(position)

            elif name and company:

                self.by_company_person[
                    (company, name)
                ].append(position)

            elif name:

                self.by_unassigned_person[
                    name
                ].append(position)

    def find_matches(self, contact):

        matches = defaultdict(set)

        email = contact.get("email_key", "")
        number = contact["resolved_account_number"]

        name = contact["contact_name_key"]

        company = normalize_account_name(
            contact.get("target_account_name")
        )

        if email:

            for position in self.by_email.get(email, ()):

                matches[position].add(
                    "EMAIL_ALREADY_ACTIVE"
                )

        if name and number:

            for position in self.by_account_person.get(
                (number, name), ()
            ):

                matches[position].add(
                    "SAME_NAME_AND_ACCOUNT"
                )

        if name and company:

            for position in self.by_company_person.get(
                (company, name), ()
            ):

                matches[position].add(
                    "SAME_NAME_AND_COMPANY"
                )

        if name:

            for position in self.by_unassigned_person.get(
                name, ()
            ):

                matches[position].add(
                    "SAME_NAME_WITHOUT_ACCOUNT"
                )

        return matches


def validate_against_active_leads(
    contacts: pd.DataFrame,
    active_leads: pd.DataFrame,
) -> LeadValidationResult:

    result = contacts.copy()

    active = prepare_active_leads(active_leads)

    index = ActiveLeadIndex(active)

    statuses = []
    reasons = []
    matched_rows = []
    evidence = []

    for contact_position, contact in enumerate(
        result.to_dict("records")
    ):

        if (
            contact["contact_status"] != "CANDIDATE"
            or contact["job_title_status"] not in (
                "QUALIFIED",
                "FALLBACK",
            )
        ):

            statuses.append("NOT_EVALUATED")
            reasons.append("CONTACT_NOT_ELIGIBLE")
            matched_rows.append(())
            continue

        matches = index.find_matches(contact)

        all_reasons = {
            reason
            for found in matches.values()
            for reason in found
        }

        if "EMAIL_ALREADY_ACTIVE" in all_reasons:

            status = "ACTIVE_LEAD"
            reason = "EMAIL_ALREADY_ACTIVE"

        elif matches:

            status = "POSSIBLE_ACTIVE_LEAD"
            reason = ", ".join(sorted(all_reasons))

        else:

            status = "AVAILABLE"
            reason = "NO_ACTIVE_LEAD_FOUND"

        source_rows = []

        for position in sorted(matches):

            lead = index.records[position]

            source_row = lead.get(
                "_source_row",
                position + 1,
            )

            source_rows.append(source_row)

            evidence.append({
                "contact_source_file": contact.get("_source_file"),
                "contact_source_sheet": contact.get("_source_sheet"),
                "contact_source_row": contact.get(
                    "_source_row",
                    contact_position + 1,
                ),
                "contact_name": contact.get("contact_name"),
                "contact_email": contact.get("email"),
                "contact_account_number": contact[
                    "resolved_account_number"
                ],
                "active_lead_name": lead["lead_name_key"],
                "active_lead_email": lead.get("email"),
                "active_lead_account_number": lead[
                    "account_number_key"
                ],
                "active_lead_source_file": lead.get("_source_file"),
                "active_lead_source_sheet": lead.get("_source_sheet"),
                "active_lead_source_row": source_row,
                "match_reason": ", ".join(
                    sorted(matches[position])
                ),
            })

        statuses.append(status)
        reasons.append(reason)
        matched_rows.append(tuple(source_rows))

    result["lead_validation_status"] = statuses
    result["lead_validation_reason"] = reasons
    result["active_lead_matched_rows"] = matched_rows

    evidence_columns = [
        "contact_source_file",
        "contact_source_sheet",
        "contact_source_row",
        "contact_name",
        "contact_email",
        "contact_account_number",
        "active_lead_name",
        "active_lead_email",
        "active_lead_account_number",
        "active_lead_source_file",
        "active_lead_source_sheet",
        "active_lead_source_row",
        "match_reason",
    ]

    return LeadValidationResult(
        contacts=result,
        active_leads=active,
        evidence=pd.DataFrame(
            evidence,
            columns=evidence_columns,
        ),
    )