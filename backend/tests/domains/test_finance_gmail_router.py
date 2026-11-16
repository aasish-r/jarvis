def test_the_last_sync_time_is_sent_as_utc():
    from datetime import datetime

    from app.domains.finance.capture.schemas import GmailConnectionStatus

    status = GmailConnectionStatus(status="active", last_synced_at=datetime(2026, 11, 16, 19, 0))
    assert status.model_dump(mode="json")["last_synced_at"].endswith(("Z", "+00:00"))
