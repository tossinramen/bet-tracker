"""Compares the NBA price move with the spread trend before either one posts.

Same team: the moneyline gets one extra unit. Opposite teams: neither posts, and both
sides are saved at 0u so the decision can be checked later.
"""

import logging
import time

log = logging.getLogger(__name__)
EXTRA = 1
# If the other side still cannot be read this long after T-20, post at the normal size.
WAIT = 100


async def compare(partner, slug, team, cut):
    """Returns "agree", "conflict", "alone" or None to try again on the next pass."""
    if partner is None:
        return "alone"
    try:
        other = await partner.opinion(slug)
    except Exception as exc:
        late = time.time() > cut + WAIT
        log.warning("NBA agreement unknown for %s (late=%s): %s", slug, late, exc)
        return "alone" if late else None
    if other is None:
        return "alone"
    return "agree" if other == team else "conflict"


def skipped(row):
    log.info("NBA conflict on %s, %s not posted", row["slug"], row["label"])
    return dict(
        row, status="skipped", units=0, skipped_units=row["units"], agreement="conflict"
    )
