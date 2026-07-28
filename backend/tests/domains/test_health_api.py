from datetime import date

from app.core.models import InputSource
from app.domains.comments.service import create_telegram_attachment
from app.domains.suggestions.models import Suggestion


async def _register(client, email: str) -> tuple[dict[str, str], str]:
    response = await client.post(
        "/api/auth/register",
        json={"email": email, "password": "pass", "name": email},  # pragma: allowlist secret
    )
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]["id"]


async def test_health_api_contract(client, db, fake_gcs):
    headers, user_id = await _register(client, "health-api@example.com")
    await client.put(
        "/api/profile",
        headers=headers,
        json={"sex_at_birth": "female"},
    )

    attachment = await create_telegram_attachment(
        db,
        user_id,
        gcs_object="users/health-api/image.jpg",
        mime_type="image/jpeg",
        size_bytes=1,
    )
    physical = await client.post(
        "/api/health/occurrences",
        headers=headers,
        json={
            "domain": "physical",
            "issue_name": "Headache",
            "category": "Pain",
            "start_date": "2026-07-20",
            "end_date": "2026-07-21",
            "severity": 6,
            "attachment_ids": [attachment.id],
        },
    )
    assert physical.status_code == 201, physical.text
    physical_body = physical.json()
    assert [item["attachment_id"] for item in physical_body["occurrence"]["attachments"]] == [
        attachment.id
    ]

    mental = await client.post(
        "/api/health/occurrences",
        headers=headers,
        json={
            "domain": "mental",
            "issue_name": "Anxiety",
            "category": "Anxiety and stress",
            "start_date": "2026-07-20",
        },
    )
    assert mental.status_code == 201, mental.text
    mental_body = mental.json()
    physical_issues = await client.get("/api/health/issues?domain=physical", headers=headers)
    mental_issues = await client.get("/api/health/issues?domain=mental", headers=headers)
    assert [item["id"] for item in physical_issues.json()] == [physical_body["issue"]["id"]]
    assert [item["id"] for item in mental_issues.json()] == [mental_body["issue"]["id"]]

    migraine = await client.post(
        "/api/health/occurrences",
        headers=headers,
        json={
            "domain": "physical",
            "issue_name": "Migraine",
            "category": "Pain",
            "start_date": "2026-07-22",
            "merge_resolution": "separate",
        },
    )
    assert migraine.status_code == 201, migraine.text
    merged = await client.post(
        f"/api/health/issues/{migraine.json()['issue']['id']}/merge",
        headers=headers,
        json={
            "destination_issue_id": physical_body["issue"]["id"],
            "canonical_name": "Headache",
            "primary_category": "Pain",
        },
    )
    assert merged.status_code == 200, merged.text
    assert (
        await client.post(f"/api/health/merges/{merged.json()['id']}/reverse", headers=headers)
    ).status_code == 200

    day = "2026-07-20"
    assert (
        await client.put(
            f"/api/health/period/{day}", headers=headers, json={"date": day, "flow": "light"}
        )
    ).status_code == 200
    overlap = await client.get(
        f"/api/health/issues/{physical_body['issue']['id']}", headers=headers
    )
    assert overlap.json()["period_overlap"]["overlap_days"] == 1
    assert (
        await client.put(
            f"/api/health/period/{day}", headers=headers, json={"date": day, "flow": "heavy"}
        )
    ).status_code == 200
    assert (await client.delete(f"/api/health/period/{day}", headers=headers)).status_code == 200
    overlap = await client.get(
        f"/api/health/issues/{physical_body['issue']['id']}", headers=headers
    )
    assert overlap.json()["period_overlap"]["overlap_days"] == 0

    source = InputSource(user_id=user_id, type="journal", content="Anxious", date=date(2026, 7, 23))
    db.add(source)
    await db.flush()
    suggestion = Suggestion(
        user_id=user_id,
        input_source_id=source.id,
        type="mental_health_issue",
        body_text="Anxiety",
        parsed_data={"source_excerpt": "Anxious"},
    )
    db.add(suggestion)
    await db.flush()
    confirm_payload = {
        "domain": "mental",
        "issue_id": mental_body["issue"]["id"],
        "category": "Anxiety and stress",
    }
    confirmed = await client.post(
        f"/api/health/suggestions/{suggestion.id}/confirm", headers=headers, json=confirm_payload
    )
    assert confirmed.status_code == 200, confirmed.text
    assert (
        await client.post(
            f"/api/health/suggestions/{suggestion.id}/confirm",
            headers=headers,
            json=confirm_payload,
        )
    ).status_code == 200

    brief = await client.post(
        "/api/health/briefs",
        headers=headers,
        json={
            "domain": "physical",
            "title": "Neurology",
            "date_from": "2026-07-01",
            "date_to": "2026-07-31",
            "issue_ids": [physical_body["issue"]["id"]],
            "image_attachment_ids": [attachment.id],
        },
    )
    assert brief.status_code == 201, brief.text
    brief_id = brief.json()["id"]
    edited = await client.patch(
        f"/api/health/briefs/{brief_id}", headers=headers, json={"content_text": "Doctor note"}
    )
    assert edited.json()["content_text"] == "Doctor note"
    regenerated = await client.post(f"/api/health/briefs/{brief_id}/regenerate", headers=headers)
    assert regenerated.status_code == 200 and regenerated.json()["content_text"] != "Doctor note"

    other_headers, _ = await _register(client, "other-health-api@example.com")
    assert (
        await client.get(
            f"/api/health/issues/{physical_body['issue']['id']}", headers=other_headers
        )
    ).status_code == 404
    assert (
        await client.get(
            f"/api/comments/attachments/{attachment.id}/view-url", headers=other_headers
        )
    ).status_code == 404
