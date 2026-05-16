import pytest


class _FakeClient:
    async def get_file(self, file_id):
        return {"file_path": f"photos/{file_id}.jpg"}

    async def download_file(self, file_path):
        return b"fakebytes-" + file_path.encode()


@pytest.mark.asyncio
async def test_ingest_photos_uploads_and_returns_attachment_ids(db, sample_user, fake_gcs):
    from app.domains.telegram.photo_ingest import ingest_photos

    ids = await ingest_photos(
        db,
        sample_user.id,
        telegram_file_ids=["a", "b"],
        client=_FakeClient(),
    )
    assert len(ids) == 2
    assert len(fake_gcs.objects) == 2
    for obj_path, meta in fake_gcs.objects.items():
        assert obj_path.startswith(f"users/{sample_user.id}/comments/")
        assert meta["mime_type"] == "image/jpeg"
