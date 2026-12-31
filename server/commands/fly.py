"""commands/fly.py — FLY <direction>: Pixies use their wings.

New in TADA, no SPUR precedent (neither copy of the SPUR source lets a
Pixie fly). Flying is an ordinary move (commands/movement.py does the
work), except that scenery marked "fly_past" can't get in the way: broken
planks don't matter to someone who isn't climbing them (scenery/rules.py).

Flying is for the whole party or nobody (Ryan's rule, see the `can_fly`
entry in TODO.md): if an ally or a follower can't fly, the player can't
leave them behind.
"""
from base_classes import PlayerRace
from commands.base_command import Command, CommandResult, Mode
from commands.help import Help, HelpCategory
from commands.movement import MoveCommand
from network_context import GameContext

_FLYING_RACES = {PlayerRace.PIXIE}


def can_fly(player) -> bool:
    return getattr(player, 'char_race', None) in _FLYING_RACES


def grounded_companions(ctx) -> tuple[list[str], list[str]]:
    """(allies, followers): names of everyone going along who can't fly.

    No ally can fly yet. Logged-off or unconscious followers are carried,
    and a Pixie can't lift anyone, so they count too.
    """
    import guild_follow
    from bar.allies import owned_allies
    allies = [ally.name for ally in owned_allies(ctx.player)]
    group = guild_follow.gather_group(
        ctx, from_level=int(getattr(ctx.player, 'map_level', 1) or 1),
        from_room=int(getattr(ctx.client, 'room', 1) or 1))
    flyers = {fctx.player.name for fctx in group.moving if can_fly(fctx.player)}
    awake = [name for name in group.following if name not in flyers]
    return allies, awake + group.unconscious


class FlyCommand(Command):
    """Move by flying, for races with wings."""

    name    = 'fly'
    modes   = {Mode.GAME}
    counts_as_move = True

    help = Help(
        summary     = 'Fly in a direction, if you have wings.',
        description = (
            'Pixies can fly instead of walking or climbing, which keeps them '
            'clear of trouble underfoot. Everyone with you has to be able to '
            'fly too: you can\'t leave allies or followers behind.'
        ),
        category = HelpCategory.MOVEMENT,
        usage    = [('fly <direction>', 'Fly up, down, north, south, east or west.')],
        examples = [('fly up', 'Flies up, without touching whatever others would climb.')],
    )

    async def execute(self, ctx: GameContext, *args) -> CommandResult:
        positional, _ = self.parse_args(*args)

        if not can_fly(ctx.player):
            await ctx.send('You flap your arms, but nothing happens.')
            return CommandResult.fail(error='cannot_fly')
        if not positional:
            await ctx.send('Fly where? Try |command|FLY UP|reset|.')
            return CommandResult.fail('No direction.', error='no_direction')

        from room_notices import names_phrase
        allies, followers = grounded_companions(ctx)
        if allies or followers:
            await ctx.send(f"{names_phrase(allies + followers)} can't fly, "
                           "and you can't leave them behind.")
            if followers and not allies:
                await ctx.send('Type |command|STAY|reset| first if you want to go alone.')
            return CommandResult.fail(error='party_cannot_fly')

        ctx.flying = True
        try:
            return await MoveCommand().execute(ctx, *positional)
        finally:
            ctx.flying = False
