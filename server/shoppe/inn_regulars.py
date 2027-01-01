"""shoppe/inn_regulars.py — the bard, the grumpy dwarf and the traveler.

Not in SPUR. While anybody is in the Inn, one of the regulars says or does
something every minute or so. The lines are in inn_chatter.json.

It costs next to nothing to run: an Inn with a player in it has one task,
which is asleep except when it sends a line, and an empty Inn has none.
There's a separate Inn on each of levels 1-5, so each gets its own.
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
from contextlib import asynccontextmanager
from pathlib import Path

from network_context import GameContext
from presence import others_present
from room_notices import room_of

log = logging.getLogger(__name__)

CHATTER_FILE = Path(__file__).parent.parent / 'inn_chatter.json'
REGULARS = ('bard', 'dwarf', 'traveler')

# Seconds to wait, picked at random between the two numbers
FIRST_WAIT = (15, 30)       # soon enough to notice them on a short visit
WAIT = (60, 120)


def load_chatter() -> list[str]:
    """Every regular's lines in one list, or an empty one if the file is
    missing or has a mistake in it: the Inn still works, just quietly."""
    try:
        data = json.loads(CHATTER_FILE.read_text(encoding='utf-8'))
        return [str(line) for who in REGULARS for line in data.get(who, [])]
    except (OSError, ValueError, AttributeError, TypeError):
        log.exception("inn_regulars: can't read %s", CHATTER_FILE)
        return []


async def _chatter(server, place: tuple, area: str) -> None:
    """Say a line to everyone in the Inn at *place* (level, room), again
    and again until cancelled. Each line is used once before any repeats."""
    lines = load_chatter()
    if not lines:
        return
    unused: list[str] = []
    wait = FIRST_WAIT
    while True:
        await asyncio.sleep(random.uniform(*wait))
        wait = WAIT
        if not unused:
            unused = random.sample(lines, len(lines))
        line = unused.pop()
        for client in list(server.clients.values()):
            # virtual_location rather than presence_area: somebody reading
            # news or writing mail in here isn't interrupted
            if (getattr(client, 'virtual_location', None) != area
                    or room_of(client) != place):
                continue
            try:
                await client.ctx.send(line)
            except Exception:
                log.warning('inn_regulars: send failed for %s', client)


@asynccontextmanager
async def regulars(ctx: GameContext, area: str):
    """`async with regulars(ctx, 'Inn'):` -- used just inside visit_area().
    The first player in starts the chatter, and the last one out stops it."""
    place = room_of(ctx.client)
    tasks = getattr(ctx.server, 'inn_chatter', None)
    if not isinstance(tasks, dict):
        tasks = ctx.server.inn_chatter = {}
    if place not in tasks or tasks[place].done():
        tasks[place] = asyncio.create_task(_chatter(ctx.server, place, area))
    try:
        yield
    finally:
        if not others_present(ctx, area) and place in tasks:
            tasks.pop(place).cancel()
