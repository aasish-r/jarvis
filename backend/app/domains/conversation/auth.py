"""Conversation auth: a user JWT OR a paired device token, resolving to one User.

Per ADR-0029 the Conversation API accepts either credential. The combined
verification lives in ``app.core.auth.dependencies.get_user_from_jwt_or_device``
so the journal write route (#146) can share it without importing this domain;
``get_conversation_user`` is the Conversation domain's name for that dependency.
"""

from __future__ import annotations

from app.core.auth.dependencies import get_user_from_jwt_or_device

get_conversation_user = get_user_from_jwt_or_device
