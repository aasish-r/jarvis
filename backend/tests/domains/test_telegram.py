from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from sqlalchemy import select

from app.ai.schemas import ExtractedItem, FullExtractionResult
from app.core.inputs.service import create_input_source
from app.core.models import User
from app.core.time import today as user_today
from app.domains.journal.service import append_entry, get_entry, upsert_entry
from app.domains.settings.models import UserSettings
from app.domains.suggestions.models import Suggestion
from app.domains.telegram.client import TelegramClient
from app.domains.telegram.inbound import process_message
from app.domains.telegram.linking import complete_linking, generate_link_token
from app.domains.telegram.models import TelegramLinkToken
from app.domains.telegram.outbound import format_suggestion_message, notify_new_suggestion
from app.domains.telegram.schemas import TelegramUpdate


async def test_link_token_model(db):
    """TelegramLinkToken can be created and queried."""
    user = User(email="tg@test.com", password_hash="x", name="TG User")
    db.add(user)
    await db.flush()

    token = TelegramLinkToken(
        user_id=user.id,
        token="abc123",
        expires_at=datetime.utcnow() + timedelta(minutes=10),
    )
    db.add(token)
    await db.flush()

    assert token.id is not None
    assert token.token == "abc123"


async def test_user_settings_telegram_chat_id(db):
    """UserSettings stores telegram_chat_id."""
    user = User(email="tg2@test.com", password_hash="x", name="TG User 2")
    db.add(user)
    await db.flush()

    settings = UserSettings(user_id=user.id, telegram_chat_id="12345678")
    db.add(settings)
    await db.flush()

    assert settings.telegram_chat_id == "12345678"


# --- Telegram Client Tests ---


@pytest.fixture
def tg_client():
    return TelegramClient(token="fake-token")


async def test_send_message(tg_client):
    mock_response = httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})
    with patch.object(tg_client._http, "post", new_callable=AsyncMock, return_value=mock_response):
        result = await tg_client.send_message(chat_id="123", text="Hello")
        assert result == {"message_id": 1}


async def test_send_message_with_inline_keyboard(tg_client):
    mock_response = httpx.Response(200, json={"ok": True, "result": {"message_id": 2}})
    keyboard = [[{"text": "Approve", "callback_data": "approve:xyz"}]]
    with patch.object(tg_client._http, "post", new_callable=AsyncMock, return_value=mock_response):
        result = await tg_client.send_message(
            chat_id="123", text="Hi", reply_markup={"inline_keyboard": keyboard}
        )
        assert result == {"message_id": 2}


async def test_answer_callback_query(tg_client):
    mock_response = httpx.Response(200, json={"ok": True, "result": True})
    with patch.object(tg_client._http, "post", new_callable=AsyncMock, return_value=mock_response):
        result = await tg_client.answer_callback_query("qid123", text="Done")
        assert result is True


async def test_edit_message_text(tg_client):
    mock_response = httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})
    with patch.object(tg_client._http, "post", new_callable=AsyncMock, return_value=mock_response):
        result = await tg_client.edit_message_text(chat_id="123", message_id=1, text="Updated")
        assert result == {"message_id": 1}


# --- Telegram Webhook Schema Tests ---


def test_parse_text_message():
    raw = {
        "update_id": 1,
        "message": {
            "message_id": 42,
            "chat": {"id": 12345, "type": "private"},
            "from": {"id": 12345, "first_name": "Test"},
            "text": "weight 95kg",
            "date": 1715400000,
        },
    }
    update = TelegramUpdate.model_validate(raw)
    assert update.message is not None
    assert update.message.text == "weight 95kg"
    assert update.message.chat.id == 12345


def test_parse_callback_query():
    raw = {
        "update_id": 2,
        "callback_query": {
            "id": "cb123",
            "from": {"id": 12345, "first_name": "Test"},
            "message": {
                "message_id": 42,
                "chat": {"id": 12345, "type": "private"},
                "from": {"id": 99, "first_name": "Bot"},
                "text": "Suggestion",
                "date": 1715400000,
            },
            "data": "approve:suggestion-uuid-123",
        },
    }
    update = TelegramUpdate.model_validate(raw)
    assert update.callback_query is not None
    assert update.callback_query.data == "approve:suggestion-uuid-123"
    assert update.callback_query.message.chat.id == 12345


def test_parse_start_command():
    raw = {
        "update_id": 3,
        "message": {
            "message_id": 1,
            "chat": {"id": 99999, "type": "private"},
            "from": {"id": 99999, "first_name": "New"},
            "text": "/start abc123",
            "date": 1715400000,
        },
    }
    update = TelegramUpdate.model_validate(raw)
    assert update.message.text == "/start abc123"


# --- Account Linking Tests ---


async def _create_user(db, email="link@test.com"):
    user = User(email=email, password_hash="x", name="Link User")
    db.add(user)
    await db.flush()
    settings = UserSettings(user_id=user.id)
    db.add(settings)
    await db.flush()
    return user


async def test_generate_link_token(db):
    user = await _create_user(db)
    token = await generate_link_token(db, user.id)
    assert len(token) == 6
    assert token.isalnum()


async def test_complete_linking_valid_token(db):
    user = await _create_user(db, email="link2@test.com")
    token = await generate_link_token(db, user.id)
    result = await complete_linking(db, token, chat_id="777888")
    assert result is not None
    assert result.telegram_chat_id == "777888"


async def test_complete_linking_replaces_existing_chat_link(db):
    old_user = await _create_user(db, email="link-old@test.com")
    new_user = await _create_user(db, email="link-new@test.com")

    old_settings_result = await db.execute(
        select(UserSettings).where(UserSettings.user_id == old_user.id)
    )
    old_settings = old_settings_result.scalar_one()
    old_settings.telegram_chat_id = "777888"
    await db.flush()

    token = await generate_link_token(db, new_user.id)
    result = await complete_linking(db, token, chat_id="777888")

    assert result is not None
    assert result.user_id == new_user.id
    assert result.telegram_chat_id == "777888"

    refreshed_old_result = await db.execute(
        select(UserSettings).where(UserSettings.user_id == old_user.id)
    )
    refreshed_old = refreshed_old_result.scalar_one()
    assert refreshed_old.telegram_chat_id is None


async def test_complete_linking_expired_token(db):
    user = await _create_user(db, email="link3@test.com")
    token_obj = TelegramLinkToken(
        user_id=user.id,
        token="expired1",
        expires_at=datetime.now(UTC) - timedelta(minutes=1),
    )
    db.add(token_obj)
    await db.flush()
    result = await complete_linking(db, "expired1", chat_id="111")
    assert result is None


async def test_complete_linking_invalid_token(db):
    result = await complete_linking(db, "nonexistent", chat_id="111")
    assert result is None


# --- Journal Append Tests ---


async def test_append_entry_no_existing(db):
    user = await _create_user(db, "append1@test.com")
    today = date.today()
    entry = await append_entry(db, user.id, today, "first message")
    assert entry.content == "first message"


async def test_append_entry_existing(db):
    user = await _create_user(db, "append2@test.com")
    today = date.today()
    await upsert_entry(db, user.id, today, "Morning journal entry.")
    entry = await append_entry(db, user.id, today, "telegram thought")
    assert "Morning journal entry." in entry.content
    assert "telegram thought" in entry.content
    assert "\n\n---\n" in entry.content


# --- Inbound Message Processing Tests ---


async def test_process_message_extracts_task(db):
    user = await _create_user(db, "inbound@test.com")
    settings_result = await db.execute(select(UserSettings).where(UserSettings.user_id == user.id))
    settings = settings_result.scalar_one()
    settings.telegram_chat_id = "55555"
    await db.flush()

    extracted = FullExtractionResult(
        items=[
            ExtractedItem(
                type="task",
                body_text="Call amma tonight",
                parsed_data={"title": "Call amma tonight", "priority": 3},
                confidence=0.9,
            )
        ]
    )

    with patch("app.domains.telegram.inbound.ExtractionEngine") as mock_engine_cls:
        mock_engine = mock_engine_cls.return_value
        mock_engine.run = AsyncMock(return_value=extracted)

        result = await process_message(
            db, user.id, "Call amma tonight", message_id=42, chat_id="55555"
        )

    assert result["committed"] == 1
    assert result["items"][0]["type"] == "task"


async def test_process_message_empty_extraction_appends_journal(db):
    user = await _create_user(db, "inbound2@test.com")
    settings_result = await db.execute(select(UserSettings).where(UserSettings.user_id == user.id))
    settings = settings_result.scalar_one()
    settings.telegram_chat_id = "55556"
    await db.flush()

    extracted = FullExtractionResult(items=[])

    with patch("app.domains.telegram.inbound.ExtractionEngine") as mock_engine_cls:
        mock_engine = mock_engine_cls.return_value
        mock_engine.run = AsyncMock(return_value=extracted)

        result = await process_message(
            db, user.id, "this work is hard", message_id=43, chat_id="55556"
        )

    assert result["committed"] == 0
    assert result["journal_appended"] is True

    # Verify journal entry exists (use user_today to match the date process_message resolved)
    resolved = await user_today(db, user.id)
    entry = await get_entry(db, user.id, resolved)
    assert "this work is hard" in entry.content


async def test_process_message_empty_extraction_uses_message_local_date(db):
    user = await _create_user(db, "inbound2dated@test.com")
    settings_result = await db.execute(select(UserSettings).where(UserSettings.user_id == user.id))
    settings = settings_result.scalar_one()
    settings.telegram_chat_id = "555560"
    await db.flush()

    extracted = FullExtractionResult(items=[])

    with patch("app.domains.telegram.inbound.ExtractionEngine") as mock_engine_cls:
        mock_engine = mock_engine_cls.return_value
        mock_engine.run = AsyncMock(return_value=extracted)

        result = await process_message(
            db,
            user.id,
            "this work is hard",
            message_id=430,
            chat_id="555560",
            message_timestamp=1783128600,
        )

    assert result["committed"] == 0
    assert result["journal_appended"] is True

    entry = await get_entry(db, user.id, date(2026, 7, 4))
    assert "this work is hard" in entry.content


async def test_process_message_extraction_context_uses_message_local_date(db):
    user = await _create_user(db, "inbound_context@test.com")
    settings_result = await db.execute(select(UserSettings).where(UserSettings.user_id == user.id))
    settings = settings_result.scalar_one()
    settings.telegram_chat_id = "555561"
    await db.flush()

    extracted = FullExtractionResult(items=[])

    with patch("app.domains.telegram.inbound.ExtractionEngine") as mock_engine_cls:
        mock_engine = mock_engine_cls.return_value
        mock_engine.run = AsyncMock(return_value=extracted)

        await process_message(
            db,
            user.id,
            "yesterday I worked out",
            message_id=431,
            chat_id="555561",
            message_timestamp=1783128600,
        )

    assert mock_engine.run.await_args.kwargs["today"] == date(2026, 7, 4)


async def test_process_message_extraction_timeout_signals_error_and_preserves_text(db):
    """Regression for prod 2026-05-28: a deepseek read-timeout dropped a meal
    ("Had 400g watermelon pulp...") to a silent journal append. The user got
    "Noted ✓" and never knew the meal wasn't logged.

    Inbound must (a) NOT crash the webhook, (b) preserve the user's text in
    the day's journal, and (c) signal `error=True` so the router can warn the
    user instead of acknowledging a successful log."""
    user = await _create_user(db, "inbound_timeout@test.com")
    settings_result = await db.execute(select(UserSettings).where(UserSettings.user_id == user.id))
    settings = settings_result.scalar_one()
    settings.telegram_chat_id = "55570"
    await db.flush()

    with patch("app.domains.telegram.inbound.ExtractionEngine") as mock_engine_cls:
        mock_engine = mock_engine_cls.return_value
        mock_engine.run = AsyncMock(side_effect=RuntimeError("LLM timeout after retry"))

        result = await process_message(
            db,
            user.id,
            "Had 400g watermelon pulp for evening snack",
            message_id=99,
            chat_id="55570",
        )

    assert result["error"] is True
    assert result["journal_appended"] is True
    assert result["committed"] == 0

    # Fail-safe: the text is still saved in today's journal so nothing is lost.
    resolved = await user_today(db, user.id)
    entry = await get_entry(db, user.id, resolved)
    assert "watermelon pulp" in entry.content


async def test_process_message_unknown_type_is_operational_error(db):
    user = await _create_user(db, "inbound3@test.com")
    settings_result = await db.execute(select(UserSettings).where(UserSettings.user_id == user.id))
    settings = settings_result.scalar_one()
    settings.telegram_chat_id = "55557"
    await db.flush()

    extracted = FullExtractionResult(
        items=[
            ExtractedItem(
                type="unknown",
                body_text="Unknown item",
                parsed_data={},
                confidence=0.9,
            )
        ]
    )

    with patch("app.domains.telegram.inbound.ExtractionEngine") as mock_engine_cls:
        mock_engine = mock_engine_cls.return_value
        mock_engine.run = AsyncMock(return_value=extracted)

        with pytest.raises(ValueError, match="Unknown extraction type"):
            await process_message(db, user.id, "Unknown item", message_id=44, chat_id="55557")


async def test_process_message_commits_weight_to_fitness_not_journal(db):
    """A telegram weight message should land in WeightLog, not the journal.

    Regression: extraction emitted a `weight` ExtractedItem but the inbound
    handler treated MATERIALIZE_MAP["weight"] as a non-callable string sentinel
    and silently dropped it.
    """
    from app.domains.fitness.weight_models import WeightLog

    user = await _create_user(db, "weighttg@test.com")
    settings_result = await db.execute(select(UserSettings).where(UserSettings.user_id == user.id))
    settings = settings_result.scalar_one()
    settings.telegram_chat_id = "55558"
    await db.flush()

    extracted = FullExtractionResult(
        items=[
            ExtractedItem(
                type="weight",
                body_text="My weight today is 95.1kg",
                parsed_data={"weight_kg": 95.1, "date": str(date.today())},
                confidence=0.9,
            )
        ]
    )

    with patch("app.domains.telegram.inbound.ExtractionEngine") as mock_engine_cls:
        mock_engine = mock_engine_cls.return_value
        mock_engine.run = AsyncMock(return_value=extracted)
        result = await process_message(
            db, user.id, "My weight today is 95.1kg", message_id=77, chat_id="55558"
        )

    assert result["committed"] == 1
    assert result["journal_appended"] is False

    rows = (await db.execute(select(WeightLog).where(WeightLog.user_id == user.id))).scalars().all()
    assert len(rows) == 1
    assert rows[0].weight_kg == 95.1


async def test_process_message_low_confidence_weight_stages_suggestion(db):
    from app.domains.fitness.weight_models import WeightLog

    user = await _create_user(db, "weightlowtg@test.com")
    extracted = FullExtractionResult(
        items=[
            ExtractedItem(
                type="weight",
                body_text="Maybe my weight is 92.6kg",
                parsed_data={"weight_kg": 92.6},
                confidence=0.69,
            )
        ]
    )

    with patch("app.domains.telegram.inbound.ExtractionEngine") as mock_engine_cls:
        mock_engine_cls.return_value.run = AsyncMock(return_value=extracted)
        result = await process_message(
            db, user.id, "Maybe my weight is 92.6kg", message_id=78, chat_id="55559"
        )

    assert result["committed"] == 0
    assert len(result["pending_suggestions"]) == 1
    assert result["pending_suggestions"][0]["type"] == "weight"
    rows = (await db.execute(select(WeightLog).where(WeightLog.user_id == user.id))).scalars().all()
    assert rows == []


# --- Meal confidence routing ---


async def test_process_message_low_confidence_meal_stages_suggestion(db):
    from app.domains.nutrition.models import NutritionLog
    from app.domains.suggestions.models import Suggestion as SuggestionModel

    user = await _create_user(db, "mealgate@test.com")
    settings_result = await db.execute(select(UserSettings).where(UserSettings.user_id == user.id))
    settings = settings_result.scalar_one()
    settings.telegram_chat_id = "60001"
    await db.flush()

    extracted = FullExtractionResult(
        items=[
            ExtractedItem(
                type="meal",
                body_text="I had a mango",
                # Mirrors the exact shape we saw in prod logs (2026-05-17).
                parsed_data={"meal_type": None, "description": "mango", "ingredients": []},
                confidence=0.69,
            )
        ]
    )

    with patch("app.domains.telegram.inbound.ExtractionEngine") as mock_engine_cls:
        mock_engine = mock_engine_cls.return_value
        mock_engine.run = AsyncMock(return_value=extracted)
        result = await process_message(
            db, user.id, "I had a mango", message_id=900, chat_id="60001"
        )

    assert result["committed"] == 0
    assert result["journal_appended"] is False

    nutrition_rows = (
        (await db.execute(select(NutritionLog).where(NutritionLog.user_id == user.id)))
        .scalars()
        .all()
    )
    assert nutrition_rows == []

    sugg_rows = (
        (
            await db.execute(
                select(SuggestionModel).where(
                    SuggestionModel.user_id == user.id, SuggestionModel.type == "meal"
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(sugg_rows) == 1
    assert sugg_rows[0].status == "pending"
    assert sugg_rows[0].body_text == "I had a mango"

    # Caller is given a nudge to send back to the user via Telegram.
    pending_summary = result.get("pending_suggestions") or []
    assert len(pending_summary) == 1
    assert pending_summary[0]["nudge_text"]


async def test_process_message_high_confidence_thin_meal_is_gated(db):
    """A confident LLM extraction with no meal_type / no ingredients is still
    low quality. Confidence alone must not auto-commit it — the 2026-05-17
    '0 kcal mango' corruption came from exactly this shape. Stage it instead."""
    from app.domains.nutrition.models import NutritionLog

    user = await _create_user(db, "mealgeneric@test.com")
    extracted = FullExtractionResult(
        items=[
            ExtractedItem(
                type="meal",
                body_text="I had a mango",
                parsed_data={"meal_type": None, "description": "mango", "ingredients": []},
                confidence=0.70,
            )
        ]
    )

    with (
        patch("app.domains.telegram.inbound.ExtractionEngine") as mock_engine_cls,
        patch(
            "app.domains.telegram.inbound.enrich_meal_extractions",
            AsyncMock(return_value=extracted.items),
        ),
    ):
        mock_engine_cls.return_value.run = AsyncMock(return_value=extracted)
        result = await process_message(
            db, user.id, "I had a mango", message_id=905, chat_id="60006"
        )

    assert result["committed"] == 0
    assert len(result["pending_suggestions"]) == 1
    rows = (await db.scalars(select(NutritionLog).where(NutritionLog.user_id == user.id))).all()
    assert rows == []
    suggestions = (
        await db.scalars(
            select(Suggestion).where(Suggestion.user_id == user.id, Suggestion.type == "meal")
        )
    ).all()
    assert len(suggestions) == 1


async def test_process_message_meal_enrichment_failure_is_operational(db):
    from app.domains.nutrition.models import NutritionLog
    from app.domains.suggestions.models import Suggestion as SuggestionModel

    user = await _create_user(db, "mealenrichfail@test.com")
    extracted = FullExtractionResult(
        items=[
            ExtractedItem(
                type="meal",
                body_text="Lunch was paneer",
                parsed_data={
                    "meal_type": "lunch",
                    "description": "paneer",
                    "ingredients": [
                        {"raw_text": "paneer", "name": "paneer", "qty": 1, "unit": "serving"}
                    ],
                },
                confidence=0.90,
            )
        ]
    )

    with (
        patch("app.domains.telegram.inbound.ExtractionEngine") as mock_engine_cls,
        patch(
            "app.domains.telegram.inbound.enrich_meal_extractions",
            AsyncMock(side_effect=RuntimeError("lookup failed")),
        ),
    ):
        mock_engine_cls.return_value.run = AsyncMock(return_value=extracted)
        with pytest.raises(RuntimeError, match="lookup failed"):
            await process_message(db, user.id, "Lunch was paneer", message_id=906, chat_id="60007")

    nutrition = (
        await db.scalars(select(NutritionLog).where(NutritionLog.user_id == user.id))
    ).all()
    suggestions = (
        await db.scalars(select(SuggestionModel).where(SuggestionModel.user_id == user.id))
    ).all()
    assert nutrition == []
    assert suggestions == []


async def test_process_message_full_meal_auto_commits(db):
    """A meal extraction with meal_type set, ingredients present, and total_kcal
    computed should still auto-commit straight to NutritionLog (preserves the
    pre-existing happy path).
    """
    from app.domains.nutrition.models import NutritionLog

    user = await _create_user(db, "mealok@test.com")
    settings_result = await db.execute(select(UserSettings).where(UserSettings.user_id == user.id))
    settings = settings_result.scalar_one()
    settings.telegram_chat_id = "60002"
    await db.flush()

    extracted = FullExtractionResult(
        items=[
            ExtractedItem(
                type="meal",
                body_text="lunch: 200g paneer",
                parsed_data={
                    "meal_type": "lunch",
                    "description": "paneer",
                    "ingredients": [
                        {
                            "raw_text": "200g paneer",
                            "name": "paneer",
                            "qty": 200.0,
                            "unit": "g",
                        }
                    ],
                    # Pretend enrichment already produced a kcal — gate looks at this.
                    "total_kcal": 520.0,
                },
                confidence=0.9,
            )
        ]
    )

    # Bypass real enrichment (USDA lookup) so the test stays hermetic.
    async def _noop_enrich(db, user_id, items, llm, usda_api_key):
        return items

    with (
        patch("app.domains.telegram.inbound.ExtractionEngine") as mock_engine_cls,
        patch("app.domains.telegram.inbound.enrich_meal_extractions", new=_noop_enrich),
    ):
        mock_engine = mock_engine_cls.return_value
        mock_engine.run = AsyncMock(return_value=extracted)
        result = await process_message(
            db, user.id, "lunch: 200g paneer", message_id=901, chat_id="60002"
        )

    assert result["committed"] == 1
    assert result["items"][0]["type"] == "meal"

    nutrition_rows = (
        (await db.execute(select(NutritionLog).where(NutritionLog.user_id == user.id)))
        .scalars()
        .all()
    )
    assert len(nutrition_rows) == 1
    assert nutrition_rows[0].meal_type == "lunch"


async def test_process_message_meal_skip_creates_skip_log(db):
    """A `meal_skip` extraction (e.g. 'skipped breakfast') must create a
    confirmed NutritionLog row with is_skipped=True and total_kcal=0."""
    from app.domains.nutrition.models import NutritionLog

    user = await _create_user(db, "mealskip@test.com")
    settings_result = await db.execute(select(UserSettings).where(UserSettings.user_id == user.id))
    settings = settings_result.scalar_one()
    settings.telegram_chat_id = "60004"
    await db.flush()

    extracted = FullExtractionResult(
        items=[
            ExtractedItem(
                type="meal_skip",
                body_text="skipped breakfast",
                parsed_data={"meal_type": "breakfast"},
                confidence=0.9,
            )
        ]
    )

    with patch("app.domains.telegram.inbound.ExtractionEngine") as mock_engine_cls:
        mock_engine = mock_engine_cls.return_value
        mock_engine.run = AsyncMock(return_value=extracted)
        result = await process_message(
            db, user.id, "skipped breakfast", message_id=903, chat_id="60004"
        )

    assert result["committed"] == 1
    assert result["items"][0]["type"] == "meal_skip"

    rows = (
        (
            await db.execute(
                select(NutritionLog).where(
                    NutritionLog.user_id == user.id,
                    NutritionLog.meal_type == "breakfast",
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(rows) == 1
    assert rows[0].is_skipped is True
    assert rows[0].total_kcal == 0
    assert rows[0].status == "confirmed"


async def test_process_message_meal_skip_invalid_meal_type_is_operational_error(db):
    from app.domains.nutrition.models import NutritionLog

    user = await _create_user(db, "mealskipbad@test.com")
    settings_result = await db.execute(select(UserSettings).where(UserSettings.user_id == user.id))
    settings = settings_result.scalar_one()
    settings.telegram_chat_id = "60005"
    await db.flush()

    extracted = FullExtractionResult(
        items=[
            ExtractedItem(
                type="meal_skip",
                body_text="skipped a snack",
                parsed_data={"meal_type": "snack"},
                confidence=0.9,
            )
        ]
    )

    with patch("app.domains.telegram.inbound.ExtractionEngine") as mock_engine_cls:
        mock_engine = mock_engine_cls.return_value
        mock_engine.run = AsyncMock(return_value=extracted)
        with pytest.raises(ValueError, match="Invalid meal_type"):
            await process_message(db, user.id, "skipped a snack", message_id=904, chat_id="60005")

    rows = (
        (await db.execute(select(NutritionLog).where(NutritionLog.user_id == user.id)))
        .scalars()
        .all()
    )
    assert rows == []


async def test_process_message_duplicate_webhook_is_no_op(db):
    """Telegram retries webhooks (every few seconds) when a delivery 5xx's.
    The second delivery must NOT create a duplicate Suggestion or NutritionLog.
    """
    from app.domains.suggestions.models import Suggestion as SuggestionModel

    user = await _create_user(db, "mealdup@test.com")
    settings_result = await db.execute(select(UserSettings).where(UserSettings.user_id == user.id))
    settings = settings_result.scalar_one()
    settings.telegram_chat_id = "60003"
    await db.flush()

    extracted = FullExtractionResult(
        items=[
            ExtractedItem(
                type="meal",
                body_text="I had a mango",
                parsed_data={"meal_type": None, "description": "mango", "ingredients": []},
                confidence=0.69,
            )
        ]
    )

    with patch("app.domains.telegram.inbound.ExtractionEngine") as mock_engine_cls:
        mock_engine = mock_engine_cls.return_value
        mock_engine.run = AsyncMock(return_value=extracted)

        # First delivery: gates to suggestion.
        first = await process_message(db, user.id, "I had a mango", message_id=902, chat_id="60003")
        # Second delivery: same telegram_message_id → no-op.
        second = await process_message(
            db, user.id, "I had a mango", message_id=902, chat_id="60003"
        )

    assert first.get("pending_suggestions") and len(first["pending_suggestions"]) == 1
    assert second.get("duplicate") is True
    assert second["committed"] == 0

    # Exactly ONE suggestion exists for this user.
    sugg_rows = (
        (await db.execute(select(SuggestionModel).where(SuggestionModel.user_id == user.id)))
        .scalars()
        .all()
    )
    assert len(sugg_rows) == 1


# --- Outbound Notification Tests ---


def test_format_suggestion_message_task():
    suggestion = MagicMock()
    suggestion.id = "sugg-1"
    suggestion.type = "task"
    suggestion.body_text = "Call amma tonight"
    suggestion.parsed_data = {"title": "Call amma tonight", "priority": 3, "due_date": None}
    suggestion.goal_id = None

    text, keyboard = format_suggestion_message(suggestion)
    assert "task" in text.lower()
    assert "Call amma tonight" in text
    assert len(keyboard["inline_keyboard"]) == 1
    assert keyboard["inline_keyboard"][0][0]["callback_data"] == "approve:sugg-1"
    assert keyboard["inline_keyboard"][0][1]["callback_data"] == "dismiss:sugg-1"


async def test_notify_new_suggestion_sends_message(db):
    user = await _create_user(db, "outbound@test.com")
    settings_result = await db.execute(select(UserSettings).where(UserSettings.user_id == user.id))
    settings = settings_result.scalar_one()
    settings.telegram_chat_id = "77777"
    await db.flush()

    suggestion = Suggestion(
        user_id=user.id,
        type="task",
        body_text="Buy groceries",
        parsed_data={"title": "Buy groceries", "priority": 2},
        status="pending",
    )
    db.add(suggestion)
    await db.flush()

    with patch("app.domains.telegram.outbound.get_telegram_client") as mock_get_client:
        mock_client = AsyncMock()
        mock_get_client.return_value = mock_client
        mock_client.send_message = AsyncMock(return_value={"message_id": 99})

        await notify_new_suggestion(db, suggestion)

        mock_client.send_message.assert_called_once()
        call_args = mock_client.send_message.call_args
        assert call_args.kwargs["chat_id"] == "77777"


# --- Webhook Router Tests ---


async def test_webhook_rejects_missing_secret(client):
    """When webhook secret is not configured (empty), all requests are rejected."""
    response = await client.post("/webhook/telegram", json={"update_id": 1})
    assert response.status_code == 403


async def test_webhook_rejects_wrong_secret(client, monkeypatch):
    """When webhook secret IS configured but header doesn't match."""
    monkeypatch.setattr("app.config.settings.telegram_webhook_secret", "test-secret")
    response = await client.post(
        "/webhook/telegram",
        json={"update_id": 1},
        headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
    )
    assert response.status_code == 403


# --- Outbound Notification Tests (continued) ---


async def test_notify_skips_telegram_sourced_suggestions(db):
    user = await _create_user(db, "outbound2@test.com")
    settings_result = await db.execute(select(UserSettings).where(UserSettings.user_id == user.id))
    settings = settings_result.scalar_one()
    settings.telegram_chat_id = "88888"
    await db.flush()

    input_source = await create_input_source(
        db,
        user.id,
        {
            "type": "telegram",
            "content": "test",
            "date": date.today(),
        },
    )

    suggestion = Suggestion(
        user_id=user.id,
        input_source_id=input_source.id,
        type="task",
        body_text="From telegram",
        parsed_data={},
        status="pending",
    )
    db.add(suggestion)
    await db.flush()

    with patch("app.domains.telegram.outbound.get_telegram_client") as mock_get_client:
        mock_client = AsyncMock()
        mock_get_client.return_value = mock_client

        await notify_new_suggestion(db, suggestion)

        mock_client.send_message.assert_not_called()


# --- Integration Tests (End-to-End) ---


async def test_full_inbound_flow_via_webhook(client, db, monkeypatch):
    """End-to-end: register user, link telegram, send message, verify auto-commit."""
    from contextlib import asynccontextmanager

    monkeypatch.setattr("app.config.settings.telegram_bot_token", "fake-token")
    monkeypatch.setattr("app.config.settings.telegram_webhook_secret", "test-secret")
    monkeypatch.setattr("app.config.settings.telegram_bot_username", "TestBot")

    # Patch get_async_session to yield the test db session
    @asynccontextmanager
    async def _mock_get_session():
        yield db

    monkeypatch.setattr("app.domains.telegram.router.get_async_session", _mock_get_session)

    # Register user
    reg = await client.post(
        "/api/auth/register",
        json={
            "email": "e2e@test.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "E2E User",
        },
    )
    token = reg.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Get user settings (creates them)
    await client.get("/api/settings", headers=headers)

    # Manually link telegram (simulate completed deep-link)
    await client.patch(
        "/api/settings",
        json={"telegram_chat_id": "999111"},
        headers=headers,
    )

    # Simulate incoming telegram webhook with extraction mocked
    with (
        patch("app.domains.telegram.inbound.ExtractionEngine") as mock_engine_cls,
        patch("app.domains.telegram.outbound.get_telegram_client") as mock_get_client,
        patch("app.domains.telegram.router.get_telegram_client") as mock_router_client,
    ):
        mock_engine = mock_engine_cls.return_value
        mock_engine.run = AsyncMock(
            return_value=FullExtractionResult(
                items=[
                    ExtractedItem(
                        type="task",
                        body_text="Buy milk",
                        parsed_data={"title": "Buy milk", "priority": 2},
                        confidence=0.9,
                    )
                ]
            )
        )

        mock_tg = AsyncMock()
        mock_get_client.return_value = mock_tg
        mock_router_client.return_value = mock_tg
        mock_tg.send_message = AsyncMock(return_value={"message_id": 1})

        response = await client.post(
            "/webhook/telegram",
            json={
                "update_id": 100,
                "message": {
                    "message_id": 50,
                    "chat": {"id": 999111, "type": "private"},
                    "from": {"id": 999111, "first_name": "E2E"},
                    "text": "Buy milk",
                    "date": 1715400000,
                },
            },
            headers={"X-Telegram-Bot-Api-Secret-Token": "test-secret"},
        )

    assert response.status_code == 200


async def test_callback_approve_via_telegram(client, db, monkeypatch):
    """Approve a suggestion via Telegram inline button."""
    from contextlib import asynccontextmanager

    monkeypatch.setattr("app.config.settings.telegram_bot_token", "fake-token")
    monkeypatch.setattr("app.config.settings.telegram_webhook_secret", "test-secret")
    monkeypatch.setattr("app.config.settings.telegram_bot_username", "TestBot")

    # Patch get_async_session to yield the test db session
    @asynccontextmanager
    async def _mock_get_session():
        yield db

    monkeypatch.setattr("app.domains.telegram.router.get_async_session", _mock_get_session)

    reg = await client.post(
        "/api/auth/register",
        json={
            "email": "cb@test.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "CB User",
        },
    )
    token = reg.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    await client.get("/api/settings", headers=headers)
    await client.patch(
        "/api/settings",
        json={"telegram_chat_id": "444555"},
        headers=headers,
    )

    # Create a pending suggestion directly in DB
    user_result = await db.execute(select(User).where(User.email == "cb@test.com"))
    user = user_result.scalar_one()

    suggestion = Suggestion(
        user_id=user.id,
        type="task",
        body_text="Test task",
        parsed_data={"title": "Test task", "priority": 3},
        status="pending",
    )
    db.add(suggestion)
    await db.flush()
    sugg_id = suggestion.id

    with patch("app.domains.telegram.router.get_telegram_client") as mock_router_client:
        mock_tg = AsyncMock()
        mock_router_client.return_value = mock_tg
        mock_tg.answer_callback_query = AsyncMock(return_value=True)
        mock_tg.edit_message_text = AsyncMock(return_value={"message_id": 1})

        response = await client.post(
            "/webhook/telegram",
            json={
                "update_id": 200,
                "callback_query": {
                    "id": "cb-id-1",
                    "from": {"id": 444555, "first_name": "CB"},
                    "message": {
                        "message_id": 77,
                        "chat": {"id": 444555, "type": "private"},
                        "from": {"id": 99, "first_name": "Bot"},
                        "text": "suggestion text",
                        "date": 1715400000,
                    },
                    "data": f"approve:{sugg_id}",
                },
            },
            headers={"X-Telegram-Bot-Api-Secret-Token": "test-secret"},
        )

    assert response.status_code == 200
    # Verify suggestion was approved
    await db.refresh(suggestion)
    assert suggestion.status == "approved"
