"""tests/commands/test_use_shield.py — commands/use.py's ItemType.SHIELD
branch of _apply_item().

Regression coverage: USE-ing a shield boosted player.shield's flat
percentage but never recorded player.active_shield_id, so STAT's shield
skill line and combat's shield-block-exp lookups silently tracked the
wrong (or no) shield after a normal USE, even though
commands/new_player.py's starting equipment and shoppe/armory.py's
purchase path both set it. Fixed 2026-08-08 by having the USE-shield
branch set active_shield_id too.
"""
from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from commands.use import UseCommand, _apply_item
from inventory import Inventory
from item_system import ItemType
from items import Item, ItemCategory


def _shield(name, item_id, price=2) -> Item:
    item = Item(id_number=item_id, name=name, category=ItemCategory.ARMOR, price=price)
    item.type = ItemType.SHIELD
    return item


def _make_player():
    player = MagicMock()
    player.inventory = Inventory()
    player.shield = 0
    player.char_class = None
    player.char_race  = None
    return player


class TestUseShieldSetsActiveShieldId(unittest.TestCase):

    def test_using_a_shield_sets_active_shield_id(self):
        # As of the 2026-08-08 per-item durability redesign, USE equips
        # the shield already sitting in inventory (non-consuming) and
        # derives player.shield from *its* .condition -- it no longer
        # boosts a flat rating for an item that was never actually carried.
        player = _make_player()
        shield = _shield('small shield', item_id=4)
        player.inventory.add(shield)
        _apply_item(shield, player)
        self.assertEqual(player.active_shield_id, 4)
        self.assertGreater(player.shield, 0)

    def test_using_a_second_shield_updates_active_shield_id(self):
        player = _make_player()
        first  = _shield('small shield', item_id=4)
        player.inventory.add(first)
        _apply_item(first, player)
        second = _shield('gold shield', item_id=5)
        player.inventory.add(second)
        _apply_item(second, player)
        self.assertEqual(player.active_shield_id, 5)

    def test_use_does_not_consume_the_shield(self):
        player = _make_player()
        shield = _shield('small shield', item_id=4)
        player.inventory.add(shield)
        _apply_item(shield, player)
        self.assertEqual(len(player.inventory.find(item_id=4)), 1)

    def test_worn_shield_rating_reflects_its_own_condition(self):
        player = _make_player()
        shield = _shield('battered shield', item_id=4)
        shield.condition = 55
        player.inventory.add(shield)
        _apply_item(shield, player)
        self.assertEqual(player.shield, 55)


class TestOthersSeeTheShieldGoUp(unittest.IsolatedAsyncioTestCase):

    async def _use(self, item) -> AsyncMock:
        ctx = MagicMock()
        ctx.send = AsyncMock()
        ctx.player = _make_player()
        ctx.player.name = 'Frodo'
        ctx.player.inventory.add(item)
        with patch('room_notices.notify', new=AsyncMock()) as notify:
            await UseCommand().execute(ctx, *item.name.split())
        return notify

    async def test_the_room_is_told(self):
        notify = await self._use(_shield('small shield', item_id=4))
        notify.assert_awaited_once()
        self.assertEqual(notify.await_args.args[1], 'Frodo raises the small shield.')

    async def test_not_for_other_things(self):
        compass = _shield('compass', item_id=9)
        compass.type = ItemType.COMPASS
        notify = await self._use(compass)
        notify.assert_not_awaited()


if __name__ == '__main__':
    unittest.main(verbosity=2)
