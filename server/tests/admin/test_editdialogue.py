"""tests/admin/test_editdialogue.py — the `editdialogue` command."""
from __future__ import annotations

import json
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from commands.editdialogue import EditDialogueCommand
from data_editing import edit_text
from dialogue_help import GUIDES, HELP
from encounters import little_girl
from menu_system import format_menu_lines
from shoppe import inn_regulars
from tests.admin.editor_ctx import EditorCtx


class TestEditDialogue(unittest.IsolatedAsyncioTestCase):

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for module, name in ((inn_regulars, 'CHATTER_FILE'), (little_girl, '_HINTS_FILE')):
            path = Path(tmp.name) / getattr(module, name).name
            shutil.copy(getattr(module, name), path)
            patcher = patch.object(module, name, path)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.inn, self.girl = inn_regulars.CHATTER_FILE, little_girl._HINTS_FILE

    async def play(self, *answers, **kwargs) -> EditorCtx:
        ctx = EditorCtx(SimpleNamespace(), answers, **kwargs)
        await EditDialogueCommand().execute(ctx)
        self.assertEqual(ctx.answers, [], 'answers left over')
        return ctx

    async def test_only_admins(self):
        ctx = await self.play(admin=False)
        self.assertIn("don't have permission", ctx.text)

    async def test_a_new_line_for_the_bard_reaches_the_inn(self):
        before = self.inn.read_text()
        await self.play('1', 'a', 'The bard bows.', '', 's', '')
        self.assertIn('The bard bows.', inn_regulars.load_chatter())
        # one line added, and a comma after the one before it
        new = [line for line in self.inn.read_text().splitlines()
               if line not in before.splitlines()]
        self.assertEqual(len(new), 2)

    async def test_the_guides_example_works_as_written(self):
        guide = '\n'.join(GUIDES['main'])
        typed = ['1', 'a', 'The bard plays a tune about a brave frog.', '', 's', '']
        for words in filter(None, typed):
            self.assertIn(f'|command|{words}|reset|', guide)
        await self.play(*typed)
        self.assertIn(typed[2], inn_regulars.load_chatter())

    async def test_every_menu_line_has_help(self):
        def look_at(ctx, menu):
            for item in menu.selectable:
                self.assertTrue(item.help_text, f'{menu.rendered_title}: {item.text}')
            return format_menu_lines(ctx, menu)

        with patch('menu_system.format_menu_lines', look_at):
            # "h" on its own opens the same page as "?"
            ctx = await self.play('h', '', '1', 'h', '', 'h1', '', '')
        self.assertIn('Try it: a new line for the bard', ctx.text)
        self.assertIn('Writing a good line', ctx.text)
        self.assertIn(HELP['line'], ctx.text)

    async def test_fix_part_of_a_line(self):
        await self.play('2', '5', '/OWN/own/', '', 's', '')
        self.assertIn('"In my day, we dug our own dungeons," says the grumpy dwarf.',
                      inn_regulars.load_chatter())

    async def test_remove_a_hint(self):
        first, *rest = little_girl.load_hints()
        await self.play('4', '1', '-', 'y', '', 's', '')
        self.assertEqual(little_girl.load_hints(), rest)

    async def test_quitting_offers_to_save(self):
        before = self.inn.read_text()
        ctx = await self.play('1', 'a', 'Hm.', '', '', 'n')
        self.assertIn('thrown away', ctx.text)
        self.assertEqual(self.inn.read_text(), before)
        await self.play('1', 'a', 'Hm.', '', '', 'y')
        self.assertIn('Hm.', inn_regulars.load_chatter())

    async def test_a_lost_connection_saves_nothing(self):
        before = self.inn.read_text()
        await self.play('1', 'a', 'Hm.')
        self.assertEqual(self.inn.read_text(), before)

    async def test_somebody_elses_changes_are_not_overwritten_unasked(self):
        ctx = EditorCtx(SimpleNamespace(), ['1', 'a', 'Mine.', '', 's', 'n', '', 'n'])
        prompt = ctx.prompt

        async def prompt_and_meddle(*args, **kwargs):
            if ctx.answers[:1] == ['Mine.']:
                data = json.loads(self.inn.read_text())
                data['bard'].append('Theirs.')
                self.inn.write_text(json.dumps(data))
            return await prompt(*args, **kwargs)

        ctx.prompt = prompt_and_meddle
        await EditDialogueCommand().execute(ctx)
        self.assertIn('changed by somebody else', ctx.text)
        self.assertIn('Theirs.', inn_regulars.load_chatter())
        self.assertNotIn('Mine.', inn_regulars.load_chatter())


class TestEditText(unittest.IsolatedAsyncioTestCase):

    async def edit(self, now, *answers):
        return await edit_text(EditorCtx(None, answers), 'Line', now)

    async def test_answers(self):
        self.assertEqual(await self.edit('a cat', ''), 'a cat')
        self.assertEqual(await self.edit('a cat', 'a dog'), 'a dog')
        self.assertEqual(await self.edit('a cat', '/cat/dog/'), 'a dog')
        self.assertEqual(await self.edit('a big cat', '/big //'), 'a cat')
        self.assertEqual(await self.edit('a cat', '/cow/dog/', '/cat/dog'), 'a dog')
        self.assertEqual(await self.edit('a cat', '-'), '')

    async def test_percent_signs_are_shown_as_written(self):
        ctx = EditorCtx(None, [''])
        await edit_text(ctx, 'Line', '%n waves')
        self.assertIn('%%n waves', ctx.text)    # send() turns %% into %


if __name__ == '__main__':
    unittest.main()
