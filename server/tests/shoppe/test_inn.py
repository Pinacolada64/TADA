"""tests/shoppe/test_inn.py

Covers shoppe/inn.py -- the Inn (v3.0 SPUR.INNS.S inn), reached from the
Merchant Shoppe via the free-text INN command word.
"""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from base_classes import PlayerMoneyTypes, PlayerRace, PlayerStat
from player import Player
from shoppe.inn import main as inn_main, rested_hp_limit


class _FakeCtx:
    closing = False

    def __init__(self, responses, player):
        self._q = list(responses)
        self.sent: list = []
        self.player = player
        self.send_room = AsyncMock()
        self.client = SimpleNamespace(room=1, ctx=self)
        self.server = SimpleNamespace(clients={1: self.client})

    async def send(self, *args):
        for a in args:
            self.sent.extend(a if isinstance(a, list) else [a])

    async def prompt(self, prompt_text: str = '', preamble_lines=None):
        # Same as the real GameContext: nothing can be asked once closing
        if self.closing:
            return None
        self.sent.extend(preamble_lines or [])
        return self._q.pop(0) if self._q else None

    def flat(self) -> str:
        return '\n'.join(str(x) for x in self.sent)


def _player(hp=20, silver=500, level=1, strength=10, race=PlayerRace.HUMAN) -> Player:
    player = Player(name='Rulan')
    player.char_race = race
    player.xp_level = level
    player.hit_points = hp
    player.experience = 0      # no random sign-off bonus
    player.once_per_day = []
    player.stats[PlayerStat.STR] = strength
    player.set_silver_absolute(PlayerMoneyTypes.IN_HAND, silver)
    return player


class TestInn(unittest.IsolatedAsyncioTestCase):
    async def _visit(self, player, *responses, roll=5):
        ctx = _FakeCtx(responses, player)
        with patch('shoppe.inn.random.randint', return_value=roll) as randint:
            await inn_main(ctx)
        self.randint = randint
        return ctx

    def _assert_no_rest(self, ctx, silver=500):
        player = ctx.player
        self.assertEqual(player.hit_points, 20)
        self.assertEqual(player.stats[PlayerStat.STR], 10)
        self.assertEqual(player.get_silver(PlayerMoneyTypes.IN_HAND), silver)
        self.assertFalse(ctx.closing)

    async def test_rest(self):
        player = _player()
        ctx = await self._visit(player, 'r', 'y')
        self.randint.assert_any_call(0, 14)
        self.assertEqual(player.hit_points, 25)
        self.assertEqual(player.stats[PlayerStat.STR], 25)
        self.assertEqual(player.get_silver(PlayerMoneyTypes.IN_HAND), 400)
        self.assertTrue(player.unsaved_changes)
        self.assertTrue(ctx.closing)
        self.assertIn('It is written!', ctx.flat())

    async def test_player_is_warned_before_paying(self):
        ctx = await self._visit(_player(), 'r', 'n')
        self.assertIn('ends your session', ctx.flat())
        self._assert_no_rest(ctx)

    async def test_hit_points_stop_at_the_limit(self):
        self.assertEqual(rested_hp_limit(_player(level=1)), 26)
        self.assertEqual(rested_hp_limit(_player(level=5)), 30)
        self.assertEqual(rested_hp_limit(_player(race=PlayerRace.OGRE)), 28)
        player = _player(hp=20)
        await self._visit(player, 'r', 'y', roll=14)
        self.assertEqual(player.hit_points, 26)

    async def test_rest_never_lowers_anything(self):
        player = _player(hp=40, strength=28)
        await self._visit(player, 'r', 'y')
        self.assertEqual(player.hit_points, 40)
        self.assertEqual(player.stats[PlayerStat.STR], 28)

    async def test_one_rest_a_day(self):
        player = _player()
        player.once_per_day = ['INN']
        ctx = await self._visit(player, 'r', 'y')
        self._assert_no_rest(ctx)
        self.assertIn('already slept', ctx.flat())

    async def test_exact_silver_is_enough_and_less_is_not(self):
        player = _player(silver=100)
        await self._visit(player, 'r', 'y')
        self.assertEqual(player.get_silver(PlayerMoneyTypes.IN_HAND), 0)
        ctx = await self._visit(_player(silver=99), 'r', 'y')
        self._assert_no_rest(ctx, silver=99)
        self.assertEqual(ctx.player.once_per_day, [])

    async def test_leaving_costs_nothing(self):
        for responses in (['', ], ['x'], ['r', ''], []):
            with self.subTest(responses=responses):
                self._assert_no_rest(await self._visit(_player(), *responses))

    async def test_buy_opens_the_general_store(self):
        ctx = _FakeCtx(['b', '1', ''], _player())
        await inn_main(ctx)
        self.assertIn('leads you to his stores', ctx.flat())
        self.assertIn('You buy the TEA for 15s.', ctx.flat())
        self.assertEqual(ctx.player.get_silver(PlayerMoneyTypes.IN_HAND), 485)
        self.assertFalse(ctx.closing)


class TestShoppeDispatch(unittest.IsolatedAsyncioTestCase):
    async def test_resting_leaves_the_shoppe_too(self):
        from shoppe.main import _shoppe_session, _show_menu
        player = _player()
        ctx = _FakeCtx(['inn', 'r', 'y', 'inn'], player)
        with patch('shoppe.main.others_present', return_value=[]):
            await _show_menu(ctx)
            await _shoppe_session(ctx, player)
        self.assertIn('[INN]', ctx.flat())
        self.assertTrue(ctx.closing)
        self.assertEqual(ctx._q, ['inn'])      # never asked again

    async def test_room_is_not_shown_to_a_sleeping_player(self):
        from commands.movement import _enter_shoppe
        for closing, shown in ((True, 0), (False, 1)):
            with self.subTest(closing=closing):
                ctx = MagicMock(closing=closing)
                ctx.server._show_room = AsyncMock()
                with patch('shoppe.main.main', new=AsyncMock()):
                    await _enter_shoppe(ctx)
                self.assertEqual(ctx.server._show_room.await_count, shown)


if __name__ == '__main__':
    unittest.main()
