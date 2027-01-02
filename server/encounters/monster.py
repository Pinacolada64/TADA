"""encounters/monster.py — SPUR.MISC4.S's rd.mons routine: the code right
after the `teleport` label (lines 44-138), plus its "tactical"/"desert"
tail (lines 140-168). Runs once per room entry whenever a live monster is
present (SPUR.MAIN.S travel2: `if m gosub rd.mons`) -- *before* any fight
starts, unlike spells/charm.py's try_charm_join_offer which fires on
*leaving* a room.

Three rolls, in SPUR's own order, each short-circuiting the next:

  1. Surprise (lines 85-96): sized off the monster + player class/race/
     weapon. Can catch the monster off guard -- a bonus on the player's
     first swing if a fight actually starts (SPUR.COMBAT.S:124/143 zs=997,
     matched here by CombatSession.is_surprise -> resolution.py's
     is_surprise param, which already existed but nothing ever set it) --
     or make the monster flee/miss the player outright before any fight
     starts.
  2. Spontaneous charm (lines 98-131, "d.charm"): an INT+WIS+level+
     alignment roll that can make almost any monster join on the spot, no
     potion required -- gated on YY (below), not on the 'charmable' (AC
     flag); the AC flag instead forces an automatic, unconditional join,
     and 'tough' monsters can never succeed via the roll (rd.mons:126 `if not
     instr(".",wy$) zq=1`). 'tough' or 'charmable' monsters skip the
     surprise roll entirely and come straight here (rd.mons:77 `if
     (instr(".",wy$)) or (instr("AC",wy$)) goto d.charm`). Reuses
     player.pending_charm / spells.charm.try_charm_join_offer verbatim --
     SPUR.MAIN.S:192 sends both this and the CHARM POTION case through
     the same `i$="CHARM":gosub lnk.msc5` join-offer flow, so the join
     prompt/honor-penalty/broadcast logic doesn't need porting twice.
  3. Ally tactical positioning / desertion (lines 140-168, "tactical"/
     "desert"): only rolled if neither 1 nor 2 fired, and only for a
     monster that's about to attack (_queue_engage()). Delegates to
     combat/engine.py's roll_tactical_ambush() -- the ORDER-aware port
     (bar/ally_data.py's AllyPosition POINT/FLANK/REAR slots), with a
     chance the posted ally deserts outright and a "caught off guard"
     result that grants the monster a bonus first swing.

  4. Turf guards (lines 79-83): monsters #65/#66/#67 are each a specific
     guild's own hired guard ("GUARD ==[]"/"GUARD -}--"/"GUARD \\|/",
     matching SPUR.GUILD.S's ww$ tags for Iron Fist/Sword/Claw). A player
     who belongs to that same guild is saluted instead of encountering
     them normally -- checked first, so it short-circuits everything
     above, including the tough/charmable skip-to-charm jump.

Two small integers on the monster record are easy to conflate and drive
different rolls below -- see programming-notes/spur-variables.md's `ma`
and `yy` entries for the full derivation:
  - MA is the monster's to-hit stat (monsters.json 'to_hit'), also used as
    a size-word index into rd.mons's own flavor-text table (huge...swift).
    Drives the surprise roll's z=10-ma term.
  - YY is a *different* number: an optional leading digit on the monster's
    NAME field in the original data file (e.g. "M.7RATTLESNAKE"), 1-7,
    matching monsters.json's 'size' string (1=huge ... 7=swift; None means
    no digit, i.e. yy=0). Gates the spontaneous-charm roll entirely (yy=0
    skips it -- confirmed real-data quirk: OLD MAN has the AC/charmable
    flag but no leading digit, so it can never be spontaneously charmed)
    and the surprise roll's "whole encounter flees in terror" branch, plus two
    charm-bonus modifiers keyed to an exact value (yy=1 vs Knights, yy=2
    vs Pixies).

Two `vv` values are collapsed into one guild in this port: SPUR's `vv`
splits each guild into an autoduel-on/off pair (e.g. Claw is 6 normally,
7 with autoduel on -- see programming-notes/spur-variables.md), but
rd.mons's own turf-guard check tests both (`vv=6 or vv=7`) -- i.e. either
autoduel state of the *same* guild salutes the same guard. This port's
player.guild field has no autoduel-state axis at all (see shoppe/clan.py,
guild_hq/main.py), so the check below is a straight guild-identity match,
matching what rd.mons actually tests.

Simplifications from source (documented, not silently dropped -- same
convention as spells/charm.py's own docstring):
  - wy$'s ":" (mechanical) flag: source lets mechanical monsters go
    through the ordinary surprise + charm rolls same as anyone (rd.mons
    never actually checks ":" itself -- only 'tough' and 'charmable' skip
    to d.charm, and the roll-success line only excludes 'tough', not
    mechanical). That reads like an unexercised corner case rather than
    intentional design -- no monster in monsters.json is both mechanical
    and charmable, so it may never have come up. This port deliberately
    keeps mechanical monsters out of both rolls entirely instead, for
    consistency with spells/charm.py's CHARM POTION handling (which does
    exclude mechanical monsters, per SPUR.SUB.S:146).
  - Per-ally "caught off guard" per-round to-hit penalty (SPUR's vz/vq)
    isn't modeled, since combat/engine.py's ally swings don't yet track a
    per-round penalty state -- only desertion (a lasting effect) is
    ported.

try_shadow_ally() is a separate, later-added mechanic from a different
source location -- SPUR.MISC.S:423 (`if not instr("@@",lo$) gosub
rnd.10z:if z>5 link dy$,"servant"`) unconditionally after a kill's loot/
ammo/hidden-exit handling, linking into SPUR.MISC2.S's "servant"/"ally"
label (lines 85-135). Called from combat/engine.py's _monster_dies()
rather than from try_monster_encounter() above, since it fires on a
monster's *death*, not on room entry. Roughly 50% chance (rnd.10z>5),
skipped in a 'water' room (SPUR's "@@" tag -- "the thief can't get you
here" reasoning applies the same way to a would-be recruit) and for The
Dwarf's kill (p.a4's own m$<>"THE DWARF" gate covers this whole block,
matching _reveal_hidden_exit()'s is_dwarf exclusion in engine.py).

Draws from the same master ally roster as bar/fat_olaf.py's Servant
Trade (bar/ally_data.py's load_allies()/save_ally_roster(), FREE/SERVANT
AllyStatus) -- SPUR's own "allies" file is that single shared roster
too (fre.ally/SPUR.SUB.S:414 frees a slot back to it on desertion, same
file sel.ally and this routine both read). Simplifications:
  - SPUR draws one random roster slot first and only then checks whether
    it's free (cb$<>"1"), fizzling into ambient flavor text if it wasn't
    -- this port filters to FREE candidates before drawing, which changes
    the odds slightly (source can "waste" a roll on an already-owned
    NPC) but avoids reproducing an implementation detail of a flat-file
    linear scan that has no equivalent here.
  - A full party (3 allies) or an empty candidate pool both fall through
    to the same ambient "sensed something" flavor lines as any other
    fizzle, rather than reproducing ally6-10's separate "tactical
    position" mumble reuse (SPUR.MISC2.S:173-178) -- that's really the
    unrelated existing-servant-pay-demand mechanic's flavor text,
    reused opportunistically by the original BASIC code for want of a
    better fallthrough target.
"""
from __future__ import annotations

import logging
import random
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from network_context import GameContext

log = logging.getLogger(__name__)

# monsters.json 'size' string -> SPUR's yy (the monster-name leading digit),
# inverse of monsters.py's own monster_sizes table (1=huge ... 7=swift).
_YY_FROM_SIZE = {
    'huge': 1, 'large': 2, 'big': 3, 'man_sized': 4,
    'short': 5, 'small': 6, 'swift': 7,
}

# SPUR.MISC4.S:80-82 -- monster number -> the one guild whose member gets
# saluted instead of encountering this guard normally. Populated lazily in
# _try_turf_guard() to avoid a module-level import of base_classes.Guild.
_TURF_GUARD_NUMBERS = (65, 66, 67)

_HP_PER_STRENGTH = 2  # matches spells/charm.py's own constant

# SPUR.MISC2.S:129-134 "ally5" -- shown when the shadow-ally roll fizzles
# (candidate pool empty, party already full, or the "not surprised" 50%
# miss). SPUR's own weighting (a=random(49)/10+1) splits these five almost
# exactly evenly (10/10/10/10/9 out of 49), so a plain random.choice is a
# faithful match without reproducing the BASIC integer-division quirk.
_SHADOW_AMBIENT_LINES = (
    'There is a soft noise.. somewhere..',
    'You sense.. something.. somebody..',
    'What was that? A shuffling noise?',
    'You sense somebody watching...',
    'A tingling runs up your spine..',
)

# SPUR.MISC2.S:111 `x=5:if vk<6 x=0` -- no penalty at all once honor is
# already this low.
_SHADOW_DECLINE_HONOR_PENALTY = 5
_SHADOW_DECLINE_HONOR_FLOOR = 6


def _current_room(ctx: 'GameContext'):
    room_no  = int(getattr(ctx.client, 'room', 0) or 0)
    level    = int(getattr(ctx.player, 'map_level', 1) or 1)
    game_map = getattr(ctx.server, 'game_map', None)
    return game_map.get_room(level, room_no) if game_map and room_no else None


def _stat(player, stat, default: int = 10) -> int:
    return int((getattr(player, 'stats', None) or {}).get(stat, default))


async def try_monster_encounter(ctx: 'GameContext', *, level: int, room_no: int) -> None:
    """Run the SPUR rd.mons rolls for the monster (if any) just entered.

    Called from Server._move() right after the player's room actually
    changes. No-op if there's no live monster here, it's already dead or
    charmed-away for this player, or a fight is already underway (SPUR
    only ever calls rd.mons on a fresh room entry).
    """
    player = ctx.player
    room = _current_room(ctx)
    monster_no = int(getattr(room, 'monster', 0) or 0) if room else 0
    if not monster_no:
        return
    if (monster_no in getattr(player, 'dead_monsters', [])
            or monster_no in getattr(player, 'charmed_monsters', [])
            or monster_no in getattr(player, 'fled_monsters', [])):
        return

    active = getattr(ctx.server, 'active_combats', {}) or {}
    session = active.get(room_no)
    if session is not None and not session._done.is_set():
        return

    from monsters import get_monster
    monster = get_monster(getattr(ctx.server, 'monsters', []), monster_no)
    if monster is None:
        return

    # SPUR rd.mons: `if m=70 gosub wraith:if vw return` -- checked before
    # even the mechanical/turf-guard gates below (see encounters/
    # ringwraith.py for the honor-gated friendly scene this can trigger).
    from encounters.ringwraith import try_recognition_scene
    if await try_recognition_scene(ctx, monster):
        return

    flags = monster.get('flags') or {}
    if flags.get('mechanical'):
        # deliberate deviation from source -- see module docstring. Still
        # hostile, though: SPUR's advent never checks ":" before m.attack.
        await _queue_engage(ctx, monster, monster_no, level=level, room_no=room_no)
        return

    if await _try_turf_guard(ctx, monster_no):
        return

    # SPUR.MISC4.S:77 `if (instr(".",wy$)) or (instr("AC",wy$)) goto d.charm`
    # -- 'tough' or 'charmable' monsters skip the surprise roll entirely.
    if not (flags.get('tough') or flags.get('charmable')):
        if await _try_surprise(ctx, monster, monster_no):
            return  # zs=998 this encounter (surprised, possibly fled) -- SPUR:
                     # `if (yy=0) or (zs=998) goto rd.mon2` skips charm/tactical too

    if await _try_spontaneous_charm(ctx, monster, monster_no, level=level, room_no=room_no):
        return

    # The monster attacks (SPUR.MAIN.S advent -> advent5 m.attack, the
    # very next thing after rd.mons returns). The fight itself starts in
    # try_monster_engage(), once the room has finished displaying.
    await _queue_engage(ctx, monster, monster_no, level=level, room_no=room_no)


# Monsters that never start a fight on their own, beyond the charm/friendly
# gates in _monster_engages(): the WILD HORSE (#136, LASSO/tame instead --
# wild_horse_events.py) and THE DWARF (#137, his own steal/relocate logic
# in encounters/dwarf.py). Both are TADA additions with no SPUR m.attack
# precedent. Hardcoded rather than imported, same circular-import reason
# as _WILD_HORSE_MONSTER_NUMBER below.
_NEVER_ENGAGES = frozenset({136, 137})


def _monster_engages(ctx: 'GameContext', monster: dict, monster_no: int) -> bool:
    """Does this monster attack the player on sight (SPUR.MAIN.S advent's
    m.attack), rather than waiting to be attacked?

    No when SPUR's zq would be set -- a charmable ("AC") monster is always
    zq=1 (rd.mons `if instr("AC",wy$) zq=1`, e.g. the OLD MAN's "waits
    patiently"), as is an alignment-friendly one (combat/engine.py's
    _is_friendly_encounter()) -- or for the TADA-only NPCs in
    _NEVER_ENGAGES.
    """
    if monster_no in _NEVER_ENGAGES:
        return False
    if (monster.get('flags') or {}).get('charmable'):
        return False
    from combat.engine import _is_friendly_encounter
    return not _is_friendly_encounter(ctx, monster)


async def _queue_engage(ctx: 'GameContext', monster: dict, monster_no: int, *,
                        level: int, room_no: int) -> bool:
    """If the monster is hostile, roll rd.mons's tactical ambush and queue
    the fight (player.pending_engage). Returns True if queued.

    SPUR.MISC4.S rd.mon2: `if zq=0 if zs=0 gosub tactical` -- the ally
    warning shout / "caught off guard" roll happens here on room entry,
    once, and only for a hostile monster the player didn't surprise
    (the caller has already returned for a surprise or a charm). Its
    result rides along in pending_engage to enter_combat(ambushed=).
    This replaced an older, lighter room-entry copy (_try_ally_tactical,
    which also picked ally positions at random instead of using ORDER)
    that ran alongside combat/engine.py's own copy at fight start,
    doubling the shout.
    """
    if not _monster_engages(ctx, monster, monster_no):
        return False
    from combat.engine import roll_tactical_ambush
    ambushed = await roll_tactical_ambush(ctx, monster, int(room_no))
    ctx.player.pending_engage = {
        'level':          level,
        'room_no':        int(room_no),
        'monster_number': monster_no,
        'ambushed':       ambushed,
    }
    return True


async def try_monster_engage(ctx: 'GameContext') -> None:
    """Start the fight queued by try_monster_encounter(), now that the
    room has been fully described -- called last thing by Server._move()
    and Server._teleport_to(), after every other room-entry event, so a
    fight that ends with the player fleeing elsewhere (or dying) doesn't
    leave this room's later entry hooks to run against the wrong room.

    The monster swings before the player's first prompt (SPUR.MAIN.S
    advent5), unless the player wins first strike (combat/engine.py's
    _monster_turn()). Re-checks everything the earlier entry hooks might
    have changed: the player's still in that room and alive, the monster's
    still there and unhandled, and nobody else's fight already has it.

    A Thief, Assassin, or Ring wearer may slip by unnoticed instead (SPUR
    zs=999, "m$ LOST SIGHT OF YOU!" -- combat/engine.py's
    lost_sight_roll()), in which case no fight starts at all: SPUR's
    travel lets a zs=999 player walk on past (`if zs<990 ... blocks your
    way`), and ATTACK still works if they'd rather fight.
    """
    player = ctx.player
    pending = getattr(player, 'pending_engage', None)
    player.pending_engage = None
    if not pending:
        return

    level   = int(getattr(player, 'map_level', 1) or 1)
    room_no = int(getattr(ctx.client, 'room', 0) or 0)
    if (pending.get('level'), pending.get('room_no')) != (level, room_no):
        return
    if int(getattr(player, 'hit_points', 1) or 0) <= 0:
        return

    monster_no = pending.get('monster_number')
    room = _current_room(ctx)
    if not room or int(getattr(room, 'monster', 0) or 0) != monster_no:
        return
    if (monster_no in getattr(player, 'dead_monsters', [])
            or monster_no in getattr(player, 'charmed_monsters', [])
            or monster_no in getattr(player, 'fled_monsters', [])):
        return

    active = getattr(ctx.server, 'active_combats', {}) or {}
    session = active.get(room_no)
    if session is not None and not session._done.is_set():
        return

    from monsters import get_monster, monster_display_name
    monster = get_monster(getattr(ctx.server, 'monsters', []), monster_no)
    if monster is None:
        return

    from combat.engine import enter_combat, lost_sight_roll
    if lost_sight_roll(player, monster):
        await ctx.send(f'{monster_display_name(monster, capitalize=True)} lost sight of you!')
        return

    await enter_combat(ctx, monster, monster_initiated=True,
                       ambushed=bool(pending.get('ambushed')))


async def _try_turf_guard(ctx: 'GameContext', monster_no: int) -> bool:
    """SPUR.MISC4.S:79-83. Returns True (and short-circuits the whole
    encounter) if *monster_no* is one of the three guild turf guards and
    the player belongs to that guild."""
    if monster_no not in _TURF_GUARD_NUMBERS:
        return False

    from base_classes import Guild
    guild_for_guard = {
        67: Guild.CLAW,
        66: Guild.SWORD,
        65: Guild.FIST,
    }
    player = ctx.player
    if getattr(player, 'guild', Guild.CIVILIAN) != guild_for_guard[monster_no]:
        return False

    await ctx.send('You meet one of your guards.')
    await ctx.send('He salutes smartly!')
    return True


async def _try_surprise(ctx: 'GameContext', monster: dict, monster_no: int) -> bool:
    """SPUR.MISC4.S:85-96. Returns True if the player surprised the monster
    at all (zs=998, whether or not it then fled) -- SPUR skips the charm
    and tactical rolls in either case, not just on a flee."""
    from base_classes import PlayerClass, PlayerRace, PlayerStat

    from monsters import monster_display_name
    player = ctx.player
    name   = monster.get('name', 'the monster')
    Name   = monster_display_name(monster, capitalize=True)
    ma     = int(monster.get('to_hit') or 4)  # SPUR ma -- see combat/resolution.py
    xp     = int(getattr(player, 'xp_level', 1) or 1)

    z = (10 - ma) * 2
    z += 2 * xp
    z += _stat(player, PlayerStat.DEX)

    char_class = getattr(player, 'char_class', None)
    char_race  = getattr(player, 'char_race', None)
    if char_class in (PlayerClass.RANGER, PlayerClass.THIEF):
        z += 15
    if char_class == PlayerClass.ASSASSIN:
        z += 7
    if char_race == PlayerRace.PIXIE:
        z += 15
    if char_race == PlayerRace.ELF:
        z += 7

    weapon = getattr(player, 'readied_weapon', None)
    wc = getattr(weapon, 'weapon_class', None) if weapon else None
    wc_str = (wc.value if hasattr(wc, 'value') else str(wc)) if wc else ''
    if wc_str.lower() == 'projectile':
        z += 15

    z = min(z, 50)

    if random.randint(0, 149) >= z:
        return False  # not surprised

    plural = bool((monster.get('flags') or {}).get('multiple_monsters'))
    article = 'some' if plural else 'a'
    size_word = (monster.get('size') or '').replace('_', ' ')
    size_txt = f'{size_word} ' if size_word else ''

    yy = _YY_FROM_SIZE.get(monster.get('size'), 0)
    if yy > 0:
        hp = int(getattr(player, 'hit_points', 10) or 10)
        xp = int(getattr(player, 'xp_level', 1) or 1)
        if random.randint(0, 99) < hp + xp * 2:
            # SPUR's md=2: only tracks are left, so the room description
            # that follows mustn't list the monster. Just for this visit --
            # see monsters.monster_has_fled().
            player.fled_here = (int(getattr(player, 'map_level', 1) or 1),
                                int(getattr(ctx.client, 'room', 0) or 0),
                                monster_no)
            from tada_utilities import is_or_are
            verb = 'run' if is_or_are(name) == 'are' else 'runs'
            await ctx.send(f'{Name} {verb} away screaming!')
            await ctx.send_room(f'{Name} {verb} away screaming from {getattr(player, "name", "someone")}!',
                                 exclude_self=True)
            return True

    if (monster.get('flags', {}) or {}).get('no_article'):
        await ctx.send(f'You surprised {name}!')
    else:
        await ctx.send(f'You surprised {article} {size_txt}{name}!')
    player.pending_surprise = {
        'level':          int(getattr(player, 'map_level', 1) or 1),
        'room_no':        int(getattr(ctx.client, 'room', 0) or 0),
        'monster_number': monster_no,
    }
    return True


# Matches simple_server.py's / wild_horse_events.py's
# _WILD_HORSE_MONSTER_NUMBER -- not imported directly, same
# load-time-circular-import reason wild_horse_events.py gives for
# hardcoding its own copy.
_WILD_HORSE_MONSTER_NUMBER = 136


async def _try_spontaneous_charm(ctx: 'GameContext', monster: dict, monster_no: int,
                                  *, level: int, room_no: int) -> bool:
    """SPUR.MISC4.S:98-131 "d.charm". Returns True if the monster joined
    (player.pending_charm is now set -- same shape spells/charm.py's
    try_charm_potion produces, so try_charm_join_offer handles the rest).

    Bug fix (8/4/26, Ryan): the wild horse (#136) used to be eligible for
    this roll like any other monster -- 'large' gives it yy=2, so it was
    never actually gated out by the yy=0 check below. That let a lured
    horse (wild_horse_events.py's sugar-cube drop) get spontaneously
    "charmed" via the generic join-offer flow the moment the player next
    entered its room, bypassing LASSO/ally_events.capture_horse.py's
    dedicated mount-capture flow entirely (no MOUNT flag, no breed/
    colour/hit_points seeding -- it'd join as a broken plain ally).
    Horses are always captured via LASSO (or the passive Druid/Ranger
    tame, CombatSession._try_class_tame) instead, so they're excluded
    from the spontaneous-charm roll altogether.
    """
    if monster_no == _WILD_HORSE_MONSTER_NUMBER:
        return False

    from base_classes import PlayerClass, PlayerRace, PlayerStat

    player = ctx.player
    flags  = monster.get('flags') or {}

    # SPUR.MISC4.S:100 `if (yy=0) or (zs=998) goto rd.mon2` -- monsters
    # with no leading size digit never get a charm roll at all, no matter
    # what their other flags say (real-data quirk: OLD MAN is 'charmable'
    # but yy=0, so it can never actually be spontaneously charmed).
    yy = _YY_FROM_SIZE.get(monster.get('size'), 0)
    if yy == 0:
        return False

    name = monster.get('name', 'the monster')
    xp   = int(getattr(player, 'xp_level', 1) or 1)
    z    = _stat(player, PlayerStat.INT) + _stat(player, PlayerStat.WIS) + 2 * xp

    char_class = getattr(player, 'char_class', None)
    char_race  = getattr(player, 'char_race', None)
    if char_class == PlayerClass.PALADIN:
        z += 20
    if char_class == PlayerClass.KNIGHT and yy == 1:  # vs. huge monsters
        z += 20
    if char_race == PlayerRace.OGRE:
        z -= 40
    if char_race == PlayerRace.PIXIE and yy == 2:  # vs. large monsters
        z += 40
    if char_race == PlayerRace.ELF:
        z += 10
    if char_race == PlayerRace.ORC:
        z -= 20
    z = min(z, 70)

    honor = int(getattr(player, 'honor', 1000) or 1000)
    evil_aligned_race = char_race in (PlayerRace.OGRE, PlayerRace.ORC)
    good_aligned_race = char_race in (PlayerRace.PIXIE, PlayerRace.ELF)

    # SPUR.MISC4.S:114/121 also do `ms=ms+(xp*5)` here -- a monster-strength
    # boost that would carry into the fight that follows. Not ported: this
    # port's CombatSession recomputes monster strength fresh from the
    # monster dict when a fight starts, with no pending-boost mechanism to
    # thread this through yet.
    if flags.get('evil'):
        if evil_aligned_race:
            z += 10
            if honor > 900:
                log.warning(
                    "aghast(goodly) player=%r char_race=%r honor=%r "
                    "evil_aligned_race=%r good_aligned_race=%r monster=%r",
                    getattr(player, 'name', None), char_race, honor,
                    evil_aligned_race, good_aligned_race, name)
                await ctx.send('(Who is aghast at your goodly ways.)')
                return False  # too virtuous despite an evil-aligned race -- charm fails
        if good_aligned_race and honor > 700:
            log.warning(
                "aghast(goodly) player=%r char_race=%r honor=%r "
                "evil_aligned_race=%r good_aligned_race=%r monster=%r",
                getattr(player, 'name', None), char_race, honor,
                evil_aligned_race, good_aligned_race, name)
            await ctx.send('(Who is aghast at your goodly ways.)')
            return False
        if honor < 900:
            z += (1000 - honor) / 20
        elif honor > 1100:
            z -= (honor - 1000) / 20
    elif flags.get('good'):
        if good_aligned_race:
            z += 10
            if honor < 1100:
                log.warning(
                    "aghast(evil) player=%r char_race=%r honor=%r "
                    "evil_aligned_race=%r good_aligned_race=%r monster=%r",
                    getattr(player, 'name', None), char_race, honor,
                    evil_aligned_race, good_aligned_race, name)
                await ctx.send('(Who is aghast at your evil ways.)')
                return False
        if evil_aligned_race and honor < 1300:
            log.warning(
                "aghast(evil) player=%r char_race=%r honor=%r "
                "evil_aligned_race=%r good_aligned_race=%r monster=%r",
                getattr(player, 'name', None), char_race, honor,
                evil_aligned_race, good_aligned_race, name)
            await ctx.send('(Who is aghast at your evil ways.)')
            return False
        if honor > 1100:
            z += (honor - 1000) / 20
        elif honor < 900:
            z -= (1000 - honor) / 20

    # rd.mons:126 `if not instr(".",wy$) zq=1` -- 'tough' monsters can
    # never succeed via the roll, no matter how high z climbs.
    charmed = not flags.get('tough') and random.randint(0, 199) + 10 < z
    # rd.mons:127 Half-Elf + DRAGON always succeeds, tough or not.
    if char_race == PlayerRace.HALF_ELF and 'DRAGON' in name.upper():
        charmed = True
    # rd.mons:128 the 'charmable' (AC flag) forces an automatic join
    # unconditionally -- the only gate it doesn't bypass is the yy=0 check
    # already applied above (an aghast-alignment cancel above returns
    # early, so those DO still block an AC-flagged monster; only the yy=0
    # gate is checked before all of this).
    if flags.get('charmable'):
        charmed = True

    if not charmed:
        return False

    from bar.allies import owned_allies
    if len(owned_allies(player)) >= 3:
        return False  # full party -- SPUR: `if a1>0 if a2>0 if a3>0` skips the offer entirely

    from monsters import monster_display_name
    mdisp = monster_display_name(monster, capitalize=True)
    look = 'look' if flags.get('multiple_monsters') else 'looks'
    await ctx.send(f'{mdisp} {look} at you adoringly...')
    player.pending_charm = {
        'level':          level,
        'room_no':        room_no,
        'monster_number': monster_no,
        'name':           name,
        'display_name':   mdisp,
        'multiple_monsters': bool(flags.get('multiple_monsters')),
        'strength':       int(monster.get('strength', 0) or 0),
        'to_hit':         int(monster.get('to_hit', 0) or 0),
    }
    return True


async def _shadow_ambient(ctx: 'GameContext') -> None:
    await ctx.send(random.choice(_SHADOW_AMBIENT_LINES))


async def try_shadow_ally(ctx: 'GameContext') -> None:
    """SPUR.MISC.S:423 -> SPUR.MISC2.S "servant"/"ally" (lines 85-135).

    Called from combat/engine.py's _monster_dies() after a non-Dwarf kill.
    See the module docstring for the full derivation and simplifications.
    """
    room = _current_room(ctx)
    if room and 'water' in (getattr(room, 'flags', None) or []):
        return  # SPUR: `if not instr("@@",lo$)` -- can't reach you on water

    if random.randint(1, 10) <= 5:
        return  # SPUR: `gosub rnd.10z:if z>5 ...` -- roughly 50% miss

    player = ctx.player
    if not hasattr(player, 'party'):
        return  # test doubles / anything not shaped like a real Player

    import net_common
    from bar.ally_data import AllyStatus, load_allies, save_ally_roster
    from bar.allies import owned_allies

    master_list = load_allies()
    candidates = [a for a in master_list if a.status == AllyStatus.FREE]
    if not candidates or len(owned_allies(player)) >= 3:
        await _shadow_ambient(ctx)
        return

    candidate = random.choice(candidates)

    await ctx.send([
        '',
        'In your concentration on the battle, you fail to see a figure',
        'watching the fight with interest. But now, the person comes',
        'forward, showing no hostile action...',
        '',
        f'"My name is {candidate.name}, I have been following you for some',
        'time now, and if you would have me, I would like to join you, ok?"',
    ])
    raw = await ctx.prompt('Let them join? (Y/N)')
    if not raw or raw.strip().upper() != 'Y':
        if int(getattr(player, 'honor', 0) or 0) >= _SHADOW_DECLINE_HONOR_FLOOR:
            player.adjust_honor(-_SHADOW_DECLINE_HONOR_PENALTY)
        await ctx.send('"Perhaps later.."')
        return

    candidate.status = AllyStatus.SERVANT
    candidate.owner = player.name
    candidate.hit_points = candidate.strength * _HP_PER_STRENGTH
    save_ally_roster(master_list)

    player_name = getattr(player, 'name', 'Someone')
    await player.party.add(ctx, player, candidate)
    await ctx.send(f'{candidate.name} bows, "Thank you! May our journey be pleasant.."')
    await ctx.send_room(
        f"{candidate.name} steps out of the shadows and joins {player_name}'s party.",
        exclude_self=True,
    )
    player.unsaved_changes = True
    net_common.append_battle_log(f"{candidate.name} joined {player.name}'s party (shadow encounter).")
