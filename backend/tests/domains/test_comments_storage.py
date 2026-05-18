def test_storage_signs_upload_url(monkeypatch):
    from app.domains.comments import storage

    monkeypatch.setattr(storage, "_bucket_name", lambda: "test-bucket")

    fake = FakeBucket()
    monkeypatch.setattr(storage, "_get_bucket", lambda: fake)
    # Skip ADC discovery — irrelevant to URL-shape test and would fail in CI.
    monkeypatch.setattr(storage, "_signing_kwargs", dict)

    result = storage.sign_upload_url(
        gcs_object="users/u1/comments/a1/x.jpg", mime_type="image/jpeg", expires_seconds=600
    )
    assert result["url"].startswith("https://signed.example/")
    assert result["expires_at"]


def test_storage_signs_view_url(monkeypatch):
    from app.domains.comments import storage

    fake = FakeBucket()
    monkeypatch.setattr(storage, "_get_bucket", lambda: fake)
    monkeypatch.setattr(storage, "_signing_kwargs", dict)

    result = storage.sign_view_url(gcs_object="users/u1/comments/a1/x.jpg", expires_seconds=600)
    assert result["url"].startswith("https://signed.example/")


class FakeBlob:
    def __init__(self, name):
        self.name = name
        self.size = 1234
        self.content_type = "image/jpeg"

    def generate_signed_url(self, **_):
        return f"https://signed.example/{self.name}"

    def reload(self):
        pass

    def exists(self):
        return True


class FakeBucket:
    def blob(self, name):
        return FakeBlob(name)
