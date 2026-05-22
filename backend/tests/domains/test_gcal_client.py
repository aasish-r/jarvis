"""Tests for app.domains.gcal.client — single Google API boundary."""

from __future__ import annotations

from datetime import UTC, date, datetime
from unittest.mock import MagicMock

import pytest
from google.auth.exceptions import RefreshError

from app.domains.gcal import client as gcal_client


@pytest.fixture(autouse=True)
def _settings(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(
        settings, "google_oauth_client_id", "fake-client-id.apps.googleusercontent.com"
    )
    monkeypatch.setattr(settings, "google_oauth_client_secret", "fake-secret")
    monkeypatch.setattr(
        settings, "google_oauth_redirect_uri", "http://localhost:8000/auth/google/callback"
    )
    yield


def test_gcal_scopes_locked_to_readonly():
    """Pitfall 4: scope MUST be calendar.readonly only."""
    assert gcal_client.GCAL_SCOPES == ["https://www.googleapis.com/auth/calendar.readonly"]


def test_build_authorization_url_carries_state_and_offline():
    state = "fake-state-jwt"
    url = gcal_client.build_authorization_url(state)
    assert "accounts.google.com/o/oauth2/auth" in url
    assert "state=fake-state-jwt" in url
    assert "access_type=offline" in url
    assert "prompt=consent" in url
    # scope is URL-encoded; the hostname segment is enough proof
    assert "calendar.readonly" in url


def test_normalize_event_timed_returns_tz_aware_datetime():
    raw = {
        "id": "evt-1",
        "summary": "Standup",
        "start": {"dateTime": "2026-05-22T09:00:00+05:30"},
        "end": {"dateTime": "2026-05-22T09:30:00+05:30"},
        "status": "confirmed",
    }
    ev = gcal_client.normalize_event(raw, calendar_id="primary")
    assert ev is not None
    assert ev["all_day"] is False
    assert isinstance(ev["start_dt"], datetime)
    assert ev["start_dt"].tzinfo is not None
    assert ev["calendar_id"] == "primary"
    assert ev["summary"] == "Standup"


def test_normalize_event_all_day_returns_dates_with_exclusive_end():
    raw = {
        "id": "evt-2",
        "summary": "Holiday",
        "start": {"date": "2026-05-22"},
        "end": {"date": "2026-05-23"},
        "status": "confirmed",
    }
    ev = gcal_client.normalize_event(raw, calendar_id="primary")
    assert ev is not None
    assert ev["all_day"] is True
    assert ev["start_dt"] == date(2026, 5, 22)
    # Google's end.date is exclusive — module docstring documents this.
    assert ev["end_dt"] == date(2026, 5, 23)


def test_normalize_events_response_filters_cancelled():
    raw_items = [
        {
            "id": "ev-keep",
            "summary": "Keep",
            "start": {"dateTime": "2026-05-22T09:00:00+00:00"},
            "end": {"dateTime": "2026-05-22T10:00:00+00:00"},
            "status": "confirmed",
        },
        {
            "id": "ev-drop",
            "summary": "Drop",
            "start": {"dateTime": "2026-05-22T11:00:00+00:00"},
            "end": {"dateTime": "2026-05-22T12:00:00+00:00"},
            "status": "cancelled",
        },
    ]
    out = gcal_client.normalize_events_response(raw_items, calendar_id="primary")
    assert len(out) == 1
    assert out[0]["id"] == "ev-keep"


def test_rfc3339_rejects_naive_and_accepts_aware():
    naive = datetime(2026, 5, 22, 0, 0, 0)
    with pytest.raises(ValueError):
        gcal_client._rfc3339(naive)
    aware = datetime(2026, 5, 22, 0, 0, 0, tzinfo=UTC)
    assert gcal_client._rfc3339(aware).startswith("2026-05-22T00:00:00")


def test_list_events_in_range_paginates_until_no_token():
    service = MagicMock()
    page1 = {
        "items": [{"id": "a"}, {"id": "b"}],
        "nextPageToken": "p2",
    }
    page2 = {"items": [{"id": "c"}], "nextPageToken": None}
    service.events.return_value.list.return_value.execute.side_effect = [page1, page2]
    out = gcal_client.list_events_in_range(
        service,
        calendar_id="primary",
        start_utc=datetime(2026, 5, 22, 0, 0, tzinfo=UTC),
        end_utc=datetime(2026, 5, 23, 0, 0, tzinfo=UTC),
    )
    assert [e["id"] for e in out] == ["a", "b", "c"]


def test_list_events_in_range_translates_refresh_error():
    service = MagicMock()
    service.events.return_value.list.return_value.execute.side_effect = RefreshError(
        "invalid_grant"
    )
    with pytest.raises(gcal_client.GCalReauthRequired):
        gcal_client.list_events_in_range(
            service,
            calendar_id="primary",
            start_utc=datetime(2026, 5, 22, 0, 0, tzinfo=UTC),
            end_utc=datetime(2026, 5, 23, 0, 0, tzinfo=UTC),
        )


def test_is_default_selected_picks_primary_and_owner_writer():
    assert gcal_client.is_default_selected({"primary": True, "accessRole": "reader"})
    assert gcal_client.is_default_selected({"accessRole": "owner"})
    assert gcal_client.is_default_selected({"accessRole": "writer"})
    assert not gcal_client.is_default_selected({"accessRole": "reader"})
    assert not gcal_client.is_default_selected({"accessRole": "freeBusyReader"})
