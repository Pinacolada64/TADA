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


if __name__ == '__main__':
    unittest.main()
