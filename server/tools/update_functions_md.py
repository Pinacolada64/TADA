#!/usr/bin/env python3
"""tools/update_functions_md.py -- keep FUNCTIONS.md in step with the code.

Reads every module and brings FUNCTIONS.md's tables up to date: adds new
functions, classes and commands, removes ones that are gone, and corrects
the arguments. What people wrote by hand stays as it is: the text above
each table, and the right-hand column of every row whose function still
exists. A new row's text comes from the function's docstring.

Usage (from server/):
    .venv/bin/python tools/update_functions_md.py           # update the file
    .venv/bin/python tools/update_functions_md.py --check   # only say what's stale

--check changes nothing, and ends with exit code 1 if anything is stale.

A module named in the first column of any other table (such as the one for
old modules) counts as covered, and gets no table of its own.

A module that isn't in FUNCTIONS.md yet goes under "New modules" near the
end. Move its section wherever it belongs; the next run leaves it there.

Written 2027-01-01.
"""
from __future__ import annotations

import argparse
import ast
import logging
import re
import sys
import warnings
from functools import lru_cache
from pathlib import Path

_SERVER_DIR = Path(__file__).resolve().parent.parent
DOC = _SERVER_DIR / 'FUNCTIONS.md'

# Not part of the server itself: tests, scripts, and ideas for later.
_SKIP_DIRS = {'.venv', '__pycache__', 'tests', 'tools', 'future', 'experiments',
              'run', 'scripts', 'build', 'dist'}
_SKIP_FILES = {'conftest.py'}

_MAX_ARGS = 90      # longer argument lists are cut short with '...'
_MAX_NOTE = 220

_HEADING = re.compile(r'^### `([\w./-]+\.py)`\s*$')
_ROW = re.compile(r'^\| `([^`]+)` \| (.*) \|$')
_TABLE_HEAD = ['| Name | What it does |', '|---|---|']
_COMMANDS_START = '<!-- commands: start -->'
_COMMANDS_END = '<!-- commands: end -->'
_NEW_HEADING = '## New modules'


# ---------------------------------------------------------------------------
# Reading the code
# ---------------------------------------------------------------------------

def modules() -> list[str]:
    """Every module FUNCTIONS.md covers, as 'combat/engine.py'."""
    found = []
    for path in sorted(_SERVER_DIR.rglob('*.py')):
        rel = path.relative_to(_SERVER_DIR)
        if _SKIP_DIRS & set(rel.parts) or rel.name in _SKIP_FILES:
            continue
        if rel.name.startswith('test_') and rel.parts[0] == 'quests':
            continue
        if symbols(rel.as_posix()):
            found.append(rel.as_posix())
    return found


@lru_cache(maxsize=None)
def _tree(module: str) -> ast.Module:
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')     # a stray backslash in a docstring
        return ast.parse((_SERVER_DIR / module).read_text(encoding='utf-8'))


def first_sentence(docstring: str | None) -> str:
    """The start of a docstring, on one line: whole sentences, as many as
    fit, and at least one."""
    if not docstring:
        return ''
    text = ' '.join(docstring.strip().split('\n\n')[0].split())
    sentences = re.split(r'(?<=[.!?]) (?=[A-Z*(`\'"])', text)
    result = sentences[0]
    for sentence in sentences[1:]:
        if len(result) + len(sentence) >= _MAX_NOTE:
            break
        result += ' ' + sentence
    return result


def _args(node) -> str:
    args = ast.parse(ast.unparse(node)).body[0].args
    for arg in args.posonlyargs + args.args + args.kwonlyargs:
        arg.annotation = None
    for arg in (args.vararg, args.kwarg):
        if arg:
            arg.annotation = None
    if args.args and args.args[0].arg in ('self', 'cls'):
        args.args.pop(0)
    text = ast.unparse(args)
    if len(text) > _MAX_ARGS:
        text = text[:_MAX_ARGS].rsplit(',', 1)[0] + ', ...'
    return text


def _class_note(node: ast.ClassDef) -> str:
    """For a class with no docstring: an Enum's members, or a dataclass's
    fields."""
    bases = [ast.unparse(base) for base in node.bases]
    if any('Enum' in base for base in bases):
        names = [t.id for n in node.body if isinstance(n, ast.Assign)
                 for t in n.targets if isinstance(t, ast.Name)]
        label = 'Choices'
    else:
        names = [n.target.id for n in node.body
                 if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)]
        label = 'Fields'
    if not names:
        return ''
    shown = ', '.join(f'`{name}`' for name in names[:10])
    return f'{label}: {shown}{" and others" if len(names) > 10 else ""}.'


@lru_cache(maxsize=None)
def symbols(module: str, private: bool = False) -> dict[str, tuple[str, str]]:
    """{'Table.render': ('Table.render(width=78)', 'Render the...')} for
    every public function, class and method, in the order of the file.
    With *private*, the ones that start with an underscore as well.
    Command classes are left out: they have a table of their own."""
    tree = _tree(module)
    found: dict[str, tuple[str, str]] = {}

    def wanted(name: str) -> bool:
        return not name.startswith('__') and (private or not name.startswith('_'))

    def visit(body, prefix: str = '') -> None:
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if not wanted(node.name):
                    continue
                star = 'await ' if isinstance(node, ast.AsyncFunctionDef) else ''
                name = prefix + node.name
                is_property = any('property' in ast.unparse(d) for d in node.decorator_list)
                shown = name if is_property else f'{star}{name}({_args(node)})'
                found.setdefault(name, (shown, first_sentence(ast.get_docstring(node))))
            elif isinstance(node, ast.ClassDef):
                if not wanted(node.name) or any(
                        ast.unparse(base).split('.')[-1] == 'Command' for base in node.bases):
                    continue
                doc = ast.get_docstring(node)
                found[prefix + node.name] = (f'class {prefix}{node.name}',
                                             first_sentence(doc) or _class_note(node))
                visit(node.body, f'{prefix}{node.name}.')
            elif isinstance(node, (ast.If, ast.Try)):
                is_main = isinstance(node, ast.If) and '__name__' in ast.unparse(node.test)
                is_types = isinstance(node, ast.If) and 'TYPE_CHECKING' in ast.unparse(node.test)
                if not is_main and not is_types:
                    visit(node.body, prefix)

    visit(tree.body)
    return found


def command_rows() -> dict[str, tuple[str, str]]:
    """The command table, from the commands the server really loads."""
    sys.path.insert(0, str(_SERVER_DIR))
    logging.disable(logging.CRITICAL)
    from commands.command_processor import create_command_processor
    commands = create_command_processor()._commands
    logging.disable(logging.NOTSET)
    rows = {}
    for name in sorted(commands):
        command = commands[name]
        module = type(command).__module__.replace('.', '/') + '.py'
        aliases = ' '.join(f'`{a}`' for a in command.aliases if a) or ''
        summary = ' '.join(str(getattr(command.help, 'summary', '') or '').split())
        rows[name] = (name, f'{aliases} | `{module}` | {_cell(summary)}')
    return rows


# ---------------------------------------------------------------------------
# Writing the document
# ---------------------------------------------------------------------------

def _cell(text: str) -> str:
    """Text that's safe inside a table: no stray column breaks or HTML."""
    text = re.sub(r'(?<!\\)\|', r'\\|', text)
    return re.sub(r'<(?=[\w/!])', r'\\<', text) if '`' not in text else text


def _key(shown: str) -> str:
    """'await Table.render(width=78)' -> 'Table.render'."""
    return re.sub(r'^(await|class) ', '', shown).split('(')[0]


def new_table(module: str, old_rows: dict[str, str], changes: list[str]) -> list[str]:
    """The rows for *module*, keeping hand-written notes from *old_rows*."""
    public, everything = symbols(module), symbols(module, private=True)
    lines = list(_TABLE_HEAD)
    for key, (shown, note) in everything.items():
        if key not in public and key not in old_rows:
            continue
        old = old_rows.get(key)
        if old is None:
            changes.append(f'{module}: {key} is missing')
        shown = shown.replace('|', '\\|')
        lines.append(f'| `{shown}` | {old if old else _cell(note)} |')
    for key in old_rows:
        if key not in everything:
            changes.append(f'{module}: {key} is gone')
    return lines


def update(text: str, changes: list[str]) -> str:
    """*text* (FUNCTIONS.md) brought up to date. What was wrong with it is
    added to *changes*."""
    have = modules()
    lines = text.split('\n')
    out: list[str] = []
    seen: set[str] = set()
    i = 0
    while i < len(lines):
        match = _HEADING.match(lines[i])
        if lines[i] == _COMMANDS_START:
            end = lines.index(_COMMANDS_END, i)
            table = ['', '| Command | Also | File | What it does |', '|---|---|---|---|']
            table += [f'| `{name}` | {rest} |' for name, rest in command_rows().values()]
            table.append('')
            if lines[i + 1:end] != table:
                changes.append('the command table is out of date')
            out += [_COMMANDS_START, *table, _COMMANDS_END]
            i = end + 1
            continue
        if not match:
            out.append(lines[i])
            i += 1
            continue

        module = match[1]
        end = i + 1
        while end < len(lines) and not re.match(r'^(#{1,3} |---$)', lines[end]):
            end += 1
        section = lines[i:end]
        i = end
        if module not in have:
            changes.append(f'{module} is gone')
            continue
        seen.add(module)
        rows = {}
        for line in section:
            row = _ROW.match(line)
            if row:
                rows[_key(row[1].replace('\\|', '|'))] = row[2].strip()
        before = [line for line in section if not line.startswith('|')]
        while before and not before[-1]:
            before.pop()
        fresh = new_table(module, rows, changes)
        old_table = [line for line in section if line.startswith('|')]
        if old_table != fresh and not any(c.startswith(f'{module}:') for c in changes):
            changes.append(f'{module}: some arguments have changed')
        out += [*before, '', *fresh, '']

    listed = set(re.findall(r'^\| `([\w./-]+\.py)` \|', text, re.M))
    missing = [module for module in have if module not in seen and module not in listed]
    if missing:
        fresh_sections = []
        for module in missing:
            changes.append(f'{module} is missing')
            about = first_sentence(ast.get_docstring(_tree(module)))
            about = re.sub(rf'^(\S*/)?{re.escape(Path(module).name)}\s*(--|—|-|:)?\s*', '', about)
            about = about[:1].upper() + about[1:]
            fresh_sections += [f'### `{module}`', '', *([about, ''] if about else []),
                               *new_table(module, {}, []), '']
        if _NEW_HEADING not in out:
            where = out.index('## Older history') if '## Older history' in out else len(out)
            out[where:where] = [_NEW_HEADING, '']
        where = out.index(_NEW_HEADING) + 2
        out[where:where] = fresh_sections
    return '\n'.join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description='Keep FUNCTIONS.md in step with the code')
    parser.add_argument('--check', action='store_true', help='only say what is stale')
    args = parser.parse_args()

    old = DOC.read_text(encoding='utf-8')
    changes: list[str] = []
    new = update(old, changes)
    for change in changes:
        print(change)
    if args.check:
        print('FUNCTIONS.md is up to date.' if not changes else f'{len(changes)} things are stale.')
        return 1 if changes else 0
    if new != old:
        DOC.write_text(new, encoding='utf-8')
    print(f'Updated FUNCTIONS.md ({len(changes)} changes).' if new != old else 'Nothing to change.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
