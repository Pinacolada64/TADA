"""tests/commands/test_strength_recovery.py

Getting Strength back: EAT (SPUR.SUB.S eat), REST (SPUR.MISC6.S rest) and
QUIT's small top-up (SPUR.LOGON.S:528-531).
"""
from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from base_classes import PlayerClass, PlayerRace, PlayerStat
from config import config
from commands.eat import EatCommand
from commands.quit import sign_off
from commands.rest import RestCommand
from items import Rations
from player import Player


def _ctx(**attrs):
    player = Player(name='Rulan')
    player.stats.update({stat: 10 for stat in PlayerStat})
    player.char_class = player.char_race = None
    for name, value in attrs.items():
        setattr(player, name, value)
    ctx = MagicMock()
    ctx.player = player
    ctx.client.room = 1
    ctx.server.active_combats = {}
    ctx.server.clients = {}
    ctx.send, ctx.send_room = AsyncMock(), AsyncMock()
    ctx.prompt = AsyncMock(return_value='')
    return ctx


def _sent(ctx) -> str:
    lines = []
    for call in ctx.send.await_args_list:
        for arg in call.args:
            lines.extend(arg if isinstance(arg, list) else [arg])
    return '\n'.join(lines)


class TestEat(unittest.IsolatedAsyncioTestCase):

    async def _eat(self, strength, *, roll_high=True, **attrs):
        ctx = _ctx(**attrs)
        ctx.player.stats[PlayerStat.STR] = strength
        ctx.player.inventory.add(Rations(number=5, name='LOAF OF BREAD', kind='food', price=30))
        with patch('survival.random.randint', side_effect=lambda low, high: high if roll_high else low):
            await EatCommand().execute(ctx, 'loaf')
        return ctx

    async def test_food_gives_strength_back(self):
        ctx = await self._eat(5, food=5)
        self.assertEqual(ctx.player.stats[PlayerStat.STR], 8)   # a 30-silver loaf: 1 to 3
        self.assertIn('(Some strength returns.)', _sent(ctx))

    async def test_druid_gets_two_more(self):
        ctx = await self._eat(5, food=5, char_class=PlayerClass.DRUID)
        self.assertEqual(ctx.player.stats[PlayerStat.STR], 10)

    async def test_stops_at_18_or_22_for_an_ogre(self):
        self.assertEqual((await self._eat(17, food=5)).player.stats[PlayerStat.STR], 18)
        ogre = await self._eat(21, food=5, char_race=PlayerRace.OGRE)
        self.assertEqual(ogre.player.stats[PlayerStat.STR], 22)

    async def test_never_lowers_a_strength_above_the_limit(self):
        ctx = await self._eat(25, food=5)
        self.assertEqual(ctx.player.stats[PlayerStat.STR], 25)
        self.assertNotIn('strength returns', _sent(ctx))

    async def test_weak_player_can_eat_on_a_full_stomach(self):
        ctx = await self._eat(3, food=config.survival_max)
        self.assertEqual(ctx.player.stats[PlayerStat.STR], 6)

    async def test_strong_player_with_a_full_stomach_keeps_the_food(self):
        ctx = await self._eat(18, food=config.survival_max)
        self.assertIn("You're not hungry.", _sent(ctx))
        self.assertEqual(len(list(ctx.player.inventory.entries())), 1)


class TestRest(unittest.IsolatedAsyncioTestCase):

    async def test_restores_what_is_low(self):
        ctx = _ctx(hit_points=10, xp_level=1)
        with patch('commands.tie._monster_here', return_value=None):
            await RestCommand().execute(ctx)
        stats = ctx.player.stats
        self.assertEqual(ctx.player.hit_points, 14)
        self.assertEqual((stats[PlayerStat.STR], stats[PlayerStat.EGY], stats[PlayerStat.CON]),
                         (14, 14, 12))
        self.assertEqual(stats[PlayerStat.WIS], 10)

    async def test_nothing_changes_once_well(self):
        ctx = _ctx(hit_points=26, xp_level=1)
        ctx.player.stats.update({PlayerStat.STR: 22, PlayerStat.EGY: 15, PlayerStat.CON: 25})
        before = dict(ctx.player.stats)
        with patch('commands.tie._monster_here', return_value=None):
            await RestCommand().execute(ctx)
        self.assertEqual(ctx.player.stats, before)
        self.assertEqual(ctx.player.hit_points, 26)

    async def test_a_monster_will_not_let_you(self):
        ctx = _ctx(hit_points=10)
        with patch('commands.tie._monster_here', return_value={'name': 'TROLL', 'number': 3}):
            result = await RestCommand().execute(ctx)
        self.assertFalse(result.success)    # so it costs no food or drink either
        self.assertEqual(ctx.player.hit_points, 10)
        self.assertIn("won't let you!", _sent(ctx))

    def test_costs_food_and_drink(self):
        self.assertTrue(RestCommand.counts_as_move)


class TestQuit(unittest.IsolatedAsyncioTestCase):

    async def test_two_points_back_up_to_spurs_limits(self):
        ctx = _ctx(hit_points=30)
        ctx.player.stats.update({
            PlayerStat.STR: 8, PlayerStat.EGY: 3, PlayerStat.WIS: 6,
            PlayerStat.INT: 7, PlayerStat.CON: 4,
        })
        await sign_off(ctx)
        stats = ctx.player.stats
        self.assertEqual(stats[PlayerStat.STR], 10)
        self.assertEqual(stats[PlayerStat.EGY], 5)
        self.assertEqual(stats[PlayerStat.WIS], 7)
        self.assertEqual(stats[PlayerStat.INT], 7)
        self.assertEqual(stats[PlayerStat.CON], 4)


if __name__ == '__main__':
    unittest.main()
