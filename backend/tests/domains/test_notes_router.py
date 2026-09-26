"""REST router tests for the notes domain."""

import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "notes@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "Notes",
        },
    )
    token = res.json()["token"]
    return {"Authorization": f"Bearer {token}"}


async def _register(client, email):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "secret123",  # pragma: allowlist secret
            "name": email,
        },
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def _create_list(client, headers, name="Date notes", description=""):
    return await client.post(
        "/api/notes/lists", headers=headers, json={"name": name, "description": description}
    )


async def _create_note(client, headers, list_id, title, **extra):
    return await client.post(
        "/api/notes", headers=headers, json={"list_id": list_id, "title": title, **extra}
    )


async def test_create_list_happy_path(client, auth_headers):
    response = await _create_list(client, auth_headers)

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["name"] == "Date notes"
    assert data["note_count"] == 0
    assert data["linked_tasks"] == []
    assert response.headers.get("x-data-effects") == "notes"


async def test_create_list_rejects_blank_and_duplicate_names(client, auth_headers):
    blank = await _create_list(client, auth_headers, name="   ")
    assert blank.status_code == 400

    await _create_list(client, auth_headers, name="Date notes")
    duplicate = await _create_list(client, auth_headers, name="date NOTES")
    assert duplicate.status_code == 400


async def test_list_lists_with_counts_and_links(client, auth_headers):
    created = await _create_list(client, auth_headers)
    list_id = created.json()["id"]
    await _create_note(client, auth_headers, list_id, "Pottery class")
    task = await client.post("/api/tasks", headers=auth_headers, json={"title": "Wedding planning"})
    await client.post(
        f"/api/notes/lists/{list_id}/tasks",
        headers=auth_headers,
        json={"task_id": task.json()["id"]},
    )

    response = await client.get("/api/notes/lists", headers=auth_headers)

    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["note_count"] == 1
    assert data[0]["linked_tasks"] == [{"id": task.json()["id"], "title": "Wedding planning"}]


async def test_update_and_delete_list(client, auth_headers):
    created = await _create_list(client, auth_headers)
    list_id = created.json()["id"]

    patched = await client.patch(
        f"/api/notes/lists/{list_id}",
        headers=auth_headers,
        json={"name": "Dates", "description": "Things to do"},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["name"] == "Dates"

    deleted = await client.delete(f"/api/notes/lists/{list_id}", headers=auth_headers)
    assert deleted.status_code == 204
    assert deleted.headers.get("x-data-effects") == "notes"

    listing = await client.get("/api/notes/lists", headers=auth_headers)
    assert listing.json() == []


async def test_update_list_rejects_blank_and_duplicate(client, auth_headers):
    await _create_list(client, auth_headers, name="Gifts")
    created = await _create_list(client, auth_headers, name="Date notes")
    list_id = created.json()["id"]

    blank = await client.patch(
        f"/api/notes/lists/{list_id}", headers=auth_headers, json={"name": " "}
    )
    assert blank.status_code == 400
    duplicate = await client.patch(
        f"/api/notes/lists/{list_id}", headers=auth_headers, json={"name": "gifts"}
    )
    assert duplicate.status_code == 400


async def test_create_note_happy_path_and_validation(client, auth_headers):
    created = await _create_list(client, auth_headers)
    list_id = created.json()["id"]

    response = await _create_note(
        client, auth_headers, list_id, "Pottery class", body="Lavelle Road", is_favourite=True
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["title"] == "Pottery class"
    assert data["list_name"] == "Date notes"
    assert data["is_favourite"] is True
    assert response.headers.get("x-data-effects") == "notes"

    blank = await _create_note(client, auth_headers, list_id, "   ")
    assert blank.status_code == 400

    unknown = await _create_note(client, auth_headers, "nope", "Orphan")
    assert unknown.status_code == 404


async def test_list_notes_filters_and_ranking(client, auth_headers):
    created = await _create_list(client, auth_headers)
    list_id = created.json()["id"]
    await _create_note(client, auth_headers, list_id, "Ordinary")
    await _create_note(client, auth_headers, list_id, "Pottery class", is_favourite=True)

    all_notes = await client.get("/api/notes", headers=auth_headers)
    assert [i["title"] for i in all_notes.json()] == ["Pottery class", "Ordinary"]

    favourites = await client.get("/api/notes?favourites_only=true", headers=auth_headers)
    assert [i["title"] for i in favourites.json()] == ["Pottery class"]

    searched = await client.get("/api/notes?q=pottery", headers=auth_headers)
    assert [i["title"] for i in searched.json()] == ["Pottery class"]

    scoped = await client.get(f"/api/notes?list_id={list_id}", headers=auth_headers)
    assert len(scoped.json()) == 2


async def test_list_notes_rejects_a_foreign_list_filter(client, auth_headers):
    _, other = await _two_users(client)
    theirs = await _create_list(client, other, name="Their list")

    response = await client.get(f"/api/notes?list_id={theirs.json()['id']}", headers=auth_headers)
    assert response.status_code == 404


async def test_update_and_delete_note(client, auth_headers):
    created = await _create_list(client, auth_headers)
    list_id = created.json()["id"]
    note = await _create_note(client, auth_headers, list_id, "Pottery class")
    note_id = note.json()["id"]

    patched = await client.patch(
        f"/api/notes/{note_id}",
        headers=auth_headers,
        json={"title": "Pottery workshop", "is_favourite": True},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["title"] == "Pottery workshop"
    assert patched.json()["is_favourite"] is True

    blank = await client.patch(f"/api/notes/{note_id}", headers=auth_headers, json={"title": " "})
    assert blank.status_code == 400

    deleted = await client.delete(f"/api/notes/{note_id}", headers=auth_headers)
    assert deleted.status_code == 204
    assert deleted.headers.get("x-data-effects") == "notes"


async def test_update_note_rejects_unknown_list(client, auth_headers):
    created = await _create_list(client, auth_headers)
    note = await _create_note(client, auth_headers, created.json()["id"], "Pottery class")

    response = await client.patch(
        f"/api/notes/{note.json()['id']}", headers=auth_headers, json={"list_id": "nope"}
    )
    assert response.status_code == 404


async def test_create_and_update_note_tags(client, auth_headers):
    created = await _create_list(client, auth_headers)
    list_id = created.json()["id"]

    note = await _create_note(
        client, auth_headers, list_id, "Pottery class", tags=[" tried ", "", "GOOD", "good"]
    )
    assert note.status_code == 200, note.text
    assert note.json()["tags"] == ["tried", "GOOD"]
    note_id = note.json()["id"]

    patched = await client.patch(
        f"/api/notes/{note_id}",
        headers=auth_headers,
        json={"tags": ["good", "finished"]},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["tags"] == ["good", "finished"]

    untouched = await client.patch(
        f"/api/notes/{note_id}", headers=auth_headers, json={"title": "Renamed"}
    )
    assert untouched.json()["tags"] == ["good", "finished"]

    cleared = await client.patch(f"/api/notes/{note_id}", headers=auth_headers, json={"tags": []})
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["tags"] == []


async def test_create_note_rejects_overlong_tags(client, auth_headers):
    created = await _create_list(client, auth_headers)

    response = await _create_note(
        client, auth_headers, created.json()["id"], "Pottery", tags=["x" * 51]
    )

    assert response.status_code == 400


async def test_list_notes_filters_by_repeated_tag_query(client, auth_headers):
    created = await _create_list(client, auth_headers)
    list_id = created.json()["id"]
    await _create_note(client, auth_headers, list_id, "Both", tags=["tried", "good"])
    await _create_note(client, auth_headers, list_id, "Only tried", tags=["tried"])
    await _create_note(client, auth_headers, list_id, "Only good", tags=["good"])

    one = await client.get("/api/notes?tag=tried", headers=auth_headers)
    assert one.status_code == 200, one.text
    assert {note["title"] for note in one.json()} == {"Both", "Only tried"}

    both = await client.get("/api/notes?tag=tried&tag=good", headers=auth_headers)
    assert both.status_code == 200, both.text
    assert [note["title"] for note in both.json()] == ["Both"]

    folded = await client.get("/api/notes?tag=GOOD", headers=auth_headers)
    assert {note["title"] for note in folded.json()} == {"Both", "Only good"}


async def test_list_tags_returns_the_vocabulary(client, auth_headers):
    created = await _create_list(client, auth_headers)
    list_id = created.json()["id"]
    await _create_note(client, auth_headers, list_id, "Ramen", tags=["Tried", "good"])
    await _create_note(client, auth_headers, list_id, "Pho", tags=["tried"])
    await _create_note(client, auth_headers, list_id, "Udon", tags=["tried"])

    response = await client.get("/api/notes/tags", headers=auth_headers)

    assert response.status_code == 200, response.text
    assert response.json() == [
        {"tag": "tried", "count": 3},
        {"tag": "good", "count": 1},
    ]


async def test_list_tags_is_user_scoped(client, auth_headers):
    _, other = await _two_users(client)
    created = await _create_list(client, other, name="Their list")
    await _create_note(client, other, created.json()["id"], "Theirs", tags=["secret"])

    response = await client.get("/api/notes/tags", headers=auth_headers)

    assert response.status_code == 200, response.text
    assert response.json() == []


async def test_link_and_unlink_task(client, auth_headers):
    created = await _create_list(client, auth_headers)
    list_id = created.json()["id"]
    task = await client.post("/api/tasks", headers=auth_headers, json={"title": "Planning"})
    task_id = task.json()["id"]

    linked = await client.post(
        f"/api/notes/lists/{list_id}/tasks", headers=auth_headers, json={"task_id": task_id}
    )
    assert linked.status_code == 204
    assert linked.headers.get("x-data-effects") == "notes"

    listing = await client.get("/api/notes/lists", headers=auth_headers)
    assert listing.json()[0]["linked_tasks"] == [{"id": task_id, "title": "Planning"}]

    unlinked = await client.delete(
        f"/api/notes/lists/{list_id}/tasks/{task_id}", headers=auth_headers
    )
    assert unlinked.status_code == 204

    listing = await client.get("/api/notes/lists", headers=auth_headers)
    assert listing.json()[0]["linked_tasks"] == []


async def test_link_task_rejects_an_unknown_task(client, auth_headers):
    created = await _create_list(client, auth_headers)

    response = await client.post(
        f"/api/notes/lists/{created.json()['id']}/tasks",
        headers=auth_headers,
        json={"task_id": "nope"},
    )
    assert response.status_code == 404


async def _two_users(client):
    first = await _register(client, "notes-one@example.com")
    second = await _register(client, "notes-two@example.com")
    return first, second


async def test_foreign_ids_are_404(client):
    first, second = await _two_users(client)
    created = await _create_list(client, first)
    list_id = created.json()["id"]
    note = await _create_note(client, first, list_id, "Pottery class")
    note_id = note.json()["id"]

    assert (
        await client.patch(f"/api/notes/lists/{list_id}", headers=second, json={"name": "Not mine"})
    ).status_code == 404
    assert (await client.delete(f"/api/notes/lists/{list_id}", headers=second)).status_code == 404
    assert (
        await client.patch(f"/api/notes/{note_id}", headers=second, json={"title": "Not mine"})
    ).status_code == 404
    assert (await client.delete(f"/api/notes/{note_id}", headers=second)).status_code == 404
    assert (
        await client.post(
            f"/api/notes/lists/{list_id}/tasks", headers=second, json={"task_id": "x"}
        )
    ).status_code == 404
