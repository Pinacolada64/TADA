"""commands/editscenery.py — In-game scenery editor (admin only)."""
from commands.base_command import Command, CommandResult, Mode
from commands.help import Help, HelpCategory
from flags import PlayerFlags


class EditSceneryCommand(Command):
    name    = 'editscenery'
    aliases = ['es']
    modes   = {Mode.GAME}

    help = Help(
        summary  = 'Open the scenery editor (admin only).',
        description = ('Scenery is anything in a room that can change: a door that opens, a '
                       'branch that breaks. Each object has states, such as shut and open, '
                       'and rules that change it from one to another. The editor opens on a '
                       'menu. Type ? there for a guide with an example to follow.'),
        category = HelpCategory.ADMINISTRATIVE,
        usage    = [('editscenery', 'Change objects in rooms, and what they do.')],
        notes    = ['Requires the Administrator flag.',
                    'Type ? or h in any menu for help with it, or h and a number for one line.',
                    'Nothing changes until you save.',
                    'Changes are in the game as soon as you save.'],
        admin_notes = ['Edits server/scenery/level_<N>.json.'],
    )

    async def execute(self, ctx, *args) -> CommandResult:
        if not ctx.player.query_flag(PlayerFlags.ADMIN):
            await ctx.send("You don't have permission to use that command.")
            return CommandResult.fail(error='permission_denied')

        from scenery.editor import main as open_editor
        await open_editor(ctx)
        return CommandResult.ok()
