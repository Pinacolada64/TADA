"""tests/scenery/test_scenery.py — objects that change (scenery/)."""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import net_common
import scenery
from base_classes import Map, Room
from bar.ally_data import Ally
from flight import Climber, Flight
from scenery import state
from scenery.data import load_level, load_scenery

_SERVER = Path(__file__).resolve().parents[2]


def _planks(room_no: int, server):
    return server.scenery[(8, room_no)][0]


class SceneryCase(unittest.IsolatedAsyncioTestCase):
    """The game's real level 8 planks, with a temporary state file."""

    @classmethod
    def setUpClass(cls):
        cls.map = Map()
        cls.map.read_map(str(_SERVER / 'level_8.json'), level=8)

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = patch.object(net_common, 'run_server_dir', tmp.name)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.state_file = Path(tmp.name) / 'scenery_state.json'
        self.server = SimpleNamespace(game_map=self.map, scenery=load_scenery(self.map))

    def ctx(self, room_no: int, hit_points: int = 20):
        player = SimpleNamespace(name='Rulan', map_level=8, hit_points=hit_points,
                                 unsaved_changes=False)
        return SimpleNamespace(player=player, client=SimpleNamespace(room=room_no),
                               server=self.server, send=AsyncMock(), send_room=AsyncMock())

    def sent(self, ctx) -> str:
        return '\n'.join(str(c.args[0]) for c in ctx.send.await_args_list)

    async def go(self, ctx, direction: str, *rolls: int) -> bool:
        """before_move(), with the dice (chance, then damage) fixed."""
        with patch('scenery.rules.random.randint', side_effect=list(rolls)):
            return await scenery.before_move(ctx, direction, level=8, room_no=ctx.client.room)

    def shown(self, room_no: int) -> str:
        return scenery.describe(self.server, 8, room_no, self.map.get_room(8, room_no).desc)


class TestPlanks(SceneryCase):

    def test_sound_planks_leave_the_description_as_it_was(self):
        self.assertEqual(self.shown(5), self.map.get_room(8, 5).desc)
        self.assertEqual(self.shown(252), self.map.get_room(8, 252).desc)

    async def test_most_climbs_change_nothing(self):
        ctx = self.ctx(5)
        self.assertTrue(await self.go(ctx, 'u', 11))
        ctx.send.assert_not_awaited()
        self.assertFalse(self.state_file.exists())

    async def test_a_plank_can_crack_but_still_holds(self):
        ctx = self.ctx(5)
        self.assertTrue(await self.go(ctx, 'u', 10))
        self.assertIn('cracks under your foot', self.sent(ctx))
        self.assertIn("Rulan's foot", ctx.send_room.await_args.args[0])
        self.assertEqual(ctx.player.hit_points, 20)
        self.assertIn('hangs by a single nail', self.shown(5))
        self.assertNotIn('A series of rickety', self.shown(5))
        self.assertIn('majestic oak tree', self.shown(5))

    async def test_a_cracked_plank_can_snap(self):
        state.set_state(_planks(5, self.server), 'cracked')
        ctx = self.ctx(5)
        self.assertFalse(await self.go(ctx, 'u', 33, 4))
        self.assertEqual(ctx.player.hit_points, 16)
        self.assertTrue(ctx.player.unsaved_changes)
        self.assertIn('you tumble to the ground', self.sent(ctx))
        self.assertIn('(You lose 4 hit points.)', self.sent(ctx))
        self.assertIn('Splintered stubs', self.shown(5))
        self.assertIn('snapped off partway', self.shown(252))

    async def test_a_cracked_plank_can_hold(self):
        state.set_state(_planks(5, self.server), 'cracked')
        self.assertTrue(await self.go(self.ctx(5), 'u', 34))
        self.assertEqual(state.current_state(_planks(5, self.server)), 'cracked')

    async def test_broken_planks_stop_everyone_going_up(self):
        state.set_state(_planks(5, self.server), 'broken')
        ctx = self.ctx(5)
        self.assertFalse(await self.go(ctx, 'u', 100))
        self.assertIn('well out of your reach', self.sent(ctx))
        self.assertEqual(ctx.player.hit_points, 20)

    async def test_nobody_is_stuck_at_the_top(self):
        state.set_state(_planks(5, self.server), 'broken')
        ctx = self.ctx(252)
        self.assertTrue(await self.go(ctx, 'd', 100, 6))
        self.assertEqual(ctx.player.hit_points, 14)

    async def test_a_fall_never_kills(self):
        for hit_points in (3, 1):
            state.set_state(_planks(5, self.server), 'cracked')
            ctx = self.ctx(5, hit_points=hit_points)
            self.assertFalse(await self.go(ctx, 'u', 1, 6))
            self.assertEqual(ctx.player.hit_points, 1)
        self.assertNotIn('You lose', self.sent(ctx))

    async def test_flying_misses_the_planks_altogether(self):
        for name in ('sound', 'cracked', 'broken'):
            state.set_state(_planks(5, self.server), name)
            for room_no, way in ((5, 'u'), (252, 'd')):
                with self.subTest(state=name, way=way):
                    ctx = self.ctx(room_no)
                    ctx.flying = Flight()
                    self.assertTrue(await self.go(ctx, way))   # no dice rolled
                    ctx.send.assert_not_awaited()
                    self.assertEqual(ctx.player.hit_points, 20)
            self.assertEqual(state.current_state(_planks(5, self.server)), name)

    async def test_flying_does_not_beat_every_obstacle(self):
        planks = _planks(5, self.server)
        del planks.states['sound']['on']['up']['fly_past']
        ctx = self.ctx(5)
        ctx.flying = Flight()
        await self.go(ctx, 'u', 1)
        self.assertIn('A plank cracks', self.sent(ctx))

    async def test_an_ally_climbing_behind_a_pixie_can_fall(self):
        state.set_state(_planks(5, self.server), 'cracked')
        ctx, bilbo = self.ctx(5), Ally('BILBO', 'm', 9, 4)
        bilbo.hit_points = 10
        ctx.flying = Flight(climbers=[Climber('BILBO', ally=bilbo)])
        self.assertFalse(await self.go(ctx, 'u', 33, 4))
        self.assertEqual((bilbo.hit_points, ctx.player.hit_points), (6, 20))
        self.assertTrue(ctx.player.unsaved_changes)
        seen = self.sent(ctx)
        self.assertIn('A plank snaps, and BILBO tumbles to the ground!', seen)
        self.assertIn('(BILBO loses 4 hit points.)', seen)
        self.assertIn("You won't leave BILBO behind", seen)
        self.assertNotIn('you tumble', seen)

    async def test_a_follower_climbing_behind_a_pixie_can_fall(self):
        state.set_state(_planks(5, self.server), 'cracked')
        ctx, sam = self.ctx(5), self.ctx(5, hit_points=9)
        ctx.flying = Flight(climbers=[Climber('Sam', ctx=sam)])
        self.assertFalse(await self.go(ctx, 'u', 33, 4))
        self.assertEqual((sam.player.hit_points, ctx.player.hit_points), (5, 20))
        self.assertIn('you tumble to the ground', self.sent(sam))
        self.assertIn('(You lose 4 hit points.)', self.sent(sam))
        self.assertIn('Sam tumbles', self.sent(ctx))

    async def test_a_logged_off_follower_is_not_hurt(self):
        state.set_state(_planks(252, self.server), 'broken')
        ctx = self.ctx(252)
        ctx.flying = Flight(climbers=[Climber('Sam')])
        self.assertTrue(await self.go(ctx, 'd', 100))
        self.assertIn('Sam climbs down', self.sent(ctx))

    async def test_other_directions_are_left_alone(self):
        state.set_state(_planks(5, self.server), 'broken')
        self.assertTrue(await self.go(self.ctx(5), 's'))

    def test_look_follows_the_state(self):
        ctx = self.ctx(5)
        self.assertIn('would hold you', scenery.look_text(ctx, 'planks'))
        self.assertIn('would hold you', scenery.look_text(ctx, 'at the Plank'))
        self.assertIsNone(scenery.look_text(ctx, 'tree'))
        self.assertIsNone(scenery.look_text(ctx, 'the'))
        state.set_state(_planks(5, self.server), 'cracked')
        self.assertIn('split down the middle', scenery.look_text(ctx, 'boards'))
        self.assertIsNone(scenery.look_text(self.ctx(22), 'planks'))


class TestState(SceneryCase):

    def test_broken_planks_stay_broken_after_a_restart(self):
        state.set_state(_planks(5, self.server), 'broken')
        self.server.scenery = load_scenery(self.map)
        self.assertEqual(state.current_state(_planks(252, self.server)), 'broken')

    def test_mended_after_24_hours(self):
        planks = _planks(252, self.server)   # either end can notice
        with patch('scenery.state.time.time', return_value=1000.0):
            state.set_state(planks, 'broken')
        with patch('scenery.state.time.time', return_value=1000.0 + 24 * 3600 - 1):
            self.assertEqual(state.current_state(planks), 'broken')
        with patch('scenery.state.time.time', return_value=1000.0 + 24 * 3600):
            self.assertEqual(state.current_state(planks), 'sound')
        self.assertEqual(json.loads(self.state_file.read_text()), {})

    def test_a_damaged_state_file_means_a_fresh_start(self):
        for text in ('not json', '[]', '{"8/5/planks": 3}', '{"8/5/planks": {"state": 7}}'):
            self.state_file.write_text(text)
            self.assertEqual(state.current_state(_planks(5, self.server)), 'sound')


class TestMistakes(unittest.TestCase):
    """A bad object is left out with a reason; the good ones still load."""

    rooms = {1: Room(1, 'HERE', 'A plain room.', {'north': 2}),
             2: Room(2, 'THERE', 'Another room.', {'south': 1})}
    good = {'name': 'door', 'states': {'shut': {'room': 'The door is shut.'}}}

    def problem(self, bad, room='1') -> str:
        problems: list[str] = []
        raw = {'2': [self.good]}
        raw[room] = raw.get(room, []) + [bad]
        found = load_level(9, self.rooms, raw, problems)
        self.assertEqual([o.name for o in found[(9, 2)]], ['door'])
        self.assertEqual(len(problems), 1, problems)
        return problems[0]

    def test_reasons(self):
        def rule(**kwargs):
            return {'name': 'x', 'states': {'a': {'on': {'north': kwargs}}}}
        cases = [
            (rule(become='borken'), 'no state "borken"'),
            (rule(chance=0), 'from 1 to 100'),
            (rule(chance='10'), 'from 1 to 100'),
            (rule(damage=[6, 1]), '[lowest, highest]'),
            (rule(others='{nmae} falls'), '{name}'),
            (rule(chanse=5), 'unknown words: chanse'),
            ({'name': 'x', 'states': {'a': {'on': {'up': {}}}}}, 'no exit up'),
            ({'name': 'x', 'states': {'a': {'on': {'sideways': {}}}}}, 'not a direction'),
            ({'name': 'x', 'states': {'a': {'mend': {'hours': 1}}}}, '"become"'),
            ({'name': 'x', 'replaces': 'Nope.', 'states': {'a': {}}}, '"replaces"'),
            ({'name': 'x', 'same_as': '2/gate', 'states': {'a': {}}}, 'no object "2/gate"'),
            ({'name': 'x', 'same_as': '2/door', 'states': {'open': {}}}, 'no such state'),
            ({'name': 'x', 'words': 'door', 'states': {'a': {}}}, 'must be a list'),
            ({'name': 'x', 'states': {'a': {'look': 5}}}, '"look" must be text'),
            (rule(fly_past='yes'), '"fly_past" must be true or false'),
            (rule(say=['Ow!']), '"say" must be text'),
            ({'name': 'x'}, 'no "states"'),
            ({'states': {'a': {}}}, 'no "name"'),
            ('planks', 'must be a {...} block'),
            ({'name': 'x', 'states': {'a': 'oops'}}, 'must be a {...} block'),
        ]
        for bad, reason in cases:
            with self.subTest(reason=reason, bad=bad):
                self.assertIn(reason, self.problem(bad))
        self.assertIn('no such room', self.problem(self.good, room='77'))
        self.assertIn('there twice', self.problem(self.good, room='2'))

    def test_an_unreadable_file_is_skipped(self):
        with TemporaryDirectory() as tmp:
            (Path(tmp) / 'level_9.json').write_text('{ "1": [ }')
            problems: list[str] = []
            game_map = SimpleNamespace(levels={9: self.rooms})
            self.assertEqual(load_scenery(game_map, Path(tmp), problems), {})
            self.assertIn('level_9.json', problems[0])


if __name__ == '__main__':
    unittest.main()
