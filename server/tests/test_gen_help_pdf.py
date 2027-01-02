"""tests/test_gen_help_pdf.py — which manual each help entry lands in
(tools/gen_help_pdf.py's player and staff PDFs)."""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'tools'))

import gen_help_pdf


def _by_name(entries):
    return {e['name']: '\n'.join(e['lines']) for e in entries}


class TestManualSplit(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.player = gen_help_pdf.collect_player_entries()
        cls.staff = gen_help_pdf.collect_staff_entries()
        cls.player_text = _by_name(cls.player)
        cls.staff_text = _by_name(cls.staff)

    def test_staff_commands_are_only_in_the_staff_manual(self):
        for name in ('#', 'ban', 'config', 'dbg', 'editmonsters', 'editplayer',
                     'list', 'logs', 'reload', 'shutdown'):
            self.assertIn(name, self.staff_text)
            self.assertNotIn(name, self.player_text)

    def test_player_commands_are_only_in_the_player_manual(self):
        for name in ('say', 'attack', 'get', 'rest', 'prefs'):
            self.assertIn(name, self.player_text)
            self.assertNotIn(name, self.staff_text)

    def test_every_command_is_in_a_manual(self):
        for name, _aliases, _help in gen_help_pdf._commands():
            self.assertTrue(name in self.player_text or name in self.staff_text, name)

    def test_player_manual_has_no_staff_syntax(self):
        text = '\n'.join(self.player_text.values())
        for staff_only in ('news #post', 'news #edit', 'news #delete', 'board #delete',
                           'board #edit', 'password <username>', 'map #overview',
                           'helpstaff #queue', 'teleport', 'editplayer'):
            self.assertNotIn(staff_only, text)
        self.assertIsNone(re.search(r'^(Admin|Staff|Helpstaff)[^\n]*:$', text, re.M))

    def test_shared_commands_show_only_their_staff_part_in_the_staff_manual(self):
        news = self.staff_text['news']
        self.assertIn('news #post', news)
        self.assertNotIn('news <id>', news)
        self.assertIn('password <username>', self.staff_text['password'])
        self.assertIn('map #overview', self.staff_text['map'])
        self.assertIn('board #delete <id>', self.staff_text['board'])

    def test_editor_guides(self):
        guide = {e['name']: e['lines'] for e in gen_help_pdf.collect_scenery_entries()}
        dialogue = gen_help_pdf.collect_dialogue_entries()
        text = '\n'.join(line for lines in [*guide.values(), *(e['lines'] for e in dialogue)]
                         for line in lines)
        self.assertIn('Try it: a new line for the bard', text)
        self.assertIn('Try it: a branch that breaks', text)
        self.assertIn('- Opens: shut, open, locked', guide['Names for states'])
        self.assertNotIn('{key}', text)
        # every |word| of markup turns into bold, or it would show in the PDF
        self.assertNotIn('|', ''.join(map(gen_help_pdf._rich, text.splitlines())))

    def test_line_editor_commands_are_split(self):
        player, staff, _intro = gen_help_pdf.collect_editor_entries()
        self.assertIn('.s', _by_name(player))
        self.assertEqual({e['name'] for e in staff}, {'.$', '.p', '.&', '.g'})
        self.assertFalse({e['name'] for e in player} & {e['name'] for e in staff})


if __name__ == '__main__':
    unittest.main()
