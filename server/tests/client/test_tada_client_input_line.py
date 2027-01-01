"""tests/client/test_tada_client_input_line.py

Regression tests for a bug Ryan reported live (12/31/26): tada_client.py's
input line sometimes cut off some of the text. It was a one-row window that
slid sideways to fit long input, and didn't slide back when text was
deleted, so the start stayed hidden. A prompt as wide as the screen hid all
of the typing. Now the input line wraps and grows instead.
"""
from __future__ import annotations

import asyncio
import unittest

from prompt_toolkit.data_structures import Size
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

import tada_client as tc

ROWS, COLUMNS = 24, 60
BACKSPACE, HOME = '\x7f', '\x01'
LONG = 'The quick brown fox jumps over the lazy dog and then runs away home'


class _Output(DummyOutput):
    def get_size(self):
        return Size(rows=ROWS, columns=COLUMNS)


class TestInputLine(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.state = tc.ClientState()
        self.app, self.output, self.input = tc._build_app(self.state)
        pipe = create_pipe_input()
        self.pipe = pipe.__enter__()
        self.addCleanup(pipe.__exit__, None, None, None)
        self.app.input, self.app.output = self.pipe, _Output()
        self.app.renderer.output = self.app.output
        self.task = asyncio.ensure_future(self.app.run_async())
        await asyncio.sleep(0.1)

    async def asyncTearDown(self):
        self.app.exit()
        await self.task

    async def press(self, *keys):
        for key in keys:
            self.pipe.send_text(key)
            await asyncio.sleep(0.1)

    def rows(self):
        """The input line as it looks on screen, one string per row."""
        cells = self.app.renderer.last_rendered_screen.data_buffer
        return [''.join(cells[y][x].char for x in range(COLUMNS))
                for y in range(ROWS) if 'input-field' in cells[y][0].style]

    async def test_long_input_is_all_visible(self):
        await self.press(LONG)
        self.assertEqual(len(self.rows()), 2)
        self.assertEqual(''.join(self.rows()).rstrip(), '> ' + LONG)

    async def test_deleting_text_brings_the_start_back(self):
        await self.press(LONG, BACKSPACE * 35)
        self.assertEqual([r.rstrip() for r in self.rows()], ['> ' + LONG[:-35]])

    async def test_sending_shrinks_it_back_to_one_row(self):
        await self.press(LONG, '\r', 'hi')
        self.assertEqual([r.rstrip() for r in self.rows()], ['> hi'])

    async def test_a_longer_prompt_does_not_hide_what_was_typed(self):
        await self.press(LONG[:50])
        self.state.prompt_text = 'A much longer prompt than before> '
        self.app.invalidate()
        await asyncio.sleep(0.1)
        self.assertEqual(''.join(self.rows()).rstrip(), self.state.prompt_text + LONG[:50])

    async def test_typing_shows_after_a_prompt_wider_than_the_screen(self):
        self.state.prompt_text = 'What would you like to call your fine new horse, adventurer? '
        await self.press('Silver')
        self.assertIn('Silver', ''.join(self.rows()))

    async def test_very_long_input_stops_growing_and_scrolls(self):
        await self.press('x' * 500 + 'END')
        self.assertEqual(len(self.rows()), tc._INPUT_MAX_ROWS)
        self.assertIn('END', self.rows()[-1])
        await self.press(HOME)
        self.assertTrue(self.rows()[0].startswith('> x'))


if __name__ == '__main__':
    unittest.main()
