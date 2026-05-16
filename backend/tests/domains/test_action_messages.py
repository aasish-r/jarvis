def test_format_complete():
    from app.domains.telegram.action_messages import format_action_confirmation

    msg = format_action_confirmation({"action": "complete", "title": "Pick up dry cleaning"})
    assert "Pick up dry cleaning" in msg
    assert "✓" in msg or "Marked done" in msg


def test_format_comment_with_attachments():
    from app.domains.telegram.action_messages import format_action_confirmation

    msg = format_action_confirmation(
        {
            "action": "comment",
            "title": "Pick up dry cleaning",
            "comment_id": "x",
            "attachment_count": 2,
        }
    )
    assert "📎" in msg
    assert "Pick up dry cleaning" in msg
