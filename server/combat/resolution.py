"""combat/resolution.py — Pure combat math.

No I/O, no async, no GameContext.  All functions take plain values and
return dataclasses.  engine.py drives I/O and applies the results.

Formulae ported from SPUR.COMBAT.S and SPUR.WEAPON.S.  SPUR variable
names are noted in comments where the mapping is non-obvious:

    wa   weapon class integer (1=hack/slash, 2=poke/jab, 3=pole/range,
                                5=projectile, 6=proximity, 10=energy)
    ma   monster size / attack rating (1=huge … 7=swift), stored as
         monster['to_hit'] in our JSON
    ws   ease-of-use score (5-9); stored as weapon.stability / 10 (JSON has ×10 form)
    wd   base damage score (3-9); stored as weapon.to_hit / 10   (JSON has ×10 form)
    zu   assembled to-hit skill  (class/race bonus + battle-exp bonus)
    zv   assembled damage bonus  (class/race bonus + battle-exp bonus)
    xp   player experience LEVEL (not raw points) — placeholder=1 until
         levelling is wired up
    vp   battle experience with a specific weapon (0-99)
    ms   monster current HP / strength, monster['strength']
    p2   hit-probability threshold the d10 roll must exceed
    p1   monster attack threshold the d10 roll must not reach

Special weapon (sw / sw$) — SPUR.MISC4.S lines 132-137, SPUR.COMBAT.S lines 127-151:
    sw   weapon number stored in the monster record (0 = no requirement)
    sw$  name of that weapon, looked up from the weapons file by record sw
"""
from __future__ import annotations

import logging
import random
from dataclasses import dataclass, field
from typing import Optional, TYPE_CHECKING

from base_classes import PlayerClass
from flags import PlayerFlags
from item_system import weapon_sfx

log = logging.getLogger(__name__)

if TYPE_CHECKING:
    from player import Player

# ---------------------------------------------------------------------------
# Weapon-class → SPUR wa integer
# ---------------------------------------------------------------------------

_WA: dict[str, int] = {
    'hack_slash_bash': 1,
    'poke_jab':        2,
    'pole_range':      3,
    'projectile':      5,
    'proximity':       6,
    'energy':         10,
}

# ---------------------------------------------------------------------------
# Battle-experience (vp) tier bonuses — SPUR.WEAPON.S lines 58-59.
#   GREEN   (0-39):  no bonus
#   VETERAN (40-98): +1 to-hit (zu), +1 damage (zv)
#   ELITE   (99):    +2 to-hit, +xp_level damage (scales with player level)
# ---------------------------------------------------------------------------

def battle_exp_bonuses(vp: int, xp_level: int) -> tuple[int, int]:
    """Return (to_hit_bonus, damage_bonus) for a given vp and player level."""
    if vp >= 99:
        return 2, xp_level
    if vp >= 40:
        return 1, 1
    return 0, 0


# Shared display colors for the GREEN/VETERAN/ELITE tiers -- used by
# commands/ready.py (weapon battle exp) and commands/stats.py (shield
# skill) so both show the identical badge for the identical thresholds.
TIER_THRESHOLDS = [
    (99, 'ELITE',   '|light_cyan|'),
    (40, 'VETERAN', '|yellow|'),
    (0,  'GREEN',   '|green|'),
]


def tier_label(vp: int) -> str:
    """Return a colour-coded tier badge for display, e.g.
    '|yellow|[[ VETERAN ]]|reset|'.

    Brackets are double-escaped ([[ ]]) so formatting.py's
    highlight_brackets() renders them as literal text instead of
    re-highlighting the badge in its own default color on top of the
    tier color set here -- without this, the badge showed nested/
    doubled ANSI codes (e.g. green-then-red) wherever it's displayed
    (commands/stats.py's Shield skill line, commands/ready.py's weapon/
    shield battle-exp badges). Same escape convention commands/
    list_locations.py's usage message and commands/help.py's _esc() use.
    """
    for threshold, name, color in TIER_THRESHOLDS:
        if vp >= threshold:
            return f'{color}[[ {name} ]]|reset|'
    return ''


# Shield-block proficiency is not part of original SPUR (there, block
# chance comes purely from the shield's own condition value). New tracked
# mechanic: mirrors battle_exp_bonuses' GREEN/VETERAN/ELITE tiers, adding a
# small bonus to the block-threshold roll once a player has blocked enough
# hits with a shield equipped. See player.py's gain_shield_proficiency().
def shield_exp_bonus(shield_proficiency: int) -> int:
    """Return an additive bonus to shield_thresh for a given proficiency."""
    if shield_proficiency >= 99:
        return 2
    if shield_proficiency >= 40:
        return 1
    return 0


def assemble_zu_zv(weapon, player_battle_exp: int, xp_level: int,
                   class_to_hit: int = 0, class_damage: int = 0,
                   ) -> tuple[int, int]:
    """
    Assemble zu (skill/to-hit) and zv (damage bonus) for one swing.

    class_to_hit / class_damage come from item_system.weapon_bonus()
    (SPUR yz / yx from the 'special' subroutine).
    """
    exp_hit, exp_dmg = battle_exp_bonuses(player_battle_exp, xp_level)
    return class_to_hit + exp_hit, class_damage + exp_dmg


# ---------------------------------------------------------------------------
# Hit-threshold computation (SPUR.COMBAT.S p.attack, lines 106-113)
# ---------------------------------------------------------------------------

def hit_threshold(weapon_class_str: str, monster_size: int,
                  zu: int, xp_level: int) -> int:
    """
    Compute p2: the d10 roll must be ≤ p2 to hit.

    weapon_class_str: WeaponClass.value, e.g. 'hack_slash_bash'
    monster_size:     1 (huge) … 7 (swift), from monster['to_hit'] (SPUR ma)
    """
    wa = _WA.get(weapon_class_str.lower(), 1)
    ma = monster_size or 4                       # default: man-sized

    if wa == 2:                                   # poke / jab
        p2 = ma - wa
    elif wa == 3 and ma < 6:                      # pole / range vs larger
        p2 = 7 - ma
    elif wa == 3 and ma >= 6:                     # pole / range vs swift/small
        p2 = ma - 3
    elif wa == 5 and ma < 6:                      # projectile vs larger
        p2 = ma
    elif wa == 5 and ma >= 6:                     # projectile vs swift/small
        p2 = 10 - ma
    elif wa in (8, 10):                           # ammo / energy
        p2 = wa - ma
    else:                                         # hack/slash/bash, proximity, unknown
        p2 = 3

    return min(7, p2 + zu + xp_level)


# ---------------------------------------------------------------------------
# Result types
# ---------------------------------------------------------------------------

@dataclass
class SpecialWeaponResult:
    """Output of check_special_weapon().

    Encodes which SPUR.COMBAT.S special-weapon branch applies for one swing.
    engine.py reads this to choose narration; resolution.py applies it to
    the AttackResult before returning.

    SPUR source references:
      sw$=""  → no_requirement=True         (line 127: goto p.a0)
      STORM in wr$ + sw$!="" → instant_kill (lines 128-129: ms=0)
      wr$!=sw$ → is_ineffective             (line 134: goto advent)
      wr$==sw$ → guaranteed_hit + bonus 2   (lines 135, 151)
      EXCALIBUR vs evil/good → damage_multiplier   (lines 147-148)
      WRAITH DAGGER vs #70  → damage_flat_bonus=40 (line 150)
      STORM/CANNON/hack-slash → storm_penetration  (line 158: b=b+xp after armor)
      STORM early-fight       → is_storm           (asserts its will, glee on kill)
      loud weapon hit sound   → scare_eligible     (scare subroutine lines 423-430)
    """
    required_weapon_name: str   = ''     # '' → no special weapon required (sw$="")
    is_ineffective:       bool  = False  # wrong weapon → attack cancelled
    instant_kill:         bool  = False  # STORM weapon → monster hp → 0
    guaranteed_hit:       bool  = False  # correct weapon → p2=10
    damage_bonus:         int   = 0      # +2 for using the required weapon
    damage_multiplier:    float = 1.0    # EXCALIBUR vs evil (×2) or good (×0.5)
    damage_flat_bonus:    int   = 0      # WRAITH DAGGER +40
    storm_penetration:    int   = 0      # SPUR line 158: +xp_level after armor (STORM/CANNON/hack-slash)
    is_storm:             bool  = False  # weapon name contains "STORM"
    scare_eligible:       bool  = False  # loud hit sound → 10% monster-scare check


@dataclass
class AttackResult:
    """Outcome of one player (or bystander) swing at a monster."""
    hit:           bool
    damage:        int          # 0 on miss
    weapon_name:   str  = ''
    weapon_id:     int  = 0     # weapon used this swing (id_number); not itself
                                # how battle exp is awarded -- see
                                # CombatSession._monster_dies(), which reads
                                # ctx.player.readied_weapon directly on a kill
    attacker_name: str  = ''
    ease_helped:   bool = False  # "(EASE OF USE HELPS!)" fast-path triggered
    is_surprise:   bool = False
    is_critical:   bool = False  # Assassin class critical hit
    ineffective:     bool = False  # special weapon required but wrong weapon used
    instant_kill:    bool = False  # STORM weapon vs special-weapon monster
    monster_scared:  bool = False  # loud weapon scared monster away (scare subroutine)
    bad_weapon_choice: bool = False  # p2<3: weapon is a poor match for this monster (SPUR.COMBAT.S:119)
    # SPUR.COMBAT.S lines 162-163: FIREBALL weapons get 10%-chance secondary heat burst
    fireball_secondary: int  = 0
    # SPUR.COMBAT.S line 164: hitting for >4 damage has a 60% chance of raising player DEX
    dex_improved:       bool = False
    # Ammo status (SPUR.COMBAT.S vn/vl): round_max=0 means this weapon doesn't
    # use ammo at all (melee, or STORM which bypasses ammo). round_max>0 means
    # it does; round_count is then rounds remaining (0 = needs reload), or
    # None if the swing was blocked outright because it was already empty
    # (SPUR.COMBAT.S:84 "NO AMMO READY!" -- no round fired, no sfx, no attack).
    round_count: Optional[int] = None
    round_max:   int = 0
    sfx: Optional[str] = None  # weapon's hit/miss sound effect for this swing (item_system.weapon_sfx)
    # Mounted CHARGE (skip branch SPUR.COMBAT.S m.attack/p.attack):
    is_charge:     bool = False  # CHARGE bonus applied (+2 hit threshold, x2 damage)
    miss_over_top: bool = False  # mounted + melee weapon whiffed clean over a small monster


@dataclass
class MonsterAttackResult:
    """Outcome of one monster swing at a player."""
    hit:               bool
    damage:            int
    shield_blocked:    int  = 0
    armor_blocked:     int  = 0
    shield_degraded:   int  = 0   # shield % lost this hit
    armor_degraded:    int  = 0   # armor % lost this hit
    shield_destroyed:  bool = False
    armor_destroyed:   bool = False
    # special effects — handled by effects.py after engine applies damage
    poisoned:  bool = False
    diseased:  bool = False
    # SPUR medusa section: fire_attack flag → extra burn damage bypassing armor
    fire_damage:        int  = 0
    # SPUR.COMBAT.S:276: level 6+ (player.map_level, SPUR's cl>5) swaps the
    # "FIRE!" flavor line for "LAZER FIRE!" and hits harder.
    fire_is_laser:       bool = False
    # SPUR.COMBAT.S:280: cl>5 and the player has a Lazer Shield readied ->
    # unconditional damage halving, "[ THE LAZER SHIELD FLASHES! ]".
    fire_shield_blocked: bool = False
    # SPUR & flag (experience_drain): drains ep on a hit (~20% chance)
    experience_drained: int  = 0
    # SPUR.COMBAT.S:267 "[WIZARDS GLOW FLASHES]": damage the caster's
    # Wizard's Glow aura (commands/cast.py) turned aside on this hit.
    glow_absorbed:      int  = 0
    # SPUR line 212: taking damage > 4 has a chance to reduce player DEX
    dex_lost:           bool = False
    # SPUR.COMBAT.S:306: ps=ps-b — dodging part of a blow tires the player:
    # half of what was avoided comes off Strength (ps)
    strength_lost:      int  = 0
    # SPUR.COMBAT.S "medusa" section, lines ~277-284: a petrify monster
    # (20% chance per attack) may attempt to petrify the player (10% chance to
    # succeed once attempted). A successful petrification bypasses the normal
    # hit/damage roll entirely -- see engine.py's handling of this result.
    turn_to_stone_attempted: bool = False
    turned_to_stone:         bool = False
    # New in TADA (Ryan's idea, not a SPUR mechanic): a player is immune
    # to monster attacks on their own birthday -- bypasses every other
    # check in monster_attacks() entirely, including turn-to-stone.
    # engine.py's _narrate_monster_swing() special-cases this instead of
    # the generic "misses you" line. See logon_events/birthday.py's
    # is_birthday_today().
    birthday_gift: bool = False
    # Monster spellcasting (SPUR.COMBAT.S m.attack's cast-trigger check +
    # SPUR.MISC4.S's mon.cst dispatch) -- a +/++ flagged monster (see
    # monsters.py's cast_one_spell/cast_multiple_spells) can replace its
    # whole swing with one of three effects instead of a normal attack.
    # See monster_casts_spell() below.
    spell_cast:     str | None = None   # 'endurance' | 'destroy' | 'teleport'
    cast_narration: list       = field(default_factory=list)
    monster_heal:   int        = 0      # 'endurance': added to the monster's own HP
    # The blow would have killed an unhurt level 1 player, and engine.py's
    # _spare_rookie() capped it.
    rookie_spared:  bool       = False


@dataclass
class AllyAttackResult:
    """Outcome of one ally swing at a monster (SPUR p.a1 section)."""
    ally_name: str
    hit:       bool
    damage:    int
    # See AttackResult.round_count/round_max: same folded no_ammo/ammo_used scheme.
    round_count: Optional[int] = None
    round_max:   int = 0
    sfx:       Optional[str] = None  # weapon's miss/hit sound effect, if it has a weapon readied


@dataclass
class FleeResult:
    escaped:            bool
    blocked_by_monster: bool = False
    impassable_room:    bool = False  # room flagged @@, **, or << (SPUR.COMBAT.S:74)


# ---------------------------------------------------------------------------
# Special weapon check (SPUR.COMBAT.S lines 127-151, SPUR.MISC4.S lines 132-137)
# ---------------------------------------------------------------------------

def check_special_weapon(
    weapon,
    monster: dict,
    weapons_data: list,
) -> SpecialWeaponResult:
    """
    Determine which special-weapon branch applies for one player swing.

    monster['special_weapon'] is the weapon number (SPUR sw); 0 = no requirement.
    The required weapon name is looked up from weapons_data by that number (SPUR sw$).

    Named-weapon specials (EXCALIBUR, WRAITH DAGGER) are checked independently
    of the sw$ requirement and always apply when the weapon name matches.

    All interactions are logged at INFO level so they appear in the server console.
    """
    weapon_name    = (getattr(weapon, 'name', '') or '').upper() if weapon else ''
    monster_name   = monster.get('name', 'monster')
    monster_number = monster.get('number', 0) or 0
    flags          = monster.get('flags', {}) or {}

    result = SpecialWeaponResult()

    # --- STORM weapon flags (always apply) ---
    # is_storm drives asserts-its-will (engine.py), glee-on-kill (engine.py), and the
    # armor-penetration bonus computed below.
    result.is_storm = 'STORM' in weapon_name

    # Scare-eligible: SPUR.COMBAT.S scare subroutine (lines 423-430) checks
    # vr∈{31,37,55} — THUNDERBOLT, SMALL CANNON, and STORM CROSSBOW by weapon
    # number — not a sound-based heuristic.
    _SCARE_WEAPON_NUMBERS = (31, 37, 55)
    weapon_number = getattr(weapon, 'number', 0) if weapon else 0
    result.scare_eligible = weapon_number in _SCARE_WEAPON_NUMBERS

    # Armor-penetration bonus (SPUR.COMBAT.S line 158):
    #   if (instr("STORM",wr$)) or (instr("CANNON",wr$)) or (wa=2) then b=b+xp
    # wa=2 in SPUR is hack/slash/bash.  storm_penetration is set to xp_level in
    # player_attacks (where xp_level is known); we just flag the eligibility here.
    wc = getattr(weapon, 'weapon_class', None) if weapon else None
    wc_str = (wc.value if hasattr(wc, 'value') else str(wc)).lower() if wc else ''
    if result.is_storm or 'CANNON' in weapon_name or wc_str == 'hack_slash_bash':
        result.storm_penetration = -1   # sentinel: player_attacks will fill in xp_level

    # --- Named-weapon specials (always apply, independent of sw$) ---
    if 'EXCALIBUR' in weapon_name:
        if flags.get('evil'):
            result.damage_multiplier = 2.0
            log.info('special_weapon: EXCALIBUR vs evil %r → damage ×2', monster_name)
        elif flags.get('good'):
            result.damage_multiplier = 0.5
            log.info('special_weapon: EXCALIBUR vs good %r → damage ÷2', monster_name)

    if 'WRAITH DAGGER' in weapon_name and monster_number == 70:
        result.damage_flat_bonus += 40
        log.info('special_weapon: WRAITH DAGGER vs wraith → +40 damage')

    # --- Required-weapon check (sw / sw$) ---
    sw = monster.get('special_weapon', 0) or 0
    if not sw:
        return result   # no requirement; normal combat

    sw_name = ''
    for w in (weapons_data or []):
        if w.get('number') == sw:
            sw_name = (w.get('name') or '').upper()
            break
    if not sw_name:
        log.warning(
            'check_special_weapon: monster %r requires weapon #%d but not found in weapons_data',
            monster_name, sw,
        )
        return result

    result.required_weapon_name = sw_name

    # STORM weapon: instant kill when a special weapon is required (SPUR.COMBAT.S lines 128-129)
    if 'STORM' in weapon_name:
        result.instant_kill = True
        log.info(
            'special_weapon: STORM weapon %r vs %r (requires %r) → instant kill',
            weapon_name, monster_name, sw_name,
        )
        return result

    # Wrong weapon: attack is ineffective (SPUR.COMBAT.S line 134)
    if weapon_name != sw_name:
        result.is_ineffective = True
        log.info(
            'special_weapon: %r is ineffective against %r (requires %r)',
            weapon_name or '(unarmed)', monster_name, sw_name,
        )
        return result

    # Correct special weapon: guaranteed hit + damage bonus (SPUR.COMBAT.S lines 135, 151)
    result.guaranteed_hit = True
    result.damage_bonus   = 2
    log.info(
        'special_weapon: %r is the required weapon for %r → guaranteed hit, +2 damage',
        weapon_name, monster_name,
    )
    return result


# ---------------------------------------------------------------------------
# Player attacks monster
# ---------------------------------------------------------------------------

def player_attacks(
    player,
    weapon,                      # Weapon item or None (unarmed)
    monster: dict,
    *,
    is_surprise:         bool = False,
    is_lurking:          bool = False,
    xp_level:            int  = 1,    # TODO: derive from player.experience once levelling exists
    class_to_hit:        int  = 0,    # pre-computed from item_system.weapon_bonus()
    class_damage:        int  = 0,
    weapons_data:        list = None, # server.weapons list; required for special-weapon checks
    monster_attack_count: int = 0,   # how many times monster has attacked this fight (SPUR vu)
    is_mounted:          bool = False,  # player currently MOUNTED (skip branch instr("*MNT",ys$))
    is_charge:           bool = False,  # player invoked CHARGE this swing
) -> AttackResult:
    """
    Resolve one player attack swing.

    Returns AttackResult.  Caller (engine.py) is responsible for:
      - sending messages via ctx.send() / ctx.send_room()
      - applying monster HP reduction
      - calling player.gain_weapon_experience() for all participants
    """
    weapon_name = getattr(weapon, 'name', 'fists') if weapon else 'fists'
    weapon_id   = getattr(weapon, 'id_number', 0)  if weapon else 0
    # Weapon JSON stores stability and to_hit as the SPUR raw digit × 10 (50-90).
    # SPUR.COMBAT.S expects the raw digit (5-9), so divide by 10 here.
    ws          = (getattr(weapon, 'stability', 50) / 10) if weapon else 5  # SPUR ws: ease of use, 5-9
    wd          = (getattr(weapon, 'to_hit',    50) / 10) if weapon else 5  # SPUR wd: base damage,  3-9
    wc          = getattr(weapon, 'weapon_class', None) if weapon else None
    wc_str      = (wc.value if hasattr(wc, 'value') else str(wc)) if wc else 'hack_slash_bash'

    exp_dict = getattr(player, 'weapon_experience', {})
    vp       = int(exp_dict.get(str(weapon_id), 0))
    zu, zv   = assemble_zu_zv(weapon, vp, xp_level, class_to_hit, class_damage)

    # Ammo check: projectile and energy weapons consume one round per swing.
    # STORM bypasses ammo entirely (SPUR.COMBAT.S:44–45, 84, 99).
    _needs_ammo = (wc_str in ('projectile', 'energy')
                   and 'STORM' not in weapon_name.upper())
    ammo_rounds = int(getattr(player, 'ammo_rounds', 0) or 0)
    ammo_damage = int(getattr(player, 'ammo_damage', 0) or 0)
    ammo_max    = int(getattr(player, 'ammo_max', 0) or 0) if _needs_ammo else 0
    miss_sfx, hit_sfx = weapon_sfx(weapon) if weapon is not None else (None, None)
    if _needs_ammo and ammo_rounds < 1:
        return AttackResult(
            hit=False, damage=0,
            round_count=None, round_max=ammo_max,
            weapon_name=weapon_name, weapon_id=weapon_id,
            attacker_name=getattr(player, 'name', ''),
        )
    # SPUR.COMBAT.S:99 vn=vn-1 -- one round fires (or is consumed) this swing,
    # win, lose, or ineffective, as long as the weapon actually fired.
    _round_count = (ammo_rounds - 1) if _needs_ammo else None

    # Special weapon check (SPUR.COMBAT.S lines 127-151)
    sw = check_special_weapon(weapon, monster, weapons_data or [])
    # Resolve storm_penetration sentinel: fill in actual xp_level now that we have it.
    # SPUR.COMBAT.S line 158: b=b+xp after armor for STORM/CANNON/hack-slash weapons.
    if sw.storm_penetration == -1:
        sw.storm_penetration = xp_level

    # Ineffective: wrong weapon for this monster, attack cancelled (SPUR line 134)
    if sw.is_ineffective:
        return AttackResult(
            hit=False, damage=0, ineffective=True,
            weapon_name=weapon_name, weapon_id=weapon_id,
            attacker_name=getattr(player, 'name', ''),
            round_count=_round_count, round_max=ammo_max, sfx=miss_sfx,
        )

    # Instant kill: STORM weapon vs special-weapon monster (SPUR lines 128-129: ms=0)
    if sw.instant_kill:
        monster_hp = int(monster.get('strength') or monster.get('hit_points') or 9999)
        return AttackResult(
            hit=True, damage=monster_hp, instant_kill=True,
            weapon_name=weapon_name, weapon_id=weapon_id,
            attacker_name=getattr(player, 'name', ''),
            round_count=_round_count, round_max=ammo_max, sfx=hit_sfx,
        )

    ma = monster.get('to_hit') or 4              # SPUR ma
    wa = _WA.get(wc_str.lower(), 1)

    # Miss over the top (skip branch SPUR.COMBAT.S:156): mounted with a melee
    # weapon (wa<5 -- hack/slash/bash, poke/jab, pole/range) can whiff clean
    # over a small/agile monster, independent of the normal hit roll.
    if is_mounted and wa < 5:
        top_roll = random.randint(1, 10)
        if top_roll < ma:
            return AttackResult(
                hit=False, damage=0, miss_over_top=True,
                weapon_name=weapon_name, weapon_id=weapon_id,
                attacker_name=getattr(player, 'name', ''),
                round_count=_round_count, round_max=ammo_max, sfx=miss_sfx,
            )

    p2 = hit_threshold(wc_str, ma, zu, xp_level)
    if is_surprise:
        p2 += 2
    # Lurking behind allies reduces effective hit skill (SPUR vq=2 → p2-vq)
    if is_lurking:
        p2 -= 2
    # CHARGE: +2 hit threshold (skip branch SPUR.COMBAT.S:139: if zw=1 p2=p2+2)
    if is_charge:
        p2 += 2
    # Correct special weapon → guaranteed hit (SPUR line 135: p2=10)
    if sw.guaranteed_hit:
        p2 = 10

    # Bad weapon choice: hit threshold is too low to be effective (SPUR.COMBAT.S:119)
    bad_weapon_choice = p2 < 3 and not sw.guaranteed_hit

    a = random.randint(1, 10)                    # SPUR rnd.10a

    # Fast-path: "ease of use helps!" (SPUR line 139: if a > ws+2)
    ease_helped = not is_lurking and not sw.guaranteed_hit and (a > ws + 2)
    if ease_helped:
        dmg = _calc_player_damage(ws, wd, zv, monster, xp_level,
                                   is_surprise=is_surprise,
                                   char_class=getattr(player, 'char_class', None),
                                   storm_penetration=sw.storm_penetration)
        dmg = _apply_special_weapon_damage(dmg, sw)
        dmg += ammo_damage  # SPUR.COMBAT.S:144 b=b+vm
        # CHARGE: double damage (skip branch SPUR.COMBAT.S:170: if zw=1 b=b*2)
        if is_charge:
            dmg *= 2
        scared = _scare_check(sw, monster, monster_attack_count)
        return AttackResult(
            hit=True, damage=dmg,
            weapon_name=weapon_name, weapon_id=weapon_id,
            attacker_name=getattr(player, 'name', ''),
            ease_helped=True, is_surprise=is_surprise,
            bad_weapon_choice=bad_weapon_choice,
            monster_scared=scared,
            round_count=_round_count, round_max=ammo_max, sfx=hit_sfx,
            is_charge=is_charge,
        )

    # Miss check (SPUR line 141: if a > p2-vq → missed)
    if a > p2:
        # Scare can still fire on a miss (SPUR line 141 calls gosub scare before p.a1)
        scared = _scare_check(sw, monster, monster_attack_count)
        return AttackResult(
            hit=False, damage=0,
            weapon_name=weapon_name, weapon_id=weapon_id,
            attacker_name=getattr(player, 'name', ''),
            bad_weapon_choice=bad_weapon_choice,
            monster_scared=scared,
            round_count=_round_count, round_max=ammo_max, sfx=miss_sfx,
        )

    # Hit
    char_class = getattr(player, 'char_class', None)
    dmg = _calc_player_damage(ws, wd, zv, monster, xp_level,
                               is_surprise=is_surprise, char_class=char_class,
                               storm_penetration=sw.storm_penetration)
    dmg = _apply_special_weapon_damage(dmg, sw)
    dmg += ammo_damage  # SPUR.COMBAT.S:144 b=b+vm

    # Assassin critical hit: 1-in-10 chance to double damage (SPUR line 146)
    is_critical = False
    try:
        from base_classes import PlayerClass
        if char_class == PlayerClass.ASSASSIN and random.randint(1, 10) == 10:
            dmg *= 2
            is_critical = True
    except Exception:
        pass

    # CHARGE: double damage (skip branch SPUR.COMBAT.S:170: if zw=1 b=b*2)
    if is_charge:
        dmg *= 2

    # Scare check: loud weapon in early fight can frighten monster away after a hit
    # (SPUR.COMBAT.S lines 423-430, called from both hit and miss paths)
    scared = _scare_check(sw, monster, monster_attack_count)

    # FIREBALL secondary heat burst (SPUR.COMBAT.S lines 162-163):
    #   if (vr=43) or (instr("FIREBALL",wr$)) gosub rnd.10z: if z=5 → secondary damage
    #   z = rnd.10z/2 * xp_level + 1
    fireball_secondary = 0
    if 'FIREBALL' in weapon_name.upper() and random.randint(1, 10) == 5:
        z = random.randint(1, 10)
        fireball_secondary = max(1, int(z / 2 * xp_level + 1))

    # DEX improvement on a significant hit (SPUR.COMBAT.S line 164):
    #   if (b>4) and (pd<15) then gosub rnd.10z: if z<6 pd=pd+1
    dex_improved = False
    if dmg > 4:
        pd = int((getattr(player, 'stats', None) or {}).get('Dexterity', 10))
        if pd < 15 and random.randint(1, 10) < 6:
            dex_improved = True

    return AttackResult(
        hit=True, damage=dmg,
        weapon_name=weapon_name, weapon_id=weapon_id,
        attacker_name=getattr(player, 'name', ''),
        is_surprise=is_surprise, is_critical=is_critical,
        bad_weapon_choice=bad_weapon_choice,
        monster_scared=scared,
        fireball_secondary=fireball_secondary,
        dex_improved=dex_improved,
        round_count=_round_count, round_max=ammo_max, sfx=hit_sfx,
        is_charge=is_charge,
    )


def _apply_special_weapon_damage(dmg: int, sw: SpecialWeaponResult) -> int:
    """Apply special-weapon damage modifiers after base damage is computed."""
    result = dmg + sw.damage_bonus
    result = int(result * sw.damage_multiplier)
    result = result + sw.damage_flat_bonus
    return max(0, result)


def _scare_check(sw: SpecialWeaponResult, monster: dict,
                 monster_attack_count: int) -> bool:
    """
    SPUR.COMBAT.S scare subroutine (lines 423-430).

    THUNDERBOLT, SMALL CANNON, or STORM CROSSBOW has a 10% chance of
    frightening a monster away during the first exchange of combat.

      if (random(10)<>5) or (vu>1) return     ← 10% chance, vu<=1 only
      if (vr<>31) and (vr<>55) and (vr<>37)   ← must be one of the 3 weapons
      if (instr(":",wy$) or instr(".",wy$))   ← mechanical/tough monsters immune
    """
    if not sw.scare_eligible:
        return False
    if monster_attack_count > 1:              # SPUR: vu>1 → return
        return False
    flags = monster.get('flags', {}) or {}
    if flags.get('mechanical') or flags.get('tough'):
        return False
    triggered = (random.randint(1, 10) == 5)  # SPUR: random(10)<>5 → skip (10% fire)
    if triggered:
        log.info('scare: %r frightened by %r (loud weapon, early combat)',
                 monster.get('name', 'monster'), sw.scare_eligible)
    return triggered


def _calc_player_damage(ws: float, wd: float, zv: int, monster: dict, xp_level: int,
                         is_surprise: bool = False, char_class=None,
                         storm_penetration: int = 0) -> int:
    """
    Damage formula (SPUR.COMBAT.S p.a5, lines 126, 143-163):
        b = random(2.0 … wd+2)             ← wd = to_hit/10 (3-9), base damage roll
        b = (b * ws / 10) + zv - 1         ← ws = stability/10 (5-9), ease-of-use scale
        if surprise: b += 3
        if b > 10: b = (b * 4) // 5        ← soft damage cap
        armor reduction from monster flags
    """
    b = random.uniform(2.0, wd + 2.0)
    b = (b * ws / 10) + zv - 1
    if is_surprise:
        b += 3
    if b > 10:
        b = (b * 4) / 5

    # Monster armor reduces damage by xp_level-scaled amounts (SPUR lines 154-158).
    # After armor, STORM/CANNON/hack-slash add back xp_level (storm_penetration).
    #   Light armor (SPUR line 155): if wa<10 b=b-(xp*2)
    #   Heavy armor (SPUR line 156): b=(b-2)-xp  (additional on top of light)
    #   Penetration (SPUR line 158): b=b+xp  (STORM/CANNON/hack-slash offset)
    flags = monster.get('flags', {})
    if flags.get('heavy_armor'):
        b = b - (xp_level * 2) - 2 - xp_level
    elif flags.get('light_armor'):
        b = b - (xp_level * 2)
    b += storm_penetration

    return max(0, int(b))


# ---------------------------------------------------------------------------
# Monster attacks player
# ---------------------------------------------------------------------------

def monster_attacks(monster: dict, player, *, stone_blocked: bool = False,
                     spells_used: set | None = None) -> MonsterAttackResult:
    """
    Resolve one monster attack against the player.
    (SPUR.COMBAT.S m.attack / medusa section, lines 217-322)

    stone_blocked: True once the Crystal Pendant has blocked this monster's
    turn-to-stone for the rest of the encounter (SPUR.MISC4.S mon.set/stone
    -- resolved once per encounter by the caller, not per attack; see
    combat/engine.py CombatSession._check_crystal_pendant()).

    spells_used: per-encounter set of which monster spells have already
    fired this fight (see monster_casts_spell()) -- mutated in place by
    this call; caller owns the set's lifetime (combat/engine.py
    CombatSession._spells_used, one per fight, same pattern as
    stone_blocked).

    Returns MonsterAttackResult.  Caller applies hp loss, shield/armor
    degradation, and passes poisoned/diseased to effects.py.
    """
    # Birthday immunity (New in TADA, Ryan's idea -- not a SPUR mechanic):
    # checked first, ahead of everything else (including monster
    # spellcasting below), so nothing about this attack can touch the
    # player at all today. Sysop-gated by the same
    # config.birthday_greeting_enabled toggle that controls the rest of
    # the birthday event, so disabling it turns off the whole package
    # consistently rather than leaving immunity on by itself.
    from config import config as _server_config
    if _server_config.birthday_greeting_enabled:
        from logon_events.birthday import is_birthday_today
        if is_birthday_today(player):
            return MonsterAttackResult(hit=False, damage=0, birthday_gift=True)

    # Monster spellcasting (SPUR.COMBAT.S m.attack's cast-trigger check,
    # lines 226-228): a +/++ flagged monster can replace this whole swing
    # with a self-heal, direct damage, or (multi-cast only) a teleport
    # that ends the fight. Checked next, ahead of turn-to-stone, matching
    # SPUR's own ordering (the cast-trigger runs before the medusa/
    # petrify section in m.attack).
    from combat.monster_spells import monster_casts_spell
    cast_result = monster_casts_spell(monster, player, spells_used if spells_used is not None else set())
    if cast_result is not None:
        return cast_result

    # Turn to stone (SPUR.COMBAT.S "medusa" section): a petrify
    # monster has a 20% chance per attack to attempt this instead of a normal
    # swing; on attempt, a 10% chance to succeed. Either way this replaces the
    # rest of the attack for this round -- no normal hit/damage roll happens.
    if (not stone_blocked
            and (monster.get('flags', {}) or {}).get('petrify')
            and random.randint(1, 10) <= 2):
        succeeded = random.randint(1, 10) == 1
        return MonsterAttackResult(
            hit=False, damage=0,
            turn_to_stone_attempted=True, turned_to_stone=succeeded,
        )

    ma  = monster.get('to_hit') or 4    # SPUR ma: size/attack rating
    ms  = monster.get('strength') or 5  # SPUR ms: monster damage capacity

    # Carrying-capacity dodge modifier (SPUR zo) — placeholder until
    # inventory weight is tracked
    zo = 1

    # Hit threshold (SPUR line 257: p1=(ma+zo-1)/2, clamped 3-8)
    p1 = max(3, min(8, int((ma + zo - 1) / 2)))
    a  = random.randint(1, 10)
    if a >= p1:                          # SPUR line 260: if a<p1 → hit
        return MonsterAttackResult(hit=False, damage=0)

    # Raw damage (SPUR lines 261-263: three rnd.10a rolls averaged)
    r1 = random.randint(1, 10)
    r2 = random.randint(1, 10)
    r3 = random.randint(1, 10)
    raw = float((r1 + r2 + r3) / 3)
    raw += (8 - ma)                      # bigger monsters hit harder

    # Wizard's Glow (SPUR.COMBAT.S:267: `if instr(mid$(zu$,7,1),"23")
    # print "[WIZARDS GLOW FLASHES]":a=a-2`) -- applied ahead of the
    # shield, same place SPUR has it. engine.py spends the round.
    glow_absorbed = 0
    if int(getattr(player, 'wizard_glow', None) or 0) > 0:
        glow_absorbed = min(2, max(0, int(raw)))
        raw -= glow_absorbed

    # Shield block (SPUR lines 269-286) -- two distinct phases (see message
    # #14, "Shields in Monster Combat"): phase 1 decides whether the shield
    # gets a hand in this attack at all, phase 2 (only reached on a phase-1
    # success) decides how much damage it soaks up.
    #
    # TODO: neither phase reads PlayerStat.STR or PlayerStat.DEX -- raw arm
    # strength holding a shield steady, and agility keeping it positioned in
    # time to block, both plausibly belong here too (not part of original
    # SPUR). combat/duel.py's _resolve_bash() has the same gap for its
    # shield-bash tactic. Neither is read yet.
    shield           = int(getattr(player, 'shield', 0) or 0)
    shield_blocked   = 0
    shield_degraded  = 0
    shield_destroyed = False
    if shield > 0:
        shield_trained = bool(player.query_flag(PlayerFlags.SHIELD_TRAINED))

        # Phase 1 (SPUR lines 270-273): z1 <= yz means the shield takes the
        # hit; z1 > yz means the monster slips past it entirely. yz = 2 +
        # xp_level (capped 8) is message #14's "20 + level*10%, max 80%"
        # base probability. Formal shield training shifts z1 down (+20%
        # effective block chance); ma>6 (small/swift monsters) shifts it up
        # (harder to block); ma<4 (large/huge monsters) shifts it down
        # (easier to block) -- message #14's Small/Swift/-, Large/Huge/+
        # modifiers.
        active_shield_id = getattr(player, 'active_shield_id', None)
        prof_dict        = getattr(player, 'shield_proficiency', {}) or {}
        shield_prof      = int(prof_dict.get(str(active_shield_id), 0)) if active_shield_id is not None else 0
        xp_level         = int(getattr(player, 'xp_level', 1) or 1)

        z1 = random.randint(1, 10)
        if shield_trained:
            z1 -= 2
        if ma > 6:
            z1 += (ma - 6)
        if ma < 4:
            z1 -= (4 - ma)
        # shield_exp_bonus() is TADA's own per-item proficiency system (not
        # part of original SPUR) -- it stacks on top as extra effective
        # block chance, same slot formal training uses.
        z1 -= shield_exp_bonus(shield_prof)
        yz = min(8, 2 + xp_level)

        if z1 <= yz:
            # Phase 2 (SPUR lines 277-286): damage absorbed.
            z2 = 2 + (shield // 25) + random.randint(0, 2)
            if getattr(player, 'char_class', None) == PlayerClass.PALADIN:
                z2 += 2
            if shield_trained:
                z2 += 1
            shield_blocked = min(int(raw), max(0, z2))
            raw -= shield_blocked

            # Shield condition lost this hit (SPUR line 281).
            shield_degraded = 1 + random.randint(0, max(0, 10 - ma))
            if shield_trained:
                shield_degraded = max(0, shield_degraded - 1)

            # Chance the shield is torn away and smashed outright (SPUR
            # lines 283-284) -- fixed per monster size, *not* tied to the
            # random degradation roll above. Message #14's rip-chance table
            # (Huge=16%, Large=13%, Big=10%, Man sized=6%) is exactly
            # 2*(7-ma)/60 for ma=2..5; formal training shaves 2 off (7-ma)
            # before doubling, i.e. -3.3%.
            rip_z = 0
            if ma < 6:
                rip_z = 7 - ma
                if shield_trained:
                    rip_z -= 1
            rip_z = max(0, rip_z) * 2
            if random.randint(0, 59) < rip_z:
                shield_destroyed = True
                shield_degraded  = shield

    # Armor block (SPUR lines 288-299)
    armor           = int(getattr(player, 'armor', 0) or 0)
    armor_blocked   = 0
    armor_degraded  = 0
    armor_destroyed = False
    if armor > 0 and raw > 0:
        block_base  = 2 + (armor // 10)
        p_roll      = 2 + random.randint(0, block_base)
        ar_deg      = 1 + (armor // 20) + random.randint(0, 2)
        if p_roll <= ar_deg:
            armor_blocked  = min(int(raw), p_roll)
            armor_degraded = ar_deg
            if random.randint(0, 99) < ar_deg * 2:
                armor_destroyed = ar_deg >= armor
                armor_degraded  = min(ar_deg, armor)
            raw -= armor_blocked

    # SPUR.COMBAT.S:306, both branches: `b=a:a=random(a*100):a=a/100+1:b=b-a:
    # b=b/2:if ps>b then if b>0 ps=ps-b:print "MORE FATIGUED)"`. What got past
    # the shield and armor (b) is only the *most* the blow can do: the damage
    # is a fresh roll of 1 to that. The part the player avoided tires them
    # instead, at half a Strength point each -- so a blow costs a lot of hit
    # points or some Strength, not a lot of both.
    potential = max(0, int(raw))
    damage    = random.randint(1, potential) if potential > 0 else 0

    # Special-effect triggers (checked by engine, applied by effects.py)
    flags    = monster.get('flags', {})
    poisoned = diseased = False
    if damage > 0:
        if flags.get('poisonous_attack') and random.randint(1, 10) < 3:
            poisoned = True
        if flags.get('diseased_attack') and random.randint(1, 10) < 3:
            diseased = True

    # Fire attack / laser (SPUR medusa section): bypasses armor entirely.
    # SPUR: a=2 (fire) or a=5 (lazer, cl>5); plasma cannon (;;) adds 4 more.
    fire_damage = 0
    fire_is_laser = False
    fire_shield_blocked = False
    if flags.get('fire_attack'):
        map_level = int(getattr(player, 'map_level', 1) or 1)
        fire_is_laser = map_level >= 6
        fire_damage = (5 if fire_is_laser else 2) + random.randint(0, 3)
        if flags.get('heavy_armor'):    # plasma cannon variant (SPUR: z=4 extra)
            fire_damage += 2
        # SPUR.COMBAT.S:280 -- unconditional halving on a readied Lazer
        # Shield (objects.json #116). Deliberately NOT the shield-skill-gated
        # block encounters/meteor.py uses for the unrelated meteor CRUNCH --
        # that gating was Ryan's own divergence *from* this exact SPUR
        # mechanic (see that module's docstring), so a monster's aimed
        # energy weapon gets the real, unconditional SPUR behavior.
        if fire_is_laser and getattr(player, 'active_shield_id', None) == 116:
            fire_shield_blocked = True
            fire_damage = fire_damage // 2

    # Experience drain (SPUR & flag): ~20% chance on a solid hit to drain xp
    # SPUR: if instr("&",wy$) and ep>(xp*13) and z<3: ep=ep-(xp*13)
    experience_drained = 0
    if damage > 0 and flags.get('experience_drain') and random.randint(1, 10) < 3:
        xp_lv = max(1, int(getattr(player, 'xp_level', 1) or 1))
        drain = xp_lv * 13
        ep = int(getattr(player, 'experience', 0) or 0)
        if ep > drain:
            experience_drained = drain

    # DEX loss on a hard hit (SPUR.COMBAT.S line 212):
    #   if (a>4) and (pd>0) then pd=pd-1
    dex_lost = False
    if damage > 4:
        pd = int((getattr(player, 'stats', None) or {}).get('Dexterity', 10))
        if pd > 0:
            dex_lost = True

    # Strength drain on hit: half of what was avoided (see `potential`
    # above). ps = Player Strength. `if ps>b`: a blow that would take the
    # last of it takes none at all, so fighting never drops it to 0.
    strength_lost = (potential - damage) // 2
    ps = (getattr(player, 'stats', None) or {}).get('Strength')
    if strength_lost >= int(10 if ps is None else ps):
        strength_lost = 0

    return MonsterAttackResult(
        hit=True, damage=damage,
        shield_blocked=shield_blocked, armor_blocked=armor_blocked,
        shield_degraded=shield_degraded, armor_degraded=armor_degraded,
        shield_destroyed=shield_destroyed, armor_destroyed=armor_destroyed,
        poisoned=poisoned, diseased=diseased,
        fire_damage=fire_damage,
        fire_is_laser=fire_is_laser,
        fire_shield_blocked=fire_shield_blocked,
        experience_drained=experience_drained,
        dex_lost=dex_lost,
        strength_lost=strength_lost,
        glow_absorbed=glow_absorbed,
    )


# ---------------------------------------------------------------------------
# Ally attacks monster (SPUR.COMBAT.S p.a1 section, lines 167-187)
# ---------------------------------------------------------------------------

def ally_attacks(ally_name: str, ally_strength: int, monster: dict,
                 has_light_armor: bool = False,
                 xp_level: int = 1,
                 weapon=None,          # Weapon item or None (unarmed -- SPUR default)
                 ammo_rounds: int = 0,
                 ammo_max: int = 0,
                 ammo_damage: int = 0,
                 to_hit: int = 4) -> AllyAttackResult:
    """
    Resolve one ally attack.  Simpler than player attacks — allies use a
    d10 roll against their own to_hit rating; damage is capped at 8 and
    scaled by player xp level.

    has_light_armor: ally has "!" flag in SPUR (light-armored ally)
    weapon: TADA-only extension -- SPUR allies never carry a weapons.json
        entry (skip branch p.a1 keys its TINK/THUD/CRUNCH sound off a
        strength-tier flag baked into the ally's descriptor string, not a
        weapon class). If the player has GIVEn this ally an actual weapon
        (commands/give.py auto-readies it), key the sfx off its
        WeaponClass instead via item_system.weapon_sfx(), and gate ammo
        the same way player_attacks() does for projectile/energy weapons.
    to_hit: New in TADA -- SPUR's p.a1 never actually consulted the ally's
        own to-hit rating (Ally.to_hit was display-only, e.g. commands/
        stats.py's "Hit%" column). Default of 4 reproduces the old flat
        SPUR threshold (miss if roll>4, i.e. a flat 40% hit chance) for
        any caller that doesn't pass one. Ryan's request.
    """
    needs_ammo = False
    if weapon is not None:
        wc = getattr(weapon, 'weapon_class', None)
        wc_str = wc.value if hasattr(wc, 'value') else str(wc or '')
        wname = (getattr(weapon, 'name', '') or '').upper()
        needs_ammo = wc_str in ('projectile', 'energy') and 'STORM' not in wname
        if needs_ammo and ammo_rounds < 1:
            return AllyAttackResult(
                ally_name=ally_name, hit=False, damage=0,
                round_count=None, round_max=ammo_max,
            )

    round_count = (ammo_rounds - 1) if needs_ammo else None
    round_max   = ammo_max if needs_ammo else 0
    miss_sfx, hit_sfx = weapon_sfx(weapon) if weapon is not None else (None, None)

    armor_bonus = 2 if has_light_armor else 0

    # SPUR line 179 was "z-a > 4 -> missed" (a=armor_bonus), a flat 40%
    # hit chance for every ally regardless of its own to_hit rating. New
    # in TADA: the threshold is now the ally's own to_hit (still a d10
    # roll, still armor_bonus-adjusted) so a 7-to-hit veteran actually
    # lands more often than a 2-to-hit rookie -- Ryan's request.
    roll = random.randint(1, 10) - armor_bonus
    if roll > to_hit:
        return AllyAttackResult(ally_name=ally_name, hit=False, damage=0,
                                 round_count=round_count, round_max=round_max,
                                 sfx=miss_sfx)

    # Damage (SPUR lines 180-186)
    b = (armor_bonus + ally_strength) / 2
    if b > 1:
        b = random.randint(1, int(b))
    b = min(8, b) + (xp_level / 2) + armor_bonus

    flags = monster.get('flags', {})
    if flags.get('heavy_armor') or flags.get('light_armor'):
        b = (b * 2) / 3

    if needs_ammo:
        b += ammo_damage  # SPUR.COMBAT.S:144 b=b+vm, same bonus USE loads for players

    damage = max(0, int(b))
    # No weapon: fall back to SPUR's own TINK/THUD/CRUNCH damage-tier sound
    # (skip branch SPUR.COMBAT.S:203-204), unrelated to weapon_sfx's
    # WeaponClass table since an unarmed SPUR ally has no weapon class.
    if weapon is None:
        sfx = '[CRUNCH]' if damage > 4 else ('[THUD]' if damage > 2 else '[TINK]')
    else:
        sfx = hit_sfx

    return AllyAttackResult(ally_name=ally_name, hit=True, damage=damage,
                             round_count=round_count, round_max=round_max,
                             sfx=sfx)


# ---------------------------------------------------------------------------
# Flee attempt (SPUR.COMBAT.S flee section, line 75)
# ---------------------------------------------------------------------------

_NO_FLEE_ROOM_FLAGS = {'water', 'snow', 'no_flee'}


def flee_attempt(player, monster: dict, monster_is_following: bool = True,
                 room=None) -> FleeResult:
    """
    Can the player escape?

    Impassable if room has any of: water (@@), snow (**), no_flee (<<)
    Monster blocks path if all of: hp > 7, monster is following, tough,
      not mechanical, random(1-10) < xp_level / 3

    SPUR.COMBAT.S flee (master): `if hp>7 if instr(".",wy$) then if not
    instr(":",wy$) gosub rnd.10z:if z<(xp/3) print \\m$" BLOCKS THE PATH!"`
    -- only a 'tough' (wy$ ".") monster ever blocks, with odds that grow
    with the player's level. The skip branch's copy is harsher (z<xp,
    plus a DJINN special case); master's is kept here.
    """
    # Impassable room check (SPUR.COMBAT.S:74)
    room_flags = set(getattr(room, 'flags', None) or [])
    if room_flags & _NO_FLEE_ROOM_FLAGS:
        return FleeResult(escaped=False, impassable_room=True)

    hp    = int(getattr(player, 'hit_points', 1) or 1)
    # Was a hardcoded `xp = 1` stub ("TODO: replace with derived xp_level
    # once levelling exists") -- which made random(1-10) < 1/3 impossible,
    # so no monster could ever block a flee. xp_level exists now.
    xp    = int(getattr(player, 'xp_level', 1) or 1)
    flags = monster.get('flags', {}) or {}

    if (hp > 7 and monster_is_following
            and flags.get('tough')
            and not flags.get('mechanical')
            and random.randint(1, 10) < xp // 3):   # BASIC integer division
        return FleeResult(escaped=False, blocked_by_monster=True)

    return FleeResult(escaped=True)
