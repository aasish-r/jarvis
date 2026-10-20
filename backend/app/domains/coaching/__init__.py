"""The coaching signal framework (wave-1 foundations, issue #173).

A ``Signal`` is a fact computed deterministically from data the user already
records; the model only ever decides how to say it. This package owns the
value type, the one-per-turn selection rule, the per-signal state row that keeps
the coach from repeating itself, and the declared per-domain read tuple. No
surface, capability, prompt, bell item or notification is wired here yet.
"""

# Imported for its side effect: ``create_all`` sees the mining marker table when
# the coaching package is imported (#181). The test harness imports
# ``app.domains.coaching.models``, which runs this package initializer first.
from app.domains.coaching import mining_models  # noqa: F401
