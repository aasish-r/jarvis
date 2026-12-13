"""The owner's own date, not the UTC date, decides what counts as a future date of birth."""

from datetime import UTC, date, datetime

import pytest

from app.domains.memory import private
from tests.test_core_time import _freeze


@pytest.mark.asyncio
async def test_future_dob_check_uses_owner_date_at_2330_utc_for_ist_owner(db, sample_user):
    sample_user.timezone = "Asia/Kolkata"
    await db.flush()
    # 23:30 UTC on 2026-01-15 is already 2026-01-16 in India.
    with _freeze(datetime(2026, 1, 15, 23, 30, tzinfo=UTC)):
        # 2026-01-16 is "today" for the owner: not a valid birth date.
        with pytest.raises(private.InvalidPrivateFact):
            await private.set_private(db, sample_user.id, "date_of_birth", None, "2026-01-16")
        # The day before is fine.
        result = await private.set_private(db, sample_user.id, "date_of_birth", None, "2026-01-15")
    assert result is not None
    assert date(2026, 1, 15).isoformat() == "2026-01-15"
