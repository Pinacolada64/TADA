"""tests/scenery/test_editor.py — the `editscenery` command.

Each test types its way through the menus, on copies of the real files.
A menu line is picked by its text (see line()), so adding one elsewhere
doesn't break these.
"""
from __future__ import annotations

import json
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import net_common
import scenery
from base_classes import Map
from commands.editscenery import EditSceneryCommand
from menu_system import format_menu_lines
from scenery import data, state
from scenery.editor import SceneryEdit, _sentences
from scenery.editor_help import GUIDES, HELP, MENU_LINES, state_names
from scenery.file_text import file_text
from tests.admin.editor_ctx import EditorCtx

_SERVER = Path(__file__).resolve().parents[2]
_ITEMS = [{'number': 174, 'name': 'iron key'}, {'number': 90, 'name': 'copper key'},
          {'number': 5, 'name': 'rock'}]


class _Ctx(EditorCtx):
    """Answers that start with "@" pick the menu line with that text."""

    async def prompt(self, prompt_text='', preamble_lines=None):
        if self.answers and self.answers[0].startswith('@'):
            wanted = self.answers.pop(0)[1:]
            start = max(i for i, line in enumerate(self.sent) if line.startswith('|cyan|'))
            start = max(i for i, line in enumerate(self.sent[:start]) if line.startswith('|cyan|'))
            for line in self.sent[start:]:
                if f'|light_red|{wanted}|reset|' in line:
                    return line.split('.')[0].split('|')[-1].strip()
            raise AssertionError(f'no "{wanted}" in the menu:\n' + '\n'.join(self.sent[start:]))
        return await super().prompt(prompt_text, preamble_lines)


class EditorCase(unittest.IsolatedAsyncioTestCase):

    @classmethod
    def setUpClass(cls):
        cls.map = Map()
        for level in (1, 2, 8):
            cls.map.read_map(str(_SERVER / f'level_{level}.json'), level=level)

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for path in (_SERVER / 'scenery').glob('level_*.json'):
            shutil.copy(path, self.dir)
        for target, name, value in ((net_common, 'run_server_dir', tmp.name),
                                    (data, '_SCENERY_DIR', self.dir)):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.server = SimpleNamespace(game_map=self.map, items=_ITEMS,
                                      scenery=data.load_scenery(self.map))

    async def play(self, *answers, **kwargs) -> _Ctx:
        ctx = _Ctx(self.server, answers, **kwargs)
        await EditSceneryCommand().execute(ctx)
        self.assertEqual(ctx.answers, [], 'answers left over')
        self.assertNotIn('Something went wrong', ctx.text)
        return ctx

    def file(self, level: int) -> dict:
        return json.loads((self.dir / f'level_{level}.json').read_text())

    def shown(self, level: int, room_no: int) -> str:
        return scenery.describe(self.server, level, room_no,
                                self.map.get_room(level, room_no).desc)


class TestMenus(EditorCase):

    async def test_only_admins(self):
        self.assertIn("don't have permission", (await self.play(admin=False)).text)

    async def test_a_new_object_is_in_the_game_after_saving(self):
        """A chest on level 2, which has no scenery file yet."""
        await self.play(
            'r', 'a', 'Chest', 'shut', 'A chest stands here.', 'It is shut.',
            '@Add a state', 'open', '@Room line', 'An open chest stands here.',
            '@Changes alone', '1.5', '@shut', '',
            '@State: shut (start)',
            '@Add something players can do', 'get key', 'iron', '@open',
            '@Player sees', 'You find a key!', '', '',
            '', '', 's', '', level=2, room=1)
        self.assertEqual(self.file(2), {'1': [{'name': 'chest', 'states': {
            'shut': {'room': 'A chest stands here.', 'look': 'It is shut.',
                     'do': {'get key': {'gives': 174, 'say': 'You find a key!',
                                        'become': 'open'}}},
            'open': {'room': 'An open chest stands here.',
                     'mend': {'hours': 1.5, 'become': 'shut'}}}}]})
        self.assertIn('A chest stands here.', self.shown(2, 1))

    async def test_change_every_part_of_a_rule(self):
        before = (self.dir / 'level_8.json').read_text()
        await self.play(
            'r', '@planks', '@State: cracked', '@Going up',
            '@Chance', '50', '@Damage', '2', '8', '@Stops player', '@Can fly past',
            '@Skipped while', '@(never)', '@Changes to', '@(stays the same)',
            '@Others see', '/snaps/breaks/', '', '', '', '', 's', '')
        rule = self.file(8)['5'][0]['states']['cracked']['on']['up']
        self.assertEqual(rule, {
            'chance': 50, 'say': 'The plank snaps, and you tumble to the ground!',
            'others': 'A plank breaks, and {name} tumbles to the ground!', 'damage': [2, 8]})
        # nothing else in the file has moved
        after = (self.dir / 'level_8.json').read_text().splitlines()
        self.assertEqual(len([line for line in after if line not in before.splitlines()]), 3)

    async def test_bad_answers_change_nothing(self):
        ctx = await self.play(
            'r', '@planks', '@State: cracked', '@Going up',
            '@Chance', '0', '@Chance', 'lots', '@Damage', '5', '2',
            '@Others see', 'Look, {nobody}!', '', '@Changes alone', 'nan',
            '@Add something players can do', 'eat planks', '', '', '', '')
        self.assertIn('only thing in braces', ctx.text)
        self.assertNotIn('unsaved', ctx.text)

    async def test_mistakes_are_shown_before_saving(self):
        before = (self.dir / 'level_8.json').read_text()
        ctx = await self.play(
            'r', '@planks', '@State: broken', '@Remove this state', 'y', '', '',
            's', 'n', '', 'n')
        self.assertIn('there is no state "broken"', ctx.text)
        self.assertEqual((self.dir / 'level_8.json').read_text(), before)

    async def test_the_sentence_to_take_over(self):
        sentences = _sentences(self.map.get_room(8, 5).desc)
        planks = self.file(8)['5'][0]['replaces']
        await self.play('r', '@planks', '@Takes over', str(sentences.index(planks) + 1),
                        '', '', '')
        for text in (room.desc for rooms in self.map.levels.values() for room in rooms.values()):
            for sentence in _sentences(text):
                self.assertIn(sentence, text)

    async def test_put_it_in_a_state_now(self):
        await self.play('r', '@planks', '@State: broken', '@Put it like this in the game now',
                        '', '', '', '')
        self.assertIn('Splintered stubs', self.shown(8, 5))
        self.assertIn('snapped off', self.shown(8, 252))

    async def test_preview_shows_unsaved_changes(self):
        ctx = await self.play('r', '@rope', '@State: none (start)', '@Room line', 'A hook juts out.',
                              '', '', '@Show the room with these changes', '', '', 'n')
        self.assertIn('A hook juts out.', ctx.text)
        self.assertNotIn('A hook juts out.', self.shown(8, 5))

    async def test_all_scenery_and_remove(self):
        await self.play('a', '@1/38 skeleton', '@Remove this object', 'y', 's', '')
        self.assertEqual([o['name'] for o in self.file(1)['38']], ['rope', 'trap door'])

    async def test_a_broken_file_is_left_alone(self):
        (self.dir / 'level_8.json').write_text('{"5": [{"name": "planks"}]}')
        self.assertIn('fixing by hand', (await self.play()).text)

    async def test_menus_fit_a_c64(self):
        from menu_system import _vis_len
        ctx = await self.play('r', '@planks', '@State: cracked', '@Going up', '', '', '', '', '',
                              columns=40)
        menu_lines = [line for line in ctx.sent if line.startswith('|light_green|')]
        self.assertEqual([line for line in menu_lines if _vis_len(line) > 40], [])


class TestRenaming(EditorCase):

    async def test_rename_a_state_everywhere(self):
        state.set_state(self.server.scenery[(8, 5)][0], 'broken')
        await self.play('r', '@planks', '@State: broken', '@Rename this state', 'snapped',
                        '', '', '', 's', '')
        level = self.file(8)
        self.assertEqual(list(level['5'][0]['states']), ['sound', 'cracked', 'snapped'])
        self.assertEqual(level['5'][0]['states']['cracked']['on']['up']['become'], 'snapped')
        self.assertEqual(list(level['252'][0]['states']), ['sound', 'cracked', 'snapped'])
        # it was "broken", which is gone, so it's back to how it starts
        self.assertEqual(state.current_state(self.server.scenery[(8, 5)][0]), 'sound')

    def test_rename_a_state_that_others_wait_for(self):
        edit = SceneryEdit(self.map)
        edit.rename_state(8, edit.objects(8, 252)[1], 'tied', 'hung')
        edit.rename_object(8, 5, edit.objects(8, 5)[1], 'cord')
        up = edit.objects(8, 5)[0]['states']['sound']['on']['up']
        self.assertEqual(up['unless'], {'cord': 'hung'})
        self.assertEqual(edit.objects(8, 252)[1]['same_as'], '5/cord')
        self.assertEqual(edit.problems(8), [])


class TestHelp(EditorCase):

    async def test_the_guides_example_works_as_written(self):
        """The steps under '?' in the first menu, typed in the order given."""
        guide = '\n'.join(GUIDES['main'])
        typed = ['r', 'a', 'branch', 'whole', 'A branch hangs over the path.',
                 'It creaks in the wind.', 'a', 'broken', '1', 'A broken branch lies here.', '',
                 '@State: whole (start)', 'g', '1', '@Player sees', 'The branch snaps!',
                 '@Changes to', '@broken', '', '', '', '', 's', '']
        for words in typed:
            if words and not words.startswith('@'):
                self.assertIn(f'|command|{words}|reset|', guide)
        await self.play(*typed, level=2, room=2)
        self.assertEqual(self.file(2), {'2': [{'name': 'branch', 'states': {
            'whole': {'room': 'A branch hangs over the path.', 'look': 'It creaks in the wind.',
                      'on': {'east': {'say': 'The branch snaps!', 'become': 'broken'}}},
            'broken': {'room': 'A broken branch lies here.'}}}]})

    async def test_a_state_name_from_the_list(self):
        names = state_names(['sound', 'cracked', 'broken'])[1]
        self.assertNotIn('cracked', names)      # it has that one already
        ctx = await self.play('r', '@planks', 'a', str(names.index('burned out') + 1),
                              '', '', '', 's', '')
        self.assertIn('States it has now: sound, cracked, broken.', ctx.text)
        self.assertEqual(list(self.file(8)['5'][0]['states'])[-1], 'burned out')

    async def test_a_number_that_is_not_in_the_list(self):
        ctx = await self.play('r', '@planks', 'a', '99', '', '', '')
        self.assertIn('The numbers go from 1 to', ctx.text)

    async def test_every_line_of_every_menu_has_help(self):
        seen = []
        manual = {(label, HELP[key]) for _, lines in MENU_LINES for label, key in lines.items()}
        in_menus = set()

        def look_at(ctx, menu):
            seen.append(menu.rendered_title)
            for item in menu.selectable:
                self.assertTrue(item.help_text, f'{menu.rendered_title}: {item.text}')
                in_menus.add((item.text, item.help_text))
            self.assertIn(['?'], [item.shortcuts for item in menu.selectable])
            return format_menu_lines(ctx, menu)

        with patch('menu_system.format_menu_lines', look_at):
            # "?" on each menu, on the way to a rule and an action
            await self.play('?', '', 'r', '?', '', '2', '?', '', '5', '?', '', '4', '?', '',
                            '', '', '', '1', '6', '4', '?', '', '', '', '', '')
        self.assertEqual(len(set(seen)), 8, seen)
        # the staff manual uses the same names, apart from the
        # lines that only something to get or to pull has
        self.assertEqual({label for label, _ in manual - in_menus},
                         {'Gives item', 'Seen elsewhere'})

    async def test_an_object_in_plain_words(self):
        ctx = await self.play('r', '@planks', 'e', '', '', '', '')
        for words in ('It starts out "sound".',
                      'If a player goes up, then they lose 1 to 6 hit points, they can\'t go that '
                      'way and it turns "broken" (33 times in 100), but not while the rope is '
                      '"tied".',
                      'After 24 hours it turns "sound" by itself.'):
            self.assertIn(words, ctx.text)
        ctx = await self.play('a', '@1/38 trap door', 'e', '', '', '')
        self.assertIn('Nothing changes it, so it stays like this.', ctx.text)
        ctx = await self.play('a', '@1/38 skeleton', 'e', '', '', '')
        self.assertIn('then they get #174 iron key and it turns "empty".', ctx.text)
        ctx = await self.play('a', '@1/58 panel', 'e', '', '', '')
        self.assertIn('If a player types "pull lever", then it turns "on" and the other rooms '
                      'with this object see something too.', ctx.text)

    async def test_something_to_pull_has_a_line_for_the_other_rooms(self):
        ctx = await self.play('a', '@1/58 panel', '6', '4', '', '', '', '')
        self.assertIn('Seen elsewhere', ctx.text)


class TestFileText(unittest.TestCase):

    def test_saving_unchanged_files_gives_the_same_text(self):
        """Otherwise one small edit would show up in git as a big one."""
        for path in (_SERVER / 'scenery').glob('level_*.json'):
            text = path.read_text(encoding='utf-8')
            self.assertEqual(file_text(json.loads(text)), text, path.name)

    def test_names_that_are_also_words_keep_their_place(self):
        rooms = {'1': [{'name': 'x', 'states': {'mend': {}, 'look': {'do': {}}}}]}
        self.assertEqual(list(json.loads(file_text(rooms))['1'][0]['states']), ['mend', 'look'])


if __name__ == '__main__':
    unittest.main()
