"""tests/scenery/test_level_1.py — the things level 1's rooms mention, and
LOOK, EXAMINE and GET on them."""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import scenery
from commands.examine import ExamineCommand
from commands.get import GetCommand
from commands.look import LookCommand
from commands.movement import MoveCommand
from scenery.state import current_state
from tests.scenery.test_chasm import ChasmCase, _ITEMS

_SERVER_DIR = Path(__file__).resolve().parents[2]

# One or two words from each room's own description that LOOK must know.
_MENTIONED = {
    1: 'passage store', 6: 'sand', 8: 'cacti walls soot crevice lava', 10: 'clouds',
    13: 'cavern entrance', 14: 'remains', 15: 'wall message', 16: 'walls markings',
    17: 'light exit', 18: 'bats cave', 20: 'lava', 21: 'fumes', 22: 'walls sticker entrance',
    23: 'sign path intersection', 27: 'bar', 32: 'ash floor', 33: 'entrance mine', 34: 'desk note',
    35: 'rocks', 37: 'doorway bar sign wall smoke', 40: 'forest mark rock peak',
    45: 'sun shaft', 46: 'supplies mark wall', 47: 'walls gems', 49: 'deposits door',
    50: 'stalactites ceiling', 51: 'stalagmites floor', 57: 'tunnel', 58: 'panel wall',
    59: 'wind', 60: 'bats cavern', 69: 'coal', 70: 'hole pit smoke', 71: 'shaft', 72: 'opening mine',
    80: 'entrance mine', 81: 'exit mine', 82: 'tunnel', 83: 'shaft', 84: 'bones corner',
    87: 'smell', 88: 'sign handwriting', 89: 'symbol wall', 90: 'entrance gate', 93: 'cabana',
    97: 'well water', 101: 'books', 103: 'fireplace', 107: 'furnace', 108: 'boiler corner',
    115: 'organ', 119: 'gas', 125: 'items stone', 130: 'table', 131: 'symbol wall', 138: 'sign wall',
    139: 'hole roof sun', 141: 'sign', 142: 'garden',
    **{room: 'forest' for room in (30, 41, 42, 43, 52, 53, 54, 55, 65, 66, 67, 68, 77, 78, 79)},
}


class TestLevelOne(ChasmCase):

    def setUp(self):
        super().setUp()
        self.server.monsters = json.loads((_SERVER_DIR / 'monsters.json').read_text())
        self.server.weapons = json.loads((_SERVER_DIR / 'weapons.json').read_text())
        self.server.rations = json.loads((_SERVER_DIR / 'rations.json').read_text())

        sigils = patch('formatting.guild_sigil_for', return_value=None)
        sigils.start()
        self.addCleanup(sigils.stop)

    def ctx(self, *args, **kwargs):
        ctx = super().ctx(*args, **kwargs)
        ctx.player.is_expert = True
        return ctx

    async def look(self, room_no: int, *words: str, command=LookCommand) -> str:
        ctx = self.ctx(room_no)
        await command().execute(ctx, *words)
        return self.sent(ctx)

    def state_of(self, room_no: int, name: str) -> str:
        return current_state(next(o for o in self.server.scenery[(1, room_no)] if o.name == name))

    async def test_everything_the_rooms_mention(self):
        self.assertEqual(len(_MENTIONED), 74)
        for room_no, words in _MENTIONED.items():
            for word in words.split():
                with self.subTest(room=room_no, word=word):
                    texts = [obj.states[obj.start].get('look')
                             for obj in self.server.scenery[(1, room_no)]]
                    self.assertIn(await self.look(room_no, word), texts)

    async def test_the_scenery_and_not_something_with_a_longer_name(self):
        for command in (LookCommand, ExamineCommand):
            self.assertIn('too hot', await self.look(6, 'sand', command=command))
            self.assertIn('buried with care', await self.look(14, 'bones', command=command))
            self.assertIn('your neck', await self.look(60, 'bats', command=command))
        self.assertNotIn('too hot', await self.look(6, 'sand', 'crab'))
        self.assertNotIn('buried with care', await self.look(14, 'ivory', 'bones'))

    async def test_something_with_exactly_that_name_comes_first(self):
        for command in (LookCommand, ExamineCommand):
            ctx = self.ctx(103, torches=1)
            await command().execute(ctx, 'torch')
            self.assertNotIn('tarry rags', self.sent(ctx))
        self.assertIn('tarry rags', await self.look(103, 'torch'))

    async def test_scenery_stays_out_of_sight_indoors(self):
        for command in (LookCommand, ExamineCommand):
            ctx = self.ctx(37)
            ctx.client.presence_area = 'Bar'
            await command().execute(ctx, 'sign')
            self.assertNotIn('grill is broken', self.sent(ctx))

    async def test_a_torch_by_the_hearth(self):
        ctx = self.ctx(103)
        self.assertIn('A torch lies beside the hearth.', self.room_text(ctx))
        await GetCommand().execute(ctx, 'torch')
        self.assertTrue(ctx.player.inventory.find(item_id=171))
        self.assertNotIn('beside the hearth', self.room_text(ctx))
        self.assertIn("don't see any", await self.look(103, 'torch'))

    async def test_the_blue_gem_is_cursed(self):
        ctx = self.ctx(47)
        ctx.player.stats = {'Intelligence': 12}
        with patch('commands.get.random.randint', return_value=3):
            await GetCommand().execute(ctx, 'gem')
        self.assertIn('blue gem is Cursed!', self.sent(ctx))
        self.assertEqual((ctx.player.hit_points, ctx.player.stats['Intelligence']), (16, 9))
        self.assertFalse(ctx.player.inventory.entries())
        self.assertEqual(self.state_of(47, 'blue gem'), 'gone')
        self.assertNotIn('blue gem', self.room_text(ctx))
        self.assertIn('Rubies', await self.look(47, 'gem'))

    async def test_leaving(self):
        """What happens on the way out never stops or hurts anyone."""
        for (level, room_no), objects in self.server.scenery.items():
            if level != 1 or room_no in (38, 39, 70, 84):   # a rope or a lift
                continue
            for obj in objects:
                for st in obj.states.values():
                    for rule in (st.get('on') or {}).values():
                        self.assertFalse({'stop', 'damage'} & set(rule))
        ctx = self.ctx(50)
        with patch('scenery.rules.random.randint', return_value=16):
            await scenery.before_move(ctx, 'e', level=1, room_no=50)
        ctx.send.assert_not_awaited()
        with patch('scenery.rules.random.randint', return_value=15):
            await scenery.before_move(ctx, 'e', level=1, room_no=50)
        self.assertIn('smashes', self.sent(ctx))
        self.assertIn('lies in pieces', self.room_text(ctx))

    async def test_the_strange_door_creaks(self):
        ctx = self.ctx(49)
        ctx.player.command_settings = SimpleNamespace(wasd_movement=False)
        with patch('bar.main.enter_bar', new=AsyncMock()) as bar, \
                patch('commands.movement.MoveCommand.parse_args', return_value=(['north'], {})):
            await MoveCommand().execute(ctx, 'north')
        bar.assert_awaited_once()
        self.assertIn('The door creaks open', self.sent(ctx))

    def test_items_it_gives_are_the_right_ones(self):
        names = {item['number']: item['name'] for item in _ITEMS}
        self.assertEqual((names[47], names[171]), ('blue gem', 'torch'))


if __name__ == '__main__':
    unittest.main()
