"""tests/scenery/test_chasm.py — the dark chasm on level 1, lights (light.py),
the skeleton's key (scenery/take.py) and the trap door into the bar."""
from __future__ import annotations

import json
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import light
import scenery
from base_classes import Map, PlayerRace
from commands.examine import ExamineCommand
from commands.get import GetCommand
from commands.light import DouseCommand, FillCommand, LightCommand
from commands.look import LookCommand
from commands.movement import MoveCommand
from commands.tie import TieCommand
from flight import Flight
from inventory import Inventory
from items import Item, ItemCategory
from scenery import state
from scenery.data import load_level, load_scenery
from scenery.rope import ROPE_ID
from simple_server import Server
from tests.scenery.test_scenery import SceneryCase

LEDGE, BOTTOM, BAR = 39, 38, 37
_ITEMS = json.loads((Path(__file__).resolve().parents[2] / 'objects.json').read_text())['items']


class ChasmCase(SceneryCase):

    @classmethod
    def setUpClass(cls):
        cls.map = Map()
        cls.map.read_map(str(Path(__file__).resolve().parents[2] / 'level_1.json'), level=1)

    def setUp(self):
        super().setUp()
        self.server = SimpleNamespace(
            game_map=self.map, scenery=load_scenery(self.map), items=_ITEMS, weapons=[],
            rations=[], monsters=[], room_items={}, clients={}, _show_room=AsyncMock())

    def ctx(self, room_no=BOTTOM, *, name='Rulan', race=PlayerRace.HUMAN, **pack):
        ctx = super().ctx(room_no)
        ctx.player.map_level = 1
        ctx.player.name = name
        ctx.player.char_race = race
        ctx.player.lit_light = None
        ctx.player.party = []
        ctx.player.inventory = Inventory(capacity=10)
        for item_id, quantity in ((light.TORCH_ID, pack.get('torches', 0)),
                                  (light.LANTERN_ID, pack.get('lantern', 0)),
                                  (light.OIL_ID, pack.get('oil', 0)),
                                  (ROPE_ID, pack.get('rope', 0))):
            if quantity:
                ctx.player.inventory.add(
                    Item(id_number=item_id, name=_ITEMS[item_id - 1]['name'],
                         category=ItemCategory.ITEM), quantity)
        ctx.client.ctx = ctx
        ctx.client.virtual_location = None
        self.server.clients[name] = ctx.client
        return ctx

    def room_text(self, ctx) -> str:
        with patch('base_classes.Room.exits_txt', return_value='West'):
            return '\n'.join(sum(Server._describe_room_parts(self._as_server(), ctx.client), []))

    def _as_server(self):
        server = self.server
        server._describe_dark_room = lambda *args: Server._describe_dark_room(server, *args)
        return server


class TestSeeing(ChasmCase):

    def test_the_dark_hides_everything(self):
        ctx = self.ctx()
        self.ctx(name='Robin')
        seen = self.room_text(ctx)
        self.assertIn("It's pitch black. Something crunches under your foot.", seen)
        self.assertIn('You hear someone breathing nearby.', seen)
        self.assertIn('Ye may travel West.', seen)
        for hidden in ('skeleton', 'deep crack', 'Robin'):
            self.assertNotIn(hidden, seen)

    def test_who_can_see(self):
        room = self.map.get_room(1, BOTTOM)
        ctx = self.ctx(torches=1)
        self.assertFalse(light.can_see(self.server, ctx.client, room))
        self.assertTrue(light.can_see(self.server, ctx.client, self.map.get_room(1, LEDGE)))
        ctx.player.lit_light = light.TORCH_ID
        self.assertTrue(light.can_see(self.server, ctx.client, room))
        other = self.ctx(name='Robin')
        self.assertTrue(light.can_see(self.server, other.client, room))   # by Rulan's torch
        ctx.client.room = LEDGE
        self.assertFalse(light.can_see(self.server, other.client, room))
        other.player.wizard_glow = 20
        self.assertTrue(light.can_see(self.server, other.client, room))
        orc = self.ctx(name='Grok', race=PlayerRace.ORC)
        other.player.wizard_glow = None
        self.assertTrue(light.can_see(self.server, orc.client, room))
        self.assertFalse(light.can_see(self.server, other.client, room))  # Orcs don't glow

    async def test_look_examine_and_get_in_the_dark(self):
        for command, words in ((LookCommand, 'too dark to see'), (ExamineCommand, 'too dark to see'),
                               (GetCommand, 'too dark to find')):
            ctx = self.ctx()
            await command().execute(ctx, 'key')
            self.assertIn(words, self.sent(ctx))
        ctx = self.ctx(torches=1)
        await LookCommand().execute(ctx, 'torch')   # carried, so they know it by touch
        self.assertNotIn('too dark', self.sent(ctx))


class TestLights(ChasmCase):

    async def test_lighting_a_torch_shows_the_room(self):
        ctx = self.ctx(torches=1)
        await LightCommand().execute(ctx, 'torch')
        self.assertIn('You light your torch.', self.sent(ctx))
        self.server._show_room.assert_awaited_once()
        await LightCommand().execute(ctx, 'torch')
        self.assertIn('already lit', self.sent(ctx))

    async def test_a_torch_burns_down_and_the_next_one_is_new(self):
        ctx = self.ctx(torches=2)
        await LightCommand().execute(ctx)
        for _ in range(light.FULL[light.TORCH_ID] - 1):
            await light.burn(ctx)
        self.assertEqual(self.sent(ctx).count('Your torch sputters.'), 1)
        self.assertIsNotNone(ctx.player.lit_light)
        await light.burn(ctx)
        self.assertIn('Your torch burns out.', self.sent(ctx))
        self.assertIn("It's pitch black.", self.sent(ctx))
        entry = ctx.player.inventory.entries()[0]
        self.assertEqual((entry.quantity, light.fuel_left(entry.item)), (1, 30))
        await light.burn(ctx)   # not lit, so nothing more to burn
        self.assertEqual(light.fuel_left(entry.item), 30)

    async def test_dousing_saves_whats_left(self):
        ctx = self.ctx(torches=1)
        await LightCommand().execute(ctx, 'torch')
        await light.burn(ctx)
        await DouseCommand().execute(ctx)
        await light.burn(ctx)
        entry = ctx.player.inventory.entries()[0]
        self.assertEqual(light.fuel_left(entry.item), 29)
        saved = Inventory.from_json(ctx.player.inventory.to_json(), capacity=10)
        self.assertEqual(light.fuel_left(saved.entries()[0].item), 29)
        await DouseCommand().execute(ctx)
        self.assertIn("aren't carrying anything that's lit", self.sent(ctx))

    async def test_a_lantern_runs_dry_and_can_be_filled(self):
        ctx = self.ctx(lantern=1, oil=1)
        await FillCommand().execute(ctx, 'lantern')
        self.assertIn('already full', self.sent(ctx))
        await LightCommand().execute(ctx, 'lantern')
        for _ in range(light.FULL[light.LANTERN_ID]):
            await light.burn(ctx)
        self.assertIn('runs out of oil', self.sent(ctx))
        await LightCommand().execute(ctx, 'lantern')
        self.assertIn('Your lantern is empty.', self.sent(ctx))
        await FillCommand().execute(ctx, 'lantern')
        self.assertEqual([e.item.id_number for e in ctx.player.inventory.entries()],
                         [light.LANTERN_ID])
        await LightCommand().execute(ctx)
        self.assertEqual(ctx.player.lit_light, light.LANTERN_ID)

    async def test_a_torch_given_away_goes_out(self):
        ctx = self.ctx(torches=1)
        await LightCommand().execute(ctx, 'torch')
        ctx.player.inventory.remove(ctx.player.inventory.entries()[0].item)
        self.assertFalse(light.carries_light(ctx.player))

    async def test_a_dropped_torch_keeps_its_own_fuel(self):
        ctx = self.ctx(torches=2)
        dropped = ctx.player.inventory.entries()[0].item
        ctx.player.inventory.remove(dropped)
        await LightCommand().execute(ctx, 'torch')
        await light.burn(ctx)
        self.assertEqual(light.fuel_left(dropped), 30)


class TestChasm(ChasmCase):

    async def test_down_needs_a_rope_or_wings(self):
        ctx = self.ctx(LEDGE, rope=1)
        move = dict(level=1, room_no=LEDGE)
        self.assertFalse(await scenery.before_move(ctx, 'd', **move))
        self.assertIn('You would need a rope.', self.sent(ctx))
        ctx.flying = Flight()
        self.assertTrue(await scenery.before_move(ctx, 'd', **move))
        ctx.flying = None
        await TieCommand().execute(ctx, 'rope')
        self.assertTrue(await scenery.before_move(ctx, 'd', **move))
        self.assertTrue(await scenery.before_move(self.ctx(), 'u', level=1, room_no=BOTTOM))

    async def test_the_skeletons_key(self):
        ctx = self.ctx(race=PlayerRace.ORC)
        self.assertIn('closed around a key', self.room_text(ctx))
        await GetCommand().execute(ctx, 'iron', 'key')
        self.assertIn('drops into your palm', self.sent(ctx))
        self.assertTrue(ctx.player.inventory.find(item_id=174))
        self.assertIn('held out', self.room_text(ctx))
        late = self.ctx(name='Grok', race=PlayerRace.ORC)
        await GetCommand().execute(late, 'key')
        self.assertFalse(late.player.inventory.find(item_id=174))
        with patch('scenery.state.time.time', return_value=time.time() + 3601):
            await GetCommand().execute(ctx, 'key')
            self.assertIn('You already have the iron key.', self.sent(ctx))
            await GetCommand().execute(late, 'key')
        self.assertTrue(late.player.inventory.find(item_id=174))

    def test_gives_is_checked(self):
        rooms = self.map.levels[1]
        for action, rule in (('get key', {'become': 'a'}), ('get key', {'become': 'a', 'gives': 'x'}),
                             ('get rope', {'become': 'a', 'gives': 174})):
            problems = []
            load_level(1, rooms, {'38': [{'name': 'x', 'states': {'a': {'do': {action: rule}}}}]},
                       problems)
            self.assertIn('gives', problems[0])

    async def test_up_through_the_floor_of_the_bar(self):
        ctx = self.ctx()
        drinker = self.ctx(BAR, name='Robin')
        drinker.client.virtual_location = 'Bar'
        with patch('bar.main.enter_bar', new=AsyncMock()) as bar, \
                patch('commands.movement.MoveCommand.parse_args', return_value=(['west'], {})), \
                patch('guild_follow.stop_following', new=AsyncMock()), \
                patch('guild_follow.gather_group') as gather, patch('visited_rooms.mark_visited'):
            from guild_follow import MovingGroup
            gather.return_value = MovingGroup([], [], [])
            ctx.player.command_settings = SimpleNamespace(wasd_movement=False)
            await MoveCommand().execute(ctx, 'west')
        bar.assert_awaited_once_with(ctx, through_floor=True)
        self.assertEqual((ctx.client.room, ctx.player.map_room), (BAR, BAR))
        self.assertIn('Your head pops up through the floor of the bar!', self.sent(ctx))
        self.assertIn("Rulan's head pops up through the floor!", self.sent(drinker))

    def test_the_trap_door_only_goes_one_way(self):
        self.assertNotIn(BOTTOM, self.map.get_room(1, BAR).exits.values())


if __name__ == '__main__':
    unittest.main()
