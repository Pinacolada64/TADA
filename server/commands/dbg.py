"""commands/dbg.py — DBG: quick toggle for PlayerFlags.DEBUG_MODE.

Debug mode already round-trips through EditPlayer's flags menu
(commands/editplayer.py), but that's several menu hops for something
toggled often during testing. This is just a shortcut to
player.toggle_flag(PlayerFlags.DEBUG_MODE) -- same underlying flag, no
new state.

Only Admins and Dungeon Masters can turn it on. Characters made before it
became off by default may still have it on, so anyone can turn it off.
"""
from __future__ import annotations

from commands.base_command import Command, CommandResult, Mode
from commands.help import Help, HelpCategory
from flags import PlayerFlags
from helpstaff.duty import is_admin_or_dm
from network_context import GameContext


class DbgCommand(Command):
    name    = 'dbg'
    modes   = {Mode.GAME}

    help = Help(
        summary  = 'Toggle debug mode on/off.',
        category = HelpCategory.ADMINISTRATIVE,
        usage    = [('dbg', 'Toggle debug mode (same flag as EditPlayer\'s Debug Mode).')],
        notes    = ['Admin or Dungeon Master only.'],
    )

    async def execute(self, ctx: GameContext, *args) -> CommandResult:
        player = ctx.player
        if not is_admin_or_dm(player) and not player.query_flag(PlayerFlags.DEBUG_MODE):
            await ctx.send('Only Admins and Dungeon Masters can use debug mode.')
            return CommandResult.fail('Not staff.')
        new_state, _ = player.toggle_flag(PlayerFlags.DEBUG_MODE)
        player.unsaved_changes = True
        await ctx.send(f"Debug mode: {'On' if new_state else 'Off'}.")
        return CommandResult.ok()
