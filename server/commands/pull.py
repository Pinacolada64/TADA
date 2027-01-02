"""commands/pull.py — PULL <thing>: a lever, or anything else the scenery
says can be pulled (scenery/pull.py). New in TADA."""
from commands.base_command import Command, CommandResult, Mode
from commands.help import Help, HelpCategory
from network_context import GameContext


class PullCommand(Command):
    name    = 'pull'
    modes   = {Mode.GAME}

    help = Help(
        summary     = 'Pull a lever, or something else in the room.',
        description = (
            'Pulls something that is part of the room. What happens may not '
            'happen where you are standing. |command|LOOK|reset| at things '
            'first: some come with a warning.'
        ),
        category = HelpCategory.INTERACTION,
        usage    = [('pull <thing>', 'Pull it, and see what happens.')],
        examples = [('pull lever', 'Pulls the lever here, if there is one.')],
        see_also = ['look'],
    )

    async def execute(self, ctx: GameContext, *args) -> CommandResult:
        from scenery.pull import pull
        words = [word.lower() for word in self.parse_args(*args)[0]]
        if not words:
            await ctx.send('Pull what?')
        elif await pull(ctx, words[-1]):   # PULL THE BIG LEVER -> lever
            return CommandResult.ok()
        return CommandResult(success=False, error='cannot_pull')
