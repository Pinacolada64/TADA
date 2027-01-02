"""tests/scenery/test_mine_lift.py — PULL (commands/pull.py, scenery/pull.py)
and the lift it runs on level 1."""
from __future__ import annotations

import time
import unittest
from unittest.mock import patch

import scenery
from commands.look import LookCommand
from commands.pull import PullCommand
from flight import Flight
from scenery.data import load_level
from tests.scenery.test_chasm import ChasmCase

CONTROL, SMOKY, PIT = 58, 70, 84


class TestMineLift(ChasmCase):

    def setUp(self):
        super().setUp()
        sigils = patch('formatting.guild_sigil_for', return_value=None)
        sigils.start()
        self.addCleanup(sigils.stop)

    async def leave(self, ctx, way: str) -> bool:
        ctx.send.reset_mock()
        return await scenery.before_move(ctx, way, level=1, room_no=ctx.client.room)

    async def pull(self, ctx, *words: str) -> bool:
        return (await PullCommand().execute(ctx, *words)).success

    def test_the_map_joins_the_two_rooms(self):
        self.assertEqual(self.map.get_room(1, SMOKY).get_exit('d'), PIT)
        self.assertEqual(self.map.get_room(1, PIT).get_exit('u'), SMOKY)

    async def test_no_lift_without_power(self):
        above, below = self.ctx(SMOKY), self.ctx(PIT, name='Robin')
        self.assertFalse(await self.leave(above, 'd'))
        self.assertIn('too far to jump', self.sent(above))
        self.assertFalse(await self.leave(below, 'u'))
        above.flying = Flight()
        self.assertTrue(await self.leave(above, 'd'))
        self.assertTrue(await self.leave(below, 'n'))

    async def test_the_lever(self):
        puller = self.ctx(CONTROL)
        above, below = self.ctx(SMOKY, name='Robin'), self.ctx(PIT, name='Grok')
        indoors, elsewhere = self.ctx(PIT, name='Tink'), self.ctx(1, name='Sam')
        other_level = self.ctx(SMOKY, name='Pip')
        indoors.client.presence_area = 'Inn'
        other_level.player.map_level = 2
        self.assertTrue(await self.pull(puller, 'the', 'big', 'lever'))
        self.assertIn('You pull the big lever', self.sent(puller))
        self.assertNotIn('overhead', self.sent(puller))
        for ctx in (above, below):
            self.assertIn('shudders into motion', self.sent(ctx))
        for ctx in (indoors, elsewhere, other_level):
            ctx.send.assert_not_awaited()
        self.assertIn('rattles up and down through it', self.room_text(above))
        self.assertIn('red lamp', self.room_text(puller))
        self.assertTrue(await self.leave(above, 'd'))
        self.assertIn('drops into the smoke', self.sent(above))
        self.assertTrue(await self.leave(below, 'u'))
        # and off again
        self.assertTrue(await self.pull(puller, 'lever'))
        self.assertFalse(await self.leave(above, 'd'))

    async def test_the_power_runs_down_after_an_hour(self):
        await self.pull(self.ctx(CONTROL), 'lever')
        below = self.ctx(PIT, name='Robin')
        with patch('scenery.state.time.time', return_value=time.time() + 3599):
            self.assertTrue(await self.leave(below, 'u'))
        with patch('scenery.state.time.time', return_value=time.time() + 3601):
            self.assertFalse(await self.leave(below, 'u'))

    async def test_things_that_cant_be_pulled(self):
        for room_no, words, said in ((CONTROL, (), 'Pull what?'),
                                     (CONTROL, ('panel',), 'nothing happens'),
                                     (CONTROL, ('teeth',), 'any "teeth"'),
                                     (PIT, ('lever',), 'any "lever"'),
                                     (38, ('lever',), 'too dark')):
            ctx = self.ctx(room_no)
            self.assertFalse(await self.pull(ctx, *words))
            self.assertIn(said, self.sent(ctx))
        ctx = self.ctx(CONTROL)
        ctx.client.presence_area = 'Guild HQ'
        self.assertFalse(await self.pull(ctx, 'lever'))

    async def test_look_follows_the_power(self):
        for on in (False, True):
            if on:
                await self.pull(self.ctx(CONTROL), 'lever')
            for room_no, thing, words in ((CONTROL, 'lever', ('all at zero', 'red lamp')),
                                          (SMOKY, 'lift', ('hang slack', 'a lot of faith')),
                                          (PIT, 'cage', ('ask the control room', 'waits just long'))):
                ctx = self.ctx(room_no)
                await LookCommand().execute(ctx, thing)
                self.assertIn(words[on], self.sent(ctx))

    def test_elsewhere_is_checked(self):
        for action, rule, problem in (
                ('pull cord', {'become': 'a', 'elsewhere': 3}, 'must be text'),
                ('pull cord', {'elsewhere': 'x'}, 'needs a "become"'),
                ('pull the cord', {'become': 'a'}, "can't"),
                ('tie rope', {'become': 'a', 'elsewhere': 'x'}, 'can\'t use "elsewhere"')):
            problems = []
            load_level(1, self.map.levels[1],
                       {'58': [{'name': 'x', 'states': {'a': {'do': {action: rule}}}}]}, problems)
            self.assertIn(problem, problems[0])


if __name__ == '__main__':
    unittest.main()
