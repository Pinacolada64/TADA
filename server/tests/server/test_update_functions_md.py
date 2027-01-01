"""tests/server/test_update_functions_md.py -- the tool that keeps
FUNCTIONS.md in step with the code."""
from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

_TOOL = Path(__file__).resolve().parents[2] / 'tools' / 'update_functions_md.py'
_spec = importlib.util.spec_from_file_location('update_functions_md', _TOOL)
tool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tool)

_CODE = '''
class Cave:
    """A cave."""
    def enter(self, who, light=None):
        """Go in."""

async def explore(ctx):
    """Look around. Then come back."""

def _hidden():
    """Not for the list."""
'''

_DOC = '''# Functions

### `cave.py`

My own words.

| Name | What it does |
|---|---|
| `Cave.enter(who)` | My note, with a \\| in it. |
| `gone()` | Old. |

## Other files

| File | What it does |
|---|---|
| `listed.py` | Needs no table. |
'''


class TestUpdate(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name, code in (('cave.py', _CODE), ('listed.py', 'def f(): pass\n'),
                           ('fresh.py', '"""fresh.py -- brand new."""\ndef g(): pass\n')):
            Path(folder.name, name).write_text(code)
        patcher = patch.object(tool, '_SERVER_DIR', Path(folder.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        for cached in (tool._tree, tool.symbols):
            cached.cache_clear()
            self.addCleanup(cached.cache_clear)
        self.changes: list[str] = []
        self.text = tool.update(_DOC, self.changes)

    def test_what_people_wrote_stays_and_arguments_are_corrected(self):
        self.assertIn('My own words.', self.text)
        self.assertIn('| `Cave.enter(who, light=None)` | My note, with a \\| in it. |', self.text)

    def test_new_functions_come_from_docstrings(self):
        self.assertIn('| `await explore(ctx)` | Look around. Then come back. |', self.text)
        self.assertNotIn('_hidden', self.text)

    def test_removed_functions_go(self):
        self.assertNotIn('gone()', self.text)
        self.assertIn('cave.py: gone is gone', self.changes)

    def test_a_new_module_gets_a_section(self):
        self.assertIn('## New modules\n\n### `fresh.py`\n\nBrand new.', self.text)

    def test_a_module_in_another_table_needs_no_section(self):
        self.assertNotIn('### `listed.py`', self.text)

    def test_a_second_run_changes_nothing(self):
        changes: list[str] = []
        self.assertEqual(tool.update(self.text, changes), self.text)
        self.assertEqual(changes, [])


if __name__ == '__main__':
    unittest.main()
