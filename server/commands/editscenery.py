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
        category = HelpCategory.ADMINISTRATIVE,
        usage    = [('editscenery', 'Change objects in rooms, and what they do.')],
        notes    = ['Requires the Administrator flag.',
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
