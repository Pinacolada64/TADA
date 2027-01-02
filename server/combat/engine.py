"""combat/engine.py — Async combat loop.

Owns all I/O (ctx.send / ctx.send_room) and state mutation.
Delegates all math to resolution.py, which is pure and testable.

Entry point:

    session = CombatSession(monster_dict, room_no=ctx.client.room)
    await session.start(ctx)

    # Later, a bystander types "attack goblin":
    await session.join(bystander_ctx)

    # Player types "flee":
    fled = await session.flee(ctx)

A CombatSession is stored per room in server.active_combats so that
additional players can join mid-fight.  It is removed from that dict
when the monster dies or all players have fled/died.
"""
from __future__ import annotations

import asyncio
import logging
import random
import re
from pathlib import Path
from typing import Dict, List, Optional, TYPE_CHECKING

from combat.resolution import (
    AttackResult,
    player_attacks,
    monster_attacks,
    ally_attacks,
    flee_attempt,
    assemble_zu_zv,
    check_special_weapon,
)
from combat import lurk, tie_up
from combat.rewards import gold_from_monster, exp_per_swing
from flags import PlayerFlags
from monsters import monster_display_name
from tada_utilities import is_or_are

if TYPE_CHECKING:
    from network_context import GameContext

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _player_name(ctx: 'GameContext') -> str:
    return getattr(ctx.player, 'name', 'Someone')


# Monster-quote pools (SPUR.MISC4.S mon.ret / perm.qt): a monster picks a fixed
# quote if one is assigned (monster['quote_number']), otherwise a random one --
# aggressive taunt (1-52) normally, or a friendly greeting (61-71) if the
# player's race is thematically simpatico with the monster's alignment flag
# (Ogre/Half-Elf + an evil monster, or Pixie/Elf + a good monster).
_TAUNT_RANGE    = (1, 52)
_FRIENDLY_RANGE = (61, 71)
_FRIENDLY_EVIL_RACES = {'Ogre', 'Half-Elf'}
_FRIENDLY_GOOD_RACES = {'Pixie', 'Elf'}


def _is_friendly_encounter(ctx: 'GameContext', monster: dict) -> bool:
    """True when the player's race is thematically simpatico with the
    monster's alignment flag (Ogre/Half-Elf + an evil monster, Pixie/Elf +
    a good monster) -- SPUR's zq flag. Shared by the monster-quote greeting
    (friendly quote pool instead of a taunt) and the tactical ambush check
    below (a friendly encounter never ambushes)."""
    m_flags = monster.get('flags', {}) or {}
    race = str(getattr(ctx.player, 'char_race', '') or '')
    return bool((m_flags.get('evil') and race in _FRIENDLY_EVIL_RACES) or
                (m_flags.get('good') and race in _FRIENDLY_GOOD_RACES))


def _pick_monster_quote(ctx: 'GameContext', monster: dict) -> Optional[str]:
    """Return a monster quote string (player name substituted for '$'), or None
    if no quotes are loaded."""
    quotes = getattr(ctx.server, 'monster_quotes', None) or {}
    if not quotes:
        return None

    quote_number = monster.get('quote_number')
    if not quote_number:
        friendly = _is_friendly_encounter(ctx, monster)
        lo, hi = _FRIENDLY_RANGE if friendly else _TAUNT_RANGE
        available = [n for n in range(lo, hi + 1) if n in quotes]
        if not available:
            return None
        quote_number = random.choice(available)

    text = quotes.get(quote_number)
    if not text:
        return None
    return text.replace('$', _player_name(ctx))


# Tactical ambush (SPUR.MISC4.S "tactical"): once per encounter, before the
# first exchange, an ambush falls on a random deployment slot -- POINT 50%,
# FLANK 20%, REAR 30% (SPUR's "1111122333", a 1-10 roll read as a digit
# string). Whoever ORDER (commands/order.py) has posted there shouts a
# warning and rolls to hold; an empty slot leaves the player themself at risk.
# Slot numbers here are SPUR's own 1/2/3 (Point/Flank/Rear); translated to
# bar.ally_data.AllyPosition inside _check_tactical_ambush() (lazily
# imported there, same as every other ally lookup in this module).
_TACTICAL_SLOT_ROLL = (1, 1, 1, 1, 1, 2, 2, 3, 3, 3)
_TACTICAL_SHOUTS = {1: "To the front!", 2: "On the flank!", 3: "To the rear!"}
_TACTICAL_POSITIONS = {1: "to the front", 2: "on the flank", 3: "to the rear"}


def _weapon_class_str(weapon) -> str:
    wc = getattr(weapon, 'weapon_class', None)
    if wc is None:
        return 'hack_slash_bash'
    return wc.value if hasattr(wc, 'value') else str(wc)


def _roll_charge_first_strike(player, monster: dict) -> bool:
    """Mounted first-strike roll (skip branch SPUR.COMBAT.S m.attack):

        a = rnd.10a; a -= 4 if projectile weapon else a += 4
        eligible if a + (monster_agility * 4) < player Dexterity

    Only called on the first exchange; determines CHARGE eligibility.
    """
    from combat.resolution import _WA
    weapon  = getattr(player, 'readied_weapon', None)
    wc_str  = _weapon_class_str(weapon)
    wa      = _WA.get(wc_str.lower(), 1)
    roll    = random.randint(1, 10)
    roll    = roll - 4 if wa == 5 else roll + 4   # wa=5: projectile ("POLE WEAPON" label in source)
    roll    = max(1, roll)
    ma      = int(monster.get('to_hit', 4) or 4)
    pd      = int((getattr(player, 'stats', None) or {}).get('Dexterity', 10))
    return roll + (ma * 4) < pd


def _class_race_strs(player) -> tuple[str, str]:
    cls  = getattr(player, 'char_class', None)
    race = getattr(player, 'char_race',  None)
    cls_str  = (cls.value  if hasattr(cls,  'value') else str(cls))  if cls  else 'Fighter'
    race_str = (race.value if hasattr(race, 'value') else str(race)) if race else 'Human'
    return cls_str, race_str


def _room_ctxs(ctx: 'GameContext', exclude: Optional['GameContext'] = None) -> list['GameContext']:
    """All GameContext objects in the same room as *ctx*, optionally excluding one."""
    room_no = getattr(ctx.client, 'room', None)
    if room_no is None:
        return []
    result = []
    for client in ctx.server.clients.values():
        c_ctx = getattr(client, 'ctx', None)
        if c_ctx is None or c_ctx is exclude:
            continue
        if getattr(client, 'room', None) == room_no:
            result.append(c_ctx)
    return result


def _award_weapon_exp(ctx: 'GameContext', weapon_id: int) -> None:
    """Award one point of battle (weapon-specific) exp to player for weapon_id.

    SPUR.MISC.S:384 (`p.a3`, the monster-just-died cleanup routine) is the
    ONLY place `vp` is ever incremented in the whole source -- confirmed by
    grepping every .S file for `vp=vp+1` / `vp = vp+1`. This port
    deliberately diverges from that (Ryan's request, no SPUR precedent):
    _monster_dies() now calls this once per landed hit for every human
    attacker in the fight, not just once for whoever lands the killing
    blow -- see _award_hit_based_skill(). `ep` (general character XP,
    SPUR.COMBAT.S:103) is the per-swing counter and remains a completely
    separate variable (see _add_exp()).
    """
    try:
        ctx.player.gain_weapon_experience(weapon_id)
    except Exception:
        log.exception('_award_weapon_exp: error awarding exp to %s', _player_name(ctx))


def _award_hit_based_skill(session: 'CombatSession', b_ctx: 'GameContext') -> str:
    """Award weapon skill for every hit *b_ctx*'s player landed this fight.

    Ryan's request: weapon skill should grow for every human attacker who
    actually connected, scaled by how many blows they landed (session's
    _hits_landed), not just a flat +1 for whoever delivered the killing
    blow. Returns a "  [+N skill]" note for the amount actually gained
    (short of the requested amount once gain_weapon_experience's 99 cap is
    hit), or '' when there's nothing to award (no readied weapon, or no
    landed hits).
    """
    weapon = getattr(b_ctx.player, 'readied_weapon', None)
    weapon_id = getattr(weapon, 'id_number', None)
    if weapon_id is None:
        return ''
    hits = session._hits_landed.get(_player_name(b_ctx), 0)
    if hits <= 0:
        return ''
    key = str(weapon_id)
    before = int(getattr(b_ctx.player, 'weapon_experience', {}).get(key, 0))
    for _ in range(hits):
        _award_weapon_exp(b_ctx, weapon_id)
    after = int(b_ctx.player.weapon_experience.get(key, before))
    gained = after - before
    return f'  [+{gained} skill]' if gained > 0 else ''


async def _add_exp(ctx: 'GameContext', amount: int) -> None:
    """Add experience points; announce level-up if threshold crossed.

    SPUR.COMBAT.S line 9: if ep>(999+(xp*100)) xp=xp+1:ep=1:gosub lvl.msg
    Threshold grows by 100 per level, so level N requires 999+(N×100) to advance.
    """
    player = ctx.player
    player.experience = int(getattr(player, 'experience', 0) or 0) + amount
    player.unsaved_changes = True
    level = int(getattr(player, 'xp_level', 1) or 1)
    if player.experience > 999 + level * 100:
        player.xp_level    = level + 1
        player.experience  = 1
        player.unsaved_changes = True
        log.info('level_up: %s is now level %d', _player_name(ctx), player.xp_level)
        await ctx.send(f'Congratulations!  You are now a Level {player.xp_level} player!')


def _record_statue(monster_name: str, player_name: str) -> None:
    """Append player_name to a per-monster memorial file (SPUR.MISC6.S `statue`
    subroutine): dy$=dx$+m$ (stripping a leading "THE "), one victim name
    appended per line, never cleared. No I/O errors should interrupt combat,
    so failures are logged and swallowed.
    """
    try:
        import net_common
        base = getattr(net_common, 'run_server_dir', None) or Path('./run/server')
        base = Path(base)
        statues_dir = base / 'statues'
        statues_dir.mkdir(parents=True, exist_ok=True)

        name = monster_name.strip()
        if name.upper().startswith('THE '):
            name = name[4:]
        safe_name = re.sub(r'[^A-Za-z0-9 _-]', '', name).strip() or 'unknown'

        path = statues_dir / f'{safe_name}.txt'
        with open(path, 'a') as f:
            f.write(f'{player_name}\n')
    except Exception:
        log.exception('_record_statue: failed to record %s petrified by %s', player_name, monster_name)


def first_statue_victim(monster_name: str) -> Optional[str]:
    """Return the first (oldest) name in *monster_name*'s memorial file, or
    None if it has none yet.

    SPUR.MAIN.S's `statue` subroutine (called from ply.locD:386 whenever a
    petrify monster is present in the room, alive or dead --
    `if (mw>0) or (md>0) then if instr("#",wy$) ... gosub statue`):
    `open #1, dy$:input #1,dy$:close` reads just the *first line* of the
    same per-monster memorial file _record_statue() writes, and shows it
    as "There is a statue of {name} here!" room dressing. Not a separate
    corpse/room-object system -- just a display of that monster's oldest
    victim, reusing the memorial file wherever the monster happens to be.
    """
    try:
        import net_common
        base = getattr(net_common, 'run_server_dir', None) or Path('./run/server')
        base = Path(base)

        name = monster_name.strip()
        if name.upper().startswith('THE '):
            name = name[4:]
        safe_name = re.sub(r'[^A-Za-z0-9 _-]', '', name).strip() or 'unknown'

        path = base / 'statues' / f'{safe_name}.txt'
        if not path.exists():
            return None
        with open(path) as f:
            first_line = f.readline().strip()
        return first_line or None
    except Exception:
        log.exception('first_statue_victim: failed to read memorial for %s', monster_name)
        return None


def load_all_statues() -> Dict[str, List[str]]:
    """Load every per-monster memorial file in <run_server_dir>/statues/ at
    once, returning {monster_name: [victim, victim, ...]} (file order, i.e.
    oldest victim first -- matches first_statue_victim()'s "first line").

    Used at server startup (simple_server.Server._load_game_data() ->
    self.statues) so admin tooling (commands/logs.py's `LOGS #STATUES`)
    can list the whole hall of statues without re-scanning the directory
    per request. _record_statue()/first_statue_victim() still read/write
    the files directly during combat -- this is a read-only snapshot for
    display, not the source of truth, so it can go stale until the next
    restart if new statues are carved mid-session.
    """
    statues: Dict[str, List[str]] = {}
    try:
        import net_common
        base = getattr(net_common, 'run_server_dir', None) or Path('./run/server')
        statues_dir = Path(base) / 'statues'
        if not statues_dir.is_dir():
            return statues
        for path in sorted(statues_dir.glob('*.txt')):
            try:
                victims = [line.strip() for line in path.read_text().splitlines() if line.strip()]
            except OSError:
                continue
            if victims:
                statues[path.stem] = victims
    except Exception:
        log.exception('load_all_statues: failed to load statue memorials')
    return statues


def _apply_dex_change(player, delta: int) -> None:
    """Apply a DEX adjustment capped at [0, 25] (SPUR pd stat).  No I/O."""
    try:
        stats   = getattr(player, 'stats', None) or {}
        current = int(stats.get('Dexterity', 10) or 10)
        new_val = max(0, min(25, current + delta))
        if new_val != current:
            player.stats['Dexterity'] = new_val
            player.unsaved_changes = True
    except Exception:
        log.exception('_apply_dex_change: failed (delta=%d)', delta)


# New players get one turn's grace (not in SPUR; Ryan's call after an alpha
# tester's guest was killed by the first blow of their first fight). 10 hit
# points is what a player wakes up with after dying (simple_server.py's
# _player_dies()), so a level 1 player at 10 or more counts as unhurt.
_ROOKIE_HP = 10
_ROOKIE_SPARED_MSG = '|yellow|You stagger, barely alive!|reset|'


def _is_unhurt_rookie(player) -> bool:
    return (int(getattr(player, 'xp_level', 1) or 1) <= 1
            and int(getattr(player, 'hit_points', 0) or 0) >= _ROOKIE_HP)


def _spare_rookie(player, result) -> None:
    """Cap *result* in place so the player is left with at least 1 hit point.

    For a player already down to 1 this turn, the swing becomes a miss."""
    hp    = int(getattr(player, 'hit_points', 1) or 1)
    total = result.damage + result.fire_damage
    if not result.hit or total < hp:
        return
    if hp <= 1:
        result.hit = False
        result.damage = result.fire_damage = result.strength_lost = 0
        if result.spell_cast:
            result.spell_cast = None    # so it's told as a plain miss
        return
    result.damage        = max(0, min(result.damage, hp - 1))
    result.fire_damage   = hp - 1 - result.damage
    result.rookie_spared = True
    if result.spell_cast == 'destroy':
        # monster_spells.py has already put the number into words.
        result.cast_narration = [*result.cast_narration[:-1],
                                 f'Zap! You take {result.damage} hits!']


def _survival_warnings(player) -> list[str]:
    """Return hunger/thirst/faint warnings to display each combat round.

    SPUR.COMBAT.S lines 21-25 (shown each trip through advent):
      pe<7 → thirsty; pe<4 → very thirsty
      ps<7 → hungry;  ps<4 → very hungry
      (pe<3) or (ps<3) → becoming faint
    """
    food  = int(getattr(player, 'food',  20) or 20)
    drink = int(getattr(player, 'drink', 20) or 20)
    msgs: list[str] = []
    if drink < 7:
        msgs.append('You are thirsty.' + ('  VERY THIRSTY!' if drink < 4 else ''))
    if food < 7:
        msgs.append('You are hungry.' + ('  VERY HUNGRY!' if food < 4 else ''))
    if food < 3 or drink < 3:
        msgs.append('You are becoming faint!')
    return msgs


def _record_kill(player, monster: dict) -> None:
    """Append the monster ID to player.kill_log -- one entry per kill, not
    deduplicated (killing the same monster type 3 times over a career counts
    3 times); player.monsters_killed, a @property, is len(kill_log), the
    kill-count stat.

    Also appends to player.dead_monsters, this port's "have I fought this
    one before" gate (re-encounter/examine/teleport/charm eligibility,
    cleared by bar/zelda.py's Resurrect Monsters) -- EXCEPT for monsters
    flagged re_animates, which are deliberately never added there
    (SPUR.COMBAT.S:198 skips adding them to xm$ for the same reason: they
    stay eligible for a full re-encounter instead of being treated as
    permanently dead). Callers that want "have I fought this one before"
    should test `mid in player.dead_monsters` directly."""
    mid = monster.get('number') or monster.get('id_number') or monster.get('id')
    if mid is None:
        return
    kl = getattr(player, 'kill_log', None)
    if isinstance(kl, list):
        kl.append(mid)
        player.unsaved_changes = True
    if not (monster.get('flags', {}) or {}).get('re_animates'):
        dm = getattr(player, 'dead_monsters', None)
        if isinstance(dm, list):
            dm.append(mid)
            player.unsaved_changes = True


def monster_gone_for(player, monster_no, *, level: int, room_no) -> Optional[str]:
    """Is the room's monster *monster_no* already dealt with, for *player*?
    Returns 'dead', 'fled' or 'charmed', or None if it's still there to
    fight. room.monster is shared, but whether it's dead is per player
    (dead_monsters etc.), so ATTACK/LURK must check this before opening a
    fresh CombatSession -- each session fights its own full-HP copy.

    'dead' also covers a re_animates kill in this same room visit
    (player.slain_here): those never go into dead_monsters (see
    _record_kill()), but SPUR still shows "YOU SEE A DEAD m$" (md=1) until
    the player leaves; it re-animates on re-entry (rd.mons runs again).
    """
    if monster_no is None:
        return None
    if (monster_no in (getattr(player, 'dead_monsters', None) or [])
            or getattr(player, 'slain_here', None) == (int(level), int(room_no), monster_no)):
        return 'dead'
    from monsters import monster_has_fled
    if monster_has_fled(player, monster_no, level=level, room_no=room_no):
        return 'fled'
    if monster_no in (getattr(player, 'charmed_monsters', None) or []):
        return 'charmed'
    return None


def _record_flee(player, monster: dict) -> None:
    """Mark a monster scared off by a loud weapon as tracks-only for this
    player -- SPUR's md==2 state (SPUR.COMBAT.S scare subroutine). Per-player,
    same shape as _record_kill's dead_monsters (room.monster itself is left
    untouched so other players still find the monster there)."""
    mid = monster.get('number') or monster.get('id_number') or monster.get('id')
    if mid is None:
        return
    fm = getattr(player, 'fled_monsters', None)
    if isinstance(fm, list) and mid not in fm:
        fm.append(mid)
        player.unsaved_changes = True


def _give_silver(player, amount: int) -> None:
    from base_classes import PlayerMoneyTypes
    try:
        kind = PlayerMoneyTypes.IN_HAND
        current = player.get_silver(kind)
        player.set_silver_absolute(kind, current + amount)
        player.unsaved_changes = True
    except Exception:
        log.exception('_give_silver: error giving %d silver', amount)


def _ammo_term(weapon_name: str) -> str:
    """Return the appropriate ammo noun for a weapon (singular)."""
    n = weapon_name.upper()
    if 'SLING' in n:
        return 'stone'
    if 'BLOWGUN' in n:
        return 'dart'
    if 'BOW' in n:
        return 'arrow'
    return 'bullet'


# The combat prompt's own menu choices, by first word (lowercased). An
# empty answer means Attack. Anything else goes to
# CombatSession._run_command_mid_fight(). 'l' stays LURK here even though
# LOOK also claims it as an alias -- type LOOK in full mid-fight.
_COMBAT_MENU_WORDS = {
    'a': 'a', 'att': 'a', 'attack': 'a', 'k': 'a', 'kill': 'a', 'fight': 'a',
    'c': 'c', 'charge': 'c',
    'l': 'l', 'lurk': 'l',
    'f': 'f', 'flee': 'f', 'run': 'f',
    'r': 'r',
    'x': 'x',
}

# Regular commands the combat prompt hands to the command processor
# (by canonical command name). SPUR.COMBAT.S's own prompt handled CAST
# itself (`if i$="CAST" goto lnk.msc3`) and sent everything else through
# `i$="advent3":goto lnk.main` to SPUR.MAIN.S's full command set -- USE,
# EAT, DRINK, WEAR, READY, QUIT, ... -- each landing back at `advent`,
# i.e. the monster swings again before the next prompt. TURN commands
# spend the player's action for the round the same way; FREE ones only
# look at things and re-prompt without a monster swing (SPUR was
# inconsistent here -- HELP went to advent2, LOOK to advent -- so this
# port just keeps reading your own sheet free). Everything else, notably
# movement (FLEE is the way out), is refused for free.
_COMBAT_TURN_COMMANDS = frozenset({
    'use', 'cast', 'eat', 'drink', 'wear', 'unwear', 'ready', 'unready', 'quit',
    'tie',
})
_COMBAT_FREE_COMMANDS = frozenset({'inv', 'stat', 'look', 'help'})


def lost_sight_roll(player, monster: dict, *, is_surprise: bool = False) -> bool:
    """SPUR.MAIN.S advent: `i$=str$(pc):if not instr(i$,"68") then if
    mid$(zu$,2,1)="0" goto advent4` / `z=pc*10+5:if mid$(zu$,2,1)="1"
    z=50` / `if random(100)>z zs=999` -- a Thief (pc=6, ~34%), an Assassin
    (pc=8, ~14%), or anyone wearing the Ring of Invisibility (~49%,
    overriding the class odds) may slip out of the monster's sight before
    it swings ("m$ LOST SIGHT OF YOU!"). A 'tough' monster (wy$ ".") never
    loses sight (`if instr(".",wy$) zs=0:goto advent4`), nor does one the
    player surprised (zs=997 skips the roll). Everyone else: always False.
    """
    if (monster.get('flags') or {}).get('tough') or is_surprise:
        return False
    from base_classes import PlayerClass
    char_class = getattr(player, 'char_class', None)
    if player.query_flag(PlayerFlags.RING_WORN):
        z = 50
    elif char_class == PlayerClass.THIEF:
        z = 65
    elif char_class == PlayerClass.ASSASSIN:
        z = 85
    else:
        return False
    return random.randint(0, 99) > z


def _monster_hp(monster: dict) -> int:
    # Not "strength or hit_points or 5": 0 is falsy, so a hit landing the
    # monster on exactly 0 read back as 5 HP -- it "healed" instead of
    # dying, and only an overshoot below 0 ever killed it (found by
    # tests/e2e/test_shared_monster_kill_e2e.py: a 4-HP TROLL took 20-30
    # blows). Same trap monsters.py's monster_is_alive() already avoids.
    for key in ('strength', 'hit_points'):
        value = monster.get(key)
        if value is not None:
            return int(value)
    return 5


def _set_monster_hp(monster: dict, hp: int) -> None:
    if 'strength' in monster:
        monster['strength'] = hp
    elif 'hit_points' in monster:
        monster['hit_points'] = hp


# ---------------------------------------------------------------------------
# CombatSession
# ---------------------------------------------------------------------------

class CombatSession:
    """A live fight between one or more players and a single monster.

    Lifecycle:
        session = CombatSession(monster, room_no)
        server.active_combats[room_no] = session
        await session.start(ctx)          # blocks until combat ends
        del server.active_combats[room_no]
    """

    def __init__(self, monster: dict, room_no: int):
        # Work on a copy so we don't mutate the server's monster template.
        self.monster   = dict(monster)
        self.room_no   = room_no
        self.leader    : Optional[GameContext] = None
        # All contexts that have attacked at least once this fight.
        self.attackers : list[GameContext] = []
        self._done     = asyncio.Event()
        self._lock     = asyncio.Lock()
        # How many times the monster has attacked this fight (SPUR vu).
        # Used by: STORM asserts its will (vu<6) and scare check (vu<=1).
        self._monster_attack_count = 0
        # This turn began with an unhurt level 1 player (_is_unhurt_rookie()),
        # so nothing in it may kill them. Set fresh by every _monster_turn().
        self._rookie_turn = False
        # Mounted CHARGE: whether this round's first-strike roll succeeded
        # (skip branch SPUR.COMBAT.S m.attack instr("*MNT",ys$) branch).
        # Only ever True on the first exchange (monster_attack_count == 0).
        self._charge_eligible = False
        # The mounted first-strike roll happens at most once per fight --
        # before the first prompt of a fight the player started, or on the
        # monster's opening swing of one it started (see _monster_turn()).
        self._charge_rolled = False
        # True when the monster started this fight itself on room entry
        # (encounters/monster.py's try_monster_engage(), via
        # enter_combat(monster_initiated=True)) -- SPUR.MAIN.S advent's
        # normal case, where m.attack runs before the player's very first
        # prompt. False when the player typed ATTACK/LURK on a monster that
        # hadn't engaged them, so the player's swing comes first.
        self.monster_initiated = False
        # SPUR zs=999 ("m$ LOST SIGHT OF YOU!", SPUR.MAIN.S advent): a
        # Thief, Assassin, or Ring of Invisibility wearer can slip out of
        # the monster's view. While set, the monster doesn't swing and
        # can't block a FLEE; the player's next attack clears it
        # (SPUR.COMBAT.S p.attack `if zs=999 zs=0`). See _roll_lost_sight().
        self._lost_sight = False
        # Crystal Pendant (item #82): resolved once per encounter (SPUR.MISC4.S
        # mon.set/stone, called when the monster is first set up, not per
        # round) -- if it blocks, the monster can never attempt turn-to-stone
        # for the rest of this fight. See _check_crystal_pendant().
        self._turn_to_stone_blocked = False
        # Monster spellcasting (SPUR.MISC4.S mon.cst, see
        # combat/monster_spells.py): which of 'end'/'end2'/'dest'/'dest2'
        # have already fired this encounter -- each usable once per fight
        # (twice for a ++ monster). One set per fight, mutated in place by
        # monster_attacks(spells_used=...).
        self._spells_used: set = set()
        # Tactical ambush (SPUR.MISC4.S "tactical"): set once, before the
        # first exchange, when nobody was posted in the ambushed slot and
        # the player themself got caught off guard. Consumed exactly once,
        # on the monster's first swing this fight (SPUR.COMBAT.S:31 "gosub
        # m.attack: if vz=1 ... SURPRISE ATTACK.. gosub m.attack" -- a bonus
        # monster attack). See _check_tactical_ambush().
        self._ambush_first_strike = False
        # First-strike bonus from encounters/monster.py's surprise roll
        # (SPUR.MISC4.S:85-96 -> SPUR.COMBAT.S zs=997). Set by enter_combat()
        # when the player has a matching player.pending_surprise; stays True
        # for the whole fight, same as SPUR's zs=997 is never reset mid-fight.
        self.is_surprise = False
        # Name of the ally that landed the killing blow this fight, set by
        # _ally_swings() right before it returns on a lethal hit -- read by
        # _monster_dies() so the "have slain" message credits the actual
        # killer instead of always crediting the player (Ryan's report:
        # allies getting the kill still showed "You have slain X!").
        self._killer_ally_name: Optional[str] = None
        # Landed-blow counter per participant name (player, bystander, or
        # ally), for the "(N blows landed)" note _monster_dies() appends to
        # non-expert players' kill message -- Ryan's request, no SPUR
        # precedent.
        self._hits_landed: dict = {}
        # Set each round by the main loop when the player chooses LURK
        # (SPUR.COMBAT.S vq=2) -- read by _resolve_monster_hit() to force
        # the monster's counter-attack onto an ally instead of the player.
        self._is_lurking_this_round = False
        # TIE <monster> (New in TADA, see combat/tie_up.py)
        self.tied = None               # a TiedUp while the monster's helpless
        self.times_tied = 0
        self.tie_tries: dict = {}      # name -> the monster's turn they tried on
        self.pockets_picked = False
        self.starting_strength = _monster_hp(self.monster)
        self.tie_level = 1             # the room's level, set by enter_combat()
        self.opening: Optional[str] = None   # typed for the player at the first prompt

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def start(self, ctx: 'GameContext') -> None:
        """Initiate combat and run the full turn loop for the leader."""
        self.leader = ctx
        await self._join_attacker(ctx)
        await self._run_loop(ctx)

    async def join(self, ctx: 'GameContext', is_lurking: bool = False) -> None:
        """A bystander joins mid-fight (they typed 'attack <monster>', or
        'lurk <monster>' -- see commands/lurk.py).

        Also how an already-joined bystander takes their next swing --
        commands/attack.py calls this every time a bystander re-types
        'attack', not just the first time (see AttackCommand.execute()'s
        docstring note) -- so the room-join announcement only fires once,
        on the swing where they weren't already in self.attackers.

        LURK doesn't redirect the monster's counter-attack here the way it
        does in _run_loop()/_resolve_monster_hit() -- the monster only ever
        swings back at the round leader (see monster_attacks() call sites),
        never at a bystander's join() swing, so there's nothing to redirect.
        """
        if self._done.is_set():
            await ctx.send('That monster is already dead.')
            return
        if is_lurking and not lurk.has_living_ally(ctx.player):
            await ctx.send('No allies — no LURK!')
            return
        is_new_attacker = ctx not in self.attackers
        if is_new_attacker and self.leader is not None and self.leader is not ctx:
            mname = monster_display_name(self.monster)
            await ctx.send_room(
                f'{_player_name(ctx)} joins {_player_name(self.leader)} in fighting {mname}!',
                exclude_self=True,
            )
        await self._join_attacker(ctx)

        # Druid/Ranger passive taming (TADA original, not SPUR) -- checked
        # for bystanders too, same as the leader's per-round check.
        if await self._try_class_tame(ctx):
            return

        # Bystanders fire one swing then wait; the leader's loop drives the fight.
        async with self._lock:
            if self._done.is_set():
                return
            result = None
            if is_lurking:
                if await lurk.resolve_swing(ctx):
                    result = self._swing(ctx, is_lurking=True)
            else:
                result = self._swing(ctx)
            if result is not None:
                await _add_exp(ctx, exp_per_swing())
                await self._narrate_player_swing(ctx, result, bystander=True)
                if result.hit:
                    self._record_hit(_player_name(ctx))
                if result.round_max > 0 and result.round_count is not None:
                    bystander_player = ctx.player
                    bystander_player.ammo_rounds = result.round_count
                    bystander_player.unsaved_changes = True
                    if not result.hit:
                        await self._stray_round(ctx, result.weapon_name,
                                                weapon_id=result.weapon_id)
                _set_monster_hp(self.monster, _monster_hp(self.monster) - result.damage)
                if _monster_hp(self.monster) <= 0:
                    await self._monster_dies(ctx)
                    return

            # The joining player's own party fights alongside them -- one
            # swing each per ATTACK/LURK, the same as the leader's allies get
            # each round in _run_loop(). Before, only the leader's allies
            # ever swung, so a second party's allies just stood there. (A
            # LURK whose own shot doesn't fire still sends the allies in,
            # also as in _run_loop().)
            await self._ally_swings(ctx)
            if _monster_hp(self.monster) <= 0:
                await self._monster_dies(ctx, player_killed=False)

    async def take_over(self, ctx: 'GameContext') -> None:
        """*ctx* becomes this fight's leader and runs its round loop, after
        the previous leader left (fled, died, disconnected, ...) while
        others were still fighting. Same monster, same HP -- the fight just
        carries on with a new player at the prompt, swinging first this
        round (they chose to attack). Blocks until the fight ends for them,
        like start()."""
        self.leader = ctx
        await self._join_attacker(ctx)
        await self._run_loop(ctx, resumed=True)

    async def flee(self, ctx: 'GameContext') -> bool:
        """Attempt to flee.  Returns True if the player escaped."""
        if self._done.is_set():
            return True
        room_no   = getattr(ctx.client, 'room', None)
        game_map  = getattr(ctx.server, 'game_map', None)
        room      = game_map.rooms.get(int(room_no)) if game_map and room_no else None
        # A monster that lost sight of the player (SPUR zs=999) isn't in a
        # position to block the way out. Nor is one that's tied up.
        result    = flee_attempt(ctx.player, self.monster,
                                 monster_is_following=not self._lost_sight and not self.tied,
                                 room=room)
        if result.impassable_room:
            await ctx.send("Can't flee from here.")
            return False
        if result.blocked_by_monster:
            mname = monster_display_name(self.monster, capitalize=True)
            await ctx.send(f'{mname} blocks your escape!')
            return False

        # Fleeing costs 1 energy (SPUR.COMBAT.S:76: pe=pe-1).
        player = ctx.player
        current_drink = int(getattr(player, 'drink', 0) or 0)
        player.drink = max(0, current_drink - 1)

        # Pick a random navigable exit and move the player there.
        direction = self._random_exit(ctx)
        if direction:
            await ctx.send(f'You flee {direction}!')
        else:
            await ctx.send('You manage to escape!')
        await ctx.send_room(f'{_player_name(ctx)} flees the battle!', exclude_self=True)
        self._remove_attacker(ctx)
        if not self.attackers:
            self._done.set()
        if direction:
            await ctx.server._move(ctx, direction)
        return True

    async def lasso(self, ctx: 'GameContext') -> bool:
        """Attempt to capture the monster as a mount ally (SPUR.USE.S "lasso").

        Only works against a monster whose name contains "HORSE"; requires an
        open party slot and no existing mount ally.  Returns True if captured
        (combat ends -- the horse is tamed, not killed).
        """
        if self._done.is_set():
            return False

        mname = self.monster.get('name', '')
        from monsters import monster_display_name
        from room_notices import notify
        who = getattr(ctx.player, 'name', None) or 'Someone'
        if 'HORSE' not in mname.upper():
            await ctx.send('You practice with the lasso.')
            await notify(ctx, f'{who} swings a lasso at {monster_display_name(self.monster)}.')
            return False

        from ally_events.capture_horse import mount_slot_available, capture_mount

        if not await mount_slot_available(ctx, verbose=True):
            return False

        await ctx.send('You capture the horse!')
        mount = await capture_mount(ctx, self.monster)
        if mount is None:
            return False
        await notify(ctx, f'{who} lassoes {monster_display_name(self.monster)}!')
        self._done.set()
        self._remove_attacker(ctx)
        return True

    # Per-round chance (not a guaranteed capture like LASSO): Druids and
    # Rangers, being especially attuned to animals, may simply win a wild
    # horse's trust mid-fight -- a TADA original mechanic, not from SPUR.
    async def _try_class_tame(self, ctx: 'GameContext') -> bool:
        """Give a Druid/Ranger a per-round chance to tame a wild horse
        outright, without needing LASSO. Silent no-op for any other class,
        any other monster, or if the player has no room for a new mount.
        Returns True if the horse was tamed (combat ends).
        """
        if self._done.is_set():
            return False

        mname = self.monster.get('name', '')
        if 'HORSE' not in mname.upper():
            return False

        from base_classes import PlayerClass
        player = ctx.player
        if getattr(player, 'char_class', None) not in (PlayerClass.DRUID, PlayerClass.RANGER):
            return False

        from ally_events.capture_horse import mount_slot_available, capture_mount

        if not await mount_slot_available(ctx, verbose=False):
            return False

        if random.randint(1, 100) > 15:   # 15% chance per round
            return False

        from base_classes import Gender
        title = 'mistress' if getattr(player, 'gender', None) == Gender.FEMALE else 'master'
        await ctx.send(
            f'A certain look passes between the two of you, and the horse '
            f'seems to accept you as its {title}!'
        )
        mount = await capture_mount(ctx, self.monster)
        if mount is None:
            return False
        self._done.set()
        self._remove_attacker(ctx)
        return True

    async def _check_crystal_pendant(self, ctx: 'GameContext') -> None:
        """Crystal Pendant (item #82): if the monster can cast turn-to-stone
        and the player is wearing the pendant (commands/wear.py, toggles
        PlayerFlags.PENDANT_WORN), roll once (not per-round) for whether it
        blocks that ability for the rest of this encounter.

        SPUR.MISC4.S mon.set/stone: 90% chance ("The CRYSTAL PENDANT flashes,
        preventing TURN TO STONE by <monster>!") permanently disables the
        monster's turn-to-stone for this fight; 10% chance the monster
        "happens to see" the pendant and counters it this one time (turn-to-
        stone remains possible for the rest of the fight either way).

        SPUR's own mon.set/glasses text calls this "wearing the CRYSTAL
        PENDANT" even though its underlying xi$ check is just an inventory
        membership test (SPUR had no separate equip step for this item) --
        Ryan's call to require the flag rather than mere possession, so
        WEAR is the action that actually matters instead of the protection
        silently auto-applying off a bare inventory check.
        """
        if not (self.monster.get('flags', {}) or {}).get('petrify'):
            return
        player = ctx.player
        if not player.query_flag(PlayerFlags.PENDANT_WORN):
            return

        mname = monster_display_name(self.monster)
        if random.randint(1, 10) != 5:
            self._turn_to_stone_blocked = True
            await ctx.send(f'The CRYSTAL PENDANT flashes, preventing TURN TO STONE by {mname}!')
        else:
            mname_cap = monster_display_name(self.monster, capitalize=True)
            await ctx.send([
                f'{mname_cap} happens to see you are',
                'wearing the CRYSTAL PENDANT, and',
                'quickly puts on ANTI-CRYSTAL PENDANT',
                'glasses!',
            ])

    def _current_room(self, ctx: 'GameContext'):
        """Level-aware room lookup for this session's room_no (see
        MECHANICS.md's note on game_map.rooms.get() being a level-1-only
        alias -- game_map.get_room(level, room_no) is the correct one)."""
        game_map = getattr(ctx.server, 'game_map', None)
        if not game_map or not self.room_no:
            return None
        level = int(getattr(ctx.player, 'map_level', 1) or 1)
        return game_map.get_room(level, int(self.room_no))

    async def _check_tactical_ambush(self, ctx: 'GameContext') -> None:
        """SPUR.MISC4.S "tactical": once per encounter (on room entry --
        see roll_tactical_ambush()), an ambush falls on a random deployment slot -- POINT 50%,
        FLANK 20%, REAR 30%. Whichever servant ORDER has posted there
        shouts a warning and rolls to hold (SPUR: roll vs. the servant's
        hit points); failing that roll either scares them off for good
        (10% chance) or just rattles them, but either way the player is
        caught off guard too (a bonus monster attack follows -- see
        self._ambush_first_strike). If nobody is posted in the ambushed
        slot, the player alone is at risk of being caught off guard,
        rolled against Intelligence + character level plus a flat 10%.

        Skipped entirely for a friendly encounter (SPUR's zq flag --
        same race/alignment affinity check as the monster-quote greeting,
        see _is_friendly_encounter()). An ELITE-flagged servant is immune
        ("is too clever to be caught off guard") -- SPUR checked for a
        literal "!" in the servant's name, which this port's data models
        as AllyFlags.ELITE (a "!" suffix marks an Elite ally's name).

        Skipped if the player has killed this monster number before (SPUR's
        xm$ check -- a rolling last-15-killed-this-session list there;
        this port already tracks every monster ever killed in
        player.dead_monsters, so that's the equivalent gate here). Also
        skipped if the player already scared this monster off once
        (player.fled_monsters, SPUR's md==2 state) -- same "already dealt
        with this one" gate.
        """
        from bar.ally_data import AllyFlags, AllyPosition, AllyStatus
        from bar.allies import owned_allies

        if _is_friendly_encounter(ctx, self.monster):
            return

        mid = self.monster.get('number') or self.monster.get('id_number') or self.monster.get('id')
        if mid is not None and (mid in (getattr(ctx.player, 'dead_monsters', None) or [])
                                 or mid in (getattr(ctx.player, 'fled_monsters', None) or [])):
            return

        # A mounted player's horse rolls its own, separate bolt chance on
        # every ambush (ally_events/horse_bolt.py) -- independent of
        # whether a servant is posted/deserts below, same as SPUR's
        # tactical/desert didn't have a MOUNT-aware branch at all.
        from ally_events.horse_bolt import maybe_bolt_mount
        await maybe_bolt_mount(ctx)

        slot_num = random.choice(_TACTICAL_SLOT_ROLL)
        slot = {1: AllyPosition.POINT, 2: AllyPosition.FLANK, 3: AllyPosition.REAR}[slot_num]
        shout = _TACTICAL_SHOUTS[slot_num]

        occupant = next(
            (a for a in owned_allies(ctx.player)
             if a.position == slot and a.status == AllyStatus.SERVANT
             and getattr(a, 'hit_points', 0) > 0
             and AllyFlags.MOUNT not in (a.flags or [])),
            None,
        )

        if occupant is not None:
            # SPUR.MISC4.S's tactical (skip branch): a god/goddess-tier
            # occupant (cln.ally's ">"/"+" markers) gets the "life force"
            # phrasing instead of the plain "SHOUTS" line -- see
            # encounters/monster.py's _try_ally_tactical for the matching
            # room-entry case.
            if AllyFlags.GOD in (occupant.flags or []):
                await ctx.send(f"'There seems to be a life force {_TACTICAL_POSITIONS[slot_num]},' "
                                f"mentions THE GOD {occupant.name}.")
            elif AllyFlags.GODDESS in (occupant.flags or []):
                await ctx.send(f"'There seems to be a life force {_TACTICAL_POSITIONS[slot_num]},' "
                                f"mentions THE GODDESS {occupant.name}.")
            else:
                await ctx.send(f"{occupant.name} shouts '{shout}'")
            roll = (random.randint(0, 298) // 10) - 9
            if roll > occupant.hit_points:
                if AllyFlags.ELITE in (occupant.flags or []):
                    await ctx.send(f'{occupant.name} is too clever to be caught off guard.')
                    return
                await ctx.send(f'{occupant.name} was caught off guard!')
                self._ambush_first_strike = True
                if random.randint(1, 10) == 5:
                    await self._ally_deserts(ctx, occupant)
            return

        # Nobody posted there -- flavor narration, then the player's own risk.
        await ctx.send(shout)
        roll = (random.randint(0, 298) // 10) - 9 + (slot_num * 3)
        player   = ctx.player
        intel    = int((getattr(player, 'stats', None) or {}).get('Intelligence', 10) or 10)
        xp_level = int(getattr(player, 'xp_level', 1) or 1)
        if roll > (intel + xp_level) or random.randint(1, 10) == 5:
            await ctx.send('You are caught off guard!')
            self._ambush_first_strike = True

    async def _ally_deserts(self, ctx: 'GameContext', ally) -> None:
        """Remove *ally* from the party with room-appropriate flavor text
        (SPUR.MISC4.S "desert"): a space-vacuum room (water/water_with_rocks
        flag reused on level 6+, see MECHANICS.md's "Special room traversal
        requirements") fires retros and flees; an ordinary water room swims
        away; otherwise the servant just runs away screaming.
        """
        from bar.ally_data import AllyStatus

        room = self._current_room(ctx)
        flags = getattr(room, 'flags', None) or [] if room else []
        is_water   = any(f in ('water', 'water_with_rocks') for f in flags)
        map_level  = int(getattr(ctx.player, 'map_level', 1) or 1)

        if is_water and map_level >= 6:
            verb = 'fires retros, and flees!'
        elif is_water:
            verb = 'jumps overboard and swims away!'
        else:
            verb = 'runs away screaming!'
        await ctx.send(f'{ally.name} {verb}')

        player = ctx.player
        player.party.remove(ally)
        ally.status = AllyStatus.FREE
        ally.owner  = None
        try:
            from bar.ally_data import load_allies, save_ally_roster
            master_list = load_allies()
            for a in master_list:
                if a.name == ally.name:
                    a.status = AllyStatus.FREE
                    a.owner  = None
                    break
            save_ally_roster(master_list)
        except Exception:
            log.exception('_ally_deserts: failed to sync roster for %r', ally.name)
        player.unsaved_changes = True

    def _random_exit(self, ctx: 'GameContext') -> str | None:
        """Return a random navigable exit direction from the player's current room, or None."""
        import random
        room_no = getattr(ctx.client, 'room', None)
        game_map = getattr(ctx.server, 'game_map', None)
        room = game_map.rooms.get(int(room_no)) if game_map and room_no else None
        if not room:
            return None
        exits = getattr(room, 'exits', {}) or {}
        choices = [d for d, dest in exits.items() if dest]
        return random.choice(choices) if choices else None

    # ------------------------------------------------------------------
    # Internal: turn loop
    # ------------------------------------------------------------------

    async def _run_loop(self, ctx: 'GameContext', *, resumed: bool = False) -> None:
        """Main per-leader combat loop.  Runs until monster dies, player dies, or fled.

        *resumed*: this fighter is taking over a fight already in progress
        (take_over()) -- skip the encounter intro (opening line, greeting,
        Crystal Pendant check), which already happened for this monster."""
        mname = monster_display_name(self.monster)
        player = ctx.player
        if resumed:
            await ctx.send(f'You take the lead against {mname}!')
            await ctx.send_room(f'{_player_name(ctx)} takes the lead against {mname}!',
                                exclude_self=True)
            await self._lead_rounds(ctx)
            return
        await self._intro_then_rounds(ctx)

    async def _intro_then_rounds(self, ctx: 'GameContext') -> None:
        mname = monster_display_name(self.monster)
        player = ctx.player

        if self.monster_initiated:
            mname_cap = monster_display_name(self.monster, capitalize=True)
            verb = 'attack' if is_or_are(self.monster.get('name', '')) == 'are' else 'attacks'
            await ctx.send(f'Combat begins!  {mname_cap} {verb} you!')
            await ctx.send_room(
                f'{mname_cap} {verb} {_player_name(ctx)}!',
                exclude_self=True,
            )
        else:
            await ctx.send(f'Combat begins!  You face {mname}!')
            await ctx.send_room(
                f'{_player_name(ctx)} attacks {mname}!',
                exclude_self=True,
            )

        # GUARDIAN (#103) shapeshifts to mirror the player -- not in the
        # SPUR source's own `guardian` gosub (SPUR.MISC4.S), just flavor
        # for its already-mirror-like stats (str 18, appears_unaffected).
        if self.monster.get('number') == 103:
            await ctx.send('The GUARDIAN shimmers, and takes on your appearance and weapons!')

        # Monster taunt/greeting (SPUR.MISC4.S mon.ret/perm.qt)
        if self.monster.get('flags', {}).get('has_quote'):
            quote = _pick_monster_quote(ctx, self.monster)
            if quote:
                await ctx.send(f"'{quote}'")

        # Crystal Pendant (SPUR.MISC4.S mon.set/stone) -- resolved once, here,
        # when the monster is first set up for this encounter.
        await self._check_crystal_pendant(ctx)

        # Tactical ambush (SPUR.MISC4.S "tactical") is no longer rolled
        # here: SPUR only runs it from rd.mons on room entry, so it's
        # rolled once there (roll_tactical_ambush(), called from
        # encounters/monster.py) and handed in via enter_combat(ambushed=)
        # -> self._ambush_first_strike. Rolling it again at fight start
        # doubled the ally's warning shout on every room-entry fight, and
        # re-rolled it after a surprise, which SPUR never does (`if zq=0
        # if zs=0 gosub tactical`).

        await self._lead_rounds(ctx)

    async def _lead_rounds(self, ctx: 'GameContext') -> None:
        """The per-round loop itself -- after the intro, or straight away
        for a fighter taking over (take_over())."""
        mname = monster_display_name(self.monster)
        player = ctx.player
        first_round = True
        # Set when the player's input was refused (CHARGE not available,
        # LURK with no allies) -- re-prompt without it costing a turn, so
        # the monster doesn't get a free swing off a typo.
        reprompt = False
        while not self._done.is_set():
            # ---- Druid/Ranger passive taming (TADA original, not SPUR) ----
            if not reprompt and await self._try_class_tame(ctx):
                return

            # ---- Per-round status warnings (SPUR.COMBAT.S lines 21-25, 88) ----
            hp = getattr(player, 'hit_points', 1)
            if hp < 9:
                await ctx.send('[+] HP DANGEROUSLY LOW [+]  (|command|FLEE|reset| might be wiser!)')
            for warn in _survival_warnings(player):
                await ctx.send(warn)

            # Too weak to wield: low Strength forces weapon drop
            # (SPUR.COMBAT.S: if ps<4 then wr$="":print "YOU ARE TOO WEAK TO WIELD YOUR WEAPON!")
            # `is None`, not `or 10`: a Strength of 0 is falsy, and used to
            # count as 10 here -- the weakest player of all kept their weapon.
            _ps = (getattr(player, 'stats', None) or {}).get('Strength')
            _ps = int(10 if _ps is None else _ps)
            if _ps < 4 and getattr(player, 'readied_weapon', None) is not None:
                player.readied_weapon = None
                await ctx.send('You are too weak to wield your weapon!')
                if not getattr(player, 'is_expert', False):
                    await ctx.send('(|command|EAT|reset| something, or |command|REST|reset| after '
                                   'the fight, to get your strength back.)')

            # ---- Monster's turn (SPUR.COMBAT.S advent5) ----
            # SPUR's main loop runs `gosub m.attack` at the top of every
            # turn, before the player's command is even read -- so the
            # monster swings first each round, and READY, skipping a turn,
            # or a blocked FLEE all cost the player a swing from it. The
            # one exception is the opening round of a fight the player
            # started (ATTACK on a monster that hadn't engaged them): there
            # p.attack runs first and the monster's first m.attack follows.
            if (self.monster_initiated or not first_round) and not reprompt:
                if await self._monster_turn(ctx):
                    return
                if self._done.is_set():
                    break
            first_round = False
            reprompt = False

            # ---- STORM asserts its will (SPUR.COMBAT.S line 59) ----
            # Early in the fight (monster attacked fewer than 6 times), a Storm
            # weapon has a 30% chance of auto-attacking without waiting for input.
            weapon = getattr(player, 'readied_weapon', None)
            weapon_name_upper = (getattr(weapon, 'name', '') or '').upper()
            auto_attack = False
            if (self._monster_attack_count < 6
                    and 'STORM' in weapon_name_upper
                    and not self._done.is_set()):
                if random.randint(1, 10) <= 3:   # SPUR: z<4 out of rnd.10z (1-10)
                    await ctx.send(f'THE {weapon_name_upper} ASSERTS ITS WILL!!')
                    auto_attack = True

            # ---- Mounted CHARGE eligibility roll (skip branch SPUR.COMBAT.S
            # m.attack, instr("*MNT",ys$) branch) -- only checked on the
            # first exchange. Independent of whether the player then picks
            # CHARGE or a plain attack, achieving first strike here means
            # the monster doesn't get to retaliate this round (see the
            # missile/pole first-strike checks in _monster_turn()).
            # Rolled here only for a fight the player started -- in one the
            # monster started, _monster_turn() already rolled it on the
            # monster's opening swing, same as SPUR's m.attack vu=1.
            if (not self._charge_rolled and self._monster_attack_count == 0
                    and player.query_flag(PlayerFlags.MOUNTED)):
                await self._roll_mounted_first_strike(ctx)

            # ---- player prompt (skipped if weapon auto-attacked) ----
            is_charge = False
            is_lurking = False
            if not auto_attack:
                charge_opt = '  [C]harge' if self._charge_eligible else ''
                # Options go in the preamble, not the prompt line itself --
                # with [C]harge/[R]eady/e[X]it all present the full line
                # ran past narrow screen widths (e.g. 40-column PETSCII).
                preamble = [
                    f'[A]ttack{charge_opt}  [L]urk  [F]lee  [R]eady  e[X]it  ({player.return_key}: Attack)',
                    f'(HP:{getattr(player, "hit_points", "?")}'
                    f'  {mname} HP:{_monster_hp(self.monster)})',
                ]
                if not getattr(player, 'is_expert', False):
                    preamble.append('(Or |command|USE|reset|, |command|CAST|reset|, '
                                    '|command|EAT|reset|, |command|DRINK|reset|, '
                                    '|command|INV|reset|...)')
                if self.opening:
                    raw, self.opening = self.opening, None
                else:
                    raw = await ctx.prompt('Command', preamble_lines=preamble)
                if raw is None:
                    # Client disconnected mid-fight (or sent bye): out of the
                    # fight, which goes on for anyone else still in it.
                    self._leave_fight(ctx)
                    break
                text = raw.strip()
                word = text.split()[0].lower() if text else 'a'
                cmd = _COMBAT_MENU_WORDS.get(word)
                if self._done.is_set():
                    # Somebody else finished the fight while this prompt was
                    # waiting, so it's an ordinary command now. It used to be
                    # refused: "You can't do that in the middle of a fight!"
                    if cmd is None:
                        ctx.typed_ahead = text
                    else:
                        await ctx.send('The fight is already over.')
                    return
                if cmd is None:
                    # Not a combat-menu choice -- maybe a regular command
                    # (USE a potion, CAST a spell, ...), see
                    # _run_command_mid_fight().
                    outcome = await self._run_command_mid_fight(ctx, text)
                    if outcome == 'ended':
                        return
                    if outcome == 'free':
                        reprompt = True
                    continue
                if cmd == 'c' and not self._charge_eligible:
                    await ctx.send('You can not CHARGE now.')
                    reprompt = True
                    continue
                # LURK (SPUR.COMBAT.S:82 "NO ALLIES - NO LURK!") -- refused
                # and re-prompted, same as an ineligible CHARGE, rather than
                # spending the round.
                if cmd == 'l' and not lurk.has_living_ally(player):
                    await ctx.send('No allies — no LURK!')
                    reprompt = True
                    continue
                if cmd == 'f':
                    fled = await self.flee(ctx)
                    if fled:
                        return
                    continue
                if cmd == 'r':
                    from commands.ready import ReadyCommand
                    await ReadyCommand().execute(ctx)
                    continue
                if cmd == 'x':
                    # Exit this menu for the round: no attack, no flee
                    # attempt -- just skip the turn and re-prompt. Like
                    # READY or a blocked FLEE, this still gives the monster
                    # its swing at the top of the next round.
                    continue
                is_charge = cmd == 'c'
                is_lurking = cmd == 'l'

            # Any attack (including a STORM weapon's auto-attack) brings the
            # monster's eyes back onto the player (SPUR.COMBAT.S p.attack:
            # `if zs=999 zs=0`).
            self._lost_sight = False

            # Consumed by _resolve_monster_hit()'s ally-redirect check below
            # (SPUR.COMBAT.S lurk.a) -- must survive past this round's
            # "async with self._lock" block, unlike the local is_lurking.
            self._is_lurking_this_round = is_lurking

            # Default: attack
            async with self._lock:
                if self._done.is_set():
                    break

                # LURK (SPUR.COMBAT.S:87-96, p.attack): Honor cost + the
                # fire-over-your-ally's-head/lurk-behind-your-allies branch.
                # A melee weapon, an empty ammo weapon, or a LIGHT-named
                # weapon (LIGHT SABRE) never fires -- the swing is skipped
                # entirely and only the allies attack this round.
                result = None
                if is_lurking:
                    if await lurk.resolve_swing(ctx):
                        result = self._swing(ctx, is_charge=is_charge, is_lurking=True)
                else:
                    # Player swings — +1 ep per attempt (SPUR.COMBAT.S line 103)
                    result = self._swing(ctx, is_charge=is_charge)

                if result is not None:
                    await _add_exp(ctx, exp_per_swing())
                    await self._narrate_player_swing(ctx, result)
                    if result.hit:
                        self._record_hit(_player_name(ctx))

                    # Ammo consumed this swing (SPUR.COMBAT.S:99 vn=vn-1)
                    if result.round_max > 0 and result.round_count is not None:
                        player.ammo_rounds = result.round_count
                        player.unsaved_changes = True
                        if not result.hit:
                            await self._stray_round(ctx, result.weapon_name,
                                                    weapon_id=result.weapon_id)

                    # Apply DEX improvement from a significant hit
                    if result.dex_improved:
                        _apply_dex_change(player, +1)

                    # Scare: loud weapon frightens monster away early in fight
                    # (SPUR.COMBAT.S scare subroutine, lines 423-430)
                    if result.monster_scared and not self.tied:
                        mname_scare = monster_display_name(self.monster).upper()
                        await ctx.send(
                            f'THE THUNDERING NOISE OF THE {result.weapon_name} '
                            f'SCARES {mname_scare} AWAY!'
                        )
                        await ctx.send_room(
                            f'{monster_display_name(self.monster, capitalize=True)} flees in terror from the noise!',
                            exclude_self=True,
                        )
                        # Leave tracks (SPUR md=2) for everyone who was in on
                        # this fight, same "credited" shape _monster_dies uses
                        # for dead_monsters.
                        witnesses = list(self.attackers)
                        if ctx not in witnesses:
                            witnesses.append(ctx)
                        for w_ctx in witnesses:
                            _record_flee(w_ctx.player, self.monster)
                        self._done.set()
                        self._remove_attacker(ctx)
                        return

                    # Total damage = direct + FIREBALL secondary heat
                    total_player_dmg = result.damage + result.fireball_secondary
                    _set_monster_hp(self.monster, _monster_hp(self.monster) - total_player_dmg)

                    if _monster_hp(self.monster) <= 0:
                        await self._monster_dies(ctx, player_killed=True)
                        return

                # Ally swings (party members)
                await self._ally_swings(ctx)

                if _monster_hp(self.monster) <= 0:
                    await self._monster_dies(ctx, player_killed=False)
                    return

                # Unseat check: charging risks being thrown from the saddle,
                # win or lose (skip branch SPUR.COMBAT.S unmount, reached
                # after the charge attack sequence resolves).
                if is_charge:
                    if await self._charge_unseat_check(ctx):
                        return

    async def _run_command_mid_fight(self, ctx: 'GameContext', text: str) -> str:
        """Run a regular command typed at the combat prompt (see
        _COMBAT_TURN_COMMANDS/_COMBAT_FREE_COMMANDS). Returns:

          'turn'  -- done; the round goes on to the monster's next swing
          'free'  -- re-prompt without spending the turn (an info command,
                     or a refused one)
          'ended' -- the fight is over for this player: the command killed
                     the monster (CAST/a grenade via the active session),
                     the player died, left the room (a teleport item), or
                     confirmed QUIT
        """
        processor = getattr(getattr(ctx, 'client', None), 'command_processor', None)
        command = processor.find_command(text.split()[0])[0] if processor else None
        name = getattr(command, 'name', None)
        if name not in _COMBAT_TURN_COMMANDS and name not in _COMBAT_FREE_COMMANDS:
            if command is None:
                await ctx.send('Huh?')
            else:
                await ctx.send("You can't do that in the middle of a fight! "
                               "(|command|FLEE|reset| to get away.)")
            return 'free'

        player = ctx.player
        level_before = getattr(player, 'map_level', None)
        result = await processor.process_input(text, ctx=ctx)

        if (getattr(result, 'data', None) or {}).get('quit'):
            # SPUR.MISC2.S cnf.quit clears the monster (mw=0) and leaves.
            # ctx.closing makes every later prompt return None, so the
            # main game loop unwinds straight into _player_quit()'s save.
            ctx.closing = True
            self._leave_fight(ctx)
            return 'ended'
        if self._done.is_set():
            return 'ended'
        if getattr(player, 'hit_points', 1) <= 0:
            await self._player_dies(ctx)
            return 'ended'
        if (getattr(ctx.client, 'room', None) != self.room_no
                or getattr(player, 'map_level', None) != level_before):
            self._leave_fight(ctx)
            return 'ended'
        if (getattr(result, 'data', None) or {}).get('free_turn'):
            return 'free'
        return 'free' if name in _COMBAT_FREE_COMMANDS else 'turn'

    def _leave_fight(self, ctx: 'GameContext') -> None:
        """Drop *ctx* from this fight, ending it if nobody's left (same
        bookkeeping as a successful flee())."""
        self._remove_attacker(ctx)
        if not self.attackers:
            self._done.set()

    async def _roll_mounted_first_strike(self, ctx: 'GameContext') -> bool:
        """Mounted CHARGE eligibility roll (skip branch SPUR.COMBAT.S
        m.attack, instr("*MNT",ys$) branch) -- at most once per fight.
        Success sets self._charge_eligible, offering [C]harge at the next
        prompt and skipping the monster's next swing."""
        self._charge_rolled = True
        self._charge_eligible = _roll_charge_first_strike(ctx.player, self.monster)
        if self._charge_eligible:
            # The CHARGE hint is for players still learning the commands --
            # [C]harge also shows in the prompt's option list either way.
            hint = '' if ctx.player.is_expert else ' (|command|CHARGE|reset| if you want)'
            await ctx.send(f'Mounted- you manage to get first strike!{hint}')
        else:
            await ctx.send("Mounted- oops, didn't get first strike..")
        return self._charge_eligible

    def _roll_lost_sight(self, player) -> bool:
        """Once per round, before the monster swings: has it lost sight of
        the player (lost_sight_roll())? Once lost, it stays lost until the
        player attacks again (see _run_loop())."""
        if not self._lost_sight:
            self._lost_sight = lost_sight_roll(player, self.monster, is_surprise=self.is_surprise)
        return self._lost_sight

    async def _monster_turn(self, ctx: 'GameContext') -> bool:
        """The monster's swing for this round (SPUR.COMBAT.S m.attack, run
        from advent5 at the top of every turn, before the player's prompt).

        Returns True if the fight ended (player killed, petrified, or
        teleported away) -- the caller just returns. Otherwise the round
        continues on to the player's prompt.

        Skipped entirely, with no swing, when:
          - the monster lost sight of the player (_roll_lost_sight());
          - it's the monster's very first swing of the fight
            (SPUR vu=1) and the player wins first strike: CHARGE
            eligibility already rolled in a player-started fight, a
            mounted roll, a loaded missile weapon, or a pole weapon roll.
            Skip branch SPUR.COMBAT.S m.attack bypasses all of these when
            the player was caught off guard (`if ((vu>1) or (vz=1)) goto
            vu>1`) -- an ambush can't be out-drawn.
        """
        player = ctx.player
        async with self._lock:
            if self._done.is_set():
                return False

            # CHARGE eligibility only lasts for the one prompt it was
            # offered at -- consumed here, at the next monster turn.
            charge_first_strike = self._charge_eligible
            self._charge_eligible = False

            if await tie_up.sits_out_turn(ctx, self):
                return False

            # Judged once, before the first swing, so that an ambush or
            # double attack in the same turn can't finish them off either.
            self._rookie_turn = _is_unhurt_rookie(player)

            mname_cap = monster_display_name(self.monster, capitalize=True)
            if self._roll_lost_sight(player):
                await ctx.send(f'{mname_cap} lost sight of you!')
                return False

            first_swing = self._monster_attack_count == 0
            if first_swing and not self._ambush_first_strike:
                # Mounted first strike achieved at a player-started
                # fight's opening prompt (see the CHARGE eligibility roll
                # in _run_loop()) -- the monster's swing is skipped
                # regardless of whether the player chose CHARGE or a plain
                # attack (SPUR.COMBAT.S m.attack: achieving first strike
                # `return`s before the real attack).
                if charge_first_strike:
                    self._monster_attack_count += 1
                    return False

                # Mounted first strike on the monster's own opening swing
                # (a fight it started): the roll happens here instead, and
                # success offers [C]harge at the prompt that follows.
                if not self._charge_rolled and player.query_flag(PlayerFlags.MOUNTED):
                    if await self._roll_mounted_first_strike(ctx):
                        self._monster_attack_count += 1
                        return False

                # Missile first strike: if ammo is loaded and monster hasn't
                # attacked yet, player's opening shot counts as first strike
                # and the monster skips its swing this round (SPUR.COMBAT.S:219
                # -- `if vu=1 if vn>0 if vz<>1 if zs<>997 if not
                # instr("LIGHT",wr$)`: not after a surprise, and never for a
                # LIGHT SABRE-style energy weapon).
                weapon_name = (getattr(getattr(player, 'readied_weapon', None), 'name', '') or '').upper()
                if (int(getattr(player, 'ammo_rounds', 0) or 0) > 0
                        and not self.is_surprise
                        and 'LIGHT' not in weapon_name):
                    await ctx.send('MISSILE: FIRST STRIKE!')
                    self._monster_attack_count += 1
                    return False

                # Pole weapon first strike: chance to outreach monster on the
                # first exchange. Roll + (monster agility × 3) + 2 < player DEX
                # → first strike; otherwise monster still swings (SPUR.COMBAT.S:221).
                _pw = getattr(player, 'readied_weapon', None)
                _wc = getattr(_pw, 'weapon_class', None)
                _wc_val = (_wc.value if hasattr(_wc, 'value') else str(_wc)).lower()
                if _wc_val == 'pole/range':
                    _ma  = int(self.monster.get('to_hit', 4) or 4)
                    _pd  = int((getattr(player, 'stats', None) or {}).get('Dexterity', 10))
                    _roll = random.randint(1, 10)
                    # await ctx.send('POLE WEAPON: ', end='')
                    if _roll + (_ma * 3) + 2 < _pd:
                        await ctx.send('Pole weapon: you manage to get first strike!')
                        self._monster_attack_count += 1
                        return False
                    else:
                        await ctx.send("OOPS, DIDN'T GET FIRST STRIKE..")

            # Monster swings back at leader
            was_first_monster_attack = self._monster_attack_count == 0

            # SPUR.COMBAT.S m.attack: `if zs=997 print m$ IS/ARE FURIOUS`
            # -- a monster the player surprised (encounters/monster.py's
            # _try_surprise, is_surprise here) is furious every round it
            # swings back; a surprised Guild turf guard (#65/66/67) also
            # calls for backup the first time (SPUR's mad.gd -- see
            # encounters/turf_guards.py).
            if self.is_surprise:
                mname_f = monster_display_name(self.monster, capitalize=True)
                verb = 'are' if self.monster.get('name', '')[-1:].upper() == 'S' else 'is'
                await ctx.send(f'{mname_f} {verb} furious!')
                from encounters.turf_guards import try_call_reinforcements
                await try_call_reinforcements(ctx, self.monster)

            m_result = monster_attacks(self.monster, player,
                                       stone_blocked=self._turn_to_stone_blocked,
                                       spells_used=self._spells_used)

            # Monster spellcasting teleport (SPUR.MISC4.S mon.cst,
            # ++-only): ends the fight outright, ahead of the normal
            # hit/miss resolution below.
            if m_result.spell_cast == 'teleport':
                await self._monster_teleports_player(ctx, m_result)
                return True

            # Turn to stone (SPUR.COMBAT.S "medusa" section): replaces the
            # rest of the monster's attack this round entirely.
            if m_result.turn_to_stone_attempted:
                mname_ts = monster_display_name(self.monster, capitalize=True)
                await ctx.send(f'{mname_ts} CASTS TURN TO STONE ON YOU!')
                if m_result.turned_to_stone:
                    await self._player_petrified(ctx)
                    return True
                await ctx.send('...IT FAILED!')
                self._monster_attack_count += 1
                return False

            # Druid regeneration: when nearly dead, 10% chance to heal
            # instead of taking damage (SPUR.COMBAT.S lines 204-207:
            # pc=2, (hp+a)<30, rnd.10z z=5 → "YO! YOU REGENERATE HIT POINTS!")
            # Not applicable to a monster spellcasting Destroy hit --
            # SPUR.MISC4.S's destroy branch applies hp=hp-z directly
            # and exits (pop:goto c.return) without ever reaching this
            # check, which lives entirely inside the normal medusa/
            # dragon swing-resolution section mon.cst bypasses.
            druid_regen = False
            if m_result.hit and m_result.damage > 0 and not m_result.spell_cast:
                try:
                    from base_classes import PlayerClass
                    hp_now = int(getattr(player, 'hit_points', 1) or 1)
                    if (getattr(player, 'char_class', None) == PlayerClass.DRUID
                            and (hp_now + m_result.damage) < 30
                            and random.randint(1, 10) == 5):
                        druid_regen = True
                except Exception:
                    pass

            if druid_regen:
                hp_now = int(getattr(player, 'hit_points', 1) or 1)
                player.hit_points = hp_now + m_result.damage
                player.unsaved_changes = True
                await ctx.send('YO!  YOU REGENERATE HIT POINTS!')
            else:
                if await self._resolve_monster_hit(ctx, m_result):
                    return True

            self._monster_attack_count += 1

            # Tactical ambush bonus attack (SPUR.COMBAT.S:31 "gosub
            # m.attack: if vz=1 ... SURPRISE ATTACK.. gosub m.attack"):
            # the pre-combat ambush check caught the player off guard --
            # the monster gets one immediate extra swing, but only on
            # its very first attack of the fight.
            if was_first_monster_attack and self._ambush_first_strike:
                self._ambush_first_strike = False
                await ctx.send('Surprise attack..')
                m_result_ambush = monster_attacks(self.monster, player,
                                                   stone_blocked=self._turn_to_stone_blocked,
                                                   spells_used=self._spells_used)
                if m_result_ambush.spell_cast == 'teleport':
                    await self._monster_teleports_player(ctx, m_result_ambush)
                    return True
                if m_result_ambush.turn_to_stone_attempted:
                    mname_ts3 = monster_display_name(self.monster, capitalize=True)
                    await ctx.send(f'{mname_ts3} CASTS TURN TO STONE ON YOU!')
                    if m_result_ambush.turned_to_stone:
                        await self._player_petrified(ctx)
                        return True
                    await ctx.send('...IT FAILED!')
                elif await self._resolve_monster_hit(ctx, m_result_ambush):
                    return True
                self._monster_attack_count += 1

            # Double attack: some monsters swing twice per round (SPUR: ] flag, 40%)
            # (SPUR.COMBAT.S: if instr("]",wy$) rnd.10a: if a<5 → DOUBLE ATTACK!)
            m_flags = self.monster.get('flags', {}) or {}
            if (m_flags.get('double_attacks')
                    and random.randint(1, 10) <= 4
                    and not self._done.is_set()):
                m_result2 = monster_attacks(self.monster, player,
                                            stone_blocked=self._turn_to_stone_blocked,
                                            spells_used=self._spells_used)
                if m_result2.spell_cast == 'teleport':
                    await self._monster_teleports_player(ctx, m_result2)
                    return True
                await ctx.send('DOUBLE ATTACK!')
                if m_result2.turn_to_stone_attempted:
                    mname_ts2 = monster_display_name(self.monster, capitalize=True)
                    await ctx.send(f'{mname_ts2} CASTS TURN TO STONE ON YOU!')
                    if m_result2.turned_to_stone:
                        await self._player_petrified(ctx)
                        return True
                    await ctx.send('...IT FAILED!')
                elif await self._resolve_monster_hit(ctx, m_result2):
                    return True
                self._monster_attack_count += 1

            if getattr(player, 'hit_points', 1) <= 0:
                await self._player_dies(ctx)
                return True
            return False

    # ------------------------------------------------------------------
    # Internal: single swing
    # ------------------------------------------------------------------

    def _swing(self, ctx: 'GameContext', is_charge: bool = False,
               is_lurking: bool = False) -> AttackResult:
        """Compute one player attack swing."""
        player  = ctx.player
        weapon  = getattr(player, 'readied_weapon', None)
        cls_str, race_str = _class_race_strs(player)
        class_to_hit = class_damage = 0
        if weapon:
            try:
                from item_system import weapon_bonus
                class_to_hit, class_damage = weapon_bonus(weapon, cls_str, race_str)
            except Exception:
                pass
        # Storm servant bonus: +2 to skill/damage granted when player readied this
        # STORM weapon and it accepted them (SPUR.WEAPON.S spec5 servant path).
        sb = getattr(player, 'storm_servant_bonus', None)
        if sb:
            class_to_hit += sb[0]
            class_damage  += sb[1]
        # POTION OF SKILL: +4 to-hit until the player next READYs a weapon
        # (SPUR.SUB.S potion subroutine, "OF SKILL" branch).
        class_to_hit += getattr(player, 'skill_potion_bonus', None) or 0
        weapons_data = getattr(ctx.server, 'weapons', None) or []
        result = player_attacks(
            player, weapon, self.monster,
            class_to_hit=class_to_hit,
            class_damage=class_damage,
            weapons_data=weapons_data,
            monster_attack_count=self._monster_attack_count,
            is_mounted=player.query_flag(PlayerFlags.MOUNTED),
            is_charge=is_charge,
            is_surprise=self.is_surprise,
            is_lurking=is_lurking,
        )
        tie_up.strike(ctx, self, result)
        return result

    def _record_hit(self, name: str) -> None:
        """Bump *name*'s landed-blow count for this fight (see _hits_landed)."""
        self._hits_landed[name] = self._hits_landed.get(name, 0) + 1

    # ------------------------------------------------------------------
    # Internal: ally swings
    # ------------------------------------------------------------------

    async def _ally_swings(self, ctx: 'GameContext') -> None:
        """Each live ally in the player's party attacks the monster once."""
        try:
            from bar.ally_data import Ally, AllyFlags, AllyStatus
        except ImportError:
            return

        party = getattr(ctx.player, 'party', None)
        if not party:
            return

        for member in party:
            if not isinstance(member, Ally):
                continue
            if getattr(member, 'status', None) in (AllyStatus.DEAD, AllyStatus.UNCONSCIOUS):
                continue
            hp = getattr(member, 'hit_points', 0)
            if hp <= 0:
                continue

            has_light = AllyFlags.ELITE in (member.flags or [])
            weapon = getattr(member, 'readied_weapon', None)
            result = ally_attacks(
                member.name,
                member.strength,
                self.monster,
                has_light_armor=has_light,
                weapon=weapon,
                ammo_rounds=getattr(member, 'ammo_rounds', 0),
                ammo_max=getattr(member, 'ammo_max', 0),
                ammo_damage=getattr(member, 'ammo_damage', 0),
                to_hit=getattr(member, 'to_hit', 4),
            )

            # No rounds ready -- ally can't fire this weapon (mirrors the
            # player's NO AMMO READY gate). Skips the swing entirely.
            if result.round_max > 0 and result.round_count is None:
                wn = getattr(weapon, 'name', 'weapon')
                await ctx.send(f'{member.name} has no rounds ready for the {wn}!')
                continue

            if result.round_max > 0 and result.round_count is not None:
                member.ammo_rounds = result.round_count

            sfx = f'{result.sfx}  ' if result.sfx else ''
            if result.hit:
                self._record_hit(member.name)
                dmg = result.damage
                mname = monster_display_name(self.monster)
                if dmg == 0:
                    await ctx.send(f'{sfx}{member.name} strikes {mname}, but inflicts no damage!')
                    await ctx.send_room(
                        f'{sfx}{member.name} strikes {mname}, but inflicts no damage!',
                        exclude_self=True,
                    )
                else:
                    await ctx.send(f'{sfx}{member.name} strikes for {dmg} damage!')
                    await ctx.send_room(
                        f'{sfx}{member.name} strikes {mname} for {dmg} damage!',
                        exclude_self=True,
                    )
                _set_monster_hp(self.monster, _monster_hp(self.monster) - dmg)
                if _monster_hp(self.monster) <= 0:
                    self._killer_ally_name = member.name
                    return
            else:
                await ctx.send(f'{sfx}{member.name} misses!')

    # ------------------------------------------------------------------
    # Internal: narration
    # ------------------------------------------------------------------

    async def _narrate_player_swing(
        self, ctx: 'GameContext', result: AttackResult, bystander: bool = False
    ) -> None:
        mname  = monster_display_name(self.monster)
        Mname  = monster_display_name(self.monster, capitalize=True)
        pname = _player_name(ctx)

        if result.round_max > 0 and result.round_count is None:
            wn   = result.weapon_name or 'weapon'
            term = _ammo_term(wn).upper() + 'S'
            await ctx.send(f'NO {term} READY for the {wn}!')
            await ctx.send('(Try |command|USE|reset| to load ammunition first.)')
            return
        if result.bad_weapon_choice:
            await ctx.send('(bad weapon choice)')
        if result.ease_helped:
            await ctx.send('(Ease of use helps!)')

        if result.is_charge:
            # TODO: horse sound effect here (NEIGH!!/WHINNY!/HOOFBEATS THUNDER!/
            # SNORT!) -- this is the mount's own charge flavor, independent of
            # result.sfx (the readied weapon's hit/miss sound).
            await ctx.send(f'YOU THUNDER DOWN UPON {mname}!')

        if result.instant_kill:
            msg  = f'Fire flashes from the {result.weapon_name}!  {Mname} is destroyed!'
            room = f'Fire flashes from {pname}\'s {result.weapon_name}!  {Mname} is destroyed!'
        elif result.ineffective:
            msg  = f'The {result.weapon_name} is ineffective against {mname}!'
            room = f'{pname}\'s {result.weapon_name} is ineffective against {mname}!'
        elif result.miss_over_top:
            msg  = f'You miss over the top of {mname}!'
            room = f'{pname} misses over the top of {mname}!'
        elif result.hit:
            crit = '  CRITICAL HIT!' if result.is_critical else ''
            surp = '  (Surprise!)' if result.is_surprise else ''
            sfx  = f'{result.sfx}  ' if result.sfx else ''
            if result.damage == 0:
                msg  = f'{sfx}You strike {mname}, but inflict no damage!{crit}{surp}'
                room = f'{sfx}{pname} strikes {mname}, but inflicts no damage!{crit}'
            else:
                msg  = f'{sfx}You strike {mname} for {result.damage} damage!{crit}{surp}'
                room = f'{sfx}{pname} strikes {mname} for {result.damage} damage!{crit}'
        else:
            sfx  = f'{result.sfx}  ' if result.sfx else ''
            msg  = f'{sfx}You miss {mname}.'
            room = f'{sfx}{pname} misses {mname}.'

        await ctx.send(msg)
        if bystander:
            await ctx.send_room(room, exclude_self=True)
        else:
            # Leader's send_room is already addressed to the whole room
            others = _room_ctxs(ctx, exclude=ctx)
            for other in others:
                await other.send(room)

        # FIREBALL secondary heat burst (SPUR.COMBAT.S lines 162-163)
        if result.fireball_secondary > 0:
            mname = monster_display_name(self.monster)
            await ctx.send(
                f'Secondary heat damage to {mname} +{result.fireball_secondary}!'
            )

        # DEX improvement notification (SPUR.COMBAT.S line 164)
        if result.dex_improved:
            await ctx.send('(You feel a bit more dexterous.)')

    async def _resolve_monster_hit(self, ctx: 'GameContext', result) -> bool:
        """Narrate and apply one monster swing, giving allies a death-save chance first.

        Returns True if the fight is over (a GOD/GODDESS ally whisked the
        player to safety, or a Saddled mount's death took the player down
        with it -- see _try_redirect_to_mount) and the caller should stop
        the combat loop immediately; False if the hit was narrated/applied
        as normal.

        SPUR.COMBAT.S "dragon" label: sac.ally is only tried when the
        incoming blow would drop HP to 0 or below (`if a>hp-1`).

        Monster spellcasting Destroy damage (result.spell_cast=='destroy')
        skips both the mount-redirect and ally-death-save checks below --
        SPUR.MISC4.S's destroy branch applies its damage directly
        (`hp=hp-z`) and has its own separate death handling
        (`goto lnk.msc6`), never reaching COMBAT.S's "lurk.a"/"dragon"
        mount-redirect/sac.ally section that a normal swing's damage
        flows through.
        """
        player = ctx.player
        if self._rookie_turn:
            _spare_rookie(player, result)
        if result.hit and not result.spell_cast:
            if self._is_lurking_this_round and await lurk.try_redirect_to_ally(self, ctx, result):
                return False
            if await self._try_redirect_to_mount(ctx):
                # Usually the round just continues (the player took no
                # damage, nothing else changed) -- but a Saddled mount's
                # death already called self._remove_attacker(ctx)/
                # self._done.set() to take the fallen player out of the
                # fight, and the caller needs to stop swinging at them.
                return self._done.is_set()

        hp = int(getattr(player, 'hit_points', 1) or 1)
        if result.hit and not result.spell_cast and (result.damage + result.fire_damage) >= hp:
            from ally_events import try_ally_death_save
            if await try_ally_death_save(ctx, result.damage + result.fire_damage):
                # Saved and carried out of the fight -- which goes on for
                # anyone else still in it (see _player_dies()).
                self._leave_fight(ctx)
                return True

        await self._narrate_monster_swing(ctx, result)
        self._apply_monster_damage(ctx, result)
        await self._check_compass_damage(ctx, result)
        return False

    async def _check_compass_damage(self, ctx: 'GameContext', result) -> None:
        """SPUR.COMBAT.S "druid" label (identical in master and the skip
        branch): every landed hit gives a readied compass a 5% chance
        (`gosub rnd.100a:if (a>54) and (a<60)`) of being damaged. Unlike
        USE's on/off toggle, this doesn't just deactivate it -- SPUR's
        `clr.cmps` drops the item entirely (`SPUR.MISC.S:161-164`), so the
        compass is destroyed, not merely switched off."""
        player = ctx.player
        if not result.hit or not getattr(player, 'compass_active', False):
            return
        if random.randint(1, 100) not in range(55, 60):
            return

        player.compass_active = False
        from item_system import ItemType
        inv = getattr(player, 'inventory', None)
        if inv is not None:
            for entry in inv.entries():
                if getattr(entry.item, 'type', None) == ItemType.COMPASS:
                    inv.remove(entry.item)
                    break
        player.unsaved_changes = True
        await ctx.send('Compass damaged!')

    async def _try_redirect_to_mount(self, ctx: 'GameContext') -> bool:
        """Skip branch SPUR.COMBAT.S lurk.a: a mounted player's horse can
        take a monster's hit instead of the player. Roll d10 vs monster
        agility; success redirects.

        The mount actually takes the damage now (hit_points seeded on
        capture -- see ally_events/capture_horse.py's capture_mount()),
        rolled the same way a normal monster swing's damage is (see
        combat/resolution.py's raw = ((r1+r2+r3)/3) + (8-ma), just without
        the armor/shield reductions a mount doesn't have. If that drops
        the mount to 0 HP, it collapses and the player is unmounted --
        with a Saddle on, the player goes down with it instead of just
        watching, which pulls them out of the fight entirely (removed
        from self.attackers, self._done set if no one else is still
        fighting -- see _resolve_monster_hit's caller-side check). Room
        stays the same either way -- nothing in this port relocates the
        player as a combat consequence, only a bolting mount's own
        bolt_room_no (see ally_events/horse_bolt.py). Both TADA-only, no
        SPUR precedent for a mount actually dying from this.
        """
        player = ctx.player
        if not player.query_flag(PlayerFlags.MOUNTED):
            return False

        from bar.allies import find_mount
        mount = find_mount(player)
        if mount is None:
            return False

        ma = int(self.monster.get('to_hit', 4) or 4)
        if random.randint(1, 10) >= ma:
            return False

        mname = monster_display_name(self.monster, capitalize=True)
        await ctx.send(f'{mname} attacks you, but strikes {mount.name} instead!')
        await ctx.send_room(
            f'{mname} attacks {_player_name(ctx)}, but strikes {mount.name} instead!',
            exclude_self=True,
        )

        r1, r2, r3 = random.randint(1, 10), random.randint(1, 10), random.randint(1, 10)
        dmg = max(0, int((r1 + r2 + r3) / 3 + (8 - ma)))
        mount.hit_points = max(0, (mount.hit_points or 0) - dmg)
        player.unsaved_changes = True
        if not player.is_expert:
            await ctx.send(f'(-{dmg} HP)')

        if mount.hit_points <= 0:
            from bar.ally_data import AllyFlags, AllyStatus

            mount.status = AllyStatus.DEAD
            player.clear_flag(PlayerFlags.MOUNTED)
            if AllyFlags.SADDLED in (mount.flags or []):
                from tada_utilities import PronounType, get_pronoun
                pronoun = get_pronoun(mount, PronounType.OBJECTIVE)
                await ctx.send(
                    f'...{mount.name} stumbles, taking you with {pronoun}, and falls, not moving.'
                )
                # "Not moving" means out of the fight, not just unmounted --
                # same exit idiom as flee() above: drop this ctx from
                # self.attackers, and end the session if no one else is
                # still fighting. No player-unconscious mechanic exists in
                # this port to hook into instead (HP 0 goes straight to
                # death, see _player_dies) -- this is the closest existing
                # "player is out of this fight, room unchanged" primitive.
                self._remove_attacker(ctx)
                if not self.attackers:
                    self._done.set()
            else:
                await ctx.send(f'...{mount.name} stumbles and falls, not moving.')

        return True

    async def _charge_unseat_check(self, ctx: 'GameContext') -> bool:
        """Skip branch SPUR.COMBAT.S unmount/unmount2: risk of being thrown
        from the saddle after a CHARGE, win or lose. Returns True if the
        fall killed the player (caller should stop the combat loop).

        score = d100 + HP + STR + CON + INT + EGY + DEX + (level x 3),
        plus class/race modifiers; score > 160 keeps the seat. Otherwise
        a Saddle gives one more (~40%) save roll before the player is
        thrown and takes 2-11 fall damage.
        """
        player = ctx.player
        if not player.query_flag(PlayerFlags.MOUNTED):
            return False

        from base_classes import PlayerClass, PlayerRace, PlayerStat
        stats = getattr(player, 'stats', None) or {}
        hp = int(getattr(player, 'hit_points', 1) or 1)
        score = random.randint(1, 100) + hp
        score += int(stats.get(PlayerStat.STR, 10) or 10)
        score += int(stats.get(PlayerStat.CON, 10) or 10)
        score += int(stats.get(PlayerStat.INT, 10) or 10)
        score += int(stats.get(PlayerStat.EGY, 10) or 10)
        score += int(stats.get(PlayerStat.DEX, 10) or 10)
        score += int(getattr(player, 'xp_level', 1) or 1) * 3

        char_class = getattr(player, 'char_class', None)
        char_race  = getattr(player, 'char_race', None)
        if char_class == PlayerClass.KNIGHT:
            score += 35
        if char_class == PlayerClass.PALADIN:
            score += 25
        if char_race == PlayerRace.ELF:
            score += 25
        if char_race in (PlayerRace.OGRE, PlayerRace.DWARF, PlayerRace.ORC):
            score -= 25

        if score > 160:
            await ctx.send('(You retain your mount!)')
            return False

        from bar.allies import find_mount
        from bar.ally_data import AllyFlags
        mount = find_mount(player)
        if mount is not None and AllyFlags.SADDLED in (mount.flags or []):
            if random.randint(1, 100) > 60:
                await ctx.send('The saddle saves you from being unseated!')
                return False

        await ctx.send('The jar knocks you from your mount!')
        player.clear_flag(PlayerFlags.MOUNTED)
        player.unsaved_changes = True

        # A horse that just threw its rider is already spooked -- reuse
        # the ambush-bolt mechanic (ally_events/horse_bolt.py) so it may
        # run off too, rather than standing calmly beside a rider it just
        # unseated.
        if mount is not None:
            from ally_events.horse_bolt import bolt_thrown_mount
            await bolt_thrown_mount(ctx, mount)

        fall_damage = min(random.randint(1, 10) + 1, hp)
        player.hit_points = hp - fall_damage
        player.unsaved_changes = True
        await ctx.send(f'You take {fall_damage} damage from the fall.')
        if player.hit_points <= 0:
            await self._player_dies(ctx)
            return True
        return False

    async def _narrate_monster_swing(
        self, ctx: 'GameContext', result
    ) -> None:
        mname = monster_display_name(self.monster, capitalize=True)

        if getattr(result, 'birthday_gift', False):
            await ctx.send(
                f'{mname} says, "I heard from a little birdie that it\'s your '
                f'birthday today. I\'m giving you the day off."'
            )
            await ctx.send_room(
                f'{mname} inexplicably lets {_player_name(ctx)} off the hook.',
                exclude_self=True,
            )
            return

        # Monster spellcasting (SPUR.MISC4.S mon.cst): endurance/destroy
        # replace the whole swing with their own narration instead of the
        # generic hit/miss lines. Teleport is handled separately by the
        # caller (ends the fight outright) before _resolve_monster_hit()
        # is even reached, so it never arrives here.
        if getattr(result, 'spell_cast', None) in ('endurance', 'destroy'):
            for line in result.cast_narration:
                await ctx.send(line)
            if getattr(result, 'rookie_spared', False):
                await ctx.send(_ROOKIE_SPARED_MSG)
            await ctx.send_room(
                f'{mname} channels strange energy at {_player_name(ctx)}.',
                exclude_self=True,
            )
            return

        # SPUR.MISC4.S mon.cst's own fallback (no effect left to cast this
        # encounter) has no print statement at all -- the monster's turn
        # is silently consumed by the failed cast attempt rather than
        # falling back to a normal miss/swing. See combat/monster_spells.py.
        if getattr(result, 'spell_cast', None) == 'wasted':
            return

        if not result.hit:
            await ctx.send(f'{mname} misses you.')
            await ctx.send_room(f'{mname} misses {_player_name(ctx)}.', exclude_self=True)
            return

        lines = []
        if getattr(result, 'glow_absorbed', 0):
            lines.append("|cyan|[Wizard's glow flashes]|reset|")
            # _apply_monster_damage() (called right after this) spends the
            # round -- the last one is announced here, ahead of it.
            if int(getattr(ctx.player, 'wizard_glow', None) or 0) <= 1:
                lines.append('The shimmering glow around you fades.')
        if result.shield_blocked:
            lines.append(f'Your shield absorbs {result.shield_blocked} damage.')
            if result.shield_destroyed:
                lines.append('|red|Your shield is destroyed!|reset|')
            elif result.shield_degraded:
                lines.append(f'Your shield condition drops by {result.shield_degraded}%.')
        if result.armor_blocked:
            lines.append(f'Your armor absorbs {result.armor_blocked} damage.')
            if result.armor_destroyed:
                lines.append('|red|Your armor is destroyed!|reset|')
            elif result.armor_degraded:
                lines.append(f'Your armor condition drops by {result.armor_degraded}%.')
        lines.append(f'|red|{mname} hits you for {result.damage} damage!|reset|')
        if result.poisoned:
            lines.append('|yellow|You feel a burning sensation -- you have been POISONED!|reset|')
        if result.diseased:
            lines.append('|yellow|You feel sick -- you have been DISEASED!|reset|')
        # SPUR medusa section: fire_attack flag → burn damage bypassing armor
        if result.fire_damage > 0:
            if result.fire_shield_blocked:
                lines.append('|cyan|[[ The lazer shield flashes! ]]|reset|')
            verb = 'Lazer fire' if result.fire_is_laser else 'Fire'
            lines.append(f'|red|{verb}!  You are scorched for {result.fire_damage} additional damage!|reset|')
        # SPUR & flag: experience drain
        if result.experience_drained > 0:
            lines.append(
                f'|yellow|ARRGG!  {mname}\'s attack drains you!  '
                f'(-{result.experience_drained} experience)|reset|'
            )
        # SPUR line 212: DEX reduction on a heavy hit
        if result.dex_lost:
            lines.append('(You feel a bit less dexterous.)')
        # SPUR.COMBAT.S:307: strength drain on any hit
        if result.strength_lost:
            lines.append(f'(The blow saps your strength. -{result.strength_lost} STR)')

        if getattr(result, 'rookie_spared', False):
            lines.append(_ROOKIE_SPARED_MSG)

        await ctx.send(lines)
        await ctx.send_room(
            f'{mname} hits {_player_name(ctx)} for {result.damage} damage!',
            exclude_self=True,
        )

    # ------------------------------------------------------------------
    # Internal: state mutation after outcomes
    # ------------------------------------------------------------------

    def _apply_monster_damage(self, ctx: 'GameContext', result) -> None:
        """Apply monster-attack damage and degradation to the player."""
        player = ctx.player

        # Endurance (SPUR.MISC4.S mon.cst): heals the monster itself
        # rather than damaging the player -- result.hit is False, so this
        # must be applied before the early hit-check below returns.
        if getattr(result, 'monster_heal', 0):
            _set_monster_hp(self.monster, _monster_hp(self.monster) + result.monster_heal)

        if not result.hit:
            return

        # Wizard's Glow (commands/cast.py): each blow it turns aside uses
        # up one of its rounds -- see commands/stats.py's display.
        if getattr(result, 'glow_absorbed', 0):
            rounds = int(getattr(player, 'wizard_glow', None) or 0) - 1
            player.wizard_glow = rounds if rounds > 0 else None
            player.unsaved_changes = True

        # Shield degradation -- writes to the equipped item's own
        # .condition (2026-08-08 durability redesign), not just the flat
        # player.shield mirror; destroyed removes it from inventory.
        if result.shield_blocked:
            # New mechanic (not in original SPUR): a successful block builds
            # per-item shield-block proficiency, mirroring weapon_experience.
            # See player.py's gain_shield_proficiency() / resolution.py's
            # shield_exp_bonus().
            player.gain_shield_proficiency(getattr(player, 'active_shield_id', None))
        if result.shield_destroyed or result.shield_degraded:
            from player import apply_equipment_degradation
            apply_equipment_degradation(player, 'shield', result.shield_degraded, result.shield_destroyed)
        player.unsaved_changes = True

        # Armor degradation -- same as shield, above.
        if result.armor_destroyed or result.armor_degraded:
            from player import apply_equipment_degradation
            apply_equipment_degradation(player, 'armor', result.armor_degraded, result.armor_destroyed)

        # HP loss (normal damage + fire damage which bypasses armor)
        hp = int(getattr(player, 'hit_points', 1) or 1)
        player.hit_points = hp - result.damage - result.fire_damage
        player.unsaved_changes = True

        # Experience drain (SPUR & flag): reduce player.experience
        if result.experience_drained > 0:
            ep = int(getattr(player, 'experience', 0) or 0)
            player.experience = max(1, ep - result.experience_drained)
            player.unsaved_changes = True

        # DEX reduction on a hard hit (SPUR.COMBAT.S line 212)
        if result.dex_lost:
            _apply_dex_change(player, -1)

        # Strength drain (SPUR.COMBAT.S:306 -- see resolution.py)
        if result.strength_lost:
            try:
                stats   = getattr(player, 'stats', None) or {}
                current = stats.get('Strength')
                current = int(10 if current is None else current)
                player.stats['Strength'] = max(0, current - result.strength_lost)
                player.unsaved_changes = True
            except Exception:
                log.exception('_apply_monster_damage: failed to apply strength_lost')

    async def _monster_dies(self, ctx: 'GameContext', *, player_killed: bool = True) -> None:
        """Handle monster death: rewards, records, cleanup.

        player_killed: True when the player (leader or a joining bystander)
        dealt the killing blow, False when it was self._killer_ally_name
        instead. Controls whether WIS is awarded (SPUR: if x1 goto p.a3
        skips WIS gain when x1 is set by an ally kill) -- also now used to
        credit the actual killer in the death message (Ryan's report:
        an ally landing the kill still showed "You have slain X!" to the
        owning player).
        """
        self._done.set()
        mname = monster_display_name(self.monster)

        killer_name = _player_name(ctx) if player_killed else (self._killer_ally_name or _player_name(ctx))
        hits = self._hits_landed.get(killer_name, 0)
        hits_note = ''
        if not getattr(ctx.player, 'is_expert', False) and hits:
            hits_note = f'  ({hits} blow{"s" if hits != 1 else ""} landed)'

        # Every human context that fought this monster (see the dead_monsters
        # crediting loop further down for why ctx is force-included) -- built
        # early so the killer's own skill gain can be folded into their kill
        # message below, not just the bystanders' "is slain!" notices.
        credited = list(self.attackers)
        if ctx not in credited:
            credited.append(ctx)
        # Keyed by id(): GameContext is a plain @dataclass (eq=True), which
        # makes instances unhashable -- using ctx itself as a dict key threw
        # "TypeError: unhashable type" here, aborting _monster_dies() before
        # it ever reached the Dwarf's room.monster=0 cleanup or the "You have
        # slain" message (Ryan's report: an ally-killed Dwarf stayed in the
        # room, fully healed, for the next `attack`).
        skill_notes = {id(b_ctx): _award_hit_based_skill(self, b_ctx) for b_ctx in credited}

        # Record the kill for everyone in the fight *now*, before the first
        # await below. self._done is already set, so a late ATTACK no longer
        # finds this session -- if the monster weren't already dead for the
        # attacker by then (dead_monsters / slain_here, see
        # monster_gone_for()), that ATTACK opened a second, fresh full-HP
        # fight against it. Recording it at the end of this method left a
        # window as wide as every send below plus the shadow-ally recruit's
        # Y/N prompt to the killer (found by tests/e2e/
        # test_shared_monster_kill_e2e.py: a bystander who'd joined and
        # missed re-fought the TROLL while the killer was being asked about
        # APOLLO). The "is slain!" notices still go out last.
        self._record_kill_for(credited)

        if player_killed:
            await ctx.send(f'|green|You have slain {mname}!{hits_note}{skill_notes[id(ctx)]}|reset|')
        else:
            await ctx.send(f'|green|{killer_name} has slain {mname}!{hits_note}{skill_notes[id(ctx)]}|reset|')

        # A monster flagged re_animates twitches on death (SPUR.MISC.S:391-394:
        # "<name> twitches strangely!"). SPUR also exempts it from being added
        # to xm$, the recently-killed list that gates tactical-ambush/intro
        # flavor on re-encounter (SPUR.COMBAT.S:198) -- this port's
        # dead_monsters is that same gate, and _record_kill() (below) skips
        # adding re_animates kills to it, so the monster stays re-encounterable
        # while still counting toward monsters_killed via kill_log.
        if (self.monster.get('flags', {}) or {}).get('re_animates'):
            await ctx.send('The body twitches strangely!')

        # A monster that can itself cast turn-to-stone becomes a statue upon
        # death, appropriately (SPUR.MAIN.S/SPUR.MISC.S/SPUR.MISC3.S: any
        # monster flagged "#" leaves "a statue of <name>" behind in the room --
        # too heavy to GET, examined as "made of stone, and kind of ugly").
        # Not yet persisted as a lasting room object (no corpse/room-object
        # tracking system exists in this port yet) -- flavor only for now.
        if (self.monster.get('flags', {}) or {}).get('petrify'):
            Mname = monster_display_name(self.monster, capitalize=True)
            await ctx.send(f'{Mname} turns to stone as it dies!')

        if player_killed:
            room_msg = f'{_player_name(ctx)} slays {mname}!{hits_note}{skill_notes[id(ctx)]}'
        else:
            room_msg = f"{_player_name(ctx)}'s {killer_name} slays {mname}!{hits_note}{skill_notes[id(ctx)]}"
        room_lines = [room_msg]

        # Bystanders who fought but didn't land the killing blow: broadcast
        # their own landed-blows/skill note to the room too (Ryan's request)
        # instead of it staying visible only in their own private "is
        # slain!" notice further down.
        for b_ctx in credited:
            if b_ctx is ctx:
                continue
            b_name = _player_name(b_ctx)
            b_hits = self._hits_landed.get(b_name, 0)
            if not b_hits:
                continue
            b_hits_note = ''
            if not getattr(b_ctx.player, 'is_expert', False):
                b_hits_note = f'  ({b_hits} blow{"s" if b_hits != 1 else ""} landed)'
            room_lines.append(f'{b_name} lands blows on {mname}!{b_hits_note}{skill_notes[id(b_ctx)]}')

        await ctx.send_room(*room_lines, exclude_self=True)

        # The Dwarf (encounters/dwarf.py): killing him pays out his entire
        # accumulated hoard instead of the usual random gold_from_monster()
        # roll (his monsters.json entry is flagged no_gold for that reason)
        # and skips hidden-exit reveal below (SPUR.MISC.S:385: "if m$<>
        # 'THE DWARF' goto p.a4" -- the reveal only runs past that check).
        from encounters.dwarf import MONSTER_NUMBER as _DWARF_MONSTER_NUMBER
        is_dwarf = self.monster.get('number') == _DWARF_MONSTER_NUMBER
        if is_dwarf:
            from encounters.dwarf import on_killed
            for line in await on_killed(ctx):
                await ctx.send(line)

        # STORM weapon glee on kill (SPUR.COMBAT.S line 197)
        weapon = getattr(ctx.player, 'readied_weapon', None)
        wname  = (getattr(weapon, 'name', '') or '').upper()
        if 'STORM' in wname:
            await ctx.send(f'THE {wname} SCREAMS IN GLEE!!')

        # Silver loot (probability + amount from rewards.py / SPUR.MISC.S p.a4,
        # gold_from_monster() there still named for SPUR's gold standard --
        # this port has since moved to a silver standard, see CLAUDE.md).
        # SPUR only ever paid the killer; this port splits it evenly across
        # every credited attacker (Ryan's request), same crediting set used
        # for skill/kill-log above -- any remainder from the integer
        # division goes to the killing-blow player (ctx).
        player = ctx.player
        silver = gold_from_monster(self.monster)
        if silver:
            n = len(credited)
            share = silver // n
            remainder = silver - share * n
            for b_ctx in credited:
                amount = share + (remainder if b_ctx is ctx else 0)
                if amount <= 0:
                    continue
                _give_silver(b_ctx.player, amount)
                split_note = f' (split {n} ways)' if n > 1 else ''
                await b_ctx.send(f'You find {amount} silver pieces on {mname}!{split_note}')

        # Droid/robot salvage: parts drop + energy-weapon power pak
        # recharge (SPUR.MISC.S:406-415, "no.gold"/"no.salvg" labels --
        # right after the gold roll in source order).
        from encounters.droid_salvage import apply as apply_droid_salvage
        await apply_droid_salvage(ctx, self.monster)

        # WIS improvement on solo kill (SPUR.COMBAT.S line 194):
        #   if x1 goto p.a3  ← skip WIS if ally dealt killing blow (x1 set in p.a1)
        #   if pw<12 then pw=pw+1:print "(YOU FEEL A BIT WISER)"
        if player_killed:
            pw = int((getattr(player, 'stats', None) or {}).get('Wisdom', 10))
            if pw < 12:
                player.stats['Wisdom'] = pw + 1
                player.unsaved_changes = True
                if not getattr(player, 'is_expert', False):
                    await ctx.send('(You feel a bit wiser.)')

        # Battle experience (vp, SPUR.MISC.S:384 "p.a3"): SPUR only ever
        # awards +1 to whoever lands the killing blow; this port instead
        # awards every human attacker skill scaled by their own landed hits
        # (see _award_hit_based_skill()) -- already applied above via
        # skill_notes, folded into the kill message rather than done here.

        # Ammo recovery for bows/slings/blowguns (SPUR.MISC.S:427)
        await self._recover_ammo(ctx)

        # Hidden exit reveal (SPUR.MISC.S:419-420, right after "gosub
        # rec.ammo" in the source): killing a monster in a room flagged
        # hidden_exit_east/west reveals the secret passage it was guarding.
        # Excludes the Dwarf (see is_dwarf comment above).
        if not is_dwarf:
            await self._reveal_hidden_exit(ctx)

        # A would-be recruit stepping out of the shadows to offer to join
        # (SPUR.MISC.S:423 -> SPUR.MISC2.S "servant"/"ally"), right after the
        # hidden-exit reveal in source too. Excludes the Dwarf for the same
        # reason as the reveal above (m$<>"THE DWARF" gates all of p.a4).
        if not is_dwarf:
            from encounters.monster import try_shadow_ally
            await try_shadow_ally(ctx)

        # Notify bystanders of the kill. Weapon skill (skill_notes, built
        # above) is no longer limited to whoever landed the killing blow --
        # every bystander who landed at least one hit gets their own
        # "[+N skill]" folded into their "is slain!" notice here.
        #
        # dead_monsters is different: it's not a reward, it's this port's
        # "have I already fought this one" gate (_check_tactical_ambush's
        # skip check, MECHANICS.md's equivalent of SPUR's xm$). Every player
        # who was actually in the fight -- not just whoever landed the
        # killing blow -- has genuinely already fought this monster, so
        # every one of self.attackers gets it added, not only `player`
        # (Ryan's request; no SPUR precedent, this port's own extension).
        #
        # ctx itself is included even if it's somehow not (yet) in
        # self.attackers (e.g. a grenade thrown at another room's fight via
        # commands/use.py) -- credited exactly once either way, since
        # _record_kill no longer dedupes (each kill is its own log entry).
        # (The recording itself happened up top, in _record_kill_for(), so
        # there's no window for a late ATTACK -- only the notices are here.)
        for b_ctx in credited:
            if b_ctx is ctx:
                continue
            Mname = monster_display_name(self.monster, capitalize=True)
            await b_ctx.send(f'|green|{Mname} is slain!{skill_notes[id(b_ctx)]}|reset|')

    def _record_kill_for(self, credited: list) -> None:
        """_record_kill() plus slain_here for every credited participant --
        synchronous on purpose (see _monster_dies()'s call site)."""
        mid = self.monster.get('number') or self.monster.get('id_number') or self.monster.get('id')
        for b_ctx in credited:
            _record_kill(b_ctx.player, self.monster)
            # Dead for this player until they leave the room, re_animates or
            # not (see monster_gone_for()) -- without this, a bystander's
            # ATTACK landing just after the kill opened a second, fresh
            # full-HP fight against the same monster (tools/
            # bot_epic_battle.py documented the race and worked around it).
            if mid is not None and self.room_no is not None:
                b_ctx.player.slain_here = (int(getattr(b_ctx.player, 'map_level', 1) or 1),
                                           int(self.room_no), mid)

    async def _reveal_hidden_exit(self, ctx: 'GameContext') -> None:
        """Reveal a hidden_exit_east/west room's secret passage on monster death.

        SPUR.MISC.S:419-420: unconditional for any non-Dwarf kill in a room
        whose raw name field carried the "->"/"<-" marker -- no other gate.
        The Dwarf exclusion is enforced by _monster_dies()'s caller (only
        calls this when not is_dwarf), not inside this method.
        """
        game_map = getattr(ctx.server, 'game_map', None)
        room_no  = getattr(ctx.client, 'room', None)
        if not game_map or not room_no:
            return
        level = int(getattr(ctx.player, 'map_level', 1) or 1)
        room  = game_map.get_room(level, int(room_no))
        if not room:
            return
        room_flags = getattr(room, 'flags', None) or []
        has_east = 'hidden_exit_east' in room_flags or getattr(room, 'hidden_exit_east', None) is not None
        has_west = 'hidden_exit_west' in room_flags or getattr(room, 'hidden_exit_west', None) is not None
        if has_east:
            await ctx.send('A search reveals a secret hole, east!')
        if has_west:
            await ctx.send('A search reveals a secret hole, west!')

    async def _recover_ammo(self, ctx: 'GameContext') -> None:
        """After combat, bow/sling/blowgun weapons may recover spent rounds (SPUR.MISC.S:427).

        Conditions: projectile weapon, not STORM, ammo_max >= 3, weapon name
        contains BOW/SLING/BLOWGUN.  Recovers 1–ammo_max rounds, capped at ammo_max.
        """
        player = ctx.player
        weapon = getattr(player, 'readied_weapon', None)
        if weapon is None:
            return
        wname = (getattr(weapon, 'name', '') or '').upper()
        if 'STORM' in wname:
            return
        wc     = getattr(weapon, 'weapon_class', None)
        wc_val = (wc.value if hasattr(wc, 'value') else str(wc)).lower() if wc else ''
        if wc_val != 'projectile':
            return
        ammo_max = int(getattr(player, 'ammo_max', 0) or 0)
        if ammo_max < 3:
            return
        if not any(kw in wname for kw in ('BOW', 'SLING', 'BLOWGUN')):
            return
        current = int(getattr(player, 'ammo_rounds', 0) or 0)
        recovered = random.randint(1, ammo_max)
        new_total = min(ammo_max, current + recovered)
        actual = new_total - current
        if actual > 0:
            player.ammo_rounds = new_total
            player.unsaved_changes = True
            term = _ammo_term(wname)
            noun = term + ('s' if actual != 1 else '')
            await ctx.send(f'YOU RECOVER {actual} {noun.upper()}.')

    async def _monster_teleports_player(self, ctx: 'GameContext', result) -> None:
        """Monster spellcasting teleport (combat/monster_spells.py,
        SPUR.MISC4.S mon.cst, ++-only): ends the fight outright rather
        than just removing the targeted attacker. SPUR's own
        `mf=0:mw=0:m$="":wy$=""` resets the monster entirely -- in this
        multiplayer port that means the whole encounter ends for every
        attacker, matching the precedent _monster_dies() already sets
        (one event ends the session for everyone in it), not flee()'s
        per-attacker removal. No kill rewards/records -- the monster
        isn't dead, it vanished."""
        self._done.set()
        for line in result.cast_narration:
            await ctx.send(line)
        mname = monster_display_name(self.monster)
        await ctx.send_room(
            f"{_player_name(ctx)} vanishes as {mname}'s magic crackles through the room!",
            exclude_self=True,
        )

    async def _player_dies(self, ctx: 'GameContext') -> None:
        """Handle player death during combat.

        Takes only this player out of the fight (_leave_fight()): anyone
        else still in it fights on against the same wounded monster, and
        the next of them to ATTACK/LURK takes the lead (take_over()). This
        used to end the fight outright, so their next ATTACK opened a fresh
        full-HP one."""
        self._leave_fight(ctx)
        mname = monster_display_name(self.monster)
        # TADA addition: a gendered sendoff on the closing line. Not SPUR-
        # sourced (see server/GENDER_AUDIT.md's "death message variant"
        # suggestion) -- symmetric "son"/"daughter" phrasing rather than
        # anything that reads as one gender getting a warmer send-off.
        from base_classes import Gender
        kin = 'daughter' if getattr(ctx.player, 'gender', None) == Gender.FEMALE else 'son'
        await ctx.send([
            f'|red|You have been slain by {mname}!|reset|',
            f'Your adventure ends here, {kin} of these lands. May your name be remembered.',
        ])
        await ctx.send_room(
            f'|red|{_player_name(ctx)} has been slain by {mname}!|reset|',
            exclude_self=True,
        )
        # Mark player dead (caller handles disconnect/respawn flow)
        ctx.player.hit_points = 0
        # For simple_server.py's _player_dies(), which clears it.
        ctx.killed_by = mname

    async def _player_petrified(self, ctx: 'GameContext') -> None:
        """Handle death by petrification (SPUR.MISC6.S death cause z=6).

        Unlike a normal kill, this doesn't announce "slain by" -- the flavor
        is that the player is turned to stone. Also writes a permanent
        memorial: a file named after the monster (stripped of a leading
        "THE "), one player name appended per victim, mirroring the original
        `statue` subroutine's `dy$=dx$+m$ ... print #1,n1$`.

        That memorial file is also the sole source for the in-world statue
        display -- commands/get.py's GET STATUE / commands/look.py's/
        commands/read.py's plaque text / simple_server.py's room
        description all show whoever's *first* in this monster's file
        whenever it's present in a room (SPUR.MAIN.S's `statue`
        subroutine -- see combat.engine.first_statue_victim()). No
        separate per-room registry: the same monster showing up
        elsewhere on the map displays the same statue there too, exactly
        like SPUR.

        Like _player_dies(), takes only this player out of the fight.
        """
        self._leave_fight(ctx)
        mname = monster_display_name(self.monster)
        await ctx.send([
            f'|red|...ARGG!! YOU ARE TURNED TO STONE!|reset|',
            'Your adventure ends here...',
        ])
        await ctx.send_room(
            f'|red|{_player_name(ctx)} has been turned to stone by {mname}!|reset|',
            exclude_self=True,
        )
        await ctx.send('(Carving your statue!)')
        # Memorial filename keyed on the bare monster name (matches
        # first_statue_victim()'s callers, e.g. commands/get.py) -- not
        # the article-prefixed display name above.
        _record_statue(self.monster.get('name', 'monster'), _player_name(ctx))

        ctx.player.hit_points = 0
        ctx.player.unsaved_changes = True

    # ------------------------------------------------------------------
    # Internal: participant tracking
    # ------------------------------------------------------------------

    async def _stray_round(self, ctx: 'GameContext', weapon_name: str,
                           weapon_id: int = 0) -> None:
        """Missed ammo/energy round may hit a party ally or bystander.

        Chance scales with weapon experience (lower skill = more likely):
          GREEN   (vp  0-39): 1-in-3
          VETERAN (vp 40-98): 1-in-6
          ELITE   (vp    99): 1-in-10

        Targets: living Ally NPCs in the shooter's party, plus other player
        attackers in the same room (bystanders who joined the fight).
        Damage: 1–4 HP (stray round, not a clean shot).
        """
        import random as _random
        from bar.ally_data import Ally, AllyStatus

        exp_dict = getattr(ctx.player, 'weapon_experience', {}) or {}
        vp = int(exp_dict.get(str(weapon_id), 0))
        if vp >= 99:
            chance = 10   # ELITE: 1-in-10
        elif vp >= 40:
            chance = 6    # VETERAN: 1-in-6
        else:
            chance = 3    # GREEN: 1-in-3

        if _random.randint(1, chance) != 1:
            return

        # Build candidate pool: living allies then other player attackers.
        ally_targets = [
            m for m in (getattr(ctx.player, 'party', None) or [])
            if isinstance(m, Ally)
            and m.status not in (AllyStatus.DEAD, AllyStatus.UNCONSCIOUS)
            and (m.hit_points or 0) > 0
        ]
        player_targets = [c for c in self.attackers if c is not ctx]

        if not ally_targets and not player_targets:
            return

        dmg = _random.randint(1, 4)

        if ally_targets and (not player_targets or _random.randint(0, 1)):
            target_ally = _random.choice(ally_targets)
            target_ally.hit_points = max(0, (target_ally.hit_points or 0) - dmg)
            ctx.player.unsaved_changes = True
            await ctx.send(
                f'Stray round from the {weapon_name} clips {target_ally.name}!'
                f'  (-{dmg} HP)'
            )
            if target_ally.hit_points <= 0:
                target_ally.status = AllyStatus.DEAD
                await ctx.send(f'{target_ally.name} has been killed by friendly fire!')
        else:
            target_ctx = _random.choice(player_targets)
            tplayer = target_ctx.player
            hp = int(getattr(tplayer, 'hit_points', 1) or 1)
            tplayer.hit_points = max(0, hp - dmg)
            tplayer.unsaved_changes = True
            tname = getattr(tplayer, 'name', 'Someone')
            await ctx.send(
                f'Stray round from the {weapon_name} hits {tname}!  (-{dmg} HP)'
            )
            await target_ctx.send(
                f'A stray round from {_player_name(ctx)}\'s {weapon_name} hits you!'
                f'  (-{dmg} HP)'
            )

    async def _join_attacker(self, ctx: 'GameContext') -> None:
        if ctx not in self.attackers:
            self.attackers.append(ctx)

    def _remove_attacker(self, ctx: 'GameContext') -> None:
        if ctx in self.attackers:
            self.attackers.remove(ctx)


# ---------------------------------------------------------------------------
# Module-level convenience
# ---------------------------------------------------------------------------

async def enter_combat(ctx: 'GameContext', monster: dict, *,
                       monster_initiated: bool = False,
                       ambushed: bool = False,
                       opening: Optional[str] = None) -> None:
    """Start a CombatSession for *ctx* against *monster*.

    Stores the session in server.active_combats[room_no] so bystanders
    can join with join_combat().  Cleans up on completion.

    *monster_initiated* is True when the monster started the fight itself
    on room entry (encounters/monster.py's try_monster_engage()) rather
    than the player typing ATTACK/LURK -- the monster then swings before
    the player's first prompt (see CombatSession.monster_initiated).

    *ambushed* carries in a "caught off guard" result from the room-entry
    tactical roll (roll_tactical_ambush()): the monster gets a bonus
    second swing on its first attack (CombatSession._ambush_first_strike).

    *opening* is the player's first move, if it isn't a plain attack: what
    they'd have typed at the combat prompt.
    """
    room_no = getattr(ctx.client, 'room', None)

    # Ensure active_combats dict exists on server
    if not hasattr(ctx.server, 'active_combats'):
        ctx.server.active_combats = {}

    if room_no in ctx.server.active_combats:
        existing = ctx.server.active_combats[room_no]
        if not existing._done.is_set():
            await ctx.send('There is already a fight in progress here — joining!')
            await join_or_lead(ctx, existing)
            return

    session = CombatSession(monster, room_no)
    session.monster_initiated = monster_initiated
    session._ambush_first_strike = ambushed
    session.opening = opening
    session.tie_level = int(getattr(ctx.player, 'map_level', 1) or 1)

    # SPUR.MISC4.S:69 -- a turf guard (#65/66/67) has a 20% chance to spawn
    # as its guild's captain instead, boosted and reflagged. Rolled here,
    # on the CombatSession's own per-fight monster copy, rather than at
    # room-entry time like SPUR's rd.mons -- see encounters/turf_guards.py's
    # try_captain_spawn() docstring for why.
    from encounters.turf_guards import try_captain_spawn
    xp_level = int(getattr(ctx.player, 'xp_level', 1) or 1)
    try_captain_spawn(session.monster, xp_level)

    # SPUR.MISC4.S wraith: the Ringwraith (#70) always fights with a
    # hardcoded flag set (plus a ring-of-invisibility bonus), regardless
    # of what's in monsters.json -- see encounters/ringwraith.py.
    from encounters.ringwraith import apply_flag_overrides
    apply_flag_overrides(session.monster, ctx.player)

    # Consume encounters/monster.py's surprise roll, if it's still pending
    # for this exact room/monster (SPUR.COMBAT.S zs=998 -> zs=997 on the
    # first attack of the fight).
    pending_surprise = getattr(ctx.player, 'pending_surprise', None)
    if (pending_surprise and pending_surprise.get('room_no') == room_no
            and pending_surprise.get('monster_number') == monster.get('number')):
        session.is_surprise = True
    ctx.player.pending_surprise = None

    if room_no is not None:
        ctx.server.active_combats[room_no] = session

    try:
        await session.start(ctx)
    finally:
        release_leader(ctx, session)
        await tie_up.fight_over(session)


def release_leader(ctx: 'GameContext', session: CombatSession) -> None:
    """Tidy up after *ctx*'s turn leading *session* ends (its round loop
    returned, however it ended).

    A fight that's over comes out of server.active_combats. One that
    isn't -- the leader fled, died or disconnected while others were
    still fighting -- stays registered with no leader, so the next of
    them to ATTACK/LURK takes over (join_or_lead()) against the same
    wounded monster. Dropping it here used to let that next ATTACK open
    a fresh, full-HP fight instead."""
    if not session._done.is_set() and ctx in session.attackers:
        session._leave_fight(ctx)        # left some other way, e.g. an exception
    if session.leader is ctx:
        session.leader = None
    active = getattr(ctx.server, 'active_combats', None) or {}
    room_no = session.room_no
    if session._done.is_set() and room_no is not None and active.get(room_no) is session:
        del active[room_no]


async def join_or_lead(ctx: 'GameContext', session: CombatSession, *,
                       is_lurking: bool = False) -> None:
    """ATTACK/LURK on a fight already in progress: one bystander swing
    (join()), or -- if its leader has left -- take over as leader."""
    if session.leader is None:
        try:
            await session.take_over(ctx)
        finally:
            release_leader(ctx, session)
            await tie_up.fight_over(session)
        return
    if is_lurking:
        await session.join(ctx, is_lurking=True)
    else:
        await session.join(ctx)


async def roll_tactical_ambush(ctx: 'GameContext', monster: dict, room_no: int) -> bool:
    """SPUR.MISC4.S rd.mons's `if zq=0 if zs=0 gosub tactical`: the ally
    warning shout / "caught off guard" roll, run once per encounter on
    room entry (encounters/monster.py) rather than when the fight starts.
    Returns True if the player was caught off guard -- pass that on to
    enter_combat(ambushed=True).

    Reuses CombatSession._check_tactical_ambush() on a throwaway session
    (its constructor only sets attributes) so the routine and its tests
    stay in one place; the session itself is discarded, never registered
    in active_combats.
    """
    probe = CombatSession(monster, room_no)
    await probe._check_tactical_ambush(ctx)
    return probe._ambush_first_strike


async def join_combat(ctx: 'GameContext') -> bool:
    """Try to join an active fight in the player's room.

    Returns True if a fight was found and joined, False if the room is quiet.
    """
    room_no = getattr(ctx.client, 'room', None)
    active  = getattr(ctx.server, 'active_combats', {})
    session = active.get(room_no)
    if session and not session._done.is_set():
        await join_or_lead(ctx, session)
        return True
    return False
