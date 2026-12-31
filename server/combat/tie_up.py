"""combat/tie_up.py — TIE <monster>: a Thief or an Assassin with a rope can
tie up the monster they're fighting. New in TADA (Ryan's idea).

A tied monster is helpless: it doesn't attack at all, and can't block the
way out, until it works itself loose. The rope is on the monster meanwhile,
not in the pack. When the fight ends, whoever tied it gets it back if
they're still there; if they left, it's gone. A monster that breaks free
sometimes snaps it.

Each class gets something more out of it:

  Thief     goes through the monster's pockets, once a fight
  Assassin  the next blow that lands does double damage

combat/engine.py calls in here in a few places and keeps the state in
CombatSession.tied (a TiedUp, or None).
"""
from __future__ import annotations

import logging
import random
from dataclasses import dataclass

from base_classes import PlayerClass
from items import Item, ItemCategory
from monsters import monster_display_name

log = logging.getLogger(__name__)

_HELPLESS_TURNS = 3
# Starting strength (which is also its hit points) from which it takes two:
# monsters.json's own "size" calls goblins and giants alike "huge"
_NEEDS_HELP_STRENGTH = 15

# Monsters a rope is no use against, by monsters.json number
_SNAKES   = {2, 9, 16, 27, 75, 121}              # and the SLICK EEL
_GHOSTS   = {30, 54, 70, 74, 92}                 # BANSHEE, wraiths, BLUE DJINN
_SHAPELESS = {33, 39, 46, 68, 100, 119}          # BLOB, YELLOW MOLD, GRAY OOZE...
_SWARMS   = {58, 72, 128, 129, 130, 132}         # more than one of them
_TOO_BIG  = {85, 86, 87, 95, 109, 110, 114, 131} # sea monsters, tanks, APPLE TREE


@dataclass
class TiedUp:
    owner:      object   # the GameContext whose rope it is
    turns_left: int      # monster turns it'll sit out
    strike:     bool     # an Assassin's double-damage blow is still to come
    carrier:    object = None   # the ally it came from, None for the owner's own pack


def _name(ctx) -> str:
    return getattr(ctx.player, 'name', None) or 'Someone'


def party_rope(player):
    """The rope *player* could use, as an inventory_select.ItemChoice (its
    .owner is the ally carrying it, or None for their own pack). Their own
    comes first. None if nobody in the party has one."""
    from inventory_select import gather_items
    from scenery.rope import ROPE_ID
    return next(iter(gather_items(
        player, category=ItemCategory.ITEM, include_allies=True,
        predicate=lambda item: getattr(item, 'id_number', None) == ROPE_ID)), None)


def _take_rope(player):
    """Take that rope out of its pack. Returns the ally it came from, or None."""
    rope = party_rope(player)
    if rope.owner is None:
        player.inventory.remove(rope.item)
    else:
        rope.entry.quantity -= 1
        if rope.entry.quantity < 1:
            rope.owner.items.remove(rope.entry)
    player.unsaved_changes = True
    return rope.owner


def why_not(ctx, monster: dict, session=None) -> str | None:
    """Why *ctx* can't even try to tie *monster* up, or None if they can."""
    player = ctx.player
    the_monster = monster_display_name(monster, capitalize=True)
    if getattr(player, 'char_class', None) not in (PlayerClass.THIEF, PlayerClass.ASSASSIN):
        return 'Only a Thief or an Assassin knows the knots for that.'
    if session is not None and session.tied is not None:
        return f'{the_monster} is already tied up.'
    if party_rope(player) is None:
        return "You don't have a rope."
    number = monster.get('number')
    if number in _SNAKES:
        return f'{the_monster} would slip out of any knot.'
    if number in _GHOSTS:
        return f'The rope would go right through {monster_display_name(monster)}.'
    if number in _SHAPELESS:
        return f"You can't find an end of {monster_display_name(monster)} to tie to the other."
    if number in _SWARMS:
        return "There's more than one of them, and you only have one rope."
    if number in _TOO_BIG:
        return "You'd need a much longer rope."
    return None


def _has_help(session, ctx) -> bool:
    from combat import lurk
    return lurk.has_living_ally(ctx.player) or any(other is not ctx for other in session.attackers)


def _chance(session, ctx) -> int:
    """Percent. Dexterity 10 against a slow troll is 60, for the first try."""
    dex = int((getattr(ctx.player, 'stats', None) or {}).get('Dexterity', 10) or 10)
    chance = 60 + 3 * (dex - 10) - 3 * (int(session.monster.get('to_hit') or 4) - 3)
    if session.is_surprise or session._lost_sight:
        chance += 20
    chance -= 20 * session.times_tied     # it's getting wise to this
    return max(10, min(90, chance))


async def try_tie(ctx, session) -> bool:
    """One attempt, at the cost of the turn. False if it was refused, which
    costs nothing; True if it was tried, whether or not it worked."""
    bystander = session.leader is not None and session.leader is not ctx
    async with session._lock:
        if session._done.is_set():
            await ctx.send('That fight is already over.')
            return False
        refusal = why_not(ctx, session.monster, session)
        strong = session.starting_strength >= _NEEDS_HELP_STRENGTH
        if refusal is None and strong and not _has_help(session, ctx):
            refusal = (f'{monster_display_name(session.monster, capitalize=True)} is too strong '
                       'to tie up on your own. You need somebody to hold on.')
        # The leader's failed try gives the monster its swing. Somebody
        # who's helping out has no such turns, so they get one try to each
        # of the monster's.
        turn = session._monster_attack_count
        if refusal is None and bystander and session.tie_tries.get(_name(ctx)) == turn:
            refusal = 'Wait for the right moment.'
        if refusal is not None:
            await ctx.send(refusal)
            return False

        if ctx not in session.attackers:
            await session._join_attacker(ctx)
        session.tie_tries[_name(ctx)] = turn
        mname = monster_display_name(session.monster)
        worked = random.randint(1, 100) <= _chance(session, ctx)
        session._lost_sight = False    # as after any attack
        if not worked:
            await ctx.send(f'You throw the rope around {mname}, but it shakes itself loose!')
            await ctx.send_room(f'{_name(ctx)} tries to tie up {mname}, and fails.',
                                exclude_self=True)
            return True

        carrier = _take_rope(ctx.player)
        is_assassin = ctx.player.char_class == PlayerClass.ASSASSIN
        tough = bool((session.monster.get('flags') or {}).get('tough'))
        session.tied = TiedUp(owner=ctx, strike=is_assassin, carrier=carrier,
                              turns_left=max(1, _HELPLESS_TURNS - strong - tough))
        session.times_tied += 1
        if carrier is not None:
            await ctx.send(f'{carrier.name} hands you a rope.')
        await ctx.send(f'You tie up {mname}! It is helpless, for now.')
        await ctx.send_room(f'{_name(ctx)} ties up {mname}!', exclude_self=True)
        if is_assassin:
            await ctx.send('You pick your spot. Your next hit will do double damage.')
        else:
            await _pick_pockets(ctx, session)
    return True


async def _pick_pockets(ctx, session) -> None:
    """A Thief's extra: a little silver, once a fight."""
    if session.pockets_picked or (session.monster.get('flags') or {}).get('no_gold'):
        return
    session.pockets_picked = True
    level = int(getattr(ctx.player, 'xp_level', 1) or 1)
    silver = random.randint(5, 15) + 5 * level
    from combat.engine import _give_silver
    _give_silver(ctx.player, silver)
    await ctx.send(f'You go through its pockets, and find {silver} silver.')


async def sits_out_turn(ctx, session) -> bool:
    """The monster's turn: True if it spends it tied up. On the turn it gets
    free it attacks as usual, so that's False."""
    tied = session.tied
    if tied is None:
        return False
    mname_cap = monster_display_name(session.monster, capitalize=True)
    if tied.turns_left > 0:
        tied.turns_left -= 1
        await ctx.send(f'{mname_cap} struggles, but the rope holds.' if tied.turns_left
                       else f'{mname_cap} struggles. The rope is working loose!')
        return True
    session.tied = None
    line = f'{mname_cap} breaks free!'
    await ctx.send(line)
    await ctx.send_room(line, exclude_self=True)
    if random.randint(1, 3) == 1:
        await _tell_owner(tied, session, 'Your rope snaps.')
    else:
        await _return_rope(tied, session)
    return False


def strike(ctx, session, result) -> None:
    """An Assassin's next blow on the monster they tied up lands double."""
    tied = session.tied
    if tied is not None and tied.strike and tied.owner is ctx and result.hit and result.damage > 0:
        tied.strike = False
        result.damage *= 2


async def fight_over(session) -> None:
    """The fight has ended, or its leader has left it: give the rope back if
    nobody's fighting any more."""
    tied = session.tied
    if tied is not None and session._done.is_set():
        session.tied = None
        await _return_rope(tied, session)


def _still_there(tied: TiedUp, session) -> bool:
    ctx = tied.owner
    return (getattr(ctx.client, 'room', None) == session.room_no
            and int(getattr(ctx.player, 'map_level', 1) or 1) == session.tie_level)


async def _tell_owner(tied: TiedUp, session, line: str) -> None:
    if _still_there(tied, session):
        try:
            await tied.owner.send(line)
        except Exception:   # hung up; the rope is already dealt with
            log.debug('could not tell %s about their rope', _name(tied.owner))


async def _return_rope(tied: TiedUp, session) -> None:
    """Back into the pack it came from, unless its owner has left it behind."""
    from scenery.rope import ROPE_ID
    player = tied.owner.player
    if not _still_there(tied, session):
        try:
            await tied.owner.send('You left your rope behind.')
        except Exception:
            log.debug('could not tell %s about their rope', _name(tied.owner))
        return
    rope = Item(id_number=ROPE_ID, name='rope', category=ItemCategory.ITEM)
    from inventory_select import _party_allies
    if any(ally is tied.carrier for ally in _party_allies(player)):
        from bar.ally_data import add_ally_item
        add_ally_item(tied.carrier, rope)
        player.unsaved_changes = True
        await _tell_owner(tied, session, f'{tied.carrier.name} takes back the rope.')
    elif player.inventory.add(rope):
        player.unsaved_changes = True
        await _tell_owner(tied, session, 'You take back your rope.')
    else:
        await _tell_owner(tied, session, 'Your pack is full, so you leave the rope behind.')
