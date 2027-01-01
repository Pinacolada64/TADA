"""tests/shoppe/test_talk_everywhere.py

SAY, POSE and other commands work at the prompts of every indoor place, not
just the Inn, Healer's Den and bar (test_inn_healer_company.py). Most of
these menus act on the first letter typed, so 'pose' used to be [P]ut, 'who'
the [W]izard, and so on.
"""
from __future__ import annotations

import importlib
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from bar.ally_data import Ally
from base_classes import Combination, CombinationTypes, Guild, PlayerMoneyTypes
from presence import enter_area
from tests.shoppe.test_inn_healer_company import _Ctx

# (module, function, area the player is standing in)
PLACES = [
    ('shoppe.bank', 'main', 'Shoppe'),
    ('shoppe.clan', 'main', 'Shoppe'),
    ('shoppe.inventory_tools', 'inventory_main', 'Shoppe'),
    ('shoppe.locker', 'main', 'Shoppe'),
    ('shoppe.school', 'main', 'Shoppe'),
    ('shoppe.ollys', 'main', 'Shoppe'),
    ('shoppe.pawn', 'main', 'Shoppe'),
    ('shoppe.armory', 'main', 'Shoppe'),
    ('shoppe.elevator', 'main', 'Elevator'),
    ('ship.main', 'main', "Ship's Stores"),
    ('ship.salvage_bay', 'main', "Ship's Stores"),
    ('ship.ammo_locker', 'main', "Ship's Stores"),
    ('ship.transporter', 'main', "Ship's Stores"),
    ('street.allies_guild', 'main', "Allies' Guild"),
    ('street.jakes', 'main', "Jake's Stable"),
]


def _visitor(server, *responses):
    ctx = _Ctx(server, 'Rulan', responses)
    player = ctx.player
    player.set_silver_absolute(PlayerMoneyTypes.IN_HAND, 9000)
    from flags import PlayerFlags
    player.clear_flag(PlayerFlags.DEBUG_MODE)
    player.combinations = {CombinationTypes.ELEVATOR: Combination(CombinationTypes.ELEVATOR)}
    return ctx


class TestTalkEverywhere(unittest.IsolatedAsyncioTestCase):

    async def test_say_and_pose(self):
        for module, function, area in PLACES:
            with self.subTest(module=module):
                server = SimpleNamespace(clients={}, items=[], weapons=[], rations=[],
                                         room_items={}, monsters=[], game_map=None,
                                         pawn_stock=[])
                ann = _Ctx(server, 'Ann')
                await enter_area(ann, area)
                visitor = _visitor(server, 'say Hello!', ':waves.', 'q', 'q', 'q')
                await enter_area(visitor, area)
                main = getattr(importlib.import_module(module), function)
                with patch('street.allies_guild.owned_allies',
                           return_value=[Ally('Conan', 'm', 5, 5)]):
                    await main(visitor)
                self.assertIn('Rulan exclaims, "Hello!"', ann.sent)
                self.assertIn('Rulan waves.', ann.sent)

    async def test_quit_in_the_elevator(self):
        """It said goodbye but left the player there, to QUIT again."""
        from shoppe import elevator
        visitor = _visitor(SimpleNamespace(clients={}), 'quit', 'y', 'quit', 'y')
        with patch.object(elevator, 'get_combination', return_value=True):
            await elevator._elevator_session(visitor, visitor.player)
        self.assertTrue(visitor.closing)
        self.assertEqual(visitor._q, ['quit', 'y'])

    async def test_guild_hq(self):
        from guild_hq import main as hq
        server = SimpleNamespace(clients={})
        ann = _Ctx(server, 'Ann')
        await enter_area(ann, 'HQ')
        visitor = _visitor(server, 'say Hello!', 'pose waves.', 'f', 'say Food', 'q', 'quit')
        await enter_area(visitor, 'HQ')
        visitor.player.guild = Guild.SWORD
        info = {'key': 'SWORD', 'name': 'The Sword', 'sigil': ''}
        state = {'food_locker': [], 'item_locker': [], 'treasury': 0, 'log': []}
        with patch.object(hq, 'load', return_value=state), patch.object(hq, 'save'):
            await hq._hq_session(visitor, visitor.player, 'sword', info)
        for line in ('Rulan exclaims, "Hello!"', 'Rulan waves.', 'Rulan says, "Food"'):
            self.assertIn(line, ann.sent)
        self.assertFalse(visitor.closing)       # QUIT just left the HQ

    async def test_bank_counts_again_after_a_command(self):
        """Silver given away at the prompt can't be deposited as well."""
        from shoppe import bank
        ctx = _visitor(SimpleNamespace(clients={}), 'd', '9000', 'q')
        ask = ctx.prompt

        async def prompt(text='', preamble_lines=None):
            if text == 'Choice' and ctx.player.get_silver(PlayerMoneyTypes.IN_HAND) == 9000:
                ctx.player.set_silver_absolute(PlayerMoneyTypes.IN_HAND, 10)
            return await ask(text, preamble_lines)
        ctx.prompt = prompt
        before = ctx.player.get_silver(PlayerMoneyTypes.IN_BANK)
        await bank.main(ctx)
        self.assertEqual(ctx.player.get_silver(PlayerMoneyTypes.IN_BANK), before)
        self.assertIn("You don't have that much!", ctx.sent)


if __name__ == '__main__':
    unittest.main()
