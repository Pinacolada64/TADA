"""tests/combat/test_command_after_shared_kill.py

Two players fight one monster, and one of them kills it while the other is
still sitting at the fight's "Command" prompt. What the other types next is
an ordinary command: it used to be refused with "You can't do that in the
middle of a fight!", and so was lost. Now the fight loop puts it in
ctx.typed_ahead, and the main command loop (Server._game_loop()) runs it.

Run with:
    .venv/bin/python3 -m pytest tests/combat/test_command_after_shared_kill.py -v
"""
from __future__ import annotations

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from combat.engine import CombatSession
from network_context import GameContext
from simple_server import Server


def _ctx():
    ctx = MagicMock()
    ctx.player = SimpleNamespace(
        name='Frodo', hit_points=50, stats={}, readied_weapon=None, party=[],
        map_level=1, unsaved_changes=False, ammo_rounds=0, return_key='Enter',
        is_expert=True, query_flag=lambda flag: False)
    ctx.client = SimpleNamespace(room=1)
    ctx.typed_ahead = None
    ctx.send = AsyncMock()
    return ctx


def _sent(ctx) -> str:
    return '\n'.join(str(c.args[0]) for c in ctx.send.call_args_list if c.args)


class TestTypedAfterTheKill(unittest.IsolatedAsyncioTestCase):

    async def _type(self, text, *, killed=True):
        """Type *text* at the fight's prompt; with *killed*, somebody else
        finishes the monster while the prompt is waiting."""
        session = CombatSession({'name': 'GORGON', 'number': 3, 'strength': 30, 'to_hit': 4},
                                room_no=1)
        ctx = _ctx()
        session.attackers = [ctx]
        session._try_class_tame = AsyncMock(return_value=False)
        session._run_command_mid_fight = AsyncMock(return_value='ended')

        async def prompt(*args, **kwargs):
            if killed:
                session._done.set()
                # The killer keeps the lock while they're asked about a new
                # ally. Nobody else may have to wait for that answer.
                await session._lock.acquire()
            return text
        ctx.prompt = prompt
        with patch.object(session, '_swing') as swing:
            await asyncio.wait_for(session._lead_rounds(ctx), timeout=2)
        swing.assert_not_called()
        return session, ctx

    async def test_a_command_is_kept_for_the_main_prompt(self):
        session, ctx = await self._type('say Nicely done!')
        self.assertEqual(ctx.typed_ahead, 'say Nicely done!')
        session._run_command_mid_fight.assert_not_awaited()
        self.assertEqual(_sent(ctx), '')

    async def test_a_fight_choice_just_says_its_over(self):
        for text in ('a', '', 'flee'):
            with self.subTest(text=text):
                _, ctx = await self._type(text)
                self.assertIsNone(ctx.typed_ahead)
                self.assertIn('already over', _sent(ctx))

    async def test_during_the_fight_nothing_changes(self):
        session, ctx = await self._type('say Help!', killed=False)
        session._run_command_mid_fight.assert_awaited_once_with(ctx, 'say Help!')
        self.assertIsNone(ctx.typed_ahead)


class TestMainLoopRunsIt(unittest.IsolatedAsyncioTestCase):

    def test_nothing_is_typed_ahead_by_default(self):
        self.assertIsNone(GameContext.typed_ahead)

    async def test_runs_once_before_asking_again(self):
        server = Server('127.0.0.1', 0)
        server._show_room = AsyncMock()
        server._player_quit = AsyncMock()
        ctx = _ctx()
        ctx.typed_ahead = 'say Nicely done!'
        ctx.flush_turn = AsyncMock()
        ctx.prompt = AsyncMock(return_value=None)     # then they disconnect
        ran = AsyncMock(return_value=SimpleNamespace(data={}, success=True, error=None))
        ctx.client.command_processor = SimpleNamespace(process_input=ran)
        with patch('bar.thug_attack.maybe_trigger_thug_attack', new=AsyncMock()):
            await server._game_loop(ctx)
        ran.assert_awaited_once_with('say Nicely done!', ctx=ctx)
        self.assertIsNone(ctx.typed_ahead)


if __name__ == '__main__':
    unittest.main(verbosity=2)
