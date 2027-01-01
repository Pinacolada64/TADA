"""tests/client/test_tada_client_settings.py

The F1 settings window in tada_client.py, driven with real key presses,
and the "Echo typed input in output" setting it controls.
"""
from __future__ import annotations

import asyncio
import io
import unittest

from prompt_toolkit.buffer import Buffer
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

import tada_client as tc

F1, CTRL_O, ESC, TAB = '\x1bOP', '\x0f', '\x1b', '\t'


class TestSettingsWindow(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.state = tc.ClientState()
        self.app, self.output, self.input = tc._build_app(self.state)
        pipe = create_pipe_input()
        self.pipe = pipe.__enter__()
        self.addCleanup(pipe.__exit__, None, None, None)
        self.app.input, self.app.output = self.pipe, DummyOutput()
        self.app.renderer.output = self.app.output
        self.app.ttimeoutlen = 0.01     # don't wait long after a lone Esc
        self.app.timeoutlen = 0.01
        self.task = asyncio.ensure_future(self.app.run_async())
        await asyncio.sleep(0.1)

    async def asyncTearDown(self):
        self.app.exit()
        await self.task

    async def press(self, *keys):
        for key in keys:
            self.pipe.send_text(key)
            await asyncio.sleep(0.1)

    async def test_echo_is_off_until_turned_on_and_saved(self):
        self.assertFalse(self.state.echo_input)
        await self.press(F1)
        self.assertTrue(self.state.settings_open)
        await self.press(' ', TAB, '\r')
        self.assertTrue(self.state.echo_input)
        self.assertFalse(self.state.settings_open)
        # and off again: the box opens showing the current setting
        await self.press(F1, ' ', TAB, '\r')
        self.assertFalse(self.state.echo_input)

    async def test_escape_and_cancel_change_nothing(self):
        await self.press(F1, ' ', ESC)
        self.assertFalse(self.state.settings_open)
        await self.press(CTRL_O, ' ', TAB, TAB, '\r')
        self.assertFalse(self.state.settings_open)
        self.assertFalse(self.state.echo_input)

    async def test_mouse_is_only_taken_while_the_window_is_open(self):
        self.assertFalse(self.app.mouse_support())      # so copying text works
        await self.press(F1)
        self.assertTrue(self.app.mouse_support())
        await self.click('[ ] Echo')
        await self.click('Save')
        self.assertTrue(self.state.echo_input)
        self.assertFalse(self.app.mouse_support())

    async def click(self, text):
        """Left-click the first place *text* appears on the screen."""
        screen = self.app.renderer.last_rendered_screen
        for y in range(screen.height):
            row = ''.join(screen.data_buffer[y][x].char for x in range(80))
            if text in row:
                x = row.index(text) + 1     # mouse reports count from 1
                # SGR mouse report: M = button down, m = button up
                await self.press(f'\x1b[<0;{x};{y + 1}M', f'\x1b[<0;{x};{y + 1}m')
                return
        self.fail(f'{text!r} is not on the screen')

    async def test_half_typed_command_survives_the_window(self):
        sent = self.app._input_future = asyncio.get_running_loop().create_future()
        await self.press('lo', F1, '\r', 'x', ESC)
        self.assertFalse(sent.done())
        await self.press('ok', '\r')
        self.assertEqual(sent.result(), 'look')


class TestShowTyped(unittest.TestCase):
    def test_log_gets_it_once_and_screen_follows_the_setting(self):
        self.addCleanup(setattr, tc, '_transcript_fp', tc._transcript_fp)
        for echo in (False, True):
            tc._transcript_fp = io.StringIO()
            buf, state = Buffer(name='output'), tc.ClientState()
            state.echo_input = echo
            tc._show_typed(buf, state, 'look')
            self.assertEqual(tc._transcript_fp.getvalue(), '> look\n')
            self.assertEqual('> look' in buf.text, echo)


if __name__ == '__main__':
    unittest.main()
