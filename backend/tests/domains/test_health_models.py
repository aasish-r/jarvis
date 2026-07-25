from datetime import date

import pytest
from pydantic import ValidationError

from app.domains.health.schemas import (
    HealthOccurrenceCreate,
    HealthSuggestionConfirmRequest,
    VisitBriefCreate,
)


def test_health_occurrence_rejects_invalid_range():
    with pytest.raises(ValidationError):
        HealthOccurrenceCreate(
            domain="physical",
            issue_name="Headache",
            category="Pain",
            start_date=date(2026, 7, 25),
            end_date=date(2026, 7, 24),
        )


def test_health_occurrence_rejects_wrong_domain_category():
    with pytest.raises(ValidationError):
        HealthOccurrenceCreate(
            domain="mental",
            issue_name="Anxiety",
            category="Pain",
            start_date=date(2026, 7, 25),
        )


def test_health_occurrence_accepts_blank_optional_fields():
    payload = HealthOccurrenceCreate(
        domain="mental",
        issue_name="Anxiety",
        category="Anxiety and stress",
        start_date=date(2026, 7, 25),
    )
    assert payload.severity is None
    assert payload.duration_text is None
    assert payload.attachment_ids == []


def test_journal_confirmation_preserves_missing_category_while_direct_logs_default_it():
    direct = HealthOccurrenceCreate(
        domain="mental", issue_name="Anxiety", start_date=date(2026, 7, 25)
    )
    journal = HealthSuggestionConfirmRequest(domain="mental", issue_name="Anxiety")
    assert direct.category == "Other"
    assert journal.category is None


def test_health_occurrence_requires_issue_id_or_name():
    with pytest.raises(ValidationError):
        HealthOccurrenceCreate(domain="physical", start_date=date(2026, 7, 25))


def test_visit_brief_requires_issues_and_valid_range():
    with pytest.raises(ValidationError):
        VisitBriefCreate(
            domain="physical",
            issue_ids=[],
            date_from=date(2026, 7, 25),
            date_to=date(2026, 7, 24),
        )
