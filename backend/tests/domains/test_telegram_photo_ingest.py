import pytest


class _FakeClient:
    async def get_file(self, file_id):
        return {"file_path": f"photos/{file_id}.jpg"}

    async def download_file(self, file_path):
        return b"fakebytes-" + file_path.encode()


class _OversizeOnFirstClient:
    """Raises ValueError("photo exceeds size cap") on the first download."""

    def __init__(self, oversized_ids: set[str]):
        self._oversized = oversized_ids

    async def get_file(self, file_id):
        return {"file_path": f"photos/{file_id}.jpg", "_file_id": file_id}

    async def download_file(self, file_path):
        # file_path embeds the file_id (photos/<id>.jpg)
        file_id = file_path.split("/", 1)[1].rsplit(".", 1)[0]
        if file_id in self._oversized:
            raise ValueError("photo exceeds size cap")
        return b"ok-" + file_path.encode()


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


@pytest.mark.asyncio
async def test_ingest_photos_skips_oversized_and_keeps_rest(db, sample_user, fake_gcs):
    """A single oversized photo must not abort the rest of the batch."""
    from app.domains.telegram.photo_ingest import ingest_photos

    client = _OversizeOnFirstClient(oversized_ids={"big"})
    ids = await ingest_photos(
        db,
        sample_user.id,
        telegram_file_ids=["small1", "big", "small2"],
        client=client,
    )
    # Two small photos succeed, the oversized one is skipped.
    assert len(ids) == 2
    assert len(fake_gcs.objects) == 2


@pytest.mark.asyncio
async def test_ingest_photos_skips_failed_download_continues_batch(db, sample_user, fake_gcs):
    """Any per-file exception is logged and skipped — batch continues."""
    from app.domains.telegram.photo_ingest import ingest_photos

    class _FlakyClient:
        async def get_file(self, file_id):
            return {"file_path": f"photos/{file_id}.jpg"}

        async def download_file(self, file_path):
            if "boom" in file_path:
                raise RuntimeError("network blew up")
            return b"ok-" + file_path.encode()

    ids = await ingest_photos(
        db,
        sample_user.id,
        telegram_file_ids=["one", "boom", "three"],
        client=_FlakyClient(),
    )
    assert len(ids) == 2
    assert len(fake_gcs.objects) == 2
