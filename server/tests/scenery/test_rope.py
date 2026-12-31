"""tests/scenery/test_rope.py — SHOOT ROPE, TIE ROPE and GET ROPE (scenery/rope.py)."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import scenery
from base_classes import PlayerClass
from commands.get import GetCommand
from commands.shoot import ShootCommand
from commands.tie import TieCommand
from inventory import Inventory
from items import Item, ItemCategory
from scenery import state
from scenery.data import load_level
from scenery.rope import ROPE_ID, carried_rope
from tests.scenery.test_scenery import SceneryCase, _planks


class RopeCase(SceneryCase):

    def setUp(self):
        super().setUp()
        # nothing lying on the ground for GET to find first
        patcher = patch('commands.get._room_available_items', return_value=[])
        patcher.start()
        self.addCleanup(patcher.stop)

    def archer(self, room_no=5, *, name='Robin', char_class=PlayerClass.ARCHER,
               bow='LONG BOW', arrows=3, rope=True):
        ctx = self.ctx(room_no)
        ctx.player.name = name
        ctx.player.char_class = char_class
        ctx.player.readied_weapon = SimpleNamespace(name=bow) if bow else None
        ctx.player.ammo_rounds = arrows
        ctx.player.inventory = Inventory(capacity=5)
        if rope:
            ctx.player.inventory.add(Item(id_number=ROPE_ID, name='rope',
                                          category=ItemCategory.ITEM))
        return ctx

    def rope_state(self) -> str:
        return state.current_state(self.server.scenery[(8, 5)][1])

    async def shoot(self, ctx, *args):
        await ShootCommand().execute(ctx, *(args or ('rope', 'up')))


class TestShootRope(RopeCase):

    async def test_an_archer_shoots_the_rope_up(self):
        ctx = self.archer()
        await self.shoot(ctx)
        self.assertEqual(self.rope_state(), 'tied')
        self.assertEqual(ctx.player.ammo_rounds, 2)
        self.assertIsNone(carried_rope(ctx.player))
        self.assertIn('the rope uncoils', self.sent(ctx))
        self.assertIn('Robin shoots an arrow', ctx.send_room.await_args.args[0])
        self.assertIn('A rope hangs down the trunk.', self.shown(5))
        self.assertIn('A rope tied to a branch', self.shown(252))
        self.assertIn('strong enough to climb', scenery.look_text(ctx, 'rope'))

    async def test_every_way_of_naming_up(self):
        for args in (('ROPE', 'UP'), ('rope', 'u')):
            ctx = self.archer()
            await self.shoot(ctx, *args)
            self.assertEqual(self.rope_state(), 'tied')
            await GetCommand().execute(ctx, 'rope')
            self.assertEqual(self.rope_state(), 'none')

    async def test_what_it_takes(self):
        cases = [
            (dict(rope=False), "don't have a rope"),
            (dict(char_class=PlayerClass.KNIGHT), 'take an Archer'),
            (dict(bow=None), 'You need a bow'),
            (dict(bow='CROSSBOW'), 'You need a bow'),
            (dict(bow='STORM BOW'), 'You need a bow'),
            (dict(bow='LONG SWORD'), 'You need a bow'),
            (dict(arrows=0), 'has no arrows'),
        ]
        for kwargs, reason in cases:
            with self.subTest(**kwargs):
                ctx = self.archer(**kwargs)
                await self.shoot(ctx)
                self.assertIn(reason, self.sent(ctx))
                self.assertEqual(self.rope_state(), 'none')
                self.assertEqual(carried_rope(ctx.player) is not None, kwargs.get('rope', True))

    async def test_nowhere_for_it_to_go(self):
        for room_no, way in ((5, 'west'), (252, 'up'), (22, 'up')):
            ctx = self.archer(room_no)
            await self.shoot(ctx, 'rope', way)
            self.assertIn('nothing that way', self.sent(ctx))
            self.assertEqual(ctx.player.ammo_rounds, 3)
            self.assertIsNotNone(carried_rope(ctx.player))

    async def test_one_rope_is_enough(self):
        await self.shoot(self.archer())
        second = self.archer(name='Will')
        await self.shoot(second)
        self.assertIn('already hangs here', self.sent(second))
        self.assertIsNotNone(carried_rope(second.player))

    async def test_not_in_a_fight(self):
        ctx = self.archer()
        session = SimpleNamespace(attackers=[ctx], _done=SimpleNamespace(is_set=lambda: False))
        self.server.active_combats = {5: session}
        await self.shoot(ctx)
        self.assertIn('middle of a fight', self.sent(ctx))
        self.assertEqual(self.rope_state(), 'none')

    async def test_shoot_something_else(self):
        for args in ((), ('troll',), ('rope',)):
            ctx = self.archer()
            await ShootCommand().execute(ctx, *args)
            self.assertIn('SHOOT ROPE UP', self.sent(ctx))
            self.assertEqual(self.rope_state(), 'none')


class TestHangingRope(RopeCase):

    async def test_everyone_can_climb_whatever_the_planks_are_like(self):
        await self.shoot(self.archer())
        for name in ('sound', 'cracked', 'broken'):
            state.set_state(_planks(5, self.server), name)
            for room_no, way in ((5, 'u'), (252, 'd')):
                with self.subTest(planks=name, way=way):
                    ctx = self.ctx(room_no)
                    self.assertTrue(await self.go(ctx, way, 1))   # one roll: the rope's own
                    self.assertIn('the rope.', self.sent(ctx))
                    self.assertEqual(ctx.player.hit_points, 20)
            self.assertEqual(state.current_state(_planks(5, self.server)), name)

    async def test_tie_it_from_the_top(self):
        ctx = self.archer(252, char_class=PlayerClass.THIEF, bow=None)
        await TieCommand().execute(ctx, 'rope')
        self.assertEqual(self.rope_state(), 'tied')
        self.assertIn('You tie the rope', self.sent(ctx))
        below = self.archer(5)
        await TieCommand().execute(below, 'rope')
        self.assertIn('already hangs here', self.sent(below))

    async def test_nothing_to_tie_it_to(self):
        ctx = self.archer(5)
        await TieCommand().execute(ctx, 'rope')
        self.assertIn('nothing here worth tying', self.sent(ctx))
        await TieCommand().execute(ctx, 'rope', 'to', 'arrow')
        self.assertIn('SHOOT ROPE UP', self.sent(ctx))
        self.assertIsNotNone(carried_rope(ctx.player))

    async def test_only_its_owner_gets_it_back(self):
        robin = self.archer()
        await self.shoot(robin)
        thief = self.archer(252, name='Will', rope=False)
        await GetCommand().execute(thief, 'rope')
        self.assertIn('belongs to Robin', self.sent(thief))
        self.assertEqual(self.rope_state(), 'tied')
        robin.client.room = 252   # from either end
        await GetCommand().execute(robin, 'rope')
        self.assertEqual(self.rope_state(), 'none')
        self.assertIsNotNone(carried_rope(robin.player))
        self.assertIn('You untie the rope', self.sent(robin))

    async def test_a_full_pack_leaves_it_hanging(self):
        ctx = self.archer()
        await self.shoot(ctx)
        for number in range(1, 6):
            ctx.player.inventory.add(Item(id_number=number, name=f'thing {number}',
                                          category=ItemCategory.ITEM))
        await GetCommand().execute(ctx, 'rope')
        self.assertEqual(self.rope_state(), 'tied')
        self.assertIsNone(carried_rope(ctx.player))

    async def test_gone_after_a_day(self):
        with patch('scenery.state.time.time', return_value=1000.0):
            await self.shoot(self.archer())
        with patch('scenery.state.time.time', return_value=1000.0 + 24 * 3600):
            self.assertEqual(self.rope_state(), 'none')
            self.assertNotIn('rope', self.shown(5))
            self.assertIsNone(scenery.look_text(self.ctx(5), 'rope'))


class TestMistakes(unittest.TestCase):

    def test_reasons(self):
        from tests.scenery.test_scenery import TestMistakes as Base

        def state_with(**kwargs):
            return {'name': 'x', 'states': {'a': kwargs}}
        for bad, reason in [
            (state_with(do={'eat rope': {'become': 'a'}}), 'players can\'t "eat rope"'),
            (state_with(do={'tie rope': {'say': 'Done.'}}), 'needs a "become"'),
            (state_with(do={'tie rope': {'become': 'a', 'damage': [1, 2]}}), 'unknown words: damage'),
            (state_with(on={'north': {'unless': 'rope'}}), '"unless" must be like'),
            (state_with(on={'north': {'unless': {'rope': 'tied'}}}), 'no such object or state'),
        ]:
            with self.subTest(reason=reason):
                problems: list[str] = []
                self.assertEqual(load_level(9, Base.rooms, {'1': [bad]}, problems), {})
                self.assertEqual(len(problems), 1, problems)
                self.assertIn(reason, problems[0])


class TestJakeSellsRope(unittest.IsolatedAsyncioTestCase):

    async def test_buy_one(self):
        from street.jakes import _MENU
        player = SimpleNamespace(inventory=Inventory(capacity=5), unsaved_changes=False,
                                 get_silver=lambda kind: 500, spent=0)
        player.subtract_silver = lambda kind, amount: setattr(player, 'spent', amount)
        ctx = SimpleNamespace(player=player, send=AsyncMock(), prompt=AsyncMock(return_value='y'))
        await dict(_MENU)['14'](ctx)
        self.assertIsNotNone(carried_rope(player))
        self.assertEqual(player.spent, 100)


if __name__ == '__main__':
    unittest.main()
