FAKE_SHA = "a" * 40


async def test_health(client, monkeypatch):
    monkeypatch.delenv("GIT_SHA", raising=False)
    response = await client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "sha": "unknown"}


async def test_health_reports_the_baked_git_sha(client, monkeypatch):
    # The Dockerfile bakes the build commit into GIT_SHA; deploys read it back here.
    monkeypatch.setenv("GIT_SHA", FAKE_SHA)
    response = await client.get("/api/health")
    assert response.json() == {"status": "ok", "sha": FAKE_SHA}
