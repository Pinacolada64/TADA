"""commands/tie.py — TIE ROPE: hang a rope for others to climb. See
scenery/rope.py. New in TADA."""
from commands.base_command import Command, CommandResult, Mode
from commands.help import Help, HelpCategory
from network_context import GameContext


class TieCommand(Command):
    name    = 'tie'
    modes   = {Mode.GAME}

    help = Help(
        summary     = 'Tie a rope where others can climb it.',
        description = (
            'Ties your rope to whatever is here, if there is something to '
            'tie it to. Anyone can climb it until you take it back with '
            '|command|GET ROPE|reset|, or until it falls down after a day.'
        ),
        category = HelpCategory.INTERACTION,
        usage    = [('tie rope', 'Tie your rope here.')],
        see_also = ['shoot'],
    )

    async def execute(self, ctx: GameContext, *args) -> CommandResult:
        words = [word.lower() for word in self.parse_args(*args)[0]]
        if not words or words[0] != 'rope':
            await ctx.send('Tie what? Try |command|TIE ROPE|reset|.')
            return CommandResult.fail(error='tie_what')
        if 'arrow' in words:   # TIE ROPE TO ARROW
            await ctx.send('Good idea! |command|SHOOT ROPE UP|reset| ties it and shoots it.')
            return CommandResult.ok()
        from scenery.rope import tie_rope
        return CommandResult.ok() if await tie_rope(ctx) else CommandResult.fail()
