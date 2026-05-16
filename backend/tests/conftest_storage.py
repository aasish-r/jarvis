"""In-memory fake of app.domains.comments.storage for tests.

Patched in via the `fake_gcs` fixture; never makes a real network call.
"""

from datetime import UTC, datetime, timedelta

import pytest

from app.domains.comments import storage


class _FakeStore:
    def __init__(self):
        self.objects: dict[str, dict] = {}
        self.signed_uploads: list[dict] = []
        self.signed_views: list[dict] = []
        self.deleted: list[str] = []

    def reset(self):
        self.objects.clear()
        self.signed_uploads.clear()
        self.signed_views.clear()
        self.deleted.clear()


@pytest.fixture
def fake_gcs(monkeypatch):
    store = _FakeStore()

    def sign_upload_url(*, gcs_object, mime_type, expires_seconds=600):
        store.signed_uploads.append({"gcs_object": gcs_object, "mime_type": mime_type})
        return {
            "url": f"https://fake.gcs/upload/{gcs_object}",
            "expires_at": datetime.now(UTC) + timedelta(seconds=expires_seconds),
        }

    def sign_view_url(*, gcs_object, expires_seconds=600):
        store.signed_views.append(gcs_object)
        return {
            "url": f"https://fake.gcs/view/{gcs_object}",
            "expires_at": datetime.now(UTC) + timedelta(seconds=expires_seconds),
        }

    def stat_object(gcs_object):
        return store.objects.get(gcs_object)

    def delete_object(gcs_object):
        store.deleted.append(gcs_object)
        store.objects.pop(gcs_object, None)

    def upload_bytes(*, gcs_object, data, mime_type):
        store.objects[gcs_object] = {"size_bytes": len(data), "mime_type": mime_type}

    monkeypatch.setattr(storage, "sign_upload_url", sign_upload_url)
    monkeypatch.setattr(storage, "sign_view_url", sign_view_url)
    monkeypatch.setattr(storage, "stat_object", stat_object)
    monkeypatch.setattr(storage, "delete_object", delete_object)
    monkeypatch.setattr(storage, "upload_bytes", upload_bytes)

    return store
