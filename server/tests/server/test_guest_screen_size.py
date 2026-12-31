"""tests/server/test_guest_screen_size.py — screen_size.py's rulers, and
guests not inheriting each other's display settings."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from terminal import ColorName
from network_context import GuestPlayer
from screen_size import (MAX_COLS, MAX_ROWS, ask_screen_size, clamp, ruler_across,
                         ruler_down)


class FakeCtx:
    def __init__(self, *answers):
        self.player = GuestPlayer()
        self.answers = list(answers)
        self.asked = []      # (columns set while asking, label, lines)
        self.send = AsyncMock()

    async def prompt(self, label='', preamble_lines=None):
        self.asked.append((self.player.client_settings.screen_columns, label,
                           list(preamble_lines or [])))
        return self.answers.pop(0)

    @property
    def size(self):
        settings = self.player.client_settings
        return settings.screen_columns, settings.screen_rows


class TestRulers(unittest.TestCase):

    def test_each_number_across_ends_in_its_own_column(self):
        ruler = ruler_across()
        self.assertEqual(len(ruler), MAX_COLS)
        for n in range(5, MAX_COLS + 1, 5):
            self.assertTrue(ruler[:n].endswith(str(n)), n)

    def test_the_instructions_give_the_width_wherever_it_is_cut(self):
        """The last number that fits, plus 1 for each character after it."""
        for width in range(20, MAX_COLS + 1):
            row = ruler_across()[:width]
            last = max(n for n in range(5, MAX_COLS + 1, 5)
                       if row.find('.' + str(n)) >= 0 and n <= width)
            after = len(row) - (row.rindex(str(last)) + len(str(last)))
            self.assertEqual(last + after, width)

    def test_the_top_number_down_is_the_height(self):
        for height in (10, 25, 48, MAX_ROWS):
            screen = [*ruler_down(below=2), 'question', 'prompt'][-height:]
            self.assertEqual(screen[0], str(height))

    def test_clamp(self):
        self.assertEqual(clamp(200, 20, 132), 132)
        self.assertEqual(clamp(5, 20, 132), 20)
        self.assertEqual(clamp(80, 20, 132), 80)
        for unusable in (None, 0, -1, '80', True):
            self.assertIsNone(clamp(unusable, 20, 132))


class TestAskScreenSize(unittest.IsolatedAsyncioTestCase):

    async def test_sets_what_was_typed(self):
        ctx = FakeCtx('97', '33')
        await ask_screen_size(ctx)
        self.assertEqual(ctx.size, (97, 33))

    async def test_return_keeps_the_default(self):
        ctx = FakeCtx('', '')
        await ask_screen_size(ctx)
        self.assertEqual(ctx.size, (40, 25))

    async def test_a_bad_answer_is_asked_again(self):
        ctx = FakeCtx('wide', '500', '80', '3', '24')
        await ask_screen_size(ctx)
        self.assertEqual(ctx.size, (80, 24))

    async def test_the_ruler_is_not_wrapped_at_the_guessed_width(self):
        ctx = FakeCtx('80', '24')
        await ask_screen_size(ctx)
        self.assertEqual([asked[0] for asked in ctx.asked], [MAX_COLS, MAX_COLS])

    async def test_disconnecting_leaves_the_size_alone(self):
        ctx = FakeCtx(None, None)
        await ask_screen_size(ctx)
        self.assertEqual(ctx.size, (40, 25))


class TestGuestIsAsked(unittest.IsolatedAsyncioTestCase):

    async def _connect(self, known):
        from commands.connect import ConnectCommand
        ctx = FakeCtx('90', '30')
        ctx.client = SimpleNamespace(username='', screen_size_known=known)
        ctx.server = SimpleNamespace(clients={}, weapons=[], items=[], messages=[])
        await ConnectCommand()._handle_guest(ctx)
        return ctx

    async def test_asked_when_the_client_did_not_say(self):
        ctx = await self._connect(known=False)
        self.assertEqual(ctx.size, (90, 30))

    async def test_not_asked_when_the_client_did(self):
        ctx = await self._connect(known=True)
        self.assertEqual(ctx.asked, [])


class TestGuestsDoNotShareSettings(unittest.TestCase):

    def test_colors_and_tabs_do_not_carry_over(self):
        first = GuestPlayer().client_settings
        second = GuestPlayer().client_settings
        before = second.colors.text_color
        first.colors.text_color = next(c for c in ColorName if c != before)
        first.tab_settings.tab_width = 3
        for settings in (second, GuestPlayer().client_settings):
            self.assertEqual(settings.colors.text_color, before)
            self.assertEqual(settings.tab_settings.tab_width, 8)


if __name__ == '__main__':
    unittest.main()
