"""commands/light.py — LIGHT, DOUSE and FILL, for torches and lanterns. See
light.py. New in TADA."""
import light as lights
from commands.base_command import Command, CommandResult, Mode
from commands.help import Help, HelpCategory
from network_context import GameContext


class LightCommand(Command):
    name    = 'light'
    modes   = {Mode.GAME}

    help = Help(
        summary     = 'Light a torch or a lantern.',
        description = (
            'Some places are pitch black, and you need a light to see '
            'anything there. One light is enough for everyone in the room.\n\n'
            f'A torch burns for {lights.FULL[lights.TORCH_ID]} moves, then it\'s gone. '
            f'A lantern burns for {lights.FULL[lights.LANTERN_ID]} moves, and '
            '|command|FILL LANTERN|reset| fills it again from a flask of oil. '
            'The Shoppe\'s General Store sells all three. '
            '|command|DOUSE|reset| puts out your light and saves what\'s left.'
        ),
        category = HelpCategory.INTERACTION,
        usage    = [('light', 'Light whichever you have.'),
                    ('light torch', 'Light a torch.'),
                    ('light lantern', 'Light your lantern.')],
        see_also = ['douse', 'fill'],
    )

    async def execute(self, ctx: GameContext, *args) -> CommandResult:
        words = [word.lower() for word in self.parse_args(*args)[0]]
        if not words:
            # a lantern first, unless it's empty: it can be filled again
            for item_id in (lights.LANTERN_ID, lights.TORCH_ID):
                entry = lights._entry(ctx.player, item_id)
                if entry is not None and lights.fuel_left(entry.item) > 0:
                    break
        elif words[-1] == 'lantern':
            item_id = lights.LANTERN_ID
        elif words[-1] == 'torch':
            item_id = lights.TORCH_ID
        else:
            await ctx.send('You can light a torch or a lantern.')
            return CommandResult.fail(error='light_what')
        return CommandResult.ok() if await lights.light(ctx, item_id) else CommandResult.fail()


class DouseCommand(Command):
    name    = 'douse'
    aliases = ['extinguish']
    modes   = {Mode.GAME}

    help = Help(
        summary     = 'Put out your torch or lantern.',
        description = 'Puts out your light, and saves what\'s left for later.',
        category = HelpCategory.INTERACTION,
        usage    = [('douse', 'Put out whatever you have lit.')],
        see_also = ['light', 'fill'],
    )

    async def execute(self, ctx: GameContext, *args) -> CommandResult:
        return CommandResult.ok() if await lights.douse(ctx) else CommandResult.fail()


class FillCommand(Command):
    name    = 'fill'
    modes   = {Mode.GAME}

    help = Help(
        summary     = 'Fill your lantern with oil.',
        description = 'Pours a flask of oil into your lantern. One flask fills it.',
        category = HelpCategory.INTERACTION,
        usage    = [('fill lantern', 'Fill your lantern.')],
        see_also = ['light', 'douse'],
    )

    async def execute(self, ctx: GameContext, *args) -> CommandResult:
        words = [word.lower() for word in self.parse_args(*args)[0]]
        if words and 'lantern' not in words:
            await ctx.send('You can only fill a lantern.')
            return CommandResult.fail(error='fill_what')
        return CommandResult.ok() if await lights.fill_lantern(ctx) else CommandResult.fail()
