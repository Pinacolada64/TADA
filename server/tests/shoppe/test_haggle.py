"""tests/shoppe/test_haggle.py — haggling in the armory (shoppe/haggle.py)."""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest.mock import patch

from base_classes import PlayerMoneyTypes, PlayerStat
from inventory import Inventory
from shoppe import haggle as haggle_module
from shoppe.armory import _buy, _sell, protection
from shoppe.haggle import accept_chance, haggle, lowest_price, patience
from tests.shoppe.test_armory_protection import _FakeCtx, _new_player

_WEAPONS = json.loads((Path(__file__).parent / '..' / '..' / 'weapons.json').read_text())

IN_HAND = PlayerMoneyTypes.IN_HAND


def _ctx(responses, charisma=10, silver=100000):
    player = _new_player()
    player.stats = {PlayerStat.CHR: charisma, PlayerStat.INT: 15}
    player.once_per_day = []
    player.set_silver_absolute(IN_HAND, silver)
    return _FakeCtx(responses, player)


def _roll(value):
    """Fix the shopkeeper's rolls: 0 takes any offer he can, 99 takes none."""
    return patch.object(haggle_module.random, 'uniform',
                        lambda low, high: min(max(value, low), high))


class TestOdds(unittest.TestCase):
    def test_more_charisma_means_better_chances(self):
        for better in (accept_chance(90, 100, 14) > accept_chance(90, 100, 10),
                       lowest_price(100, 14) < lowest_price(100, 10),
                       patience(18) > patience(3)):
            self.assertTrue(better)

    def test_documented_numbers(self):
        self.assertEqual(accept_chance(95, 100, 10), 15)
        self.assertEqual(accept_chance(95, 100, 18), 55)
        self.assertEqual(accept_chance(95, 100, 0), 5)
        self.assertEqual(lowest_price(1000, 10), 850)
        self.assertEqual(lowest_price(1000, 25), 750)
        self.assertEqual(lowest_price(1000, 0), 970)


class TestHaggle(unittest.IsolatedAsyncioTestCase):
    async def _haggle(self, ctx, roll=99, price=1000):
        with _roll(roll):
            return await haggle(ctx, price, 'small shield')

    async def test_yes_pays_the_listed_price_without_using_up_the_haggle(self):
        ctx = _ctx(['y'])
        self.assertEqual(await self._haggle(ctx), 1000)
        self.assertEqual(ctx.player.once_per_day, [])

    async def test_no_blank_and_zero_buy_nothing(self):
        for answer in ('n', '', '0', 'maybe'):
            self.assertIsNone(await self._haggle(_ctx([answer])))

    async def test_offer_taken(self):
        self.assertEqual(await self._haggle(_ctx(['900 silver']), roll=0), 900)

    async def test_never_below_his_lowest_price(self):
        ctx = _ctx(['849', 'n'])
        self.assertIsNone(await self._haggle(ctx, roll=0))

    async def test_he_comes_down_but_stays_above_the_offer(self):
        ctx = _ctx(['900', 'y'])
        # roll 99 is cut to the largest step: 10 / 4 = 2.5%
        self.assertEqual(await self._haggle(ctx), 975)
        self.assertIn("I ask but 975 for this", ctx._flat())
        self.assertEqual(await self._haggle(_ctx(['980', 'y'])), 981)

    async def test_overpaying_is_accepted(self):
        ctx = _ctx(['1,500'])
        self.assertEqual(await self._haggle(ctx), 1500)
        self.assertIn('stares at you', ctx._flat())

    async def test_negative_offer_is_growled_at(self):
        ctx = _ctx(['-5', 'n'])
        self.assertIsNone(await self._haggle(ctx))
        self.assertIn('less than nothing', ctx._flat())

    async def test_cannot_offer_silver_you_lack_but_can_haggle_into_range(self):
        ctx = _ctx(['y', '900'], silver=900)
        self.assertEqual(await self._haggle(ctx, roll=0), 900)
        self.assertIn('not have enough silver', ctx._flat())

    async def test_paltry_and_repeated_offers_do_not_lower_the_price(self):
        ctx = _ctx(['1', '2', 'y'])
        self.assertEqual(await self._haggle(ctx), 1000)
        ctx = _ctx(['900', '900', 'y'])
        self.assertEqual(await self._haggle(ctx), 975)
        self.assertIn('higher than thy last', ctx._flat())

    async def test_patience_runs_out(self):
        ctx = _ctx([str(n) for n in range(700, 800)])
        self.assertIsNone(await self._haggle(ctx))
        self.assertIn('BEGONE', ctx._flat())
        self.assertEqual(len(ctx._q), 100 - (patience(10) + 1))

    async def test_once_a_day_per_item(self):
        ctx = _ctx(['900', 'n', '900', 'y'])
        self.assertIsNone(await self._haggle(ctx))
        self.assertEqual(await self._haggle(ctx, roll=0), 1000)
        self.assertIn('My price stands', ctx._flat())


class TestArmory(unittest.IsolatedAsyncioTestCase):
    async def test_haggled_armor_costs_the_offer(self):
        ctx = _ctx(['9', '280', 'q'])       # leather armor, listed at 300
        with _roll(0):
            await protection(ctx)
        self.assertEqual(len(ctx.player.inventory.find(item_id=24)), 1)
        self.assertEqual(ctx.player.get_silver(IN_HAND), 100000 - 280)

    async def test_haggled_weapon_never_sells_for_more_than_was_paid(self):
        ctx = _ctx(['1', 'n', '200', 'q'], charisma=18)   # LONG SWORD, listed at 250
        player = ctx.player
        with _roll(0):
            await _buy(ctx, player, player.inventory, _WEAPONS)
        self.assertEqual(player.get_silver(IN_HAND), 100000 - 200)
        # ...even after logging off and back on
        player.inventory = Inventory.from_json(
            json.loads(json.dumps(player.inventory.to_json())), weapons_data=_WEAPONS)
        ctx._q = ['1', 'y']
        await _sell(ctx, player, player.inventory, _WEAPONS)
        self.assertEqual(player.get_silver(IN_HAND), 100000)

    async def test_full_pack_is_noticed_before_haggling(self):
        ctx = _ctx(['9', 'q'])
        ctx.player.inventory = Inventory(capacity=0)
        await protection(ctx)
        self.assertNotIn('offer another price', ctx._flat())
        self.assertEqual(ctx.player.once_per_day, [])


if __name__ == '__main__':
    unittest.main()
