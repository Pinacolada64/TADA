"""tests/client/test_tada_client_transcript_log.py

Covers tada_client.py's --log transcript writing: _append_output()
mirrors every line it appends to the output buffer into _transcript_fp
when one is set, and _log_typed() adds what the player typed. Found live 2026-08-27 that --log alone (without
--debug) produced an effectively empty file, because it only ever
controlled Python's own logging.basicConfig() filename -- this module
has no log.debug()/info() calls at all, so there was nothing for that
mechanism to capture. _append_output() is the one choke point every
line shown on screen passes through (server output and disconnect
notices), so mirroring
it there captures the actual gameplay session instead.
"""
from __future__ import annotations

import io
import unittest
from unittest.mock import MagicMock, patch

from prompt_toolkit.buffer import Buffer

import tada_client as tc


class TestTranscriptLogging(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, tc, '_transcript_fp', tc._transcript_fp)
        tc._transcript_fp = None

    def test_no_transcript_fp_does_not_raise(self):
        buf = Buffer(name='output')
        tc._append_output(buf, ['hello'])  # must not raise with no fp set

    def test_lines_written_to_transcript_fp(self):
        fp = io.StringIO()
        tc._transcript_fp = fp
        buf = Buffer(name='output')
        tc._append_output(buf, ['Date: Saturday, Jul 25, 2026 10:31 AM', 'Title: Test post'])
        self.assertEqual(fp.getvalue(),
                          'Date: Saturday, Jul 25, 2026 10:31 AM\nTitle: Test post\n')

    def test_typed_input_echo_is_captured(self):
        # It isn't echoed on screen, but a transcript needs it too, not
        # just server output.
        fp = io.StringIO()
        tc._transcript_fp = fp
        tc._log_typed('look')
        self.assertEqual(fp.getvalue(), '> look\n')

    def test_empty_lines_list_writes_nothing(self):
        fp = io.StringIO()
        tc._transcript_fp = fp
        buf = Buffer(name='output')
        tc._append_output(buf, [])
        self.assertEqual(fp.getvalue(), '')

    def test_multiple_appends_accumulate_in_order(self):
        fp = io.StringIO()
        tc._transcript_fp = fp
        buf = Buffer(name='output')
        tc._append_output(buf, ['first'])
        tc._append_output(buf, ['second'])
        self.assertEqual(fp.getvalue(), 'first\nsecond\n')


class TestTypedInputIsNotEchoed(unittest.IsolatedAsyncioTestCase):
    async def test_sent_and_logged_but_not_on_screen(self):
        self.addCleanup(setattr, tc, '_transcript_fp', tc._transcript_fp)
        tc._transcript_fp = io.StringIO()
        buf, state = Buffer(name='output'), tc.ClientState()
        state.connected = True
        typed = iter(['look', '^^', None])
        sent = []

        async def get_input(app):
            return next(typed)

        async def send(writer, message):
            sent.append(message['text'])

        with patch.object(tc, '_get_input', get_input), patch.object(tc, '_send_message', send):
            await tc._input_loop(MagicMock(), buf, state, MagicMock(is_running=False))
        self.assertEqual(sent, ['look', 'look'])
        self.assertEqual(buf.text.strip(), '[repeating: look]')
        self.assertIn('> look\n> ^^\n', tc._transcript_fp.getvalue())


class TestPasswordsStayOutOfTheTranscript(unittest.IsolatedAsyncioTestCase):
    """Players are asked to share their --log files, so no password may end
    up in one, or on screen with the F1 echo setting on."""

    async def play(self, typed, echo=False):
        """Type each (prompt, text). Returns what was sent, the screen and the log."""
        self.addCleanup(setattr, tc, '_transcript_fp', tc._transcript_fp)
        tc._transcript_fp = io.StringIO()
        buf, state = Buffer(name='output'), tc.ClientState()
        state.connected, state.echo_input = True, echo
        steps, sent = iter(typed), []

        async def get_input(app):
            state.prompt_text, text = next(steps, ('', None))
            return text

        async def send(writer, message):
            sent.append(message['text'])

        with patch.object(tc, '_get_input', get_input), patch.object(tc, '_send_message', send):
            await tc._input_loop(MagicMock(), buf, state, MagicMock(is_running=False))
        return sent, buf.text, tc._transcript_fp.getvalue()

    async def test_every_password_prompt(self):
        for prompt in ('Choose a password', 'Confirm password', 'Current password',
                       'New password', 'Confirm new password', '[12:55] Password> '):
            for echo in (False, True):
                with self.subTest(prompt=prompt, echo=echo):
                    sent, screen, saved = await self.play([(prompt, 'sekrit'), ('main> ', 'look')], echo)
                    self.assertEqual(sent, ['sekrit', 'look'])
                    self.assertNotIn('sekrit', screen + saved)
                    self.assertIn('> (password hidden)\n> look', saved)

    async def test_password_after_a_command(self):
        for command in ('connect alexa', 'CON alexa', 'login alexa', 'new alexa', 'create alexa'):
            with self.subTest(command=command):
                sent, screen, saved = await self.play(
                    [('login> ', f'{command} sekrit'), ('login> ', '^^')], echo=True)
                self.assertEqual(sent, [f'{command} sekrit'] * 2)
                self.assertNotIn('sekrit', screen + saved)
                self.assertIn(f'> {command} (password hidden)', saved)

    async def test_recall_skips_passwords(self):
        sent, screen, saved = await self.play(
            [('main> ', 'look'), ('New password> ', 'sekrit'), ('main> ', '^^')])
        self.assertEqual(sent, ['look', 'sekrit', 'look'])
        self.assertNotIn('sekrit', screen + saved)

    async def test_password_that_looks_like_a_recall(self):
        sent, _, _ = await self.play([('main> ', 'look'), ('New password> ', '^0')])
        self.assertEqual(sent, ['look', '^0'])

    async def test_ordinary_text_is_left_alone(self):
        _, _, saved = await self.play([('login> ', 'connect guest'), ('main> ', 'say my new sword is here')])
        self.assertEqual(saved, '> connect guest\n> say my new sword is here\n')

    def test_random_password_is_shown_but_not_saved(self):
        self.addCleanup(setattr, tc, '_transcript_fp', tc._transcript_fp)
        tc._transcript_fp = io.StringIO()
        buf = Buffer(name='output')
        tc._append_output(buf, ['Your random password is: bofatu', 'Is this OK?'])
        self.assertIn('bofatu', buf.text)
        self.assertEqual(tc._transcript_fp.getvalue(),
                         'Your random password is: (password hidden)\nIs this OK?\n')


if __name__ == '__main__':
    unittest.main()
