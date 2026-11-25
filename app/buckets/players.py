"""Which buckets this browser has joined, kept in the signed session cookie (D-003).

`session["rb_players"]` maps a join code to `[player_id, joined_at]`. An entry lasts
12 hours from joining (no sliding renewal). The server also checks the `players` row on
every request, so a player the host removed is sent back to the join page. At most
MAX_ENTRIES buckets are remembered; the oldest is dropped first.
"""

import time

from flask import session

KEY = "rb_players"
ENTRY_LIFETIME = 12 * 60 * 60
MAX_ENTRIES = 8


def clock() -> float:
    """Current time in seconds. Tests replace this module attribute."""
    return time.time()


def _entries() -> dict[str, list[int]]:
    raw = session.get(KEY)
    if not isinstance(raw, dict):
        return {}
    good: dict[str, list[int]] = {}
    for code, value in raw.items():
        if (
            isinstance(code, str)
            and isinstance(value, list)
            and len(value) == 2
            and all(isinstance(v, int) for v in value)
        ):
            good[code] = value
    return good


def player_id(code: str) -> int | None:
    """This browser's player id in bucket `code`, or None (never joined, or expired)."""
    entry = _entries().get(code)
    if entry is None:
        return None
    pid, joined = entry
    age = clock() - joined
    if age < 0 or age >= ENTRY_LIFETIME:
        forget(code)
        return None
    return pid


def remember(code: str, pid: int) -> None:
    entries = _entries()
    entries.pop(code, None)
    entries[code] = [pid, int(clock())]
    while len(entries) > MAX_ENTRIES:
        oldest = min(entries, key=lambda c: entries[c][1])
        entries.pop(oldest)
    session[KEY] = entries


def forget(code: str) -> None:
    entries = _entries()
    if entries.pop(code, None) is not None:
        session[KEY] = entries
