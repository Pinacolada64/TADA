"""tests/commands/test_read_book_tip.py — READ's tip when the book is lying
in the room instead of being carried."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from base_classes import PlayerStat
from commands.read import ReadCommand
from flags import PlayerFlags
from item_system import ItemType
from items import Item, ItemCategory
from player import Player

TIP = 'same room with a book'


def book(number=12, name='Dusty Tome', kind=ItemType.BOOK):
    return Item(id_number=number, name=name, type=kind, category=ItemCategory.ITEM)


class TestReadBookTip(unittest.IsolatedAsyncioTestCase):

    async def read(self, *args, here=(), carried=(), intelligence=10, expert=False):
        player = Player(name='Rulan')
        player.stats = {PlayerStat.INT: intelligence, PlayerStat.WIS: 10}
        (player.set_flag if expert else player.clear_flag)(PlayerFlags.EXPERT_MODE)
        for item in carried:
            player.inventory.add(item)
        ctx = SimpleNamespace(player=player, send=AsyncMock(), server=None)
        room = [(item.name, SimpleNamespace(item=item), None) for item in here]
        with patch('commands.get._room_available_items', return_value=room):
            await ReadCommand().execute(ctx, *args)
        return '\n'.join(line for call in ctx.send.await_args_list for arg in call.args
                         for line in ([arg] if isinstance(arg, str) else arg))

    async def test_shown_when_carrying_no_books(self):
        for args in ((), ('tome',)):
            sent = await self.read(*args, here=[book()])
            self.assertIn('You have no books!', sent)
            self.assertIn(TIP, sent)

    async def test_shown_when_carrying_a_different_book(self):
        sent = await self.read('tome', here=[book()], carried=[book(13, 'Atlas')])
        self.assertIn(TIP, sent)

    async def test_not_shown_without_a_matching_book(self):
        self.assertNotIn(TIP, await self.read())
        self.assertNotIn(TIP, await self.read('atlas', here=[book()]))
        self.assertNotIn(TIP, await self.read(here=[book(1, 'lantern', None)]))

    async def test_not_shown_in_expert_mode(self):
        self.assertNotIn(TIP, await self.read(here=[book()], expert=True))

    async def test_color_codes_do_not_break_the_line_early(self):
        sent = await self.read(here=[book()])
        self.assertIn('it up first to |command|READ|reset| it.', sent)

    async def test_low_intelligence_only_hears_about_the_guide(self):
        guide = book(62, "Adventurer's Guide")
        self.assertNotIn(TIP, await self.read(here=[book()], intelligence=3))
        self.assertIn(TIP, await self.read(here=[guide], intelligence=3))


class TestTitledBoxWrapping(unittest.TestCase):

    def test_long_words_and_line_breaks_stay_inside_the_box(self):
        from formatting import titled_box
        ctx = SimpleNamespace(player=Player(name='Rulan'))
        for body in ('see http://' + 'x' * 60 + ' ok', 'one\ntwo'):
            for line in titled_box(ctx, 'T', body, width=40):
                self.assertEqual(len(line), 40, line)
                self.assertNotIn('\n', line)


if __name__ == '__main__':
    unittest.main()
