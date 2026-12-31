"""commands/rest.py — REST: sit down for a bit and get your strength back.

SPUR.MAIN.S:351 "rest" (is there time, and will the monster let you?) and
SPUR.MISC6.S:462 "rest" (what it does), the same on both branches:

    rest
     if mw print \\m$" won't let you!":goto advent
     gosub tim.chk:if ev-ex<260 print \\"You don't have enough time!":goto advent
    ...
     ew=ew-240:if hp<(25+xp) hp=hp+4:print "(hp+4)"
     if ps<15 ps=ps+4:print "Some strength returns    (+4)"
     if ps>20 ps=ps-2:print "You feel a tad hungry    (-2)"
     if pe<15 pe=pe+4:print "Some energy returns      (+4)"
     if pe>20 pe=pe-2:print "You feel a tad thirsty   (-2)"
     if pt<25 pt=pt+2:print "You feel a bit healthier (+2)"

Two differences from SPUR:
  - The cost. SPUR takes 4 minutes off your session, but nothing enforces a
    session limit here (config.session_time_limit_minutes), so resting makes
    you hungrier and thirstier instead, the same as a move does
    (counts_as_move, survival.py).
  - No -2 to Strength or Energy over 20. Those two are SPUR's hunger and
    thirst as well, which is what "a tad hungry" means. This port keeps
    food and drink separately, and the cost above already covers it.
"""
from __future__ import annotations

from base_classes import PlayerStat
from commands.base_command import Command, CommandResult, Mode
from commands.help import Help, HelpCategory
from network_context import GameContext

# stat, only if under, points gained, message
_STAT_GAINS = (
    (PlayerStat.STR, 15, 4, 'Some strength returns.'),
    (PlayerStat.EGY, 15, 4, 'Some energy returns.'),
    (PlayerStat.CON, 25, 2, 'You feel a bit healthier.'),
)
_HP_LIMIT = 25      # plus the player's level
_HP_GAIN  = 4


class RestCommand(Command):
    name    = 'rest'
    aliases = []
    modes   = {Mode.GAME}
    counts_as_move = True

    help = Help(
        summary     = 'Rest for a bit to get your strength back.',
        description = (
            'Resting gives you back some hit points, Strength, Energy and '
            'Constitution, if they are low. You can rest again and again, '
            "but it makes you hungrier and thirstier, and you can't rest "
            'with a monster about.'
        ),
        category = HelpCategory.GENERAL,
        usage    = [('rest', 'Rest for a bit.')],
        see_also = ['eat', 'drink', 'pray', 'stats'],
    )

    async def execute(self, ctx: GameContext, *args) -> CommandResult:
        from commands.messaging import is_in_combat
        from commands.tie import _monster_here
        from monsters import monster_display_name
        from room_notices import notify, who
        player = ctx.player

        monster = _monster_here(ctx)
        if monster is not None:
            await ctx.send(f"{monster_display_name(monster, capitalize=True)} won't let you!")
            return CommandResult.fail(error='monster_here')
        if is_in_combat(ctx):
            await ctx.send("You can't rest in the middle of a fight!")
            return CommandResult.fail(error='in_combat')

        lines = ['You rest for a bit...', 'Y-a-w-n...']
        hp = int(getattr(player, 'hit_points', 0) or 0)
        if hp < _HP_LIMIT + int(getattr(player, 'xp_level', 1) or 1):
            player.hit_points = hp + _HP_GAIN
            lines.append(f'Your wounds hurt less. (+{_HP_GAIN} hit points)')
        for stat, limit, gain, message in _STAT_GAINS:
            now = int(player.stats.get(stat, 0) or 0)
            if now < limit:
                player.stats[stat] = now + gain
                lines.append(f'{message} (+{gain} {stat.value})')
        lines.append('You feel rested.')
        player.unsaved_changes = True

        await notify(ctx, f'{who(player)} sits down to rest for a bit.')
        await ctx.send(lines)
        return CommandResult.ok()
