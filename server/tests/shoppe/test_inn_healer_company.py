"""tests/shoppe/test_inn_healer_company.py

Players in the Inn, the Healer's Den and the Wall Bar & Grill
see each other come and go and can talk with SAY -- presence.py's
visit_area() and prompt_in_area(). Uses the real SayCommand and the real
GameContext.send_room(), with only the network left out.
"""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from bar.main import Bar, enter_bar
from base_classes import PlayerMoneyTypes
from commands.command_processor import CommandProcessor
from commands.drop import DropCommand
from commands.get import GetCommand
from commands.look import LookCommand
from commands.pose import PoseCommand
from commands.quit import QuitCommand
from commands.say import SayCommand
from flags import PlayerFlags
from items import Item, ItemCategory
from network_context import GameContext
from player import Player
from presence import enter_area
from shoppe.healer import main as healer_main
from shoppe.inn import main as inn_main

INN = 'Inn'
DEN = "Healer's Den"


class _Ctx:
    closing = False
    send_room = GameContext.send_room

    def __init__(self, server, name, responses=(), level=1):
        self.player = Player(name=name)
        self.player.map_level = level
        self.player.hit_points = 16
        self.player.experience = 0
        self.player.set_silver_absolute(PlayerMoneyTypes.IN_HAND, 1000)
        self._q = list(responses)
        self.sent: list[str] = []
        self.server = server
        self.client = SimpleNamespace(room=1, ctx=self, virtual_location=None,
                                      presence_area=None)
        processor = CommandProcessor(self.client)
        processor.register_command(SayCommand())
        processor.register_command(QuitCommand())
        processor.register_command(LookCommand())
        processor.register_command(PoseCommand())
        self.client.command_processor = processor
        server.clients[name] = self.client

    async def send(self, *args):
        for a in args:
            self.sent.extend(a if isinstance(a, list) else [a])

    async def prompt(self, prompt_text='', preamble_lines=None):
        if self.closing:
            return None
        return self._q.pop(0) if self._q else None


class TestCompany(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.server = SimpleNamespace(clients={})

    async def _at(self, name, *areas, level=1):
        ctx = _Ctx(self.server, name, level=level)
        for area in areas:
            await enter_area(ctx, area)
        return ctx

    async def _visitor(self, *responses):
        ctx = _Ctx(self.server, 'Rulan', responses)
        await enter_area(ctx, 'Shoppe')
        return ctx

    async def test_arrive_talk_and_leave(self):
        for area, main in ((INN, inn_main), (DEN, healer_main)):
            with self.subTest(area=area):
                self.server.clients.clear()
                ann = await self._at('Ann', 'Shoppe', area)
                shopper = await self._at('Bob', 'Shoppe')
                lobby = await self._at('Cid')
                upstairs = await self._at('Dee', 'Shoppe', area, level=2)
                for other in (ann, shopper, lobby, upstairs):
                    other.sent.clear()

                visitor = await self._visitor('n', 'n', 'say Hello!', '')
                for other in (ann, shopper, lobby, upstairs):
                    other.sent.clear()
                await main(visitor)

                came, went = (f'Rulan steps {way} the {area}.' for way in ('into', 'out of'))
                self.assertEqual(ann.sent, [came, 'Rulan exclaims, "Hello!"', went])
                self.assertEqual(shopper.sent, [came, went])   # no eavesdropping
                self.assertEqual(lobby.sent, [])
                self.assertEqual(upstairs.sent, [])
                self.assertIn('Also here: Ann', visitor.sent)
                self.assertIn('You exclaim, "Hello!"', visitor.sent)
                self.assertEqual(visitor.client.virtual_location, 'Shoppe')

    async def test_talking_does_not_answer_a_question(self):
        """SAY at a Y/N or a number question: the question is asked again."""
        ann = await self._at('Ann', DEN)
        visitor = _Ctx(self.server, 'Rulan', ['"One moment', 'n', 'y', 'say Four', '4', ''])
        await healer_main(visitor)
        self.assertEqual(visitor.player.hit_points, 20)
        self.assertIn('Rulan says, "One moment"', ann.sent)
        self.assertIn('Rulan says, "Four"', ann.sent)

    async def test_alone(self):
        visitor = await self._visitor('')
        await inn_main(visitor)
        self.assertNotIn('Also here', '\n'.join(visitor.sent))

    async def test_unhurt_player_can_stay_and_talk(self):
        ann = await self._at('Ann', DEN)
        visitor = _Ctx(self.server, 'Rulan', ['say Hi', ''])
        visitor.player.hit_points = 40
        await healer_main(visitor)
        self.assertIn('Rulan says, "Hi"', ann.sent)

    async def test_sleeper_does_not_walk_out(self):
        ann = await self._at('Ann', INN)
        visitor = _Ctx(self.server, 'Rulan', ['r', 'y'])
        await inn_main(visitor)
        self.assertIn('Rulan falls asleep.', ann.sent)
        self.assertNotIn('Rulan steps out of the Inn.', ann.sent)
        self.assertIsNone(visitor.client.virtual_location)

    async def test_dropped_player_is_seen_to_leave(self):
        """Closing the client (ctx.closing) isn't signing off: nobody has
        said "falls asleep", so the others are still told."""
        ann = await self._at('Ann', INN)
        visitor = _Ctx(self.server, 'Rulan')
        visitor.closing = True
        await inn_main(visitor)
        self.assertIn('Rulan steps out of the Inn.', ann.sent)

    async def test_quit_really_quits(self):
        """QUIT used to say goodbye and leave the player in the shop, free to
        QUIT again for another experience bonus."""
        visitor = _Ctx(self.server, 'Rulan', ['quit', 'y', 'quit', 'y'])
        await inn_main(visitor)
        self.assertTrue(visitor.closing)
        self.assertEqual(visitor._q, ['quit', 'y'])

    async def test_look_shows_this_place_and_who_is_here(self):
        """LOOK used to describe the map room upstairs (Merchant Lobby).
        The server here has no _show_room(), so showing it would fail."""
        for area, title, main in ((INN, 'Inn', inn_main), (DEN, "Healer's Den", healer_main)):
            with self.subTest(area=area):
                self.server.clients.clear()
                ann = await self._at('Ann', 'Shoppe', area)
                shopper = await self._at('Bob', 'Shoppe')
                visitor = _Ctx(self.server, 'Rulan', ['look', ''])
                visitor.player.hit_points = 40
                await enter_area(visitor, 'Shoppe')
                shopper.sent.clear()
                await main(visitor)
                self.assertIn(title, visitor.sent)
                self.assertEqual(visitor.sent.count('Also here: Ann'), 2)  # arriving, LOOK
                self.assertIn('Rulan looks around.', ann.sent)
                self.assertNotIn('Rulan looks around.', shopper.sent)

    async def test_look_at_people(self):
        await self._at('Ann', 'Shoppe', INN)
        await self._at('Bob', 'Shoppe')
        visitor = _Ctx(self.server, 'Rulan', ['look ann', 'look bob', ''])
        await inn_main(visitor)
        text = '\n'.join(visitor.sent)
        self.assertIn('Ann looks like', text)
        self.assertIn("You don't see any 'bob' here.", text)

    async def test_look_cannot_see_the_lobby_floor(self):
        visitor = await self._visitor()
        with patch('commands.get._room_available_items',
                   return_value=[("Adventurer's Guide", MagicMock(), None)]):
            await LookCommand().execute(visitor, 'guide')
        self.assertEqual(visitor.sent[-1], "You don't see any 'guide' here.")

    async def test_get_and_drop_are_refused(self):
        visitor = await self._visitor()
        visitor.player.inventory.add(Item(id_number=1, name='lamp', category=ItemCategory.ITEM))
        await GetCommand().execute(visitor, 'guide')
        self.assertEqual(visitor.sent[-1], "I wouldn't touch that if I were you.")
        await DropCommand().execute(visitor, 'lamp')
        self.assertEqual(visitor.sent[-1], 'You might never see it again.')
        self.assertEqual(len(list(visitor.player.inventory.entries())), 1)

    async def test_commands_in_the_shoppe(self):
        """'look' opened [L] Player List, and 'whisper' went to the [W]izard."""
        from shoppe.main import _shoppe_session
        ann = await self._at('Ann', 'Shoppe')
        visitor = await self._visitor('look', 'pose waves.', 'say Hi', 'x')
        await _shoppe_session(visitor, visitor.player)
        self.assertTrue(any('Torchlight' in str(l) for l in visitor.sent))
        self.assertIn('Rulan waves.', ann.sent)
        self.assertIn('Rulan says, "Hi"', ann.sent)

    async def test_pose(self):
        for area, main in ((INN, inn_main), (DEN, healer_main)):
            with self.subTest(area=area):
                self.server.clients.clear()
                ann = await self._at('Ann', area)
                visitor = _Ctx(self.server, 'Rulan', ['pose waves.', ':grins.', ''])
                visitor.player.hit_points = 40
                await main(visitor)
                self.assertIn('Rulan waves.', ann.sent)
                self.assertIn('Rulan grins.', ann.sent)
                self.assertIn('You wave.', visitor.sent)


class TestTalkInTheBar(unittest.IsolatedAsyncioTestCase):
    """The bar's menus act on the first letter typed: 'say hello' walked the
    player south, and 'pose' was "Hm?"."""

    async def _visit(self, *responses):
        self.server = SimpleNamespace(clients={})
        self.ann = _Ctx(self.server, 'Ann')
        await enter_area(self.ann, 'Bar')
        self.ann.sent.clear()
        visitor = _Ctx(self.server, 'Rulan', responses)
        await enter_bar(visitor)
        return visitor

    async def test_say_and_pose(self):
        visitor = await self._visit('say Hello!', '"Well met', 'pose waves.', ':grins.', 'q')
        for line in ('Rulan exclaims, "Hello!"', 'Rulan says, "Well met"',
                     'Rulan waves.', 'Rulan grins.'):
            self.assertIn(line, self.ann.sent)
        self.assertFalse([l for l in self.ann.sent if 'moves' in l])
        self.assertEqual(visitor.player.hit_points, 16)
        self.assertIn('Also here: Ann', visitor.sent)

    async def test_moving_still_works(self):
        await self._visit('s', 'south', 'say', 'q')
        self.assertIn('Rulan moves south.', self.ann.sent)
        self.assertFalse([l for l in self.ann.sent if l.startswith('Rulan say')])

    async def test_other_commands(self):
        """Whole words are commands; the bar's own words and letters aren't."""
        visitor = await self._visit('look', 'quit', 'n')
        self.assertIn('Rulan looks around.', self.ann.sent)
        self.assertTrue(any('dim and smoky' in l for l in visitor.sent))
        self.assertFalse(visitor.closing)           # QUIT just left the bar
        self.assertEqual(visitor._q, ['n'])

    async def test_d_is_for_staff(self):
        for flag, allowed in ((None, False), (PlayerFlags.ADMIN, True),
                              (PlayerFlags.DUNGEON_MASTER, True)):
            with self.subTest(flag=flag):
                self.server = SimpleNamespace(clients={})
                visitor = _Ctx(self.server, 'Rulan', ['d', 'q'])
                if flag:
                    visitor.player.set_flag(flag)
                before = visitor.player.is_debug
                await enter_bar(visitor)
                self.assertEqual(visitor.player.is_debug != before, allowed)

    async def test_at_somebodys_table(self):
        """Vinny, Skip and the rest have menus of their own."""
        import importlib
        for module in ('skip', 'vinny', 'bar_none', 'fat_olaf', 'blue_djinn', 'zelda'):
            with self.subTest(module=module):
                self.server = SimpleNamespace(clients={})
                ann = _Ctx(self.server, 'Ann')
                await enter_area(ann, 'Bar')
                visitor = _Ctx(self.server, 'Rulan', ['say Hello!', ':waves.', 'q'])
                await enter_area(visitor, 'Bar')
                await importlib.import_module(f'bar.{module}').main(visitor, Bar())
                self.assertIn('Rulan exclaims, "Hello!"', ann.sent)
                self.assertIn('Rulan waves.', ann.sent)


if __name__ == '__main__':
    unittest.main()
