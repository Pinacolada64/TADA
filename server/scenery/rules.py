"""scenery/rules.py — what players see of an object, and what it does."""
from __future__ import annotations

import logging
import random

from scenery.state import current_state, set_state

log = logging.getLogger(__name__)

# LOOK AT THE PLANKS -> planks
_SKIP_WORDS = ('at', 'the')


def _objects_in(server, level: int, room_no: int) -> list:
    scenery = getattr(server, 'scenery', None)
    # isinstance: a bare test double's .scenery isn't a real dict
    return scenery.get((level, room_no), []) if isinstance(scenery, dict) else []


def _state_of(obj) -> dict:
    """The text and rules for the state *obj* is in. Empty if this room has
    nothing to say about it (a "same_as" object needn't list every state)."""
    return obj.states.get(current_state(obj), {})


def describe(server, level: int, room_no: int, desc: str) -> str:
    """*desc*, the room's own description, with each object's line in it."""
    for obj in _objects_in(server, level, room_no):
        text = _state_of(obj).get('room', '')
        if obj.replaces:
            desc = desc.replace(obj.replaces, text)
        elif text:
            desc = f'{desc} {text}'
    return desc.strip()


def look_text(ctx, target: str) -> str | None:
    """What LOOK or EXAMINE says about *target*, or None if it isn't
    scenery in this room."""
    words = target.lower().split()
    while words and words[0] in _SKIP_WORDS:
        words.pop(0)
    wanted = ' '.join(words)
    level = int(getattr(ctx.player, 'map_level', 1) or 1)
    room_no = int(getattr(ctx.client, 'room', 0) or 0)
    for obj in _objects_in(ctx.server, level, room_no):
        if wanted == obj.name or wanted in obj.words:
            state = _state_of(obj)
            return state.get('look') or state.get('room') or 'You see nothing special.'
    return None


def _hurt(player, damage: list[int]) -> int:
    """Take a random amount of hit points off *player*; return how many.
    Never the last one: scenery can hurt you, but not kill you."""
    before = int(getattr(player, 'hit_points', 0) or 0)
    lost = max(0, min(random.randint(*damage), before - 1))
    if lost:
        player.hit_points = before - lost
        player.unsaved_changes = True
    return lost


async def before_move(ctx, direction: str, *, level: int, room_no: int) -> bool:
    """Apply the rules for leaving this way. False means the player stays.

    Called by Server._move() before anyone moves, so when a leader is
    stopped, so is everyone following them.
    """
    from base_classes import compass_txts
    from room_notices import notify

    way = compass_txts.get(direction, direction).lower()
    for obj in _objects_in(ctx.server, level, room_no):
        rule = (_state_of(obj).get('on') or {}).get(way)
        if rule and rule.get('fly_past') and getattr(ctx, 'flying', False) is True:
            continue   # nobody climbing, nothing to break (commands/fly.py)
        if not rule or random.randint(1, 100) > rule.get('chance', 100):
            continue
        if 'become' in rule:
            set_state(obj, rule['become'])
        if rule.get('say'):
            await ctx.send(rule['say'])
        if rule.get('others'):
            await notify(ctx, rule['others'].format(name=ctx.player.name))
        if rule.get('damage'):
            lost = _hurt(ctx.player, rule['damage'])
            if lost:
                await ctx.send(f'(You lose {lost} hit point{"" if lost == 1 else "s"}.)')
        if rule.get('stop'):
            log.debug('%s stopped by %s going %s', ctx.player.name, obj.key, way)
            return False
    return True
