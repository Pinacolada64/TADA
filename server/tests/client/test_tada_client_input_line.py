"""tests/client/test_tada_client_input_line.py

Regression tests for a bug Ryan reported live (12/31/26): tada_client.py's
input line sometimes cut off some of the text. It was a one-row window that
slid sideways to fit long input, and didn't slide back when text was
deleted, so the start stayed hidden. A prompt as wide as the screen hid all
of the typing. Now the input line wraps and grows instead.

What Ryan had seen was this: a message arriving from the server replaced the
prompt, so '[5:04 PM] main> look' became 'mainlook'.
"""
from __future__ import annotations

import asyncio
import types
import unittest
from unittest.mock import MagicMock

from prompt_toolkit.data_structures import Size
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

import net_common as nc
import tada_client as tc
from network_context import GameContext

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
        await self.redrawn(0)

    async def asyncTearDown(self):
        self.app.exit()
        await self.task

    async def press(self, *keys):
        for key in keys:
            before = self.app.render_counter
            self.pipe.send_text(key)
            await self.redrawn(before)

    async def redrawn(self, before: int):
        """Wait until the screen has been drawn since render number *before*.
        0.1 seconds is usually plenty, but not always on a busy machine: a
        GitHub run once looked at the screen before the typing was on it."""
        await asyncio.sleep(0.1)
        for _ in range(1000):
            if self.app.render_counter > before:
                return
            await asyncio.sleep(0.01)
        self.fail('the screen was never redrawn')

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

    async def test_a_message_arriving_leaves_the_prompt_alone(self):
        # The server's own code makes the messages here, so this also notices
        # if the server changes how it sends prompts.
        to_client, from_client = asyncio.Queue(), asyncio.Queue()

        class Server:
            clients = {}

            async def send_message(self, writer, message):
                await to_client.put(nc.to_jsonb(message) + b'\n')

        ctx = GameContext.for_guest(types.SimpleNamespace(readline=from_client.get),
                                    MagicMock(), Server(), MagicMock())
        ctx.set_prompt('main')
        tasks = [
            asyncio.ensure_future(tc._receive_loop(
                types.SimpleNamespace(readline=to_client.get),
                self.output, self.state, self.app)),
            asyncio.ensure_future(ctx.prompt('Name your horse')),
        ]
        await asyncio.sleep(0.1)
        await self.press('Silv')
        before = self.rows()
        self.assertIn('Name your horse> Silv', before[0])
        await ctx.send('Alexa says, "Hello there!"')
        await asyncio.sleep(0.1)
        self.assertIn('Hello there!', self.output.text)
        self.assertEqual(self.rows(), before)

        # A real new prompt still replaces the old one.
        tasks.append(asyncio.ensure_future(ctx.prompt('Are you sure')))
        await asyncio.sleep(0.1)
        self.assertIn('Are you sure> Silv', self.rows()[0])
        for task in tasks:
            task.cancel()


if __name__ == '__main__':
    unittest.main()
