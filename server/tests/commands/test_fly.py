"""tests/commands/test_fly.py — FLY <direction> (commands/fly.py)."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from bar.ally_data import Ally, AllyStatus
from base_classes import PlayerRace
from commands.fly import FlyCommand
from flight import Flight, flight_of
from room_notices import flight_line


def _person(name, race, *, following=None, room=5):
    player = SimpleNamespace(
        name=name, id=name.lower(), char_race=race, party=[], map_level=8, map_room=room,
        guild_following=following, carried_followers=[], active_duel=None,
        query_flag=lambda flag: False)
    client = SimpleNamespace(room=room, virtual_location=None)
    ctx = SimpleNamespace(player=player, client=client, send=AsyncMock(), flying=None)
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
            moves.append((*args, flight_of(ctx)))
        with patch('commands.fly.MoveCommand.execute', new=move):
            await FlyCommand().execute(ctx, *args)
        self.assertIsNone(ctx.flying)
        return moves

    def sent(self, ctx) -> str:
        return ' '.join(str(c.args[0]) for c in ctx.send.await_args_list)

    async def test_a_pixie_flies(self):
        for way in ('up', 'down', 'n'):
            self.assertEqual(await self.fly(_person('Tink', PlayerRace.PIXIE), args=(way,)),
                             [(way, Flight())])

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

    async def test_everyone_goes_the_way_they_can(self):
        ctx = _person('Tink', PlayerRace.PIXIE)
        bilbo = Ally('BILBO', 'm', 9, 4)
        bilbo.status = AllyStatus.SERVANT
        ctx.player.party = [bilbo]
        bell = _person('Bell', PlayerRace.PIXIE, following='tink')
        grog = _person('Grog', PlayerRace.OGRE, following='tink')
        (_, flight), = await self.fly(ctx, bell, grog)
        self.assertEqual(flight.flyers, ['Bell'])
        self.assertEqual(flight.climber_names, ['BILBO', 'Grog'])
        self.assertIs(flight.climbers[0].ally, bilbo)
        self.assertIs(flight.climbers[1].ctx, grog)

    async def test_a_pixie_cannot_lift_anyone(self):
        ctx = _person('Tink', PlayerRace.PIXIE)
        ctx.player.carried_followers = [{'id': 'bell', 'name': 'Bell', 'unconscious': True}]
        self.assertEqual(await self.fly(ctx), [])
        self.assertIn("can't lift Bell", self.sent(ctx))
        # ... but someone climbing can
        grog = _person('Grog', PlayerRace.OGRE, following='tink')
        (_, flight), = await self.fly(ctx, grog)
        self.assertEqual(flight.carried, ['Bell'])

    async def test_flying_stops_even_if_the_move_goes_wrong(self):
        ctx = _person('Tink', PlayerRace.PIXIE)
        ctx.server = SimpleNamespace(clients={})
        with patch('commands.fly.MoveCommand.execute', side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                await FlyCommand().execute(ctx, 'up')
        self.assertIsNone(ctx.flying)

    def test_what_everyone_reads(self):
        for args, leader, line in [
            (('u', [], []), None, 'You fly up.'),
            (('u', [], ['Sam']), None, 'You fly up, while Sam climbs behind you.'),
            (('n', [], ['Sam', 'Pip']), None, 'You fly north, while Sam and Pip follow behind you.'),
            (('down', ['Bell'], ['Sam']), None, 'You and Bell fly down, while Sam climbs behind you.'),
            (('u', [], []), 'Tink', 'Tink flies up.'),
            (('u', [], ['Sam']), 'Tink', 'Tink flies up, while Sam climbs behind.'),
            (('e', ['Bell'], ['Sam', 'Pip']), 'Tink',
             'Tink and Bell fly east, while Sam and Pip follow behind.'),
        ]:
            self.assertEqual(flight_line(*args, leader=leader), line)
        self.assertIsNone(flight_line('sideways', [], []))


class TestFlyingGroup(unittest.IsolatedAsyncioTestCase):
    """The real Server._move(), with one follower who flies and one who can't."""

    async def test_each_reads_their_own_version(self):
        from pathlib import Path
        from base_classes import Map
        from simple_server import Server

        server = Server('127.0.0.1', 0, 0)
        server.game_map = Map()
        server.game_map.read_map(
            str(Path(__file__).resolve().parents[2] / 'level_8.json'), level=8)
        server.scenery = {}

        def person(name, race, **kwargs):
            ctx = _person(name, race, **kwargs)
            ctx.server = server
            ctx.client.presence_area = None
            ctx.player.command_settings = None
            return ctx
        tink = person('Tink', PlayerRace.PIXIE)
        bell = person('Bell', PlayerRace.PIXIE, following='tink')
        grog = person('Grog', PlayerRace.OGRE, following='tink')
        below, above = person('Low', PlayerRace.ELF), person('High', PlayerRace.ELF, room=252)
        everyone = (tink, bell, grog, below, above)
        server.clients = {i: ctx.client for i, ctx in enumerate(everyone)}

        quiet = ('encounters.desert.try_desert_sweat', 'ally_events.try_ally_find_silver',
                 'wild_horse_events.try_wandering_horse_encounter', 'encounters.dwarf.try_steal',
                 'encounters.little_girl.try_encounter', 'encounters.meteor.try_encounter',
                 'encounters.ringwraith.try_wraith_stalks', 'encounters.galadriel.try_encounter',
                 'encounters.djinn_sighting.try_encounter',
                 'ally_events.starvation.try_encounter', 'spells.charm.try_charm_join_offer')
        patches = [patch(name, new=AsyncMock()) for name in quiet]
        patches += [patch.object(Server, name, new=AsyncMock())
                    for name in ('_show_room', '_show_room_then_encounter', '_monster_engages')]
        patches += [patch('visited_rooms.mark_visited'), patch('encounters.dwarf.maybe_relocate')]
        for each in patches:
            each.start()
            self.addCleanup(each.stop)

        await FlyCommand().execute(tink, 'up')

        def read(ctx):
            return [line for call in ctx.send.await_args_list for line in call.args]
        self.assertEqual(read(tink), ['You and Bell fly up, while Grog climbs behind you.'])
        self.assertEqual(read(bell), ['You fly up after Tink.'])
        self.assertEqual(read(grog), ['You climb up behind Tink.'])
        self.assertEqual(read(below), ['Tink and Bell fly up, while Grog climbs behind.'])
        self.assertEqual(read(above), ['Tink arrives from below, with Bell and Grog following.'])
        self.assertEqual([ctx.client.room for ctx in (tink, bell, grog)], [252] * 3)


if __name__ == '__main__':
    unittest.main()
