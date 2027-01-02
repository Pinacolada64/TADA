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


def describe_dark(server, level: int, room_no: int) -> str:
    """What someone without a light notices about the objects here."""
    return ' '.join(text for obj in _objects_in(server, level, room_no)
                    if (text := _state_of(obj).get('dark', '')))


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
            if not state.get('look') and not state.get('room'):
                continue   # not here at the moment, like a rope nobody has tied
            return state.get('look') or state.get('room') or 'You see nothing special.'
    return None


def named_look_text(ctx, target: str) -> str | None:
    """look_text(), for LOOK and EXAMINE to try before they search for part
    of a name: "sand" is the sand here, and not the sand crab. None if
    something else here has *target* as its whole name."""
    from commands.examine import names_here
    text = look_text(ctx, target)
    if text is not None and any(target == (name or '').strip().lower() for name in names_here(ctx)):
        return None
    return text


def _hurt(someone, damage: list[int]) -> int:
    """Take a random amount of hit points off a player or an ally; return
    how many. Never the last one: scenery can hurt you, but not kill you."""
    before = int(getattr(someone, 'hit_points', 0) or 0)
    lost = max(0, min(random.randint(*damage), before - 1))
    if lost:
        someone.hit_points = before - lost
    return lost


def _points(lost: int) -> str:
    return f'{lost} hit point{"" if lost == 1 else "s"}'


async def _happens_to_player(ctx, rule: dict) -> None:
    from room_notices import notify
    if rule.get('say'):
        await ctx.send(rule['say'])
    if rule.get('others'):
        await notify(ctx, rule['others'].format(name=ctx.player.name))
    if rule.get('damage'):
        lost = _hurt(ctx.player, rule['damage'])
        if lost:
            ctx.player.unsaved_changes = True
            await ctx.send(f'(You lose {_points(lost)}.)')


async def _happens_to_climber(ctx, rule: dict, climber) -> None:
    """The leader is flying, and *climber* (flight.Climber) is the one the
    planks crack under. The leader reads what everyone else does."""
    from room_notices import notify_except
    if rule.get('others'):
        text = rule['others'].format(name=climber.name)
        await ctx.send(text)
        await notify_except(ctx, [text], [climber.ctx.client] if climber.ctx else [])
    if climber.ctx:
        # a follower who is playing: it happens to them, in their words
        if rule.get('say'):
            await climber.ctx.send(rule['say'])
        if rule.get('damage'):
            lost = _hurt(climber.ctx.player, rule['damage'])
            if lost:
                climber.ctx.player.unsaved_changes = True
                await climber.ctx.send(f'(You lose {_points(lost)}.)')
    elif climber.ally and rule.get('damage'):
        lost = _hurt(climber.ally, rule['damage'])
        if lost:
            ctx.player.unsaved_changes = True    # allies are saved with their leader
            await ctx.send(f'({climber.name} loses {_points(lost)}.)')


def _skipped(ctx, level: int, room_no: int, rule: dict) -> bool:
    """True if the rule's "unless" is so: {"rope": "tied"} means a rope
    hangs in this room, and nobody needs the planks."""
    unless = rule.get('unless') or {}
    return any(unless.get(obj.name) == current_state(obj)
               for obj in _objects_in(ctx.server, level, room_no))


def find_action(ctx, action: str):
    """(object, its rule) for something a player can do here right now, such
    as "tie rope" -- a key in the "do" block of the state an object is in.
    None if there's no such thing here."""
    level = int(getattr(ctx.player, 'map_level', 1) or 1)
    room_no = int(getattr(ctx.client, 'room', 0) or 0)
    for obj in _objects_in(ctx.server, level, room_no):
        rule = (_state_of(obj).get('do') or {}).get(action)
        if rule:
            return obj, rule
    return None


async def happened(ctx, rule: dict) -> None:
    """Tell the player and the room about an action that worked."""
    await _happens_to_player(ctx, rule)


async def before_move(ctx, direction: str, *, level: int, room_no: int) -> bool:
    """Apply the rules for leaving this way. False means the player stays.

    Called by Server._move() before anyone moves, so when a leader is
    stopped, so is everyone following them.
    """
    from base_classes import compass_txts
    from flight import flight_of
    from room_notices import names_phrase

    way = compass_txts.get(direction, direction).lower()
    flight = flight_of(ctx)
    for obj in _objects_in(ctx.server, level, room_no):
        rule = (_state_of(obj).get('on') or {}).get(way)
        if not rule or _skipped(ctx, level, room_no, rule):
            continue
        flying_past = flight is not None and bool(rule.get('fly_past'))
        if flying_past and not flight.climbers:
            continue   # nobody climbing, nothing to break
        if random.randint(1, 100) > rule.get('chance', 100):
            continue
        if 'become' in rule:
            set_state(obj, rule['become'])
        if flying_past:
            await _happens_to_climber(ctx, rule, random.choice(flight.climbers))
        else:
            await _happens_to_player(ctx, rule)
        if rule.get('stop'):
            if flying_past:
                await ctx.send(f"You won't leave {names_phrase(flight.climber_names)} behind, "
                               'so you land again.')
            log.debug('%s stopped by %s going %s', ctx.player.name, obj.key, way)
            return False
    return True
