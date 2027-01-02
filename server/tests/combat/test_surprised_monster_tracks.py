"""tests/combat/test_surprised_monster_tracks.py — a monster that runs away
when the player surprises it on the way in (SPUR.MISC4.S:96, md=2) leaves only
tracks for the rest of that visit, and is back the next time they walk in.

Bug this covers (Ryan, 1/1/27): "The TROLL run away screaming!" was followed
by "There is a huge TROLL here."
"""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from base_classes import Map
from combat.engine import monster_gone_for
from monsters import monster_has_fled
from player import Player
from simple_server import Server

_TROLL = {'number': 3, 'name': 'TROLL', 'size': 'huge', 'to_hit': 4,
          'strength': 20, 'flags': {}, 'description': 'A big ugly troll.'}


def _setup(monster=_TROLL):
    """A real Server and Player in level 1, room 13, with *monster* there."""
    server = Server.__new__(Server)
    room = MagicMock(monster=monster['number'], item=0, weapon=0, food=0,
                     exits={}, flags=[], desc='A large cavern.', alignment='')
    room.name = 'CAVERN'
    server.game_map = MagicMock(spec=Map)
    server.game_map.get_room.return_value = room
    server.monsters = [monster]
    server.items, server.weapons, server.rations = [], [], []
    server.room_items, server.clients, server.active_combats = {}, {}, {}

    player = Player(name='Testerson')
    player.map_level, player.map_room, player.hit_points = 1, 13, 20
    ctx = SimpleNamespace(player=player, server=server, sent=[])
    ctx.client = SimpleNamespace(room=13, map_level=1, player=player, ctx=ctx)

    async def send(*args, **_):
        for a in args:
            ctx.sent.extend(a if isinstance(a, (list, tuple)) else [a])
    ctx.send = send
    ctx.send_room = AsyncMock()
    return server, ctx


async def _enter_and_scare(server, ctx):
    # randint(0, 149) -> 0: surprised; randint(0, 99) -> 0: it runs.
    with patch('encounters.monster.random.randint', return_value=0):
        await server._show_room_then_encounter(ctx, level=1, room_no=13)
    return '\n'.join(str(line) for line in ctx.sent)


class TestSurprisedMonsterLeavesTracks(unittest.IsolatedAsyncioTestCase):

    async def test_room_shows_tracks_not_the_monster(self):
        server, ctx = _setup()
        text = await _enter_and_scare(server, ctx)
        self.assertIn('The TROLL runs away screaming!', text)
        self.assertIn('You see TROLL tracks here.', text)
        self.assertNotIn('huge TROLL here', text)
        self.assertIsNone(ctx.player.pending_engage)

    async def test_plural_monster_run_away(self):
        server, ctx = _setup({**_TROLL, 'name': 'WOLVES'})
        text = await _enter_and_scare(server, ctx)
        self.assertIn('The WOLVES run away screaming!', text)

    async def test_commands_agree_it_has_gone(self):
        from commands.examine import _examine_monster
        from commands.get import GetCommand
        from commands.look import LookCommand
        from spells.charm import try_charm_potion
        server, ctx = _setup()
        await _enter_and_scare(server, ctx)

        self.assertEqual(monster_gone_for(ctx.player, 3, level=1, room_no=13), 'fled')
        self.assertIn('tracks', _examine_monster(ctx, _TROLL)[0])
        ctx.sent.clear()
        await LookCommand()._describe_monster(ctx, _TROLL)
        self.assertEqual(ctx.sent, ['You see TROLL tracks here.'])
        ctx.sent.clear()
        await GetCommand()._try_get_living(ctx, 'troll')
        self.assertIn('LAUGHTER', ctx.sent[0])
        ctx.sent.clear()
        self.assertFalse(await try_charm_potion(ctx))
        self.assertIn('no monster here', ctx.sent[0])

    async def test_only_counts_in_that_room_and_is_not_permanent(self):
        server, ctx = _setup()
        await _enter_and_scare(server, ctx)
        self.assertFalse(monster_has_fled(ctx.player, 3, level=1, room_no=14))
        self.assertFalse(monster_has_fled(ctx.player, 3, level=2, room_no=13))
        self.assertEqual(ctx.player.fled_monsters, [])

    async def test_leaving_the_room_brings_it_back(self):
        server, ctx = _setup()
        await _enter_and_scare(server, ctx)
        # The real _move(), stopped right after it forgets the last room.
        server.game_map.get_room.return_value.exits = {'n': 14, 'north': 14}
        with patch('spells.charm.try_charm_join_offer',
                   new=AsyncMock(side_effect=StopAsyncIteration)):
            with self.assertRaises((StopAsyncIteration, RuntimeError)):
                await server._move(ctx, 'n')
        self.assertIsNone(ctx.player.fled_here)


if __name__ == '__main__':
    unittest.main()
