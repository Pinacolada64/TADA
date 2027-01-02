"""scenery/editor.py — change scenery from menus, without touching the JSON.

The `editscenery` command opens this. The menus follow the shape of the
files (README.md here explains every word in them):

    a room -> its objects -> an object's states -> a state's rules

Everything works on a copy of the files. Save checks the copy with the
same code the server uses to load it, writes it, and loads it into the
running game, so changes show up without a restart.
"""
from __future__ import annotations

import copy
import re
from types import SimpleNamespace

from data_editing import (Draft, edit_text, guide_item, leave_editor, literal, menu_loop, pick,
                          save_drafts, short)
from menu_system import Menu, MenuItem
from scenery import data, rules, state
from scenery.editor_help import GUIDES, HELP, state_names
from scenery.file_text import file_text
from tada_utilities import input_yes_no


class SceneryEdit:
    """The copies of the scenery files, and changes that touch several
    places in them at once."""

    def __init__(self, game_map, directory=None):
        directory = directory or data._SCENERY_DIR
        self.game_map = game_map
        self.directory = directory
        self.drafts = {level: Draft(directory / f'level_{level}.json', file_text)
                       for level in sorted(game_map.levels)}
        for draft in self.drafts.values():
            _check_shape(draft)

    def room(self, level: int, room_no: int):
        return self.game_map.get_room(level, room_no)

    def objects(self, level: int, room_no: int) -> list[dict]:
        return self.drafts[level].data.get(str(room_no), [])

    def add_object(self, level: int, room_no: int, obj: dict) -> None:
        self.drafts[level].data.setdefault(str(room_no), []).append(obj)

    def remove_object(self, level: int, room_no: int, obj: dict) -> None:
        rooms = self.drafts[level].data
        rooms[str(room_no)] = [o for o in rooms[str(room_no)] if o is not obj]
        if not rooms[str(room_no)]:
            del rooms[str(room_no)]

    def everywhere(self, level: int):
        """Every (room number, object) on a level."""
        for room_no, objects in self.drafts[level].data.items():
            for obj in objects:
                yield int(room_no), obj

    def owner(self, level: int, obj: dict) -> dict:
        """The object whose states *obj* follows: itself, unless it has a
        "same_as"."""
        for room_no, other in self.everywhere(level):
            # the server reads names as lowercase too (data.py's _build())
            if obj.get('same_as') == f'{room_no}/{other["name"].strip().lower()}':
                return other
        return obj

    def rename_object(self, level: int, room_no: int, obj: dict, name: str) -> None:
        """Rename it, and everything that mentions it."""
        old = obj['name']
        for _, other in self.everywhere(level):
            if other.get('same_as') == f'{room_no}/{old}':
                other['same_as'] = f'{room_no}/{name}'
        for other in self.objects(level, room_no):
            for rule in _rules_of(other):
                _rename_key(rule.get('unless', {}), old, name)
        if obj.get('words') == [old]:
            obj['words'] = [name]
        obj['name'] = name

    def rename_state(self, level: int, obj: dict, old: str, new: str) -> None:
        """Rename one of its states, in every room the object is seen from."""
        owner = self.owner(level, obj)
        for room_no, other in self.everywhere(level):
            if self.owner(level, other) is not owner:
                continue
            _rename_key(other['states'], old, new)
            for rule in _rules_of(other, mends=True):
                if rule.get('become') == old:
                    rule['become'] = new
            for neighbor in self.objects(level, room_no):
                for rule in _rules_of(neighbor):
                    if rule.get('unless', {}).get(other['name']) == old:
                        rule['unless'][other['name']] = new

    def problems(self, level: int) -> list[str]:
        """What the server would complain about if it loaded this level."""
        found: list[str] = []
        data.load_level(level, self.game_map.levels[level],
                        copy.deepcopy(self.drafts[level].data), found, quiet=True)
        return found

    def description(self, level: int, room_no: int) -> str:
        """The room as players would see it, with every object in the state
        it's in right now."""
        scenery = data.load_level(level, self.game_map.levels[level],
                                  copy.deepcopy(self.drafts[level].data), quiet=True)
        return rules.describe(SimpleNamespace(scenery=scenery), level, room_no,
                              self.room(level, room_no).desc or '')


def _check_shape(draft: Draft) -> None:
    """Raise ValueError if a file is laid out in a way the menus can't show.
    Smaller mistakes are fine: those can be fixed in the editor."""
    def is_block(value) -> bool:
        return isinstance(value, dict)

    rooms = draft.data
    if not is_block(rooms) or not all(room_no.isdigit() for room_no in rooms):
        raise ValueError(f'{draft.path.name} must be a {{...}} block of room numbers')
    for room_no, objects in rooms.items():
        good = isinstance(objects, list) and all(
            is_block(obj) and isinstance(obj.get('name'), str)
            and is_block(obj.get('states')) and obj['states']
            and all(is_block(one_state)
                    and all(is_block(one_state.get(kind, {}))
                            and all(map(is_block, one_state.get(kind, {}).values()))
                            for kind in ('on', 'do'))
                    for one_state in obj['states'].values())
            for obj in objects)
        if not good:
            raise ValueError(f'{draft.path.name}, room {room_no}, needs fixing by hand first')


def _rules_of(obj: dict, mends: bool = False):
    """Every rule and action in an object, and its "mend" blocks if asked."""
    for one_state in obj['states'].values():
        yield from one_state.get('on', {}).values()
        yield from one_state.get('do', {}).values()
        if mends and 'mend' in one_state:
            yield one_state['mend']


def _rename_key(block: dict, old: str, new: str) -> None:
    """Rename a key and keep its place: the first state is how an object
    starts, so the order matters."""
    renamed = [(new if key == old else key, value) for key, value in block.items()]
    block.clear()
    block.update(renamed)


def _sentences(text: str) -> list[str]:
    """Split a description into sentences, each exactly as it's written."""
    return [s.strip() for s in re.findall(r'[^.!?]+(?:[.!?]+["\')]*|$)', text or '') if s.strip()]


def _set(block: dict, key: str, value) -> None:
    """Set a word, or take it out of the file if it's empty."""
    if value in (None, '', [], {}):
        block.pop(key, None)
    else:
        block[key] = value


# ---------------------------------------------------------------------------
# Menu lines that several menus use
# ---------------------------------------------------------------------------

def _guide_item(name: str, text: str = 'Help with this menu') -> MenuItem:
    """The '?' line at the end of every menu."""
    return guide_item(GUIDES[name], text, HELP['guide'])


def _text_item(ctx, label: str, block: dict, key: str) -> MenuItem:
    async def change(ctx):
        text = await edit_text(ctx, label, block.get(key, ''))
        if key == 'others':
            try:
                text.format(name='Rulan')
            except (AttributeError, KeyError, IndexError, ValueError):
                await ctx.send('The only thing in braces can be {name}. Nothing was changed.')
                return
        _set(block, key, text)
    return MenuItem(text=label, action=change, help_text=HELP[key],
                    dot_leader_handler=short(ctx, block.get(key) or '-'))


def _yes_no_item(label: str, block: dict, key: str) -> MenuItem:
    async def change(ctx):
        _set(block, key, not block.get(key) or None)
    return MenuItem(text=label, action=change, help_text=HELP[key],
                    dot_leader_handler='Yes' if block.get(key) else 'No')


def _become_item(ctx, block: dict, states, *, can_clear: bool) -> MenuItem:
    async def change(ctx):
        choices = [(name, name) for name in states]
        if can_clear:
            choices.append(('(stays the same)', ''))
        chosen = await pick(ctx, 'Change to which state?', choices)
        if chosen is not None:
            _set(block, 'become', chosen)
    return MenuItem(text='Changes to', action=change, help_text=HELP['become'],
                    dot_leader_handler=short(ctx, block.get('become') or '(stays the same)'))


async def _ask_name(ctx, what: str, taken, now: str = '', lines=(), names=()) -> str | None:
    """Ask for the name of an object or a state. None if there isn't one.
    *lines* come before the question, and a number picks one of *names*."""
    lines = [*lines, f'The name of the {what}, in a word or two.']
    if now:
        lines = [f'The {what} is called "{now}".', *lines]
    raw = await ctx.prompt('Name', preamble_lines=lines)
    name = ' '.join((raw or '').lower().split())
    if names and name.isdigit():
        if not 1 <= int(name) <= len(names):
            await ctx.send(f'The numbers go from 1 to {len(names)}.')
            return None
        name = names[int(name) - 1]
    if not name or name == now:
        return None
    if '/' in name:
        await ctx.send("A name can't have a slash in it.")
        return None
    if name in taken:
        await ctx.send(f'There is already a "{name}" here.')
        return None
    return name


async def _ask_state_name(ctx, what: str, taken, now: str = '') -> str | None:
    """Ask for a state's name, with a list of names to pick from."""
    lines, names = state_names(taken)
    intro = ['A state is one way the object can be. Players never see its name.']
    if taken:
        intro.append(f'States it has now: {", ".join(taken)}.')
    intro += ['', 'Some names that go together. Type a number, or make up a name of your own:',
              *lines, '']
    return await _ask_name(ctx, what, taken, now, lines=intro, names=names)


async def _ask_number(ctx, prompt: str, lines: list[str], low: int, high: int) -> int | None:
    raw = (await ctx.prompt(prompt, preamble_lines=lines) or '').strip()
    if not raw:
        return None
    if not raw.isdigit() or not low <= int(raw) <= high:
        await ctx.send(f'That has to be a number from {low} to {high}. Nothing was changed.')
        return None
    return int(raw)


# ---------------------------------------------------------------------------
# A rule or an action
# ---------------------------------------------------------------------------

async def _edit_rule(ctx, edit: SceneryEdit, level: int, room_no: int, obj: dict,
                     one_state: dict, kind: str, name: str) -> None:
    """*kind* is "on" for leaving the room a certain way, "do" for an action."""
    states = edit.owner(level, obj)['states']

    async def chance(ctx):
        number = await _ask_number(ctx, 'Chance', ['How often, from 1 to 100?'], 1, 100)
        if number is not None:
            # leaving it out means always
            _set(one_state[kind][name], 'chance', None if number == 100 else number)

    async def damage(ctx):
        low = await _ask_number(ctx, 'Lowest', ['The fewest hit points to lose? 0 for none.'],
                                0, 999)
        if low is None:
            return
        high = await _ask_number(ctx, 'Highest', ['And the most? 0 for no damage at all.'],
                                 low, 999)
        if high is not None:
            _set(one_state[kind][name], 'damage', [low, high] if high else None)

    async def unless(ctx):
        others = [(f'{other["name"]} is {name_}', {other['name']: name_})
                  for other in edit.objects(level, room_no) if other is not obj
                  for name_ in edit.owner(level, other)['states']]
        if not others:
            await ctx.send("There's no other object in this room.")
            return
        chosen = await pick(ctx, 'Skip this rule while...', [*others, ('(never)', {})])
        if chosen is not None:
            _set(one_state[kind][name], 'unless', chosen)

    async def gives(ctx):
        item = await _ask_item(ctx)
        if item:
            one_state[kind][name]['gives'] = item['number']

    async def remove(ctx):
        if await input_yes_no(ctx, f'Remove "{name}"?', default=False):
            del one_state[kind][name]
            if not one_state[kind]:
                del one_state[kind]

    def build() -> Menu | None:
        rule = one_state.get(kind, {}).get(name)
        if rule is None:
            return None
        menu = Menu(title=f'{obj["name"]}: {"going " if kind == "on" else ""}{name}')
        if 'gives' in rule or data.is_take(name):
            menu.add_item(MenuItem(text='Gives item', action=gives, help_text=HELP['gives'],
                                   dot_leader_handler=short(ctx, _item_name(ctx, rule.get('gives')))))
        menu.add_item(_text_item(ctx, 'Player sees', rule, 'say'))
        menu.add_item(_text_item(ctx, 'Others see', rule, 'others'))
        if data.is_pull(name):
            menu.add_item(_text_item(ctx, 'Seen elsewhere', rule, 'elsewhere'))
        menu.add_item(_become_item(ctx, rule, states, can_clear=kind == 'on'))
        if kind == 'on':
            low, high = rule.get('damage', (0, 0))
            menu.add_item(MenuItem(text='Chance', action=chance, help_text=HELP['chance'],
                                   dot_leader_handler=f'{rule.get("chance", 100)}'))
            menu.add_item(MenuItem(text='Damage', action=damage, help_text=HELP['damage'],
                                   dot_leader_handler=f'{low} to {high}' if high else 'None'))
            menu.add_item(_yes_no_item('Stops player', rule, 'stop'))
            menu.add_item(_yes_no_item('Can fly past', rule, 'fly_past'))
            skips = ', '.join(f'{k} is {v}' for k, v in rule.get('unless', {}).items())
            menu.add_item(MenuItem(text='Skipped while', action=unless, help_text=HELP['unless'],
                                   dot_leader_handler=short(ctx, skips or 'Never')))
        menu.add_item(MenuItem(text='Remove this', shortcuts=['X'], action=remove,
                               help_text=HELP['remove']))
        menu.add_item(_guide_item(kind))
        return menu

    await menu_loop(ctx, build)


def _item_name(ctx, number) -> str:
    item = next((i for i in ctx.server.items if i.get('number') == number), None)
    return f'#{number} {item["name"]}' if item else '(pick one)'


async def _ask_item(ctx) -> dict | None:
    """Ask for an item by number, or by part of its name."""
    raw = await ctx.prompt('Item', preamble_lines=["The item's number, or part of its name."])
    wanted = (raw or '').strip().lower()
    if not wanted:
        return None
    found = [item for item in ctx.server.items
             if wanted == str(item['number'])
             or not wanted.isdigit() and wanted in item['name'].lower()]
    if not found:
        await ctx.send('There is no item like that.')
        return None
    if len(found) == 1:
        return found[0]
    return await pick(ctx, 'Which item?', [(f'#{i["number"]} {i["name"]}', i) for i in found])


# ---------------------------------------------------------------------------
# A state
# ---------------------------------------------------------------------------

async def _edit_state(ctx, edit: SceneryEdit, level: int, room_no: int, obj: dict,
                      name: str) -> None:
    room = edit.room(level, room_no)
    follows = bool(obj.get('same_as'))

    async def add_direction(ctx):
        free = [way for way in data.DIRECTIONS
                if room.get_exit(way) and way not in obj['states'][name].get('on', {})]
        if not free:
            await ctx.send('Every exit from this room has a rule already.')
            return
        way = await pick(ctx, 'Going which way?', [(way, way) for way in free])
        if way:
            obj['states'][name].setdefault('on', {})[way] = {}
            await _edit_rule(ctx, edit, level, room_no, obj, obj['states'][name], 'on', way)

    async def add_action(ctx):
        known = sorted(data.ACTIONS)
        raw = await ctx.prompt('Action', preamble_lines=[
            f'Players can "get" or "pull" and one word, such as "get key" or "pull lever", '
            f'or: {", ".join(known)}.'])
        action = ' '.join((raw or '').lower().split())
        if not action:
            return
        if action not in data.ACTIONS and not data.is_take(action) and not data.is_pull(action):
            await ctx.send(f'Players can\'t "{literal(action)}" yet. New actions need Python code.')
            return
        actions = obj['states'][name].get('do', {})
        if action in actions:
            await ctx.send('That action is here already.')
            return
        rule = {}
        if data.is_take(action):
            item = await _ask_item(ctx)
            if not item:
                return
            rule['gives'] = item['number']
        become = await pick(ctx, 'Then it changes to which state?',
                            [(s, s) for s in edit.owner(level, obj)['states']])
        if become is None:
            return      # an action has to change something
        rule['become'] = become
        obj['states'][name].setdefault('do', {})[action] = rule
        await _edit_rule(ctx, edit, level, room_no, obj, obj['states'][name], 'do', action)

    async def mend(ctx):
        one_state = obj['states'][name]
        raw = (await ctx.prompt('Hours', preamble_lines=[
            'Change by itself after how many hours? 0 for never.']) or '').strip()
        if not raw:
            return
        try:
            hours = float(raw)
        except ValueError:
            hours = -1
        if not 0 <= hours < 100000:     # also keeps "inf" and "nan" out
            await ctx.send('That has to be a number of hours. Nothing was changed.')
            return
        if hours == 0:
            _set(one_state, 'mend', None)
            return
        become = await pick(ctx, 'And it changes to which state?',
                            [(s, s) for s in obj['states'] if s != name])
        if become is not None:
            one_state['mend'] = {'hours': int(hours) if hours.is_integer() else hours,
                                 'become': become}

    async def rename(ctx):
        nonlocal name
        new = await _ask_state_name(ctx, 'state', edit.owner(level, obj)['states'], name)
        if new:
            edit.rename_state(level, obj, name, new)
            name = new

    async def make_first(ctx):
        states = obj['states']
        others = {k: v for k, v in states.items() if k != name}
        mine = states[name]
        states.clear()
        states.update({name: mine, **others})

    async def remove(ctx):
        if len(obj['states']) == 1:
            await ctx.send('An object needs at least one state.')
        elif await input_yes_no(ctx, f'Remove the state "{name}"?', default=False):
            del obj['states'][name]

    async def put_now(ctx):
        live = next((o for o in ctx.server.scenery.get((level, room_no), [])
                     if o.name == obj['name']), None)
        # the room this object follows may list states that this one doesn't
        if live is None or name not in live.states:
            await ctx.send('Save first, so the game knows about it.')
            return
        state.set_state(live, name)
        await ctx.send(f'The {obj["name"]} in the game is now "{name}".')

    def open_rule(kind: str, rule_name: str):
        async def _open(ctx):
            await _edit_rule(ctx, edit, level, room_no, obj, obj['states'][name], kind, rule_name)
        return _open

    def build() -> Menu | None:
        one_state = obj['states'].get(name)
        if one_state is None:
            return None
        menu = Menu(title=f'{obj["name"]}, when it\'s "{name}"')
        menu.add_item(_text_item(ctx, 'Room line', one_state, 'room'))
        menu.add_item(_text_item(ctx, 'LOOK says', one_state, 'look'))
        menu.add_item(_text_item(ctx, 'In the dark', one_state, 'dark'))
        for way, rule in one_state.get('on', {}).items():
            menu.add_item(MenuItem(text=f'Going {way}', action=open_rule('on', way),
                                   help_text=HELP['on'],
                                   dot_leader_handler=short(ctx, _summary(rule), leave=28)))
        for action, rule in one_state.get('do', {}).items():
            menu.add_item(MenuItem(text=action.capitalize(), action=open_rule('do', action),
                                   help_text=HELP['do'],
                                   dot_leader_handler=short(ctx, _summary(rule), leave=28)))
        menu.add_item(MenuItem(text='Add a rule for going somewhere', shortcuts=['G'],
                               action=add_direction, help_text=HELP['on']))
        menu.add_item(MenuItem(text='Add something players can do', shortcuts=['D'],
                               action=add_action, help_text=HELP['do']))
        if not follows:     # "mend" and the order belong to the object it follows
            mends = one_state.get('mend')
            menu.add_item(MenuItem(
                text='Changes alone', action=mend, help_text=HELP['mend'],
                dot_leader_handler=short(ctx, f'to {mends["become"]} in {mends["hours"]} hours'
                                         if mends else 'Never')))
            if name != next(iter(obj['states'])):
                menu.add_item(MenuItem(text='Make this how it starts', shortcuts=['F'],
                                       action=make_first, help_text=HELP['first']))
        menu.add_item(MenuItem(text='Rename this state', shortcuts=['N'], action=rename,
                               help_text=HELP['rename']))
        menu.add_item(MenuItem(text='Put it like this in the game now', shortcuts=['P'],
                               action=put_now, help_text=HELP['put_now']))
        menu.add_item(MenuItem(text='Remove this state', shortcuts=['X'], action=remove,
                               help_text=HELP['remove']))
        menu.add_item(_guide_item('state'))
        return menu

    await menu_loop(ctx, build)


def _summary(rule: dict) -> str:
    """A rule in a few words, for a menu line."""
    parts = []
    if rule.get('chance', 100) != 100:
        parts.append(f'{rule["chance"]} in 100')
    if rule.get('stop'):
        parts.append('stops')
    if rule.get('damage'):
        parts.append(f'hurts {rule["damage"][0]}-{rule["damage"][1]}')
    if rule.get('become'):
        parts.append(f'now {rule["become"]}')
    return ', '.join(parts) or 'text only'


# ---------------------------------------------------------------------------
# An object
# ---------------------------------------------------------------------------

def _explain(ctx, edit: SceneryEdit, level: int, obj: dict) -> list[str]:
    """What an object does, in plain words."""
    owner = edit.owner(level, obj)
    lines = [f'|heading|The {obj["name"]}|reset|', '',
             f'It starts out "{next(iter(owner["states"]))}".']
    if owner is not obj:
        lines.append(f'It is the same object as {obj["same_as"]} (room/name), seen from here. '
                     'When one changes, so does the other.')
    for name, one_state in obj['states'].items():
        lines += ['', f'|heading|When it\'s "{name}":|reset|']
        seen = one_state.get('room') or one_state.get('look')
        lines.append(f'- Players see: {literal(seen)}' if seen else "- Players can't see it.")
        for way, rule in one_state.get('on', {}).items():
            lines.append(f'- If a player goes {way}, then {_in_words(ctx, rule)}.')
        for action, rule in one_state.get('do', {}).items():
            lines.append(f'- If a player types "{action}", then {_in_words(ctx, rule)}.')
        # the other end of the object can have a rule that changes it too
        ends = [other for _, other in edit.everywhere(level) if edit.owner(level, other) is owner]
        mends = owner['states'].get(name, {}).get('mend')
        if mends:
            hours = f'{mends["hours"]} hour{"" if mends["hours"] == 1 else "s"}'
            lines.append(f'- After {hours} it turns "{mends["become"]}" by itself.')
        elif not any(rule.get('become', name) != name for end in ends
                     for kind in ('on', 'do')
                     for rule in end['states'].get(name, {}).get(kind, {}).values()):
            lines.append('- Nothing changes it, so it stays like this.')
    return lines


def _in_words(ctx, rule: dict) -> str:
    """The "then" half of a rule."""
    parts = []
    if rule.get('gives'):
        parts.append(f'they get {_item_name(ctx, rule["gives"])}')
    if rule.get('damage'):
        parts.append(f'they lose {rule["damage"][0]} to {rule["damage"][1]} hit points')
    if rule.get('stop'):
        parts.append("they can't go that way")
    if rule.get('become'):
        parts.append(f'it turns "{rule["become"]}"')
    if rule.get('elsewhere'):
        parts.append('the other rooms with this object see something too')
    if not parts:
        parts.append('they only see some text' if rule.get('say') else 'nothing happens yet')
    text = ', '.join(parts[:-1]) + (' and ' if len(parts) > 1 else '') + parts[-1]
    if rule.get('chance', 100) != 100:
        text += f' ({rule["chance"]} times in 100)'
    if rule.get('unless'):
        text += ', but not while ' + ' or '.join(
            f'the {name} is "{state_}"' for name, state_ in rule['unless'].items())
    return text


async def _edit_object(ctx, edit: SceneryEdit, level: int, room_no: int, obj: dict) -> None:
    room = edit.room(level, room_no)

    async def rename(ctx):
        taken = [o['name'] for o in edit.objects(level, room_no)]
        name = await _ask_name(ctx, 'object', taken, obj['name'])
        if name:
            edit.rename_object(level, room_no, obj, name)

    async def words(ctx):
        text = await edit_text(ctx, 'Names', ', '.join(obj.get('words', [])))
        _set(obj, 'words', [' '.join(w.lower().split()) for w in text.split(',') if w.strip()])

    async def replaces(ctx):
        sentences = _sentences(room.desc)
        if not sentences:
            await ctx.send("This room's description is empty.")
            return
        await ctx.send(["The sentences in this room's description:",
                        *(f'{n}. {literal(s)}' for n, s in enumerate(sentences, 1))])
        number = await _ask_number(ctx, 'Sentence', [
            'Which one does this object take over? 0 for none.'], 0, len(sentences))
        if number is not None:
            _set(obj, 'replaces', sentences[number - 1] if number else None)

    async def same_as(ctx):
        choices = [(f'{other["name"]} in room {number}', f'{number}/{other["name"]}')
                   for number, other in edit.everywhere(level)
                   if other is not obj and not other.get('same_as')]
        chosen = await pick(ctx, 'The same object as...', [*choices, ('(no other)', '')])
        if chosen is None:
            return
        if chosen and any('mend' in s for s in obj['states'].values()):
            if not await input_yes_no(ctx, 'The other object decides when it changes by '
                                           'itself. Drop the hours set here?', default=False):
                return
            for one_state in obj['states'].values():
                one_state.pop('mend', None)
        _set(obj, 'same_as', chosen)

    async def add_state(ctx):
        owner = edit.owner(level, obj)
        if owner is not obj:
            # it can only be in the states the other object has
            missing = [(s, s) for s in owner['states'] if s not in obj['states']]
            if not missing:
                await ctx.send('It has all the states of the object it follows.')
                return
            name = await pick(ctx, 'Which state?', missing)
        else:
            name = await _ask_state_name(ctx, 'new state', obj['states'])
        if name:
            obj['states'][name] = {}
            await _edit_state(ctx, edit, level, room_no, obj, name)

    async def explain(ctx):
        await ctx.send(_explain(ctx, edit, level, obj))
        await ctx.prompt(f'Press {ctx.player.return_key} to go back')

    async def remove(ctx):
        if await input_yes_no(ctx, f'Remove the {obj["name"]} from this room?', default=False):
            edit.remove_object(level, room_no, obj)

    def build() -> Menu | None:
        if not any(o is obj for o in edit.objects(level, room_no)):
            return None
        menu = Menu(title=f'{obj["name"]} (level {level}, room {room_no})')
        menu.add_item(MenuItem(text='Name', action=rename, help_text=HELP['name'],
                               dot_leader_handler=short(ctx, obj['name'])))
        menu.add_item(MenuItem(text='Other names', action=words, help_text=HELP['words'],
                               dot_leader_handler=short(ctx, ', '.join(obj.get('words', [])) or '-')))
        menu.add_item(MenuItem(text='Takes over', action=replaces, help_text=HELP['replaces'],
                               dot_leader_handler=short(ctx, obj.get('replaces') or '-')))
        menu.add_item(MenuItem(text='Same object as', action=same_as, help_text=HELP['same_as'],
                               dot_leader_handler=short(ctx, obj.get('same_as') or '-')))
        start = next(iter(edit.owner(level, obj)['states']))
        for name, one_state in obj['states'].items():
            async def open_state(ctx, name=name):
                await _edit_state(ctx, edit, level, room_no, obj, name)
            starts = ' (start)' if name == start else ''
            menu.add_item(MenuItem(
                text=f'State: {name}{starts}', action=open_state, help_text=HELP['state'],
                dot_leader_handler=short(ctx, one_state.get('room') or one_state.get('look')
                                         or "(can't be seen)", leave=34)))
        menu.add_item(MenuItem(text='Add a state', shortcuts=['A'], action=add_state,
                               help_text=HELP['add_state']))
        menu.add_item(MenuItem(text='Explain this object', shortcuts=['E'], action=explain,
                               help_text=HELP['explain']))
        menu.add_item(MenuItem(text='Remove this object', shortcuts=['X'], action=remove,
                               help_text=HELP['remove']))
        menu.add_item(_guide_item('object'))
        return menu

    await menu_loop(ctx, build)


# ---------------------------------------------------------------------------
# A room, and the main menu
# ---------------------------------------------------------------------------

async def _edit_room(ctx, edit: SceneryEdit, level: int, room_no: int) -> None:
    room = edit.room(level, room_no)

    async def add(ctx):
        name = await _ask_name(ctx, 'object', [o['name'] for o in edit.objects(level, room_no)])
        if not name:
            return
        start = await _ask_state_name(ctx, 'state it starts in', [])
        if not start:
            await ctx.send('An object needs a state to start in. Nothing was added.')
            return
        obj = {'name': name, 'states': {start: {}}}
        for label, key in (('Room line', 'room'), ('LOOK says', 'look')):
            _set(obj['states'][start], key, await edit_text(ctx, label))
        edit.add_object(level, room_no, obj)
        await _edit_object(ctx, edit, level, room_no, obj)

    async def preview(ctx):
        await ctx.send(['Players see:', literal(edit.description(level, room_no))])

    def build() -> Menu:
        menu = Menu(title=short(ctx, f'Level {level}, room {room_no}: {room.name}', leave=4))
        for obj in edit.objects(level, room_no):
            async def open_object(ctx, obj=obj):
                await _edit_object(ctx, edit, level, room_no, obj)
            menu.add_item(MenuItem(text=obj['name'], action=open_object,
                                   help_text=HELP['open_object'],
                                   dot_leader_handler=short(ctx, ', '.join(obj['states']))))
        menu.add_item(MenuItem(text='Add an object', shortcuts=['A'], action=add,
                               help_text=HELP['add_object']))
        menu.add_item(MenuItem(text='Show the room with these changes', shortcuts=['V'],
                               action=preview, help_text=HELP['preview']))
        menu.add_item(_guide_item('room'))
        return menu

    await menu_loop(ctx, build)


async def main(ctx) -> None:
    game_map = getattr(ctx.server, 'game_map', None)
    if not game_map or not game_map.levels:
        await ctx.send("The map isn't loaded, so there are no rooms to edit.")
        return
    try:
        edit = SceneryEdit(game_map)
    except (OSError, ValueError) as error:
        await ctx.send(f"The scenery files can't be read: {error}")
        return
    drafts = list(edit.drafts.values())

    async def this_room(ctx):
        level = int(getattr(ctx.player, 'map_level', 1) or 1)
        room_no = int(getattr(ctx.client, 'room', 0) or 0)
        if not edit.room(level, room_no):
            await ctx.send("You aren't in a room that can have scenery.")
            return
        await _edit_room(ctx, edit, level, room_no)

    async def another_room(ctx):
        level = await _ask_number(ctx, 'Level', ['Which level is it on?'],
                                  min(game_map.levels), max(game_map.levels))
        if level is None:
            return
        rooms = game_map.levels.get(level) or {}
        raw = (await ctx.prompt('Room', preamble_lines=['Which room number?']) or '').strip()
        if not raw:
            return
        if not raw.isdigit() or int(raw) not in rooms:
            await ctx.send(f'There is no such room on level {level}.')
            return
        await _edit_room(ctx, edit, level, int(raw))

    async def all_scenery(ctx):
        found = [(f'{level}/{room_no} {obj["name"]}', (level, room_no, obj))
                 for level in edit.drafts for room_no, obj in edit.everywhere(level)]
        chosen = await pick(ctx, 'All scenery (level/room)', found)
        if chosen:
            await _edit_object(ctx, edit, *chosen)

    def find_problems() -> list[str]:
        return [literal(p) for level, draft in edit.drafts.items() if draft.data
                for p in edit.problems(level)]

    async def check(ctx):
        await ctx.send(find_problems() or ['No mistakes found.'])

    async def save(ctx) -> bool:
        if not any(draft.changed for draft in drafts):
            await ctx.send('Nothing has changed.')
            return True
        problems = find_problems()
        if problems:
            await ctx.send(['These need fixing. The game leaves out any object '
                            'with a mistake in it:', *problems])
            if not await input_yes_no(ctx, 'Save anyway?', default=False):
                return False
        saved = await save_drafts(ctx, drafts)
        ctx.server.scenery = data.load_scenery(game_map, edit.directory)
        state.forget_missing_states(ctx.server.scenery)
        if saved:
            await ctx.send('Your changes are in the game now.')
        return saved

    def build() -> Menu:
        changed = any(draft.changed for draft in drafts)
        count = sum(1 for level in edit.drafts for _ in edit.everywhere(level))
        menu = Menu(title=f'Scenery Editor{" (unsaved changes)" if changed else ""}')
        menu.add_item(MenuItem(text='The room you are in', shortcuts=['R'], action=this_room,
                               help_text=HELP['this_room']))
        menu.add_item(MenuItem(text='Another room', shortcuts=['O'], action=another_room,
                               help_text=HELP['other_room']))
        menu.add_item(MenuItem(text='All scenery', shortcuts=['A'], action=all_scenery,
                               help_text=HELP['all'],
                               dot_leader_handler=count))
        menu.add_item(MenuItem(text='Check for mistakes', shortcuts=['C'], action=check,
                               help_text=HELP['check']))
        menu.add_item(MenuItem(text='Save', shortcuts=['S'], action=save,
                               help_text=HELP['save']))
        menu.add_item(_guide_item('main', 'New here? Start with this'))
        return menu

    while True:
        await menu_loop(ctx, build, top=True)
        if await leave_editor(ctx, drafts, save):
            return
