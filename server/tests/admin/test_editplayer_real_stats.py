"""tests/admin/test_editplayer_real_stats.py

editplayer's Attributes menu on a real Player. The stand-in player in
test_editplayer.py has no set_stat_absolute(), which hid that the real one
did nothing: the menu said "Strength set to 15." and changed nothing.
"""
from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, MagicMock

from base_classes import PlayerStat
from commands.editplayer import _attributes_menu
from player import Player


class TestAttributesMenu(unittest.IsolatedAsyncioTestCase):

    async def _edit(self, stat: PlayerStat, typed: str) -> Player:
        player = Player(name='Rulan')
        player.stats[PlayerStat.STR] = player.stats[PlayerStat.EGY] = 10
        player.unsaved_changes = False
        ctx = MagicMock()
        ctx.player = player
        ctx.send = AsyncMock()
        ctx.prompt = AsyncMock(return_value=typed)
        item = next(i for i in _attributes_menu(ctx).menu_items if i.text == stat.value)
        await item.action(ctx)
        self.shown = item.dot_leader_handler(ctx)
        return player

    async def test_a_new_value_is_kept_and_will_be_saved(self):
        player = await self._edit(PlayerStat.STR, '15')
        self.assertEqual(player.stats[PlayerStat.STR], 15)
        self.assertEqual(self.shown, '15')
        self.assertTrue(player.unsaved_changes)

    async def test_energy_can_go_up_to_25(self):
        player = await self._edit(PlayerStat.EGY, '25')
        self.assertEqual(player.stats[PlayerStat.EGY], 25)

    async def test_cancelling_changes_nothing(self):
        player = await self._edit(PlayerStat.STR, '')
        self.assertEqual(player.stats[PlayerStat.STR], 10)
        self.assertFalse(player.unsaved_changes)


if __name__ == '__main__':
    unittest.main()
