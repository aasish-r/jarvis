"""#557 T3: the pause on the server — context, recording, reply and themes.

Behaviour at the API (the device-token routes) and at the theme read and the
consolidation job. The model is always faked: ``app.domains.mental.pause`` and
``app.domains.mental.pause_themes`` resolve their client through
``get_llm_client``, which these tests replace.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, select

from app.ai.focus_pause import PauseReplyDraft, ThemeMerge, ThemeMerges
from app.core import scheduler as scheduler_module
from app.core.auth.service import create_token
from app.core.time import local_day_window_utc, user_tz, week_span
from app.core.time import now as user_now
from app.core.time import today as user_today
from app.domains.coaching.review_models import CoachBehaviourContract
from app.domains.mental import pause as pause_module
from app.domains.mental import pause_themes
from app.domains.mental.models import FocusPause
from app.domains.planner.models import TimeBlock
from app.domains.tasks.models import Task
from app.domains.wellbeing.models import WellbeingDevice, WellbeingTrackedDomain

INSTAGRAM = "com.instagram.android"


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _pair_device(client, user_id: str) -> dict[str, str]:
    code = (await client.post("/api/wellbeing/link", headers=_headers(user_id))).json()["code"]
    exchange = await client.post(
        "/api/wellbeing/exchange", json={"code": code, "device_name": "Pixel"}
    )
    return {"Authorization": f"Bearer {exchange.json()['token']}"}


async def _block(db, user_id: str, *, start_min: int, end_min: int | None, **fields) -> TimeBlock:
    now = datetime.now(UTC)
    block = TimeBlock(
        user_id=user_id,
        title=fields.pop("title", "Write the Q4 plan"),
        block_type=fields.pop("block_type", "focus"),
        source="manual",
        starts_at=now + timedelta(minutes=start_min),
        ends_at=now + timedelta(minutes=end_min) if end_min is not None else None,
        status=fields.pop("status", "planned"),
        **fields,
    )
    db.add(block)
    await db.flush()
    return block


async def _midday(db, user) -> None:
    """Put the owner's clock near local noon so blocks an hour or two away stay
    on today (the context lists today's windows; the default IST day ends at
    18:30 UTC, which made these tests fail in the evening)."""
    offset = (12 - datetime.now(UTC).hour) % 24
    if offset > 14:
        offset -= 24
    user.timezone = f"Etc/GMT{-offset:+d}" if offset else "UTC"
    await db.flush()


async def _track(db, user_id: str, **fields) -> WellbeingTrackedDomain:
    item = WellbeingTrackedDomain(user_id=user_id, **fields)
    db.add(item)
    await db.flush()
    return item


class FakeReplyLLM:
    """Answers the reply prompt with a fixed draft (or raises, or stalls)."""

    def __init__(self, draft: PauseReplyDraft | None = None, *, error=None, delay=0.0):
        self.draft = draft or PauseReplyDraft(
            headline="Write the three headings you already know",
            body="Start with the smallest one; the rest will follow.",
            theme="not sure how to start",
            reason="unclear",
        )
        self.error = error
        self.delay = delay
        self.calls: list[dict] = []

    async def complete(self, prompt, response_model=None, system_prompt=None, **_):
        self.calls.append({"prompt": prompt, "system": system_prompt, "model": response_model})
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error is not None:
            raise self.error
        return self.draft


@pytest.fixture
def reply_llm(monkeypatch):
    llm = FakeReplyLLM()
    monkeypatch.setattr(pause_module, "get_llm_client", lambda *a, **k: llm)
    return llm


async def _pauses(db, user_id: str) -> list[FocusPause]:
    return list(
        (
            await db.execute(
                select(FocusPause)
                .where(FocusPause.user_id == user_id)
                .order_by(FocusPause.occurred_at)
            )
        )
        .scalars()
        .all()
    )


# --- context (AC7, AC8, AC9, AC19) ---------------------------------------------------


async def test_context_with_no_block_running_says_so(client, db, sample_user):
    device = await _pair_device(client, sample_user.id)
    await _midday(db, sample_user)
    await _block(db, sample_user.id, start_min=60, end_min=120, title="Later block")
    await _block(db, sample_user.id, start_min=-10, end_min=30, block_type="meeting")
    await _block(db, sample_user.id, start_min=-10, end_min=30, status="done")
    await _block(db, sample_user.id, start_min=-10, end_min=30, status="cancelled")

    res = await client.get("/api/mental/pause/context", headers=device)

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["running"] is None
    assert body["minutes_left"] is None
    # The later window is still listed so a device can decide offline (unless,
    # late in the owner's evening, it starts after local midnight).
    local_now = await user_now(db, sample_user.id)
    later_is_today = (local_now + timedelta(minutes=60)).date() == local_now.date()
    expected = ["Later block"] if later_is_today else []
    assert [w["title"] for w in body["windows"]] == expected
    assert body["open_minutes"] == 5


async def test_context_names_the_running_planned_block_and_minutes_left(client, db, sample_user):
    device = await _pair_device(client, sample_user.id)
    await _midday(db, sample_user)
    running = await _block(db, sample_user.id, start_min=-20, end_min=25)
    later = await _block(db, sample_user.id, start_min=90, end_min=150, title="Reply to Arun")
    await _block(db, sample_user.id, start_min=-120, end_min=-60, title="Already over")

    body = (await client.get("/api/mental/pause/context", headers=device)).json()

    assert body["running"]["time_block_id"] == running.id
    assert body["running"]["title"] == "Write the Q4 plan"
    assert body["running"]["source"] == "planned"
    assert body["minutes_left"] in {25, 26}
    # The context lists today's windows only: late in the owner's evening the
    # later block starts after local midnight and is tomorrow's.
    local_now = await user_now(db, sample_user.id)
    later_is_today = (local_now + timedelta(minutes=90)).date() == local_now.date()
    expected = [running.id, later.id] if later_is_today else [running.id]
    assert [w["time_block_id"] for w in body["windows"]] == expected


async def test_context_treats_a_started_focus_session_as_running(client, db, sample_user):
    device = await _pair_device(client, sample_user.id)
    session = await _block(
        db, sample_user.id, start_min=-5, end_min=None, status="in_progress", title="Focus session"
    )

    body = (await client.get("/api/mental/pause/context", headers=device)).json()

    assert body["running"]["time_block_id"] == session.id
    assert body["running"]["source"] == "session"
    # A session's end is unknown: a rolling window ahead, and no countdown.
    ends = datetime.fromisoformat(body["running"]["ends_at"])
    now = datetime.fromisoformat(body["now"])
    assert timedelta(minutes=59) <= ends - now <= timedelta(minutes=61)
    assert body["minutes_left"] is None


async def test_a_session_past_its_planned_length_still_runs_until_finished(client, db, sample_user):
    """#577: a session started with a length stays the running one until Finish."""
    device = await _pair_device(client, sample_user.id)
    session = await _block(
        db, sample_user.id, start_min=-40, end_min=-15, status="in_progress", title="Focus session"
    )

    body = (await client.get("/api/mental/pause/context", headers=device)).json()

    assert body["running"]["time_block_id"] == session.id
    assert body["running"]["source"] == "session"
    ends = datetime.fromisoformat(body["running"]["ends_at"])
    assert ends > datetime.fromisoformat(body["now"])


async def test_context_carries_this_weeks_change_from_last_weeks_review(client, db, sample_user):
    device = await _pair_device(client, sample_user.id)
    monday, _ = week_span(await user_today(db, sample_user.id))
    for week_start, behaviour in (
        (monday - timedelta(days=14), "An older change"),
        (monday - timedelta(days=7), "Phone in the drawer for afternoon blocks"),
    ):
        db.add(
            CoachBehaviourContract(
                user_id=sample_user.id,
                week_start=week_start,
                behaviour=behaviour,
                anchor="After lunch",
                bad_day_minimum="Ten minutes",
                if_then="If I reach for it, then I put it back",
            )
        )
    await db.flush()

    body = (await client.get("/api/mental/pause/context", headers=device)).json()

    assert body["change"] == "Phone in the drawer for afternoon blocks"


async def test_context_has_no_change_when_none_was_set(client, db, sample_user):
    device = await _pair_device(client, sample_user.id)

    body = (await client.get("/api/mental/pause/context", headers=device)).json()

    assert body["change"] is None
    assert body["shortcuts"] == []


async def test_only_items_with_pause_on_and_not_work_pause(client, db, sample_user):
    device = await _pair_device(client, sample_user.id)
    # Pairing seeds the default tracked list; start from a known one.
    await db.execute(delete(WellbeingTrackedDomain))
    await _track(db, sample_user.id, kind="android", app_package=INSTAGRAM, category="social")
    await _track(db, sample_user.id, kind="web", domain="reddit.com", category="social")
    await _track(
        db,
        sample_user.id,
        kind="web",
        domain="youtube.com",
        category="entertainment",
        pause_enabled=False,
    )
    await _track(db, sample_user.id, kind="web", domain="github.com", category="professional")
    await _track(db, sample_user.id, kind="web", domain="news.com", category="news", enabled=False)

    body = (await client.get("/api/mental/pause/context", headers=device)).json()

    pauses = {(row["domain"] or row["app_package"]): row["pauses"] for row in body["tracked"]}
    assert pauses == {
        INSTAGRAM: True,
        "reddit.com": True,
        "youtube.com": False,
        "github.com": False,
    }
    labels = {row["app_package"]: row["label"] for row in body["tracked"] if row["app_package"]}
    assert labels[INSTAGRAM] == "Instagram"


async def test_shortcuts_are_the_most_used_recent_themes_in_the_owners_words(
    client, db, sample_user
):
    device = await _pair_device(client, sample_user.id)
    device_row = (await db.execute(select(WellbeingDevice))).scalar_one()
    now = datetime.now(UTC).replace(tzinfo=None)
    counts = {
        "not sure how to start": 4,
        "Bored of the spreadsheet": 3,
        "waiting on Arun": 2,
        "checking the score": 1,
    }
    for theme, count in counts.items():
        for index in range(count):
            db.add(
                FocusPause(
                    user_id=sample_user.id,
                    device_id=device_row.id,
                    occurred_at=now - timedelta(hours=index + 1),
                    platform="android",
                    app_package=INSTAGRAM,
                    outcome="answered",
                    answer=theme,
                    theme=theme,
                )
            )
    # Old answers do not count, however many.
    for index in range(6):
        db.add(
            FocusPause(
                user_id=sample_user.id,
                device_id=device_row.id,
                occurred_at=now - timedelta(days=20, hours=index),
                platform="android",
                app_package=INSTAGRAM,
                outcome="answered",
                answer="an old reason",
                theme="an old reason",
            )
        )
    await db.flush()

    body = (await client.get("/api/mental/pause/context", headers=device)).json()

    assert body["shortcuts"] == [
        "not sure how to start",
        "Bored of the spreadsheet",
        "waiting on Arun",
    ]


async def test_context_needs_a_device_token(client, sample_user):
    res = await client.get("/api/mental/pause/context", headers=_headers(sample_user.id))

    assert res.status_code == 401


# --- recording (AC10, AC11) ----------------------------------------------------------


async def test_back_and_skip_are_recorded_without_a_model_call(client, db, sample_user, reply_llm):
    device = await _pair_device(client, sample_user.id)
    block = await _block(db, sample_user.id, start_min=-10, end_min=40)

    back = await client.post(
        "/api/mental/pause",
        headers=device,
        json={"outcome": "back", "platform": "android", "app_package": INSTAGRAM},
    )
    skip = await client.post(
        "/api/mental/pause",
        headers=device,
        json={"outcome": "skip", "platform": "web", "domain": "Reddit.com"},
    )

    assert back.status_code == 200, back.text
    assert back.json() == {
        "id": back.json()["id"],
        "outcome": "back",
        "reply": None,
        "theme": None,
        "open_minutes": 5,
    }
    assert skip.json()["outcome"] == "skip"
    assert reply_llm.calls == []
    rows = await _pauses(db, sample_user.id)
    assert [(row.outcome, row.time_block_id) for row in rows] == [
        ("back", block.id),
        ("skip", block.id),
    ]
    assert rows[1].domain == "reddit.com"
    assert rows[1].platform == "web"


async def test_an_answer_gets_one_next_step_built_from_the_block_and_its_task(
    client, db, sample_user, reply_llm
):
    device = await _pair_device(client, sample_user.id)
    task = Task(user_id=sample_user.id, title="Draft the Q4 plan outline", status="confirmed")
    done = Task(user_id=sample_user.id, title="Book the room", status="done")
    db.add_all([task, done])
    await db.flush()
    block = await _block(db, sample_user.id, start_min=-10, end_min=40, tasks=[task, done])
    reply_llm.draft = PauseReplyDraft(
        headline="Write the three headings you already know.",
        body="Start with the smallest one; the rest will follow.",
        theme="Not sure how to start",
        reason="unclear",
        split_task_id=task.id,
    )

    res = await client.post(
        "/api/mental/pause",
        headers=device,
        json={
            "outcome": "answered",
            "platform": "android",
            "app_package": INSTAGRAM,
            "answer": "  not sure how to start the outline  ",
            "time_block_id": block.id,
        },
    )

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["reply"] == {
        "headline": "Write the three headings you already know",
        "body": "Start with the smallest one; the rest will follow.",
        "action": {"kind": "split_task", "task_id": task.id, "task_title": task.title},
    }
    assert body["theme"] == "Not sure how to start"
    assert body["open_minutes"] == 5
    # One model call, given the answer, the block's title and its open task.
    assert len(reply_llm.calls) == 1
    prompt = reply_llm.calls[0]["prompt"]
    assert "not sure how to start the outline" in prompt
    assert "Write the Q4 plan" in prompt
    assert "Draft the Q4 plan outline" in prompt
    assert "Book the room" not in prompt
    assert "Instagram" in prompt
    (row,) = await _pauses(db, sample_user.id)
    assert row.outcome == "answered"
    assert row.answer == "not sure how to start the outline"
    assert row.theme == "Not sure how to start"
    assert row.reason == "unclear"
    assert row.reply_headline == "Write the three headings you already know"
    assert row.reply_body == "Start with the smallest one; the rest will follow."
    assert row.time_block_id == block.id


async def test_an_answer_joins_an_existing_theme_in_the_owners_words(
    client, db, sample_user, reply_llm
):
    device = await _pair_device(client, sample_user.id)
    device_row = (await db.execute(select(WellbeingDevice))).scalar_one()
    db.add(
        FocusPause(
            user_id=sample_user.id,
            device_id=device_row.id,
            occurred_at=datetime.now(UTC).replace(tzinfo=None) - timedelta(days=1),
            platform="android",
            app_package=INSTAGRAM,
            outcome="answered",
            answer="didn't know where to begin",
            theme="Didn't know where to begin",
        )
    )
    await db.flush()
    await _block(db, sample_user.id, start_min=-10, end_min=40)
    reply_llm.draft = PauseReplyDraft(
        headline="Pick the first line",
        body="Write one sentence and stop.",
        theme="didn't know where to begin",
        reason="something-else",
        split_task_id="not-a-task",
    )

    body = (
        await client.post(
            "/api/mental/pause",
            headers=device,
            json={
                "outcome": "answered",
                "platform": "android",
                "app_package": INSTAGRAM,
                "answer": "no idea where to start",
            },
        )
    ).json()

    assert "Didn't know where to begin" in reply_llm.calls[0]["prompt"]
    assert body["theme"] == "Didn't know where to begin"
    # No split for a block without tasks, and an unknown reason is dropped.
    assert body["reply"]["action"] is None
    rows = await _pauses(db, sample_user.id)
    assert rows[-1].reason is None


async def test_a_shortcut_joins_its_theme_with_no_model_call(client, db, sample_user, reply_llm):
    device = await _pair_device(client, sample_user.id)
    device_row = (await db.execute(select(WellbeingDevice))).scalar_one()
    db.add(
        FocusPause(
            user_id=sample_user.id,
            device_id=device_row.id,
            occurred_at=datetime.now(UTC).replace(tzinfo=None) - timedelta(days=1),
            platform="android",
            app_package=INSTAGRAM,
            outcome="answered",
            answer="too tired to think",
            theme="Too tired",
            reason="capacity",
        )
    )
    await db.flush()
    await _block(db, sample_user.id, start_min=-10, end_min=40)

    body = (
        await client.post(
            "/api/mental/pause",
            headers=device,
            json={
                "outcome": "answered",
                "platform": "web",
                "domain": "reddit.com",
                "shortcut": "too tired",
            },
        )
    ).json()

    assert reply_llm.calls == []
    assert body["theme"] == "Too tired"
    assert body["reply"] is None
    assert body["open_minutes"] == 5
    row = (await _pauses(db, sample_user.id))[-1]
    assert (row.answer, row.theme, row.reason) == ("Too tired", "Too tired", "capacity")


@pytest.mark.parametrize("failure", ["error", "slow"])
async def test_a_failed_or_slow_model_still_records_and_opens(
    client, db, sample_user, monkeypatch, failure
):
    device = await _pair_device(client, sample_user.id)
    llm = (
        FakeReplyLLM(error=RuntimeError("provider down"))
        if failure == "error"
        else FakeReplyLLM(delay=1.0)
    )
    monkeypatch.setattr(pause_module, "get_llm_client", lambda *a, **k: llm)
    monkeypatch.setattr(pause_module, "REPLY_TIMEOUT_SECONDS", 0.05)
    await _block(db, sample_user.id, start_min=-10, end_min=40)

    res = await client.post(
        "/api/mental/pause",
        headers=device,
        json={
            "outcome": "answered",
            "platform": "android",
            "app_package": INSTAGRAM,
            "answer": "bored",
        },
    )

    assert res.status_code == 200, res.text
    assert res.json()["reply"] is None
    assert res.json()["open_minutes"] == 5
    (row,) = await _pauses(db, sample_user.id)
    assert row.outcome == "answered"
    assert row.answer == "bored"
    # A short answer keeps its own words as the theme until the job tidies it.
    assert row.theme == "bored"
    assert row.reply_headline is None


async def test_a_pause_whose_block_is_gone_is_unattributed(client, db, sample_user, reply_llm):
    device = await _pair_device(client, sample_user.id)

    res = await client.post(
        "/api/mental/pause",
        headers=device,
        json={
            "outcome": "answered",
            "platform": "android",
            "app_package": INSTAGRAM,
            "answer": "bored",
            "time_block_id": "deleted-block-id",
        },
    )

    assert res.status_code == 200, res.text
    (row,) = await _pauses(db, sample_user.id)
    assert row.time_block_id is None
    assert "(no block title)" in reply_llm.calls[0]["prompt"]


async def test_the_server_re_resolves_the_block_the_device_named(client, db, sample_user):
    device = await _pair_device(client, sample_user.id)
    running = await _block(db, sample_user.id, start_min=-10, end_min=40)
    other = await _block(db, sample_user.id, start_min=-200, end_min=-150, title="Earlier")

    await client.post(
        "/api/mental/pause",
        headers=device,
        json={
            "outcome": "back",
            "platform": "android",
            "app_package": INSTAGRAM,
            "time_block_id": other.id,
        },
    )

    (row,) = await _pauses(db, sample_user.id)
    assert row.time_block_id == running.id


async def test_theme_summary_survives_a_deleted_block(client, db, sample_user):
    device = await _pair_device(client, sample_user.id)
    block = await _block(db, sample_user.id, start_min=-10, end_min=40)
    await client.post(
        "/api/mental/pause",
        headers=device,
        json={"outcome": "back", "platform": "android", "app_package": INSTAGRAM},
    )
    # The planner deletes blocks with ``db.delete``; SQLite does not SET NULL.
    await db.delete(block)
    await db.flush()

    today = await user_today(db, sample_user.id)
    why = await pause_module.theme_summary(db, sample_user.id, today, today)

    assert why.pauses.back == 1


# --- themes (AC11, AC12) --------------------------------------------------------------


async def _answers(db, user_id: str, device_id: str, rows: list[tuple]) -> None:
    # Keep every row inside the owner's local day: just after their midnight the
    # last few minutes would otherwise spill into yesterday.
    day_start, _ = local_day_window_utc(await user_tz(db, user_id), await user_today(db, user_id))
    now = max(datetime.now(UTC).replace(tzinfo=None), day_start + timedelta(minutes=30))
    for index, row in enumerate(rows):
        outcome, answer, theme, reason, target = (*row, None, None, None)[:5]
        db.add(
            FocusPause(
                user_id=user_id,
                device_id=device_id,
                occurred_at=now - timedelta(minutes=index + 1),
                platform="web" if target and "." in target else "android",
                domain=target if target and "." in target else None,
                app_package=None if target and "." in target else (target or INSTAGRAM),
                outcome=outcome,
                answer=answer,
                theme=theme,
                reason=reason,
            )
        )
    await db.flush()


async def test_below_ten_answers_themes_stay_empty_but_pauses_are_counted(client, db, sample_user):
    await _pair_device(client, sample_user.id)
    device_row = (await db.execute(select(WellbeingDevice))).scalar_one()
    await _answers(
        db,
        sample_user.id,
        device_row.id,
        [("answered", "bored", "bored")] * 9
        + [("back", None, None)] * 3
        + [("skip", None, None)] * 2,
    )

    today = await user_today(db, sample_user.id)
    why = await pause_module.theme_summary(db, sample_user.id, today, today)

    assert why.answer_count == 9
    assert why.min_answers == 10
    assert why.themes == []
    assert (why.pauses.total, why.pauses.back, why.pauses.skip, why.pauses.answered) == (
        14,
        3,
        2,
        9,
    )


async def test_themes_carry_counts_a_quote_and_an_idea_for_the_top_ones(client, db, sample_user):
    await _pair_device(client, sample_user.id)
    device_row = (await db.execute(select(WellbeingDevice))).scalar_one()
    stack = await _track(
        db, sample_user.id, kind="web", domain="stackoverflow.com", category="other"
    )
    await _answers(
        db,
        sample_user.id,
        device_row.id,
        [
            ("answered", "no idea how to start the deck", "not sure how to start", "unclear"),
            ("answered", "not sure how to start", "not sure how to start", "unclear"),
            ("answered", "where do I even begin", "not sure how to start", "unclear"),
            ("answered", "not sure how to start", "not sure how to start", None),
            (
                "answered",
                "needed it for work, looking up an error",
                "looking something up",
                None,
                "stackoverflow.com",
            ),
            (
                "answered",
                "look up the API docs",
                "looking something up",
                None,
                "stackoverflow.com",
            ),
            ("answered", "looking something up", "looking something up", None, "stackoverflow.com"),
            ("answered", "so tired", "too tired", "capacity"),
            ("answered", "exhausted after lunch", "too tired", "capacity"),
            ("answered", "checking the cricket score", "the cricket score", None),
            ("back", None, None),
        ],
    )

    today = await user_today(db, sample_user.id)
    why = await pause_module.theme_summary(db, sample_user.id, today, today)

    assert why.answer_count == 10
    assert why.pauses.back == 1
    assert [(t.label, t.count) for t in why.themes] == [
        ("not sure how to start", 4),
        ("looking something up", 3),
        ("too tired", 2),
        ("the cricket score", 1),
    ]
    first, second, third, fourth = why.themes
    # The quote is one verbatim answer: the latest typed one, not the shortcut label.
    assert first.example_quote == "no idea how to start the deck"
    assert first.reason == "unclear"
    assert first.idea is not None and first.idea.action == "make_change"
    assert second.idea is not None and second.idea.action == "mark_as_work"
    assert second.idea.tracked_item_id == stack.id
    assert third.reason == "capacity"
    assert third.idea is not None and third.idea.action == "make_change"
    assert fourth.idea is None


async def test_a_common_theme_without_a_reason_offers_ask_jarvis(client, db, sample_user):
    await _pair_device(client, sample_user.id)
    device_row = (await db.execute(select(WellbeingDevice))).scalar_one()
    await _answers(
        db,
        sample_user.id,
        device_row.id,
        [("answered", "checking the cricket score", "the cricket score")] * 10,
    )

    today = await user_today(db, sample_user.id)
    (theme,) = (await pause_module.theme_summary(db, sample_user.id, today, today)).themes

    assert theme.idea is not None and theme.idea.action == "ask_jarvis"
    assert "the cricket score" in theme.idea.text


async def test_the_period_bounds_the_themes(client, db, sample_user):
    await _pair_device(client, sample_user.id)
    device_row = (await db.execute(select(WellbeingDevice))).scalar_one()
    await _answers(db, sample_user.id, device_row.id, [("back", None, None)])

    today = await user_today(db, sample_user.id)
    earlier = today - timedelta(days=7)
    why = await pause_module.theme_summary(db, sample_user.id, earlier, earlier)

    assert why.pauses.total == 0


# --- consolidation (the scheduled job) ------------------------------------------------


class FakeMergeLLM:
    def __init__(self, merges: ThemeMerges | Exception):
        self.merges = merges
        self.calls: list[str] = []

    async def complete(self, prompt, response_model=None, system_prompt=None, **_):
        self.calls.append(prompt)
        if isinstance(self.merges, Exception):
            raise self.merges
        return self.merges


async def test_consolidation_keeps_the_owners_phrasing(client, db, sample_user):
    await _pair_device(client, sample_user.id)
    device_row = (await db.execute(select(WellbeingDevice))).scalar_one()
    await _answers(
        db,
        sample_user.id,
        device_row.id,
        [
            ("answered", "x", "not sure how to start"),
            ("answered", "x", "not sure how to start"),
            ("answered", "x", "Not sure how to start."),
            ("answered", "x", "didn't know where to begin"),
            ("answered", "x", "too tired"),
        ],
    )
    llm = FakeMergeLLM(
        ThemeMerges(
            merges=[
                ThemeMerge(keep="not sure how to start", absorb=["didn't know where to begin"]),
                ThemeMerge(keep="an invented label", absorb=["too tired"]),
            ]
        )
    )

    relabelled = await pause_themes.consolidate_user_themes(db, sample_user.id, llm=llm)

    assert relabelled == 2
    themes = sorted(row.theme for row in await _pauses(db, sample_user.id))
    assert themes == ["not sure how to start"] * 4 + ["too tired"]
    # The model saw the labels left after the exact merge, with their counts.
    assert '"not sure how to start" (3)' in llm.calls[0]
    assert "Not sure how to start." not in llm.calls[0]


async def test_consolidation_survives_a_model_failure(client, db, sample_user):
    await _pair_device(client, sample_user.id)
    device_row = (await db.execute(select(WellbeingDevice))).scalar_one()
    await _answers(
        db,
        sample_user.id,
        device_row.id,
        [("answered", "x", "bored"), ("answered", "x", "Bored"), ("answered", "x", "tired")],
    )

    relabelled = await pause_themes.consolidate_user_themes(
        db, sample_user.id, llm=FakeMergeLLM(RuntimeError("down"))
    )

    assert relabelled == 1
    assert sorted(row.theme for row in await _pauses(db, sample_user.id)) == [
        "bored",
        "bored",
        "tired",
    ]


async def test_consolidation_skips_the_model_without_new_answers(client, db, sample_user):
    await _pair_device(client, sample_user.id)
    device_row = (await db.execute(select(WellbeingDevice))).scalar_one()
    old = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=5)
    for theme in ("bored", "tired"):
        db.add(
            FocusPause(
                user_id=sample_user.id,
                device_id=device_row.id,
                occurred_at=old,
                platform="android",
                app_package=INSTAGRAM,
                outcome="answered",
                answer=theme,
                theme=theme,
            )
        )
    await db.flush()
    llm = FakeMergeLLM(ThemeMerges())

    await pause_themes.consolidate_user_themes(db, sample_user.id, llm=llm)

    assert llm.calls == []


async def test_the_theme_job_runs_each_owner_and_is_registered(
    client, db, sample_user, monkeypatch
):
    from contextlib import asynccontextmanager

    await _pair_device(client, sample_user.id)
    device_row = (await db.execute(select(WellbeingDevice))).scalar_one()
    await _answers(
        db,
        sample_user.id,
        device_row.id,
        [("answered", "x", "bored"), ("answered", "x", "Bored")],
    )

    @asynccontextmanager
    async def _session():
        yield db

    monkeypatch.setattr("app.core.db.async_session", _session)
    llm = FakeMergeLLM(ThemeMerges())
    monkeypatch.setattr(pause_themes, "get_llm_client", lambda *a, **k: llm)

    await scheduler_module._focus_pause_themes_job()

    assert {row.theme for row in await _pauses(db, sample_user.id)} == {"bored"}
    scheduler_module.register_jobs()
    job = scheduler_module.scheduler.get_job("focus_pause_themes")
    assert job is not None
