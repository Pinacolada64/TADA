"""shoppe/inn.py — the Inn (SPUR.INNS.S `inn` port).

Comes from an older SPUR than the one in SPUR-code/: Greg W. Davis's
v3.0 "Spur Inns Segment" (08/02/87). Neither master's nor skip's
SPUR-code/ has it.

[R]est costs 100, restores 0-14 hit points (`a=random(15):hp=hp+a`), sets
Strength to 25 (`ps=25`), then uses up the player's remaining time for
the day and logs them off (`ex=ev:goto tim.chk0`). [B]uy sells rations
1-10, the same ones as the Shoppe's General Store, so it reuses that.

Differences from the original, all deliberate:

- Entrance: v3.0 reached the inn by going IN from a room whose room
  command was 7 (SPUR.MAIN.S travel3: `if (di=7) and (rc=7)
  lk$="inn"`). No room in this port's level data has rc=7, so the inn is
  a Shoppe command word (INN) instead, like LOCKER and SCHOOL. main()
  needs nothing from the Shoppe, so a map room could call it as it is.
- One rest a day: this server has no daily time allowance for a rest to
  use up, and a player can log straight back in. Without a limit, rests
  could be bought back to back.
- Hit points: v3.0 had no ceiling here. rested_hp_limit() adds one.
- Strength already above 25 is left alone rather than lowered.
- The innkeeper says beforehand that resting ends the session, and asks.
- Costs are in silver, not gold.
- You stay until you choose to leave, instead of after one answer, so
  players can meet here and talk (presence.visit_area/prompt_in_area).
"""
import logging
import random

from network_context import GameContext
from presence import prompt_in_area, visit_area
from shoppe.inn_regulars import regulars

log = logging.getLogger(__name__)

_ROOM_COST = 100
_RESTED_STRENGTH = 25

# player.once_per_day entry; cleared at the first login of a new day
_ONCE_PER_DAY_KEY = 'INN'


def rested_hp_limit(player) -> int:
    """Hit points above which a night's rest does no more good.

    This port has no max-HP field. This is the same ceiling SPUR uses when
    eating or drinking restores hit points (SPUR.SUB.S:78,103:
    `zz=25:if pr=2 zz=27` / `if hp<(zz+xp) hp=hp+a`; race 2 is Ogre).
    """
    from base_classes import PlayerRace

    xp_level = int(getattr(player, 'xp_level', 1) or 1)
    base = 27 if getattr(player, 'char_race', None) == PlayerRace.OGRE else 25
    return base + xp_level


def _apply_rest(player) -> None:
    """Restore hit points and Strength; never lowers either."""
    from base_classes import PlayerStat

    # SPUR's random(15) is 0-14
    rested = min(player.hit_points + random.randint(0, 14), rested_hp_limit(player))
    player.hit_points = max(player.hit_points, rested)
    player.stats[PlayerStat.STR] = max(player.stats.get(PlayerStat.STR, 0), _RESTED_STRENGTH)
    player.unsaved_changes = True


async def _rest(ctx: GameContext) -> bool:
    """Rent a bed for the night. Returns True if the player slept, which
    ends their session."""
    from base_classes import PlayerMoneyTypes
    from commands.quit import sign_off

    player = ctx.player
    if _ONCE_PER_DAY_KEY in player.once_per_day:
        await ctx.send('"Thou hast already slept here today! Come back tomorrow."')
        return False

    await ctx.send([
        '',
        'The Innkeeper says:',
        f'"That will be {_ROOM_COST} silver pieces for the room."',
        '',
        '(You will sleep until you next log in: resting ends your session.)',
    ])
    raw = await prompt_in_area(ctx, 'Y/N', answers={'y', 'yes', 'n', 'no'},
                               preamble_lines=['Take the room? Y/N'])
    if raw is None or raw.strip().upper() not in ('Y', 'YES'):
        return False

    if not player.subtract_silver(PlayerMoneyTypes.IN_HAND, _ROOM_COST):
        await ctx.send('You do not have enough silver.')
        return False

    player.once_per_day.append(_ONCE_PER_DAY_KEY)
    _apply_rest(player)
    await ctx.send([
        '',
        'He collects his rent, and leads you to a room with a bed of straw.',
        '"Sleep well, mighty Adventurer!"',
        '',
    ])
    await sign_off(ctx)
    # Every later prompt now returns None, so the menus the player came in
    # through unwind to the main game loop, which saves and disconnects.
    ctx.closing = True
    return True


async def main(ctx: GameContext) -> None:
    """Rest for the night, or buy food and drink. (SPUR.INNS.S inn)"""
    await ctx.send([
        '',
        'The Innkeeper greets you:',
        '"Hail and well met, mighty adventurer! Art Thou here for [R]est or to '
        '[B]uy food and drink for your journey?"',
    ])
    async with visit_area(ctx, 'Inn'), regulars(ctx, 'Inn'):
        await _inn_session(ctx)


async def _inn_session(ctx: GameContext) -> None:
    """Inner inn loop, called after presence is established."""
    from shoppe.main import _general_store

    while True:
        raw = await prompt_in_area(
            ctx, 'Inn',
            answers={'r', 'rest', 'b', 'buy', 'q', 'x', ''},
            preamble_lines=[f'[R]est, [B]uy, or {ctx.player.return_key} to leave'])
        if raw is None:
            return
        choice = raw.strip().lower()
        if choice in ('', 'q', 'x'):
            return
        if choice in ('b', 'buy'):
            await ctx.send('The Innkeeper leads you to his stores.')
            await _general_store(ctx)
        elif choice in ('r', 'rest'):
            if await _rest(ctx):
                return
        else:
            await ctx.send('The Innkeeper looks puzzled.')
