def test_task_action_schema_round_trips():
    from app.ai.schemas import TaskAction

    a = TaskAction(
        action="complete",
        target_task_id="t1",
        target_confidence=0.9,
        candidate_task_ids=["t1"],
    )
    assert a.action == "complete"
    assert a.target_confidence == 0.9


def test_task_action_comment_with_attachments():
    from app.ai.schemas import TaskAction

    a = TaskAction(
        action="comment",
        target_task_id=None,
        target_confidence=0.4,
        candidate_task_ids=["t1", "t2"],
        body="budget is 10k",
        attachment_telegram_file_ids=["AAAA"],
    )
    assert a.body == "budget is 10k"
    assert a.attachment_telegram_file_ids == ["AAAA"]
