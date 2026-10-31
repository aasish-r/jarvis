"""Device-capture contract fixtures for the phone-only capture tests (#331).

The Kotlin filter/parser test and the backend read the same JSON contract file,
so an allowlist or extraction drift between phone and server fails a suite.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from app.domains.finance.capture.pipeline import RawCapture

# --- Android device capture contract (#331) ----------------------------------
#
# The contract fixture lives in the Android module's test resources because the
# Kotlin filter/parser test loads it as a classpath resource; this loader is how
# the backend test reads the exact same file, so client/server drift fails a
# suite instead of shipping.

DEVICE_CONTRACT_PATH = (
    Path(__file__).resolve().parents[3]
    / "mobile"
    / "android-wellbeing-app"
    / "src"
    / "test"
    / "resources"
    / "finance_device_capture_contract.json"
)

DEVICE_CONTRACT_RECEIVED_AT = datetime(2026, 10, 31, 0, 0, 0)


def load_device_contract() -> dict:
    """The shared Android↔backend capture contract cases."""
    return json.loads(DEVICE_CONTRACT_PATH.read_text(encoding="utf-8"))


def device_capture(case: dict, *, external_id: str | None = None) -> RawCapture:
    """Build the pipeline's RawCapture from one contract case."""
    return RawCapture(
        source=case["source"],
        external_message_id=external_id or f"device-{case['name']}",
        sender=case["sender"],
        subject=case["title"],
        body=case["body"],
        received_at=DEVICE_CONTRACT_RECEIVED_AT,
    )
