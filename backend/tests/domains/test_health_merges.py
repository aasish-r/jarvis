from datetime import date

import pytest

from app.core.models import User
from app.domains.health.models import HealthIssue, HealthOccurrence
from app.domains.health.occurrences import find_exact_issue, summarize_issue


async def seed_merge_pair(db, user_id, *, destination_domain="physical"):
    source = HealthIssue(
        user_id=user_id,
        domain="physical",
        display_name="Migraine",
        normalized_name="migraine",
        primary_category="Pain",
    )
    destination = HealthIssue(
        user_id=user_id,
        domain=destination_domain,
        display_name="Headache",
        normalized_name="headache",
        primary_category="Pain" if destination_domain == "physical" else "Other",
    )
    db.add_all([source, destination])
    await db.flush()
    source_occurrence = HealthOccurrence(
        user_id=user_id,
        issue_id=source.id,
        start_date=date(2026, 7, 2),
        source_type="direct",
        source_excerpt="source note",
    )
    destination_occurrence = HealthOccurrence(
        user_id=user_id,
        issue_id=destination.id,
        start_date=date(2026, 7, 2),
        source_type="direct",
        source_excerpt="destination note",
    )
    db.add_all([source_occurrence, destination_occurrence])
    await db.flush()
    return source, destination, source_occurrence, destination_occurrence


async def test_merge_preserves_occurrence_issue_ids_and_adds_alias(db, sample_user):
    from app.domains.health.merges import merge_issues

    source, destination, source_occurrence, destination_occurrence = await seed_merge_pair(
        db, sample_user.id
    )
    merge = await merge_issues(
        db,
        sample_user.id,
        source.id,
        destination.id,
        canonical_name="Headache",
        primary_category="Pain",
    )

    assert source_occurrence.issue_id == source.id
    assert destination_occurrence.issue_id == destination.id
    assert source.merged_into_id == destination.id
    assert (
        await find_exact_issue(db, sample_user.id, "physical", source.display_name) == destination
    )
    assert merge.reversed_at is None
    assert (await summarize_issue(db, sample_user.id, destination)).reported_day_count == 1


async def test_merge_allows_a_canonical_name_held_by_merged_history(db, sample_user):
    from app.domains.health.merges import merge_issues

    old_source, destination, *_ = await seed_merge_pair(db, sample_user.id)
    old_source.display_name = "Legs swelling"
    old_source.normalized_name = "legs swelling"
    destination.display_name = "Legs swelling"
    destination.normalized_name = "legs swelling"
    await db.flush()
    await merge_issues(db, sample_user.id, old_source.id, destination.id, "Legs swelling", "Pain")

    new_source = HealthIssue(
        user_id=sample_user.id,
        domain="physical",
        display_name="Legs swelling a lot",
        normalized_name="legs swelling a lot",
        primary_category="Pain",
    )
    db.add(new_source)
    await db.flush()

    await merge_issues(db, sample_user.id, new_source.id, destination.id, "Legs swelling", "Pain")

    assert new_source.merged_into_id == destination.id


async def test_reverse_restores_destination_and_source(db, sample_user):
    from app.domains.health.merges import merge_issues, reverse_merge

    source, destination, *_ = await seed_merge_pair(db, sample_user.id)
    merge = await merge_issues(db, sample_user.id, source.id, destination.id, "Headache", "Pain")

    await reverse_merge(db, sample_user.id, merge.id)

    assert merge.source_issue.merged_into_id is None
    assert merge.destination_issue.display_name == merge.destination_name_before
    assert merge.reversed_at is not None
    assert await find_exact_issue(db, sample_user.id, "physical", "Migraine") == source


async def test_candidates_are_same_domain_range_clipped_and_include_recent_excerpts(
    db, sample_user
):
    from app.domains.health.merges import list_merge_candidates

    source, destination, *_ = await seed_merge_pair(db, sample_user.id)
    db.add(
        HealthOccurrence(
            user_id=sample_user.id,
            issue_id=destination.id,
            start_date=date(2026, 7, 3),
            source_type="direct",
            source_excerpt="newer note",
        )
    )
    mental = HealthIssue(
        user_id=sample_user.id,
        domain="mental",
        display_name="Stress",
        normalized_name="stress",
        primary_category="Anxiety and stress",
    )
    db.add(mental)
    await db.flush()

    candidates = await list_merge_candidates(
        db, sample_user.id, source.id, date(2026, 7, 2), date(2026, 7, 2)
    )

    assert [candidate.id for candidate in candidates] == [destination.id]
    assert candidates[0].first_reported_date == date(2026, 7, 2)
    assert candidates[0].latest_reported_date == date(2026, 7, 2)
    assert candidates[0].reported_day_count == 1
    assert candidates[0].recent_excerpts == ["newer note", "destination note"]


@pytest.mark.parametrize(
    "invalid",
    ["self", "cross_domain", "cycle", "non_root_source", "non_root_destination", "other_user"],
)
async def test_merge_rejects_invalid_roots_domains_and_ownership(db, sample_user, invalid):
    from app.domains.health.merges import merge_issues

    source, destination, *_ = await seed_merge_pair(
        db, sample_user.id, destination_domain="mental" if invalid == "cross_domain" else "physical"
    )
    if invalid == "self":
        destination = source
    elif invalid == "cycle":
        source.merged_into_id = destination.id
        destination.merged_into_id = source.id
    elif invalid == "non_root_source":
        source.merged_into_id = destination.id
    elif invalid == "non_root_destination":
        destination.merged_into_id = source.id
    elif invalid == "other_user":
        other = User(email="other@e.com", password_hash="x", name="Other")
        db.add(other)
        await db.flush()
        destination.user_id = other.id
    await db.flush()

    with pytest.raises((LookupError, ValueError)):
        await merge_issues(db, sample_user.id, source.id, destination.id, "Headache", "Pain")


async def test_reverse_rejects_out_of_order_and_preserves_each_merge_alias(db, sample_user):
    from app.domains.health.merges import merge_issues, reverse_merge

    source_a, destination, *_ = await seed_merge_pair(db, sample_user.id)
    source_b = HealthIssue(
        user_id=sample_user.id,
        domain="physical",
        display_name="Tension headache",
        normalized_name="tension headache",
        primary_category="Pain",
    )
    db.add(source_b)
    await db.flush()
    first = await merge_issues(db, sample_user.id, source_a.id, destination.id, "Headache", "Pain")
    second = await merge_issues(db, sample_user.id, source_b.id, destination.id, "Headache", "Pain")

    with pytest.raises(ValueError, match="newest"):
        await reverse_merge(db, sample_user.id, first.id)
    await reverse_merge(db, sample_user.id, second.id)

    assert await find_exact_issue(db, sample_user.id, "physical", "Tension headache") == source_b
    assert await find_exact_issue(db, sample_user.id, "physical", "Migraine") == destination
