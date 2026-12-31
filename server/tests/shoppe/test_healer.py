"""tests/shoppe/test_healer.py

Covers shoppe/healer.py -- the Healer's Den (v3.0 SPUR.INNS.S healer),
reached from the Merchant Shoppe via the free-text HEALER command word.
"""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from base_classes import PlayerMoneyTypes, PlayerRace
from player import Player
from shoppe.healer import healthy_hp, main as healer_main


class _FakeCtx:
    def __init__(self, responses, player):
        self._q = list(responses)
        self.sent: list = []
        self.player = player
        self.client = SimpleNamespace(room=1, ctx=self)
        self.server = SimpleNamespace(clients={1: self.client})

    async def send(self, *args):
        for a in args:
            self.sent.extend(a if isinstance(a, list) else [a])

    async def prompt(self, prompt_text: str = '', preamble_lines=None):
        self.sent.extend(preamble_lines or [])
        return self._q.pop(0) if self._q else None

    def flat(self) -> str:
        return '\n'.join(str(x) for x in self.sent)


def _player(hp=16, silver=1000, level=1, race=PlayerRace.HUMAN) -> Player:
    player = Player(name='Rulan')
    player.char_race = race
    player.xp_level = level
    player.hit_points = hp
    player.set_silver_absolute(PlayerMoneyTypes.IN_HAND, silver)
    return player


class TestHealer(unittest.IsolatedAsyncioTestCase):
    async def _visit(self, player, *responses):
        ctx = _FakeCtx(responses, player)
        await healer_main(ctx)
        return ctx

    def _assert(self, player, hp, silver):
        self.assertEqual(player.hit_points, hp)
        self.assertEqual(player.get_silver(PlayerMoneyTypes.IN_HAND), silver)

    def test_healthy_hp_scales_with_level_and_ogre(self):
        self.assertEqual(healthy_hp(_player(level=1)), 26)
        self.assertEqual(healthy_hp(_player(level=5)), 30)
        self.assertEqual(healthy_hp(_player(level=1, race=PlayerRace.OGRE)), 28)

    async def test_full_heal_costs_25_per_point(self):
        player = _player(hp=16, silver=1000)      # 10 wounds
        await self._visit(player, 'y')
        self._assert(player, 26, 750)
        self.assertTrue(player.unsaved_changes)

    async def test_exact_silver_is_enough(self):
        player = _player(hp=16, silver=250)
        await self._visit(player, 'y')
        self._assert(player, 26, 0)

    async def test_unhurt_player_is_turned_away(self):
        player = _player(hp=26)
        ctx = await self._visit(player, 'y')
        self._assert(player, 26, 1000)
        self.assertIn('begone', ctx.flat())

    async def test_hp_above_healthy_is_not_lowered(self):
        player = _player(hp=40)
        await self._visit(player, 'y')
        self._assert(player, 40, 1000)

    async def test_decline_then_partial(self):
        player = _player(hp=16, silver=1000)
        await self._visit(player, 'n', 'y', '4')
        self._assert(player, 20, 900)

    async def test_cannot_afford_full_falls_back_to_partial(self):
        player = _player(hp=16, silver=100)
        ctx = await self._visit(player, 'y', 'y', '4')
        self._assert(player, 20, 0)
        self.assertIn('Do not try my patience', ctx.flat())

    async def test_partial_reasks_on_bad_amounts(self):
        player = _player(hp=16, silver=100)
        ctx = await self._visit(player, 'n', 'y', '11', 'lots', '5', '2')
        self._assert(player, 18, 50)
        self.assertIn('eye examination', ctx.flat())
        self.assertIn('125 silver', ctx.flat())

    async def test_leaving_costs_nothing(self):
        for responses in (['n', 'n'], ['n', 'y', ''], ['n', 'y', '0'],
                          ['n', 'y', '-3'], []):
            with self.subTest(responses=responses):
                player = _player()
                await self._visit(player, *responses)
                self._assert(player, 16, 1000)

    async def test_too_poor_for_one_point_is_not_offered_partial(self):
        player = _player(silver=24)
        ctx = await self._visit(player, 'y', 'y', '1')
        self._assert(player, 16, 24)
        self.assertNotIn('bind some of your wounds', ctx.flat())


class TestShoppeDispatch(unittest.IsolatedAsyncioTestCase):
    async def test_healer_word_opens_the_den(self):
        from shoppe.main import _shoppe_session, _show_menu
        player = _player()
        ctx = _FakeCtx(['healer', 'y', 'q'], player)
        with patch('shoppe.main.others_present', return_value=[]):
            await _show_menu(ctx)
            await _shoppe_session(ctx, player)
        self.assertEqual(player.hit_points, 26)
        self.assertIn('[HEALER]', ctx.flat())


if __name__ == '__main__':
    unittest.main()
