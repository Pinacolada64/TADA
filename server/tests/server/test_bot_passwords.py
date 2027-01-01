"""tests/server/test_bot_passwords.py

Test bots' passwords come from a private file (tools/bot_credentials.py),
and tools/change_bot_passwords.py can replace them.
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

import net_common

TOOLS = Path(__file__).resolve().parents[2] / 'tools'
sys.path.insert(0, str(TOOLS))

import bot_credentials  # noqa: E402
import change_bot_passwords  # noqa: E402


class TestBotPasswords(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.file = self.dir / 'creds.json'

    def test_new_passwords_are_random_and_work_on_a_c64(self):
        a, b = bot_credentials.new_password(), bot_credentials.new_password()
        self.assertNotEqual(a, b)
        self.assertEqual(a, a.lower())      # they're compared in lowercase
        self.assertEqual(net_common.petscii_unsafe_password_chars(a), '')

    def test_setup_makes_one_then_keeps_it(self):
        first = bot_credentials.password_for_setup('botdummy', self.file)
        self.assertEqual(bot_credentials.password_for_setup('botdummy', self.file), first)
        self.assertEqual(bot_credentials.load_password('botdummy', self.file), first)
        self.assertNotEqual(bot_credentials.password_for_setup('botlasso', self.file), first)
        self.assertEqual(self.file.stat().st_mode & 0o077, 0)   # nobody else can read it

    def test_a_missing_password_stops_the_script(self):
        bot_credentials.set_password('default', 'shared', self.file)
        with self.assertRaises(SystemExit):
            bot_credentials.load_password('botdummy', self.file)

    def test_change(self):
        net = self.dir / 'net'
        net.mkdir()
        for name in ('botdummy', 'railbender'):
            (net / f'login-{name}.json').write_text(
                json.dumps({'password': net_common.hash_password('old'), 'id': name}))
        files = change_bot_passwords.login_files(self.dir, [])
        self.assertEqual(list(files), ['botdummy'])             # not a person's character
        change_bot_passwords.change('botdummy', files['botdummy'], self.file)
        saved = json.loads(files['botdummy'].read_text())
        self.assertEqual(saved['id'], 'botdummy')
        self.assertFalse(net_common.verify_password('old', saved['password'])[0])
        new = bot_credentials.load_password('botdummy', self.file)
        self.assertTrue(net_common.verify_password(new, saved['password'])[0])

    def test_no_script_has_a_password_in_it(self):
        typed_in = re.compile(r"""['"]connect \w+ \w|^\w*PASSWORD\s*=\s*['"]""", re.M)
        # these make throwaway accounts on a throwaway server
        allowed = {'bot_bang_markup.py', 'bot_follow_me.py', 'bot_helpstaff.py',
                   'bot_spells.py'}
        for script in TOOLS.glob('*.py'):
            if script.name not in allowed:
                with self.subTest(script=script.name):
                    self.assertIsNone(typed_in.search(script.read_text(encoding='utf-8')))


if __name__ == '__main__':
    unittest.main()
