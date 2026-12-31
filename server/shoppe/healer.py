"""shoppe/healer.py — the Healer's Den (SPUR.INNS.S `healer` port).

Comes from an older SPUR than the one in SPUR-code/: Greg W. Davis's
v3.0 "Spur Inns Segment" (08/02/87). Neither master's nor skip's
SPUR-code/ has it.

Differences from the original, all deliberate:

- Entrance: v3.0 reached the Den by going IN from a room whose room
  command was 9 (SPUR.MAIN.S travel3: `if (di=7) and (rc=9)
  lk$="healer"`). No room in this port's level data has rc=9, so the Den
  is a Shoppe command word (HEALER) instead, like LOCKER and SCHOOL.
- Healthy HP: v3.0 used xp*25, because it also multiplied hit points at
  every level-up (SPUR.MAIN.S:688 `hp=hp*xp`). Later SPUR and this port
  don't, so xp*25 would let a level 4 player buy 100 HP when everything
  else tops out around 30. See healthy_hp() for what's used instead.
- v3.0 *lowered* HP that was over the maximum (`if hp>t then hp=t`).
  Not ported: it would rob a player of a Scroll of Endurance's bonus.
- Costs are in silver, not gold.
- You stay until you choose to leave, even if you're unhurt, so players
  can meet here and talk (presence.visit_area/prompt_in_area).
"""
import logging

from network_context import GameContext
from presence import prompt_in_area, try_global_command, visit_area

log = logging.getLogger(__name__)

# SPUR.INNS.S: t=t1*25 -- 25 per missing hit point
_COST_PER_HP = 25


def healthy_hp(player) -> int:
    """Hit points at which the healer considers *player* unhurt.

    This port has no max-HP field. This is the same ceiling SPUR uses when
    eating or drinking restores hit points (SPUR.SUB.S:78,103:
    `zz=25:if pr=2 zz=27` / `if hp<(zz+xp) hp=hp+a`; race 2 is Ogre).
    """
    from base_classes import PlayerRace

    xp_level = int(getattr(player, 'xp_level', 1) or 1)
    base = 27 if getattr(player, 'char_race', None) == PlayerRace.OGRE else 25
    return base + xp_level


async def _ask_yes_no(ctx: GameContext, question: str) -> bool:
    raw = await prompt_in_area(ctx, 'Y/N', answers={'y', 'yes', 'n', 'no'},
                               preamble_lines=[f'{question} Y/N'])
    return raw is not None and raw.strip().upper() in ('Y', 'YES')


async def _ask_partial(ctx: GameContext, wounds: int) -> int:
    """SPUR.INNS.S heal.1a: ask how many hit points to restore.

    Returns an amount the player needs and can afford, or 0 to leave.
    """
    from base_classes import PlayerMoneyTypes

    player = ctx.player
    if not await _ask_yes_no(ctx, 'Would you like me to bind some of your wounds instead?'):
        return 0

    while True:
        raw = await ctx.prompt(
            'Hit points',
            preamble_lines=[
                f'How many hit points would you like restored? '
                f'(1-{wounds}, {player.return_key} to leave)'])
        if raw is None or not raw.strip():
            return 0
        try:
            amount = int(raw.strip())
        except ValueError:
            if await try_global_command(ctx, raw):      # SAY, WHO...
                continue
            await ctx.send('The healer waits for you to name a number.')
            continue
        if amount < 1:
            return 0
        if amount > wounds:
            await ctx.send('"When was your last eye examination?"')
            continue
        if player.get_silver(PlayerMoneyTypes.IN_HAND) < amount * _COST_PER_HP:
            await ctx.send(f'"That would cost {amount * _COST_PER_HP:,} silver, '
                           f'and you do not have it."')
            continue
        return amount


async def main(ctx: GameContext) -> None:
    """Buy back lost hit points at 25 silver each. (SPUR.INNS.S healer)"""
    await ctx.send(['', "You have entered the Healer's Den!", ''])
    async with visit_area(ctx, "Healer's Den"):
        welcome = await _consult(ctx)
        while True:
            raw = await prompt_in_area(
                ctx, 'Healer',
                answers={'h', 'heal', 'q', 'x', ''},
                preamble_lines=[f'[H]eal, or {ctx.player.return_key} to leave'])
            if raw is None or raw.strip().lower() in ('', 'q', 'x'):
                break
            if raw.strip().lower() in ('h', 'heal'):
                welcome = await _consult(ctx) or welcome
            else:
                await ctx.send('The healer does not understand you.')
        if welcome:
            await ctx.send('The healer says, "Come again soon!" as you leave.')


async def _consult(ctx: GameContext) -> bool:
    """The healer looks the player over and offers to heal them. Returns
    False if they aren't hurt, and so not welcome."""
    from base_classes import PlayerMoneyTypes

    player = ctx.player
    wounds = healthy_hp(player) - int(player.hit_points or 0)
    if wounds <= 0:
        await ctx.send('"You do not need my services... begone! I have work to do!"')
        return False

    silver = player.get_silver(PlayerMoneyTypes.IN_HAND)
    full_cost = wounds * _COST_PER_HP
    await ctx.send([
        '"Step right this way... I see you need my help."',
        '',
        f'Hit points: {player.hit_points} of {healthy_hp(player)}',
        f'Silver in hand: {silver:,}',
        '',
        f'"I will heal all your wounds for {full_cost:,} pieces of silver."',
    ])

    amount = 0
    if await _ask_yes_no(ctx, 'Do you agree?'):
        if silver >= full_cost:
            amount = wounds
        else:
            await ctx.send('"Do not try my patience, adventurer. You do not have '
                           'enough silver to cover the costs of the healing process."')

    # Not in the original, which offered this even to a penniless player.
    if not amount and silver >= _COST_PER_HP:
        amount = await _ask_partial(ctx, wounds)

    if amount and player.subtract_silver(PlayerMoneyTypes.IN_HAND, amount * _COST_PER_HP):
        player.hit_points += amount
        player.unsaved_changes = True
        await ctx.send([
            '',
            '"Good! This will only take a minute..."',
            '',
            'The healer appears to go into a trance for a second and then reaches '
            'out to touch you. You feel the blood within your veins start to pulse '
            'strongly within you. After a while, the healer stops and your wounds '
            'have been healed.',
            '',
            f'(Hit points: {player.hit_points})',
        ])
    return True
