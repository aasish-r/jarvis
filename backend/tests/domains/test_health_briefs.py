from datetime import date

import pytest

from app.domains.health.schemas import VisitBriefCreate, VisitBriefUpdate


async def seed_issue(db, user_id, *, domain="physical", name="Headache", category="Pain"):
    from app.domains.health.models import HealthIssue

    issue = HealthIssue(
        user_id=user_id,
        domain=domain,
        display_name=name,
        normalized_name=name.lower(),
        primary_category=category,
    )
    db.add(issue)
    await db.flush()
    return issue


async def seed_occurrence(db, user_id, issue_id, **values):
    from app.domains.health.models import HealthOccurrence

    occurrence = HealthOccurrence(
        user_id=user_id,
        issue_id=issue_id,
        start_date=values.pop("start_date", date(2026, 7, 20)),
        source_type=values.pop("source_type", "direct"),
        **values,
    )
    db.add(occurrence)
    await db.flush()
    return occurrence


async def test_create_brief_uses_only_selected_records_and_optional_sections(db, sample_user):
    from app.domains.health.briefs import create_brief
    from app.domains.health.periods import upsert_bleed_day
    from app.domains.health.schemas import BleedDayUpsert

    selected = await seed_issue(db, sample_user.id)
    ignored = await seed_issue(db, sample_user.id, name="Nausea")
    selected_excerpt = await seed_occurrence(
        db,
        sample_user.id,
        selected.id,
        start_date=date(2026, 7, 20),
        end_date=date(2026, 7, 21),
        severity=3,
        accompanying="light sensitivity",
        things_tried="rest",
        reported_response="helped",
        source_type="journal",
        source_excerpt="Selected excerpt",
    )
    await seed_occurrence(
        db,
        sample_user.id,
        selected.id,
        start_date=date(2026, 7, 22),
        source_type="journal",
        source_excerpt="Unselected excerpt",
    )
    await seed_occurrence(
        db, sample_user.id, ignored.id, severity=8, source_excerpt="Must not appear"
    )
    await upsert_bleed_day(db, sample_user.id, BleedDayUpsert(date=date(2026, 7, 20), flow="light"))

    brief = await create_brief(
        db,
        sample_user.id,
        VisitBriefCreate(
            domain="physical",
            title="Neurology visit",
            appointment_date=date(2026, 8, 1),
            date_from=date(2026, 7, 1),
            date_to=date(2026, 7, 31),
            issue_ids=[selected.id],
            include_interventions=True,
            include_excerpts=True,
            excerpt_occurrence_ids=[selected_excerpt.id],
            help_note="Please help identify patterns.",
        ),
    )

    assert "Neurology visit" in brief.content_text
    assert "Appointment: 2026-08-01" in brief.content_text
    assert "Reason for visit: Please help identify patterns." in brief.content_text
    assert "Headache\nReported on 3 days, from 2026-07-20 to 2026-07-22." in brief.content_text
    assert "Pattern: a continuous 3-day run." in brief.content_text
    assert "Severity recorded: 3/10." in brief.content_text
    assert "Associated symptoms: light sensitivity." in brief.content_text
    assert "Tried: rest. Reported response: helped." in brief.content_text
    assert "Nausea" not in brief.content_text
    assert "Must not appear" not in brief.content_text
    assert "Selected excerpt" in brief.content_text
    assert "Unselected excerpt" not in brief.content_text
    assert "Observed run" not in brief.content_text
    assert "Period overlap" not in brief.content_text
    assert "This is patient-reported information, not a diagnosis." in brief.content_text


async def test_create_brief_excludes_one_day_occurrences_outside_the_selected_range(
    db, sample_user
):
    from app.domains.health.briefs import create_brief

    issue = await seed_issue(db, sample_user.id, name="Leg swelling")
    await seed_occurrence(db, sample_user.id, issue.id, start_date=date(2026, 7, 25), severity=8)

    brief = await create_brief(
        db,
        sample_user.id,
        VisitBriefCreate(
            domain="physical",
            date_from=date(2026, 7, 28),
            date_to=date(2026, 7, 28),
            issue_ids=[issue.id],
        ),
    )

    assert "No reports recorded in this date range." in brief.content_text
    assert "Severity recorded" not in brief.content_text


async def test_create_brief_rejects_mixed_domain_and_foreign_issue_or_image(db, sample_user):
    from app.core.models import User
    from app.domains.comments.service import create_telegram_attachment
    from app.domains.health.attachments import claim_attachments
    from app.domains.health.briefs import create_brief

    physical = await seed_issue(db, sample_user.id)
    mental = await seed_issue(db, sample_user.id, domain="mental", name="Anxiety", category="Mood")
    other = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    foreign = await seed_issue(db, other.id)
    occurrence = await seed_occurrence(db, sample_user.id, physical.id)
    attachment = await create_telegram_attachment(
        db,
        sample_user.id,
        gcs_object="users/x/image.jpg",
        mime_type="image/jpeg",
        size_bytes=1,
    )
    await claim_attachments(db, sample_user.id, occurrence.id, [attachment.id])
    foreign_occurrence = await seed_occurrence(db, other.id, foreign.id)
    foreign_attachment = await create_telegram_attachment(
        db,
        other.id,
        gcs_object="users/other/image.jpg",
        mime_type="image/jpeg",
        size_bytes=1,
    )
    await claim_attachments(db, other.id, foreign_occurrence.id, [foreign_attachment.id])

    base = dict(domain="physical", date_from=date(2026, 7, 1), date_to=date(2026, 7, 31))
    with pytest.raises(LookupError):
        await create_brief(db, sample_user.id, VisitBriefCreate(**base, issue_ids=[mental.id]))
    with pytest.raises(LookupError):
        await create_brief(db, sample_user.id, VisitBriefCreate(**base, issue_ids=[foreign.id]))
    with pytest.raises(LookupError):
        await create_brief(
            db,
            sample_user.id,
            VisitBriefCreate(
                **base,
                issue_ids=[physical.id],
                image_attachment_ids=[foreign_attachment.id],
            ),
        )
    with pytest.raises(LookupError):
        await create_brief(
            db,
            sample_user.id,
            VisitBriefCreate(
                **base,
                issue_ids=[physical.id],
                include_excerpts=True,
                excerpt_occurrence_ids=[foreign_occurrence.id],
            ),
        )


async def test_create_combined_brief_groups_selected_records_without_inferring_causation(
    db, sample_user
):
    from app.core.models import User
    from app.domains.comments.service import create_telegram_attachment
    from app.domains.health.attachments import claim_attachments
    from app.domains.health.brief_router import list_briefs_route
    from app.domains.health.briefs import create_brief

    physical = await seed_issue(db, sample_user.id, name="Headache")
    mental = await seed_issue(db, sample_user.id, domain="mental", name="Anxiety", category="Mood")
    ignored = await seed_issue(db, sample_user.id, name="Nausea")
    physical_occurrence = await seed_occurrence(
        db,
        sample_user.id,
        physical.id,
        start_date=date(2026, 7, 20),
        source_type="journal",
        source_excerpt="Headache note",
    )
    mental_occurrence = await seed_occurrence(
        db,
        sample_user.id,
        mental.id,
        start_date=date(2026, 7, 20),
        source_type="journal",
        source_excerpt="Anxiety note",
    )
    ignored_occurrence = await seed_occurrence(
        db, sample_user.id, ignored.id, source_type="journal", source_excerpt="Ignored note"
    )
    selected_attachment = await create_telegram_attachment(
        db,
        sample_user.id,
        gcs_object="users/x/selected.jpg",
        mime_type="image/jpeg",
        size_bytes=1,
    )
    ignored_attachment = await create_telegram_attachment(
        db,
        sample_user.id,
        gcs_object="users/x/ignored.jpg",
        mime_type="image/jpeg",
        size_bytes=1,
    )
    await claim_attachments(db, sample_user.id, physical_occurrence.id, [selected_attachment.id])
    await claim_attachments(db, sample_user.id, ignored_occurrence.id, [ignored_attachment.id])

    brief = await create_brief(
        db,
        sample_user.id,
        VisitBriefCreate(
            domain="combined",
            date_from=date(2026, 7, 1),
            date_to=date(2026, 7, 31),
            issue_ids=[physical.id, mental.id],
            include_excerpts=True,
            excerpt_occurrence_ids=[physical_occurrence.id, mental_occurrence.id],
            image_attachment_ids=[selected_attachment.id],
        ),
    )

    assert "Physical health" in brief.content_text
    assert "Mental health" in brief.content_text
    assert "Headache note" in brief.content_text
    assert "Anxiety note" in brief.content_text
    assert "Ignored note" not in brief.content_text
    assert "Both physical and mental concerns were recorded on 2026-07-20." in brief.content_text
    assert "caused" not in brief.content_text.lower()
    briefs = await list_briefs_route(domain="combined", current_user=sample_user, db=db)
    assert [item.id for item in briefs] == [brief.id]

    with pytest.raises(LookupError):
        await create_brief(
            db,
            sample_user.id,
            VisitBriefCreate(
                domain="combined",
                date_from=date(2026, 7, 1),
                date_to=date(2026, 7, 31),
                issue_ids=[physical.id, mental.id],
                include_excerpts=True,
                excerpt_occurrence_ids=[ignored_occurrence.id],
            ),
        )
    with pytest.raises(LookupError):
        await create_brief(
            db,
            sample_user.id,
            VisitBriefCreate(
                domain="combined",
                date_from=date(2026, 7, 1),
                date_to=date(2026, 7, 31),
                issue_ids=[physical.id, mental.id],
                image_attachment_ids=[ignored_attachment.id],
            ),
        )

    other = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    foreign = await seed_issue(db, other.id)
    with pytest.raises(LookupError):
        await create_brief(
            db,
            sample_user.id,
            VisitBriefCreate(
                domain="combined",
                date_from=date(2026, 7, 1),
                date_to=date(2026, 7, 31),
                issue_ids=[foreign.id],
            ),
        )


async def test_update_keeps_manual_text_and_regenerate_replaces_it(db, sample_user):
    from app.domains.health.briefs import create_brief, regenerate_brief, update_brief
    from app.domains.health.periods import upsert_bleed_day
    from app.domains.health.schemas import BleedDayUpsert

    issue = await seed_issue(db, sample_user.id)
    await seed_occurrence(db, sample_user.id, issue.id, start_date=date(2026, 7, 20))
    brief = await create_brief(
        db,
        sample_user.id,
        VisitBriefCreate(
            domain="physical",
            date_from=date(2026, 7, 1),
            date_to=date(2026, 7, 31),
            issue_ids=[issue.id],
            include_period_overlap=True,
        ),
    )

    await update_brief(db, sample_user.id, brief.id, VisitBriefUpdate(content_text="Doctor note"))
    await update_brief(db, sample_user.id, brief.id, VisitBriefUpdate(title="Edited title"))
    assert brief.content_text == "Doctor note"

    await upsert_bleed_day(
        db, sample_user.id, BleedDayUpsert(date=date(2026, 7, 20), flow="medium")
    )
    regenerated = await regenerate_brief(db, sample_user.id, brief.id)
    assert "Doctor note" not in regenerated.content_text
    assert (
        "Period overlap: 1 of 1 reported days overlapped with recorded bleeding"
        in regenerated.content_text
    )
