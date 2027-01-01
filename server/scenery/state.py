"""scenery/state.py — which objects have changed, and since when.

run/server/scenery_state.json holds only the objects that aren't in their
starting state, so broken planks stay broken after a restart:

    {"8/5/planks": {"state": "broken", "since": 1798704000.0}}

Nothing runs on a timer. An object that mends itself is checked whenever
someone sees or uses it (current_state()): if its time is up, it has
mended.
"""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path

log = logging.getLogger(__name__)


def _state_file() -> Path:
    # Looked up on every call, so tests that point run_server_dir at a
    # temporary directory never touch the live game's file.
    import net_common
    return Path(net_common.run_server_dir or Path('run') / 'server') / 'scenery_state.json'


def _load() -> dict:
    path = _state_file()
    try:
        if path.exists():
            data = json.loads(path.read_text(encoding='utf-8'))
            if isinstance(data, dict):
                return data
            log.warning('%s is not a {...} block, starting afresh', path)
    except (OSError, ValueError):
        log.exception('Failed to load scenery state')
    return {}


def _save(data: dict) -> None:
    """Write a new file and swap it in, so a crash can't leave half a file."""
    path = _state_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        new = path.with_suffix('.tmp')
        new.write_text(json.dumps(data, indent=2), encoding='utf-8')
        os.replace(new, path)
    except OSError:
        log.exception('Failed to save scenery state')


def current_state(obj) -> str:
    """The name of the state *obj* is in now, mending it first if it's due."""
    saved = _load().get(obj.key)
    if not isinstance(saved, dict):
        return obj.start
    state = saved.get('state')
    since = saved.get('since')
    mend = obj.mends.get(state)
    if mend and isinstance(since, (int, float)):
        if time.time() - since >= mend['hours'] * 3600:
            set_state(obj, mend['become'])
            return mend['become']
    return state if isinstance(state, str) else obj.start


def changed_by(obj) -> str | None:
    """Who put *obj* into the state it's in, if set_state() was told."""
    saved = _load().get(obj.key)
    return saved.get('by') if isinstance(saved, dict) else None


def set_state(obj, state: str, *, by: str | None = None) -> None:
    """Put *obj* into *state* from now on. *by* is the player responsible,
    for an object that is somebody's (a rope)."""
    data = _load()
    if state == obj.start:
        data.pop(obj.key, None)
    else:
        data[obj.key] = {'state': state, 'since': time.time()}
        if by:
            data[obj.key]['by'] = by
    _save(data)
    log.info('Scenery %s is now %s', obj.key, state)


def forget_missing_states(scenery: dict) -> None:
    """Put an object back to how it starts if the state it was in is gone,
    because somebody renamed or removed it. Without this the object would
    have no text and no rules, and would seem to vanish."""
    for objects in scenery.values():
        for obj in objects:
            # a "same_as" object needn't list every state, so ask the owner
            owns_state = obj.key == f'{obj.level}/{obj.room}/{obj.name}'
            if owns_state and current_state(obj) not in obj.states:
                set_state(obj, obj.start)
