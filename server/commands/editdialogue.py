"""commands/editdialogue.py — In-game dialogue editor (admin only)."""
from commands.base_command import Command, CommandResult, Mode
from commands.help import Help, HelpCategory
from flags import PlayerFlags


class EditDialogueCommand(Command):
    name    = 'editdialogue'
    aliases = ['ed']
    modes   = {Mode.GAME}

    help = Help(
        summary  = 'Open the dialogue editor (admin only).',
        category = HelpCategory.ADMINISTRATIVE,
        usage    = [('editdialogue', 'Change what the Inn regulars and the little girl say.')],
        notes    = ['Requires the Administrator flag.',
                    'Lines are picked at random, so a new one can take a while to turn up.'],
        admin_notes = ['Edits inn_chatter.json and little_girl_hints.json.'],
    )

    async def execute(self, ctx, *args) -> CommandResult:
        if not ctx.player.query_flag(PlayerFlags.ADMIN):
            await ctx.send("You don't have permission to use that command.")
            return CommandResult.fail(error='permission_denied')

        from dialogue_editor import main as open_editor
        await open_editor(ctx)
        return CommandResult.ok()
