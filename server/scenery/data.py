"""scenery/data.py — read and check the scenery JSON files.

A mistake in a file must never stop the server from starting, so every
object is checked on its own: a bad one is logged and left out, and the
rest still load. tests/scenery/test_level_files.py fails on any problem
in the files that ship with the game.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

_SCENERY_DIR = Path(__file__).parent

# Directions a rule can use. Room.get_exit() takes the same words.
DIRECTIONS = ('north', 'east', 'south', 'west', 'up', 'down')

# What a "do" block can offer. The commands behind them are in rope.py. "get"
# and any other word is something to pick up (take.py), and "pull" and any
# other word is something to pull (pull.py).
ACTIONS = {'tie rope', 'get rope', *(f'shoot rope {way}' for way in DIRECTIONS)}

_OBJECT_KEYS = {'name', 'words', 'replaces', 'same_as', 'states'}
_STATE_KEYS = {'room', 'look', 'dark', 'on', 'do', 'mend'}
_RULE_KEYS = {'chance', 'say', 'others', 'damage', 'stop', 'become', 'fly_past', 'unless'}
_ACTION_KEYS = {'say', 'others', 'become', 'gives', 'elsewhere'}
_MEND_KEYS = {'hours', 'become'}


@dataclass
class SceneryObject:
    """One object in one room."""
    level: int
    room: int
    name: str
    words: list[str]          # what LOOK accepts, lowercase
    states: dict[str, dict]   # state name -> its "room", "look", "on", "mend"
    key: str                  # whose state this follows, e.g. "8/5/planks"
    start: str                # state it is in until something changes it
    replaces: str = ''        # sentence in the room's description it takes over
    mends: dict[str, dict] = field(default_factory=dict)   # state -> its "mend"


class SceneryError(ValueError):
    """Something in a scenery file that can't be used."""


def _check_keys(what: str, found: dict, allowed: set[str]) -> None:
    if not isinstance(found, dict):
        raise SceneryError(f'{what} must be a {{...}} block')
    unknown = sorted(set(found) - allowed)
    if unknown:
        raise SceneryError(f'{what} has unknown words: {", ".join(unknown)}')


def _check_text(what: str, found: dict, *keys: str) -> None:
    for key in keys:
        if key in found and not isinstance(found[key], str):
            raise SceneryError(f'{what}: "{key}" must be text in quotes')


def _is_number(value) -> bool:
    # bool is a kind of int in Python, but "chance": true is a mistake
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _check_rule(what: str, rule: dict, state_names) -> None:
    _check_keys(what, rule, _RULE_KEYS)
    _check_text(what, rule, 'say', 'others')
    chance = rule.get('chance', 100)
    if not _is_number(chance) or not 0 < chance <= 100:
        raise SceneryError(f'{what}: "chance" must be from 1 to 100')
    damage = rule.get('damage')
    if damage is not None:
        if (not isinstance(damage, list) or len(damage) != 2
                or not all(isinstance(n, int) for n in damage)
                or not 0 <= damage[0] <= damage[1]):
            raise SceneryError(f'{what}: "damage" must be [lowest, highest]')
    for key in ('stop', 'fly_past'):
        if not isinstance(rule.get(key, False), bool):
            raise SceneryError(f'{what}: "{key}" must be true or false')
    unless = rule.get('unless', {})
    if (not isinstance(unless, dict)
            or not all(isinstance(state, str) for state in unless.values())):
        raise SceneryError(f'{what}: "unless" must be like {{"rope": "tied"}}')
    if 'become' in rule and rule['become'] not in state_names:
        raise SceneryError(f'{what}: there is no state "{rule["become"]}"')
    if 'others' in rule:
        try:
            rule['others'].format(name='Rulan')
        except (AttributeError, KeyError, IndexError, ValueError):
            raise SceneryError(f'{what}: "others" can only use {{name}}') from None


def is_take(action: str) -> bool:
    """True for "get key" and the like, where a player ends up with an item.
    A rope is somebody's, and has rules of its own (rope.py)."""
    return action.startswith('get ') and action != 'get rope' and len(action.split()) == 2


def is_pull(action: str) -> bool:
    """True for "pull lever" and the like."""
    return action.startswith('pull ') and len(action.split()) == 2


def _check_action(what: str, action: dict, state_names, takes: bool, pulls: bool) -> None:
    _check_keys(what, action, _ACTION_KEYS)
    _check_text(what, action, 'elsewhere')
    _check_rule(what, {k: v for k, v in action.items() if k not in ('gives', 'elsewhere')},
                state_names)
    if 'elsewhere' in action and not pulls:
        raise SceneryError(f'{what} can\'t use "elsewhere"')
    if takes != isinstance(action.get('gives'), int):
        raise SceneryError(f'{what}: "gives" must be an item number' if takes
                           else f'{what} can\'t use "gives"')
    if 'become' not in action:
        raise SceneryError(f'{what} needs a "become" state')


def _check_states(what: str, states: dict, state_names, room) -> None:
    for state_name, state in states.items():
        where = f'{what}, state "{state_name}"'
        if state_name not in state_names:
            raise SceneryError(f'{where}: the object it follows has no such state')
        _check_keys(where, state, _STATE_KEYS)
        _check_text(where, state, 'room', 'look', 'dark')
        for direction, rule in (state.get('on') or {}).items():
            if direction not in DIRECTIONS:
                raise SceneryError(f'{where}: "{direction}" is not a direction')
            if not room.get_exit(direction):
                raise SceneryError(f'{where}: room #{room.number} has no exit {direction}')
            _check_rule(f'{where}, "{direction}"', rule, state_names)
        for action, rule in (state.get('do') or {}).items():
            if action not in ACTIONS and not is_take(action) and not is_pull(action):
                raise SceneryError(f'{where}: players can\'t "{action}". They can: '
                                   f'{", ".join(sorted(ACTIONS))}, or "get" or "pull" and one word')
            _check_action(f'{where}, "{action}"', rule, state_names,
                          is_take(action), is_pull(action))
        mend = state.get('mend')
        if mend is not None:
            _check_keys(f'{where}, "mend"', mend, _MEND_KEYS)
            if not _is_number(mend.get('hours')) or mend['hours'] <= 0:
                raise SceneryError(f'{where}: "mend" needs "hours" above 0')
            if mend.get('become') not in state_names:
                raise SceneryError(f'{where}: "mend" needs a "become" state')


def _build(level: int, room, raw: dict, owners: dict[str, SceneryObject]) -> SceneryObject:
    """Turn one object's JSON into a SceneryObject, or raise SceneryError.

    *owners* holds the level's objects that have their own state, by
    "room/name", for a "same_as" object to follow.
    """
    _check_keys('the object', raw, _OBJECT_KEYS)
    name = str(raw.get('name') or '').strip().lower()
    if not name:
        raise SceneryError('the object has no "name"')
    states = raw.get('states')
    if not isinstance(states, dict) or not states:
        raise SceneryError(f'"{name}" has no "states"')

    same_as = raw.get('same_as')
    if same_as:
        owner = owners.get(same_as)
        if owner is None:
            raise SceneryError(f'"{name}": there is no object "{same_as}"')
        key, start, mends, state_names = owner.key, owner.start, owner.mends, owner.states
        if any('mend' in state for state in states.values() if isinstance(state, dict)):
            raise SceneryError(f'"{name}": put "mend" on "{same_as}" instead')
    else:
        key, state_names = f'{level}/{room.number}/{name}', states
        start = next(iter(states))   # the first one written is how it starts
        mends = {}
    _check_states(f'"{name}"', states, state_names, room)
    if not same_as:
        mends = {s: state['mend'] for s, state in states.items() if state.get('mend')}

    replaces = raw.get('replaces') or ''
    if replaces and replaces not in (room.desc or ''):
        raise SceneryError(f'"{name}": the "replaces" sentence is not in the '
                           f'description of room #{room.number}')

    words = raw.get('words') or [name]
    if not isinstance(words, list):
        raise SceneryError(f'"{name}": "words" must be a list, like ["planks", "boards"]')
    words = [str(w).lower() for w in words]
    return SceneryObject(level=level, room=room.number, name=name, words=words,
                         states=states, key=key, start=start, replaces=replaces,
                         mends=mends)


def _check_unless(objects: list[SceneryObject], all_states: dict[str, dict]) -> None:
    """Every "unless" in one room has to name an object there, and one of
    its states. *all_states* holds each owner's states, by its key."""
    here = {obj.name: all_states[obj.key] for obj in objects}
    for obj in objects:
        for state in obj.states.values():
            for rule in (state.get('on') or {}).values():
                for name, wanted in (rule.get('unless') or {}).items():
                    if wanted not in here.get(name, ()):
                        raise SceneryError(f'"{obj.name}": "unless" says "{name}": "{wanted}", '
                                           "but there's no such object or state here")


def load_level(level: int, rooms: dict, raw_rooms: dict, problems: list[str] | None = None,
               *, quiet: bool = False) -> dict[tuple[int, int], list[SceneryObject]]:
    """Build one level's scenery from its parsed JSON.

    Each problem is logged, and added to *problems* if a list is given.
    *quiet* keeps them out of the log, for the editor's unfinished work.
    """
    def report(room_no, error) -> None:
        text = f'level {level} room {room_no}: {error}'
        if not quiet:
            log.warning('Scenery left out, %s', text)
        if problems is not None:
            problems.append(text)

    found: dict[tuple[int, int], list[SceneryObject]] = {}
    owners: dict[str, SceneryObject] = {}
    # Objects with their own state first, so "same_as" can name one in a
    # room further down the file.
    for following in (False, True):
        for room_no, objects in raw_rooms.items():
            for raw in objects if isinstance(objects, list) else [objects]:
                if bool(isinstance(raw, dict) and raw.get('same_as')) != following:
                    continue
                try:
                    room = rooms.get(int(room_no)) if str(room_no).isdigit() else None
                    if room is None:
                        raise SceneryError('there is no such room')
                    obj = _build(level, room, raw, owners)
                    if not following:
                        short = f'{obj.room}/{obj.name}'
                        if short in owners:
                            raise SceneryError(f'"{obj.name}" is there twice')
                        owners[short] = obj
                    found.setdefault((level, obj.room), []).append(obj)
                except SceneryError as error:
                    report(room_no, error)
                except Exception as error:   # a shape the checks didn't expect
                    report(room_no, f'could not be read ({error})')
    all_states = {obj.key: obj.states for obj in owners.values()}
    for (_, room_no), objects in list(found.items()):
        try:
            _check_unless(objects, all_states)
        except SceneryError as error:
            report(room_no, error)
            del found[(level, room_no)]
    return found


def load_scenery(game_map, directory: Path | None = None, problems: list[str] | None = None,
                 ) -> dict[tuple[int, int], list[SceneryObject]]:
    """Read level_<N>.json for every loaded level: {(level, room): [objects]}."""
    directory = directory or _SCENERY_DIR
    scenery: dict[tuple[int, int], list[SceneryObject]] = {}
    for level, rooms in (getattr(game_map, 'levels', None) or {}).items():
        path = directory / f'level_{level}.json'
        if not path.exists():
            continue
        try:
            raw_rooms = json.loads(path.read_text(encoding='utf-8'))
            if not isinstance(raw_rooms, dict):
                raise ValueError('the file must be a {...} block of room numbers')
        except (OSError, ValueError) as error:
            log.warning('Scenery file %s not loaded: %s', path, error)
            if problems is not None:
                problems.append(f'{path.name}: {error}')
            continue
        scenery.update(load_level(level, rooms, raw_rooms, problems))
    if scenery:
        log.info('Loaded %d scenery objects', sum(len(objs) for objs in scenery.values()))
    return scenery
