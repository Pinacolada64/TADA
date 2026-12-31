"""tests/commands/test_fly.py — FLY <direction> (commands/fly.py)."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from bar.ally_data import Ally
from base_classes import PlayerRace
from commands.fly import FlyCommand
from room_notices import departure_line


def _person(name, race, *, following=None, room=5):
    player = SimpleNamespace(
        name=name, id=name.lower(), char_race=race, party=[], map_level=8, map_room=room,
        guild_following=following, carried_followers=[], active_duel=None,
        query_flag=lambda flag: False)
    client = SimpleNamespace(room=room, virtual_location=None)
    ctx = SimpleNamespace(player=player, client=client, send=AsyncMock(), flying=False)
    client.ctx = ctx
    return ctx


class TestFly(unittest.IsolatedAsyncioTestCase):

    async def fly(self, ctx, *others, args=('up',)):
        """Run FLY; return the directions MoveCommand was given while flying."""
        server = SimpleNamespace(clients={i: c.client for i, c in enumerate((ctx, *others))})
        for each in (ctx, *others):
            each.server = server
        moves = []

        async def move(_self, ctx, *args):
            moves.append((*args, ctx.flying))
        with patch('commands.fly.MoveCommand.execute', new=move):
            await FlyCommand().execute(ctx, *args)
        self.assertFalse(ctx.flying)
        return moves

    def sent(self, ctx) -> str:
        return ' '.join(str(c.args[0]) for c in ctx.send.await_args_list)

    async def test_a_pixie_flies(self):
        for way in ('up', 'down', 'n'):
            self.assertEqual(await self.fly(_person('Tink', PlayerRace.PIXIE), args=(way,)),
                             [(way, True)])

    async def test_nobody_else_can(self):
        for race in PlayerRace:
            if race is PlayerRace.PIXIE:
                continue
            ctx = _person('Rulan', race)
            self.assertEqual(await self.fly(ctx), [])
            self.assertIn('flap your arms', self.sent(ctx))

    async def test_no_direction(self):
        ctx = _person('Tink', PlayerRace.PIXIE)
        self.assertEqual(await self.fly(ctx, args=()), [])
        self.assertIn('Fly where?', self.sent(ctx))

    async def test_an_ally_keeps_you_on_the_ground(self):
        ctx = _person('Tink', PlayerRace.PIXIE)
        ally = Ally.__new__(Ally)
        ally.name = 'Bilbo'
        ctx.player.party = [ally]
        self.assertEqual(await self.fly(ctx), [])
        self.assertIn("Bilbo can't fly", self.sent(ctx))
        self.assertNotIn('STAY', self.sent(ctx))

    async def test_followers_must_be_pixies_too(self):
        ctx = _person('Tink', PlayerRace.PIXIE)
        bell = _person('Bell', PlayerRace.PIXIE, following='tink')
        self.assertEqual(await self.fly(ctx, bell), [('up', True)])
        ogre = _person('Grog', PlayerRace.OGRE, following='tink')
        self.assertEqual(await self.fly(ctx, bell, ogre), [])
        self.assertIn("Grog can't fly", self.sent(ctx))
        self.assertIn('STAY', self.sent(ctx))

    async def test_a_pixie_cannot_lift_anyone(self):
        ctx = _person('Tink', PlayerRace.PIXIE)
        ctx.player.carried_followers = [{'id': 'bell', 'name': 'Bell'}]
        self.assertEqual(await self.fly(ctx), [])

    async def test_flying_stops_even_if_the_move_goes_wrong(self):
        ctx = _person('Tink', PlayerRace.PIXIE)
        ctx.server = SimpleNamespace(clients={})
        with patch('commands.fly.MoveCommand.execute', side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                await FlyCommand().execute(ctx, 'up')
        self.assertFalse(ctx.flying)

    def test_what_others_see(self):
        tink = SimpleNamespace(name='Tink', party=[])
        self.assertEqual(departure_line(tink, 'u', flying=True), 'Tink flies up.')
        self.assertEqual(departure_line(tink, 'u'), 'Tink moves up.')


if __name__ == '__main__':
    unittest.main()
