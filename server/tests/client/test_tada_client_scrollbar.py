"""tests/client/test_tada_client_scrollbar.py

The scrollbar on the right of tada_client.py's output area: where the bar
is while scrolling, and that a full-width line from the server still fits
beside it.
"""
from __future__ import annotations

import asyncio
import json
import os
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from prompt_toolkit.data_structures import Size
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

import tada_client as tc

ROWS, COLUMNS = 24, 80
OUTPUT_ROWS = ROWS - 2      # the status bar and input line take the other two
PAGE_UP, PAGE_DOWN = '\x1b[5~', '\x1b[6~'


class _Output(DummyOutput):
    def get_size(self):
        return Size(rows=ROWS, columns=COLUMNS)


class TestScrollbar(unittest.IsolatedAsyncioTestCase):
    async def show(self, lines, *keys):
        """Put *lines* in the output area, press *keys*, return the screen."""
        app, output, _ = tc._build_app(tc.ClientState())
        tc._append_output(output, lines)
        with create_pipe_input() as pipe:
            app.input, app.output = pipe, _Output()
            app.renderer.output = app.output
            task = asyncio.ensure_future(app.run_async())
            await asyncio.sleep(0.1)
            for key in keys:
                pipe.send_text(key)
                await asyncio.sleep(0.1)
            screen = app.renderer.last_rendered_screen
            app.exit()
            await task
        return screen

    def bar(self, screen):
        """The rows the moving part of the scrollbar covers."""
        return [y for y in range(OUTPUT_ROWS)
                if 'scrollbar.button' in screen.data_buffer[y][COLUMNS - 1].style]

    async def test_bar_moves_with_the_scrollback(self):
        lines = [f'line {n}' for n in range(200)]
        last = OUTPUT_ROWS - 2      # the row above the down arrow
        bottom = self.bar(await self.show(lines))
        self.assertEqual(bottom[-1], last)
        up = self.bar(await self.show(lines, *[PAGE_UP] * 4))
        self.assertLess(up[0], bottom[0])
        top = self.bar(await self.show(lines, *[PAGE_UP] * 12))
        self.assertEqual(top[0], 1)
        again = self.bar(await self.show(lines, *[PAGE_UP] * 12, *[PAGE_DOWN] * 12))
        self.assertEqual(again, bottom)

    async def test_bar_fills_the_track_when_everything_fits(self):
        bar = self.bar(await self.show(['hello', 'there']))
        self.assertEqual(bar, list(range(1, OUTPUT_ROWS - 1)))

    async def test_widest_server_line_fits_beside_it(self):
        writer = MagicMock(drain=AsyncMock())
        reader = MagicMock(readline=AsyncMock(return_value=b''))
        with patch('shutil.get_terminal_size',
                   return_value=os.terminal_size((COLUMNS, ROWS))):
            await tc._login(reader, writer, MagicMock(), tc.ClientState(),
                            MagicMock(), 'alexa', 'x')
        width = json.loads(writer.write.call_args_list[0].args[0])['columns']
        screen = await self.show(['#' * width, 'next'])
        row = ''.join(screen.data_buffer[1][x].char for x in range(4))
        self.assertEqual(row, 'next')       # no blank or wrapped row between


if __name__ == '__main__':
    unittest.main()
