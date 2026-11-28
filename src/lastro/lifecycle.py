"""The life of a rule: which status may follow which, and when a date has passed.

    draft ──(a person promotes)──────────────▶ active
    active ──(an anchor broke, or valid_until passed, or a person asks)──▶ under_review
    under_review ──(a person confirms it still holds)──▶ active
    active | under_review ──(a newer rule replaces it)──▶ superseded
    anything ──(a person retires it)──────────▶ archived

Nothing leaves the vault. `superseded` and `archived` rules are no longer
handed to agents, and every query can still reach them with their reason.

This module holds the vocabulary and the date logic. The statements that
change a note live in `lastro.store`, the only module that opens the vault.
"""

from __future__ import annotations

from lastro.guard import GuardError
from lastro.model import STATUSES

# Where a rule may go from each status.
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("active", "archived"),
    "active": ("under_review", "superseded", "archived"),
    "under_review": ("active", "superseded", "archived"),
    "superseded": ("archived",),
    "archived": (),
}
assert tuple(TRANSITIONS) == STATUSES

# Statuses in which a rule is handed to agents: in force, or flagged for a person.
DELIVERED = ("active", "under_review")


def check_move(rule: str, old: str | None, new: str) -> None:
    """Raise unless a rule in status `old` may move to `new`."""
    if new not in STATUSES:
        raise GuardError(f"'{new}' is not a status (known: {', '.join(STATUSES)})")
    allowed = TRANSITIONS.get(old or "", ())
    if new not in allowed:
        options = ", ".join(allowed) or "nowhere: it is the last stop"
        raise GuardError(f"'{rule}' is {old}: it cannot become {new} (from {old} a rule can go to {options})")


def is_past(value: str | None, today: str) -> bool:
    """True when an ISO date lies before `today`.

    Dates in the vault may be cut to a month ('2026-11') or a year ('2026').
    A cut date covers its whole period: '2026' is past only from 2027 on.
    """
    value = (value or "").strip()
    if not value or not today:
        return False
    return value < today[: len(value)]


def expiry_reason(valid_until: str, today: str) -> str:
    return f"valid_until {valid_until} passed (noticed on {today})"


# Demotes rules whose valid_until passed. Runs at every open, so the status in
# the note always tells the truth. The comparison is the Cypher twin of is_past.
EXPIRE_STATEMENT = (
    "MATCH (r:Rule) "
    "WHERE r.status = 'active' AND r.valid_until IS NOT NULL AND toString(r.valid_until) <> '' "
    "AND toString(r.valid_until) < substring($today, 0, size(toString(r.valid_until))) "
    "SET r.status = 'under_review', "
    "r.review_reason = 'valid_until ' + toString(r.valid_until) + ' passed (noticed on ' + $today + ')' "
    "RETURN r.name AS name"
)
