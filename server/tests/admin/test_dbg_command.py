"""tests/test_dbg_command.py

Unit tests for commands/dbg.py: a fast shortcut for toggling
PlayerFlags.DEBUG_MODE without going through EditPlayer's flags menu.
"""
import unittest
from unittest.mock import AsyncMock, MagicMock

from commands.dbg import DbgCommand
from flags import PlayerFlags
from player import Player


def make_ctx(*, toggled_state=True):
    player = MagicMock()
    player.toggle_flag = MagicMock(return_value=(toggled_state, None))
    player.unsaved_changes = False

    ctx = MagicMock()
    ctx.player = player
    ctx.send = AsyncMock()
    return ctx


class TestDbgCommand(unittest.IsolatedAsyncioTestCase):

    async def test_toggle_on_reports_on(self):
        cmd = DbgCommand()
        ctx = make_ctx(toggled_state=True)
        res = await cmd.execute(ctx)
        self.assertTrue(res.success)
        ctx.send.assert_awaited_once_with('Debug mode: On.')

    async def test_toggle_off_reports_off(self):
        cmd = DbgCommand()
        ctx = make_ctx(toggled_state=False)
        res = await cmd.execute(ctx)
        self.assertTrue(res.success)
        ctx.send.assert_awaited_once_with('Debug mode: Off.')

    async def test_marks_unsaved_changes(self):
        cmd = DbgCommand()
        ctx = make_ctx()
        await cmd.execute(ctx)
        self.assertTrue(ctx.player.unsaved_changes)

    async def test_calls_toggle_flag_on_player(self):
        cmd = DbgCommand()
        ctx = make_ctx()
        await cmd.execute(ctx)
        ctx.player.toggle_flag.assert_called_once()


class TestWhoCanUseIt(unittest.IsolatedAsyncioTestCase):

    async def _dbg(self, *flags):
        player = Player(name='Rulan')
        for flag in flags:
            player.set_flag(flag)
        ctx = MagicMock()
        ctx.player = player
        ctx.send = AsyncMock()
        await DbgCommand().execute(ctx)
        return player.is_debug

    async def test_new_characters_start_with_it_off(self):
        self.assertFalse(Player(name='Rulan').is_debug)

    async def test_only_staff_can_turn_it_on(self):
        self.assertFalse(await self._dbg())
        self.assertTrue(await self._dbg(PlayerFlags.ADMIN))
        self.assertTrue(await self._dbg(PlayerFlags.DUNGEON_MASTER))

    async def test_anyone_can_turn_it_off(self):
        self.assertFalse(await self._dbg(PlayerFlags.DEBUG_MODE))


if __name__ == '__main__':
    unittest.main()
