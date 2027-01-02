"""scenery/file_text.py — turn a level's scenery back into the text of its
JSON file, laid out the way the files are written by hand.

json.dumps() would put every word of a list on its own line, so saving one
small change from the editor would rewrite half the file. Here short lists
and blocks stay on one line, and the words come in the same order as in
README.md.
"""
from __future__ import annotations

import json

# The order to write words in. Anything else keeps its place after these.
_ORDER = {word: place for place, word in enumerate((
    # an object
    'name', 'words', 'same_as', 'replaces', 'states',
    # a state
    'dark', 'room', 'look', 'on', 'do',
    # a rule or an action
    'gives', 'fly_past', 'unless', 'chance', 'say', 'others', 'elsewhere', 'damage', 'stop', 'become',
    # a state again
    'mend'))}
_ONE_LINE = ('unless', 'mend')


def _in_order(block: dict) -> list[tuple]:
    return sorted(block.items(), key=lambda pair: _ORDER.get(pair[0], len(_ORDER)))


def _quote(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def _write(value, indent: str, *, sort: bool, one_line: bool = False) -> str:
    inner = indent + '  '
    if isinstance(value, dict) and value:
        if one_line:
            return '{ ' + ', '.join(f'{_quote(k)}: {_quote(v)}' for k, v in value.items()) + ' }'
        parts = []
        for key, item in (_in_order(value) if sort else value.items()):
            # Room numbers, states, directions and actions are names, not
            # words of ours: a state called "look" has to stay where it is,
            # because the first state is how the object starts.
            names_inside = sort and key in ('states', 'on', 'do')
            parts.append(f'{inner}{_quote(key)}: '
                         + _write(item, inner, sort=not names_inside,
                                  one_line=sort and key in _ONE_LINE))
        return '{\n' + ',\n'.join(parts) + f'\n{indent}}}'
    if isinstance(value, list) and any(isinstance(item, (dict, list)) for item in value):
        return ('[\n' + ',\n'.join(inner + _write(item, inner, sort=True) for item in value)
                + f'\n{indent}]')
    return _quote(value)


def file_text(rooms: dict) -> str:
    """The text of a level_<N>.json file holding *rooms*."""
    return _write(rooms, '', sort=False) + '\n'
