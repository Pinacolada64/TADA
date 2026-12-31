"""guild_hq/guildmaster.py — who holds each guild's Guildmaster job.

Rules and storage only; the menu is guild_hq/guildmaster_menu.py. This is
the first part of Ryan's guildmaster plan (12/30/26). Members voting for a
guildmaster, fixed terms and the tie-breaking duel come later.

The old guildmasters (v3.0 SPUR, GUILDMASTER.S, 1987) were players who
founded their own guild, and the guild dissolved when they resigned. Here
the three guilds always carry on:

  1. When a job is empty, staff (Admins and Dungeon Masters) are asked to
     stand in. Dungeon Masters get mail and a reminder at login.
  2. If every Dungeon Master turns it down, or nobody has stood in after
     STAFF_ANSWER_DAYS, an NPC with a random name takes the job.
  3. Staff can still take over from an NPC later.

Nothing runs on a timer. current() brings a guild's record up to date
whenever somebody looks at it, and refresh_all() does that for all three
guilds at each login.

Stored in its own file, not in guild-<key>.json: an open HQ menu holds a
copy of that file and writes it back after each choice, which would undo a
change made here in the meantime.

run/server/guildmasters.json:
  {
    "CLAW": {
      "kind":     "empty" | "npc" | "standin",
      "name":     the holder's name, '' while empty,
      "since":    when this began (ISO date and time),
      "declined": [names of staff who turned the job down, while empty]
    },
    ...
  }
"""
from __future__ import annotations

import datetime
import json
import logging
import random
from pathlib import Path
from types import SimpleNamespace

from guild_hq.state import GUILD_KEYS

log = logging.getLogger(__name__)

# How long staff have to answer before an NPC takes an empty job.
STAFF_ANSWER_DAYS = 7

EMPTY   = 'empty'
NPC     = 'npc'
STANDIN = 'standin'

GUILD_NAMES = {
    'CLAW':  'Mark of the Claw',
    'SWORD': 'Mark of the Sword',
    'FIST':  'The Iron Fist',
}

# Used when net_common.run_server_dir isn't set.
_DEFAULT_DIR = Path('run') / 'server'


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------

def _run_dir() -> Path:
    import net_common
    return Path(getattr(net_common, 'run_server_dir', None) or _DEFAULT_DIR)


def _load_all() -> dict:
    path = _run_dir() / 'guildmasters.json'
    try:
        if path.exists():
            return json.loads(path.read_text())
    except Exception:
        log.exception('Failed to load %s', path)
    return {}


def _save(guild_key: str, record: dict) -> None:
    path = _run_dir() / 'guildmasters.json'
    records = _load_all()
    records[guild_key] = record
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(records, indent=2))
    except Exception:
        log.exception('Failed to save %s', path)


def _record(kind: str, name: str = '') -> dict:
    return {
        'kind':     kind,
        'name':     name,
        'since':    datetime.datetime.now().isoformat(),
        'declined': [],
    }


def saved_characters() -> list[dict]:
    """Every saved character's data, straight from the save files."""
    found = []
    for path in sorted(_run_dir().glob('player-*.json')):
        try:
            data = json.loads(path.read_text())
        except Exception:
            log.warning('Could not read %s', path)
            continue
        if isinstance(data, dict) and data.get('name'):
            found.append(data)
    return found


# ---------------------------------------------------------------------------
# Staff
# ---------------------------------------------------------------------------

def is_staff(player) -> bool:
    """Admins and Dungeon Masters may stand in as Guildmaster."""
    from flags import PlayerFlags
    return bool(player.query_flag(PlayerFlags.ADMIN)
                or player.query_flag(PlayerFlags.DUNGEON_MASTER))


def dungeon_masters() -> list[str]:
    """Names of all saved characters with the Dungeon Master flag.

    Only Dungeon Masters get the mail about an empty job, and only their
    answers can end the wait early: most of the bot test characters are
    Admins, and they'd never answer."""
    from flags import PlayerFlags
    names = []
    for data in saved_characters():
        flag = (data.get('flags') or {}).get(PlayerFlags.DUNGEON_MASTER.value)
        # Saved as {'name': ..., 'status': bool}
        if flag.get('status') if isinstance(flag, dict) else flag:
            names.append(data['name'])
    return names


def _same(name_a: str, name_b: str) -> bool:
    return name_a.strip().lower() == name_b.strip().lower()


def has_declined(record: dict, player_name: str) -> bool:
    return any(_same(n, player_name) for n in record['declined'])


# ---------------------------------------------------------------------------
# Changing hands
# ---------------------------------------------------------------------------

def _npc_name() -> str:
    """A random name no player, bar ally or other NPC guildmaster has."""
    from base_classes import Gender
    from commands.new_player import _ally_name_taken, _generate_random_name

    taken = {data['name'].lower() for data in saved_characters()}
    taken |= {r['name'].lower() for r in _load_all().values()}
    name = ''
    for _ in range(200):
        gender = random.choice((Gender.MALE, Gender.FEMALE))
        name = _generate_random_name(SimpleNamespace(gender=gender))
        if name.lower() not in taken and not _ally_name_taken(name):
            return name
    # Nearly every name is in use; make this one different.
    return f'{name} the Elder'


def vacate(guild_key: str) -> dict:
    """Empty the job, and ask the Dungeon Masters to stand in."""
    import mail
    record = _record(EMPTY)
    _save(guild_key, record)
    for name in dungeon_masters():
        mail.add_system_message(
            name,
            f'{GUILD_NAMES[guild_key]} has no Guildmaster. Will you stand in? '
            f'To answer, visit their HQ and choose G for Guildmaster. If '
            f'nobody stands in within {STAFF_ANSWER_DAYS} days, someone else '
            f'will be found for the job.')
    return record


def appoint_npc(guild_key: str) -> dict:
    record = _record(NPC, _npc_name())
    _save(guild_key, record)
    log.info('NPC %s is now Guildmaster of %s', record['name'], guild_key)
    return record


def stand_in(guild_key: str, player_name: str) -> bool:
    """Give the job to a staff member. False if a stand-in already has it."""
    if current(guild_key)['kind'] == STANDIN:
        return False
    _save(guild_key, _record(STANDIN, player_name))
    return True


def turn_down(guild_key: str, player_name: str) -> dict:
    """Note that a staff member doesn't want an empty job. Returns the
    record, which is an NPC's if that was the last Dungeon Master's answer."""
    record = current(guild_key)
    if record['kind'] == EMPTY and not has_declined(record, player_name):
        record['declined'].append(player_name)
        _save(guild_key, record)
    return current(guild_key)


def step_down(guild_key: str, player_name: str) -> dict:
    """A stand-in gives up the job, and an NPC takes over. Staff have
    already had their chance, so they aren't asked again."""
    record = current(guild_key)
    if record['kind'] == STANDIN and _same(record['name'], player_name):
        record = appoint_npc(guild_key)
    return record


def days_left(record: dict) -> int:
    """Whole days until an NPC takes an empty job, rounded up."""
    end = (datetime.datetime.fromisoformat(record['since'])
           + datetime.timedelta(days=STAFF_ANSWER_DAYS))
    seconds = (end - datetime.datetime.now()).total_seconds()
    return max(0, -int(-seconds // 86400))


def current(guild_key: str) -> dict:
    """This guild's record, brought up to date first: a job that has never
    been recorded starts out empty, and one that has been empty too long
    goes to an NPC."""
    record = _load_all().get(guild_key)
    if record is None:
        return vacate(guild_key)
    if record['kind'] == EMPTY:
        masters = dungeon_masters()
        all_declined = bool(masters) and all(
            has_declined(record, name) for name in masters)
        if all_declined or days_left(record) == 0:
            return appoint_npc(guild_key)
    return record


def refresh_all() -> dict[str, dict]:
    """current() for all three guilds, keyed by guild."""
    return {key: current(key) for key in GUILD_KEYS}


def describe(record: dict) -> str:
    """One line for the HQ and the guildmaster menu."""
    if record['kind'] == EMPTY:
        return "The Guildmaster's chair is empty."
    if record['kind'] == STANDIN:
        return f"{record['name']} is standing in as Guildmaster."
    return f"{record['name']} is the Guildmaster."
