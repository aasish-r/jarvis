"""The card builders the Health page runs, in no particular order (#555).

Each builder owns one module so parallel work never shares a file. Ordering,
Pin/Hide, goals and prompts happen in ``assemble.py``.
"""

from app.domains.health.page.conditions import build_condition_cards
from app.domains.health.page.contract import CardBuilder
from app.domains.health.page.everyday import build_everyday_cards

CARD_BUILDERS: tuple[CardBuilder, ...] = (build_everyday_cards, build_condition_cards)
