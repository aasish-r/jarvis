"""Capability tests for the comments-over-notes surface (ADR-0053).

A Comment annotates its parent — a task or a note. The Assistant gets the note
half here: read a note's comments and add one, resolving the note by id or by
title/list with ``notes.search`` semantics. The write is reversible through the
hidden ``notes.delete_comment`` Capability, so undo is the exact inverse.
"""

from datetime import date

import pytest

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext, PermissionScope
from app.ai.capabilities.notes import SearchNotesInput
from app.ai.capabilities.notes_comments import (
    CommentOnNoteInput,
    DeleteNoteCommentInput,
    ReadNoteCommentsInput,
)
from app.domains.comments import service as comments_service
from app.domains.notes import service as notes_service

NOTE_COMMENT_CAPABILITIES = ("notes.comments", "notes.comment", "notes.delete_comment")


def _context(db, user):
    return CapabilityContext(db=db, user_id=user.id, today=date.today())


async def _note(db, user, *, list_name="Ideas", title="Grow medicinal plants"):
    note_list = await notes_service.create_note_list(db, user.id, list_name)
    return await notes_service.create_note(db, user.id, {"list_id": note_list.id, "title": title})


async def _other_user(db):
    from app.core.models import User

    user = User(email="other@e.com", password_hash="x", name="Other")
    db.add(user)
    await db.flush()
    return user


async def _apply_undo(db, user, result):
    registry = build_default_registry()
    capability = registry.get(result.undo.capability)
    assert capability is not None
    assert capability.hidden, f"{capability.name} must stay hidden (undo only)"
    params = capability.input_schema.model_validate(result.undo.params)
    return await capability.run(_context(db, user), params)


def test_every_note_comment_capability_is_registered_with_the_right_scope():
    registry = build_default_registry()

    for name in NOTE_COMMENT_CAPABILITIES:
        assert registry.get(name) is not None, name

    assert registry.get("notes.comments").permission_scope is PermissionScope.read
    assert registry.get("notes.comment").permission_scope is PermissionScope.write
    assert registry.get("notes.delete_comment").permission_scope is PermissionScope.write

    # The read and the write are discoverable; the delete is undo-only.
    assert registry.get("notes.comments").hidden is False
    assert registry.get("notes.comment").hidden is False
    assert registry.get("notes.comments").core is False
    assert registry.get("notes.comment").core is False
    assert registry.get("notes.delete_comment").hidden is True


async def test_read_returns_the_note_summary_and_its_comments(db, sample_user):
    note = await _note(db, sample_user, list_name="Date notes", title="Pottery class")
    await comments_service.create_comment(
        db, sample_user.id, body="Walk in the park", attachment_ids=[], note_id=note.id
    )
    attachment = await comments_service.create_detached_attachment(
        db,
        sample_user.id,
        gcs_object="users/u/comments/a/photo.jpg",
        mime_type="image/jpeg",
        size_bytes=10,
    )
    await comments_service.create_comment(
        db,
        sample_user.id,
        body="A photo of the studio",
        attachment_ids=[attachment.id],
        note_id=note.id,
    )

    capability = build_default_registry().get("notes.comments")
    result = await capability.run(_context(db, sample_user), ReadNoteCommentsInput(note_id=note.id))

    assert result.output["matched"] is True
    assert result.output["note"]["id"] == note.id
    assert result.output["note"]["title"] == "Pottery class"
    assert result.output["note"]["list_name"] == "Date notes"
    bodies = {comment["body"]: comment for comment in result.output["comments"]}
    assert set(bodies) == {"Walk in the park", "A photo of the studio"}
    assert bodies["Walk in the park"]["has_attachments"] is False
    assert bodies["A photo of the studio"]["has_attachments"] is True
    assert bodies["Walk in the park"]["source"] == "web"
    assert bodies["Walk in the park"]["created_at"]


async def test_read_resolves_a_note_by_title_or_by_list(db, sample_user):
    note = await _note(db, sample_user, list_name="Gifts", title="Espresso machine")

    capability = build_default_registry().get("notes.comments")

    by_title = await capability.run(
        _context(db, sample_user), ReadNoteCommentsInput(title="espresso")
    )
    by_list = await capability.run(_context(db, sample_user), ReadNoteCommentsInput(list="Gifts"))
    unknown = await capability.run(
        _context(db, sample_user), ReadNoteCommentsInput(title="nothing like this")
    )

    assert by_title.output["matched"] is True
    assert by_title.output["note"]["id"] == note.id
    assert by_list.output["matched"] is True
    assert by_list.output["note"]["id"] == note.id
    assert unknown.output["matched"] is False
    assert unknown.output["comments"] == []


async def test_an_ambiguous_title_returns_candidates_not_a_guess(db, sample_user):
    note_list = await notes_service.create_note_list(db, sample_user.id, "Classes")
    for title in ("Pottery class", "Yoga class"):
        await notes_service.create_note(
            db, sample_user.id, {"list_id": note_list.id, "title": title}
        )

    capability = build_default_registry().get("notes.comments")
    result = await capability.run(_context(db, sample_user), ReadNoteCommentsInput(title="class"))

    assert result.output["matched"] is False
    assert {note["title"] for note in result.output["candidates"]} == {
        "Pottery class",
        "Yoga class",
    }


async def test_a_note_summary_carries_the_comment_count_for_the_pane_chip(db, sample_user):
    note = await _note(db, sample_user, list_name="Date notes", title="Pottery class")
    await comments_service.create_comment(
        db, sample_user.id, body="Loved it", attachment_ids=[], note_id=note.id
    )

    context = _context(db, sample_user)
    registry = build_default_registry()
    comments_result = await registry.get("notes.comments").run(
        context, ReadNoteCommentsInput(note_id=note.id)
    )
    search_result = await registry.get("notes.search").run(
        context, SearchNotesInput(query="Pottery")
    )

    assert comments_result.output["note"]["comment_count"] == 1
    assert search_result.output["notes"][0]["comment_count"] == 1


async def test_comment_on_a_note_applies_immediately_and_is_undoable(db, sample_user):
    note = await _note(db, sample_user, list_name="Career ideas", title="Create content")

    capability = build_default_registry().get("notes.comment")
    result = await capability.run(
        _context(db, sample_user),
        CommentOnNoteInput(body="Try a weekly newsletter first", title="Create content"),
    )

    assert result.output["note_id"] == note.id
    assert result.output["note_title"] == "Create content"
    assert result.output["body"] == "Try a weekly newsletter first"
    assert result.undo is not None
    assert result.undo.capability == "notes.delete_comment"

    comments = await comments_service.list_comments(db, sample_user.id, note_id=note.id)
    assert [comment.body for comment in comments] == ["Try a weekly newsletter first"]
    assert comments[0].source == "ai"
    assert result.undo.params == {"comment_id": comments[0].id}


async def test_the_hidden_delete_comment_undo_is_the_exact_inverse(db, sample_user):
    note = await _note(db, sample_user)
    capability = build_default_registry().get("notes.comment")
    result = await capability.run(
        _context(db, sample_user), CommentOnNoteInput(body="Maybe", note_id=note.id)
    )

    undo_result = await _apply_undo(db, sample_user, result)

    assert undo_result.output["deleted"] is True
    assert await comments_service.list_comments(db, sample_user.id, note_id=note.id) == []


async def test_commenting_on_an_ambiguous_title_saves_nothing(db, sample_user):
    note_list = await notes_service.create_note_list(db, sample_user.id, "Classes")
    for title in ("Pottery class", "Yoga class"):
        await notes_service.create_note(
            db, sample_user.id, {"list_id": note_list.id, "title": title}
        )

    capability = build_default_registry().get("notes.comment")
    result = await capability.run(
        _context(db, sample_user), CommentOnNoteInput(body="Fun", title="class")
    )

    assert result.output["needs_clarification"] is True
    assert "Which note do you mean?" in result.output["question"]
    assert result.undo is None
    for title in ("Pottery class", "Yoga class"):
        note = next(
            n
            for n in await notes_service.list_notes(db, sample_user.id, query=title)
            if n.title == title
        )
        assert await comments_service.list_comments(db, sample_user.id, note_id=note.id) == []


async def test_commenting_on_a_note_that_does_not_exist_saves_nothing(db, sample_user):
    capability = build_default_registry().get("notes.comment")

    result = await capability.run(
        _context(db, sample_user), CommentOnNoteInput(body="Fun", title="nothing like this")
    )

    assert result.output["needs_clarification"] is True
    assert "couldn't find that note" in result.output["question"]
    assert result.undo is None


async def test_another_users_note_is_never_resolved_owned_or_commented_on(db, sample_user):
    other = await _other_user(db)
    other_note = await _note(db, other, list_name="Their ideas", title="Their note")

    read = build_default_registry().get("notes.comments")
    read_result = await read.run(
        _context(db, sample_user), ReadNoteCommentsInput(note_id=other_note.id)
    )
    write = build_default_registry().get("notes.comment")
    write_result = await write.run(
        _context(db, sample_user),
        CommentOnNoteInput(body="Hijacked", note_id=other_note.id),
    )

    assert read_result.output["matched"] is False
    assert write_result.output["needs_clarification"] is True
    assert await comments_service.list_comments(db, other.id, note_id=other_note.id) == []


async def test_another_users_comment_cannot_be_deleted_by_undo(db, sample_user):
    other = await _other_user(db)
    other_note = await _note(db, other)
    capability = build_default_registry().get("notes.comment")
    comment_result = await capability.run(
        _context(db, other), CommentOnNoteInput(body="Mine", note_id=other_note.id)
    )
    comment_id = comment_result.output["comment_id"]

    delete = build_default_registry().get("notes.delete_comment")
    with pytest.raises(LookupError):
        await delete.run(_context(db, sample_user), DeleteNoteCommentInput(comment_id=comment_id))

    comments = await comments_service.list_comments(db, other.id, note_id=other_note.id)
    assert [comment.id for comment in comments] == [comment_id]
