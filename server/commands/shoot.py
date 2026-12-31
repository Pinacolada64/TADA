"""commands/shoot.py — SHOOT ROPE <direction>: an Archer ties a rope to an
arrow and shoots it where nobody can climb. See scenery/rope.py.

New in TADA. Shooting at a monster is still ATTACK.
"""
from commands.base_command import Command, CommandResult, Mode
from commands.help import Help, HelpCategory
from network_context import GameContext

_DIRECTIONS = {'n': 'north', 's': 'south', 'e': 'east', 'w': 'west', 'u': 'up', 'd': 'down'}


class ShootCommand(Command):
    name    = 'shoot'
    modes   = {Mode.GAME}

    help = Help(
        summary     = 'Shoot a rope up a tree or across a gap.',
        description = (
            'An Archer can tie a rope to an arrow and shoot it somewhere '
            'nobody can reach. The rope stays there for everyone to use. '
            'You need a rope, a readied bow and at least one arrow loaded.\n\n'
            'Whoever put a rope up can take it back with |command|GET ROPE|reset|. '
            'A rope left hanging falls down after a day.'
        ),
        category = HelpCategory.INTERACTION,
        usage    = [('shoot rope <direction>', 'Shoot a rope that way.')],
        examples = [('shoot rope up', 'Shoots a rope to whatever is overhead.')],
        see_also = ['tie'],
    )

    async def execute(self, ctx: GameContext, *args) -> CommandResult:
        words = [word.lower() for word in self.parse_args(*args)[0]]
        if not words or words[0] != 'rope':
            await ctx.send('You can |command|SHOOT ROPE UP|reset|, or |command|ATTACK|reset| '
                           'a monster.')
            return CommandResult.fail(error='shoot_what')
        way = words[-1]
        way = _DIRECTIONS.get(way, way)
        if way not in _DIRECTIONS.values():
            await ctx.send('Which way? Try |command|SHOOT ROPE UP|reset|.')
            return CommandResult.fail(error='no_direction')
        from scenery.rope import shoot_rope
        return CommandResult.ok() if await shoot_rope(ctx, way) else CommandResult.fail()
