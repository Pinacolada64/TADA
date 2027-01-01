"""tests/client/test_tada_client_config.py

tada_client.py's config file (~/.tada_client.json): the echo setting and the
character names it remembers. Every test uses a temporary file, never the
real one.
"""
from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from prompt_toolkit.buffer import Buffer

import tada_client as tc


class ConfigCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / '.tada_client.json'

    def saved(self):
        return json.loads(self.path.read_text())


class TestFile(ConfigCase):
    def test_first_run_has_normal_values_and_writes_nothing(self):
        self.assertEqual(tc._load_config(self.path), {'echo_input': False, 'characters': []})
        self.assertFalse(self.path.exists())

    def test_echo_is_remembered_by_the_next_client(self):
        tc._remember_echo(self.path, True)
        self.assertTrue(tc.ClientState(config_path=self.path).echo_input)

    def test_newest_name_first_no_repeats_and_at_most_nine(self):
        for name in ['alexa', 'bob', 'Alexa']:
            tc._remember_character(self.path, name)
        self.assertEqual(self.saved()['characters'], ['Alexa', 'bob'])
        for n in range(12):
            tc._remember_character(self.path, f'hero{n}')
        self.assertEqual(len(self.saved()['characters']), 9)
        self.assertEqual(self.saved()['characters'][0], 'hero11')

    def test_saving_one_thing_keeps_the_rest(self):
        self.path.write_text('{"my_note": "hi", "characters": ["bob"]}')
        tc._remember_echo(self.path, True)
        self.assertEqual(self.saved(),
                         {'my_note': 'hi', 'characters': ['bob'], 'echo_input': True})

    def test_damaged_file_is_set_aside(self):
        self.path.write_text('{"characters": ["bob"')
        with self.assertLogs(tc.log, 'WARNING'):
            self.assertEqual(tc._load_config(self.path)['characters'], [])
        self.assertIn('bob', self.path.with_suffix('.bad').read_text())

    def test_wrong_kinds_of_value_are_ignored(self):
        self.path.write_text('{"echo_input": "yes", "characters": ["bob", 7, ""]}')
        self.assertEqual(tc._load_config(self.path), {'echo_input': False, 'characters': ['bob']})

    def test_unwritable_folder_is_reported_not_raised(self):
        with self.assertLogs(tc.log, 'WARNING'):
            self.assertFalse(tc._remember_echo(self.path.parent / 'missing' / 'x.json', True))


class TestAskUsername(unittest.TestCase):
    def ask(self, names, answer):
        with patch('builtins.input', return_value=answer), patch('builtins.print'):
            return tc._ask_username(names)

    def test_number_name_or_guest(self):
        names = ['alexa', 'bob']
        self.assertEqual(self.ask(names, '2'), 'bob')
        self.assertEqual(self.ask(names, 'carol'), 'carol')
        self.assertEqual(self.ask(names, '3'), '3')     # not on the list, so a name
        self.assertEqual(self.ask(names, '0'), '0')
        self.assertEqual(self.ask(names, ''), 'guest')
        self.assertEqual(self.ask([], '1'), '1')


class TestRememberingLogins(ConfigCase):
    def welcome(self, state, *lines):
        """Feed server lines through the real receive loop, then hang up."""
        frames = [json.dumps({'lines': [line]}).encode() + b'\n' for line in lines] + [b'']

        class Reader:
            async def readline(self):
                return frames.pop(0)

        asyncio.run(tc._receive_loop(Reader(), Buffer(name='output'), state, MagicMock()))

    def test_only_a_login_that_worked_is_remembered(self):
        state = tc.ClientState(config_path=self.path)
        state.login_name = 'alexa'
        self.welcome(state, 'Wrong password.')
        self.assertFalse(self.path.exists())
        tc._note_login_name(state, 'connect bob s3cret')
        self.welcome(state, 'Welcome, Bob!')
        self.assertEqual(self.saved()['characters'], ['bob'])
        self.assertNotIn('s3cret', self.path.read_text())

    def test_guests_and_new_characters_are_not(self):
        for typed in ('connect guest', 'new'):
            state = tc.ClientState(config_path=self.path)
            state.login_name = 'typo'
            tc._note_login_name(state, typed)
            self.welcome(state, 'Welcome, Guest 1!')
            self.assertFalse(self.path.exists())

    def test_commands_in_the_game_are_not_logins(self):
        state = tc.ClientState(config_path=self.path)
        state.character_name = 'Bob'
        tc._note_login_name(state, 'login alexa')
        self.assertIsNone(state.login_name)


if __name__ == '__main__':
    unittest.main()
