"""commands/fly.py — FLY <direction>: Pixies use their wings.

New in TADA, no SPUR precedent (neither copy of the SPUR source lets a
Pixie fly). Flying is an ordinary move (commands/movement.py does the
work), except that scenery marked "fly_past" can't get in the way: broken
planks don't matter to someone who isn't climbing them (scenery/rules.py).

Everyone in the party goes the way they can (Ryan's design): a Pixie
leading allies or followers flies while they climb or follow behind, and
the planks can still break under them. See flight.py.
"""
from commands.base_command import Command, CommandResult, Mode
from commands.help import Help, HelpCategory
from commands.movement import MoveCommand
from flight import can_fly, plan_flight
from network_context import GameContext


class FlyCommand(Command):
    """Move by flying, for races with wings."""

    name    = 'fly'
    modes   = {Mode.GAME}
    counts_as_move = True

    help = Help(
        summary     = 'Fly in a direction, if you have wings.',
        description = (
            'Pixies can fly instead of walking or climbing, which keeps them '
            'clear of trouble underfoot. Allies and followers without wings '
            'climb or follow behind you. If they can\'t get through, you '
            'don\'t leave them behind.'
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

        flight = plan_flight(ctx)
        if flight.carried and not flight.climbers:
            from room_notices import names_phrase
            await ctx.send(f"You can't lift {names_phrase(flight.carried)} off the ground.")
            return CommandResult.fail(error='too_heavy')

        ctx.flying = flight
        try:
            return await MoveCommand().execute(ctx, *positional)
        finally:
            ctx.flying = None
