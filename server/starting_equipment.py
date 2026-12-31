"""starting_equipment.py — beginner shield/armor/weapon assignment at character creation.

Not part of original SPUR: SPUR.LOGON.S:158-159 rolls shield+armor together
with a single 50% check, and whichever passes is rated random(30) (a 0-29%
intactness). This module is a deliberate deviation, per Ryan: independent
50/50 rolls for shield and armor, a <70% intactness rating, and a starter
weapon chosen by class/race proficiency.

No standalone shield/armor proficiency table exists anywhere in the port
(only item_system.weapon_bonus() has class/race weapon affinities), so
eligibility here is a light gate grounded in existing class/race flavor
text (base_classes.py's PlayerClassText/PlayerRaceText) rather than an
invented table:
  - Wizards are "physically frail" and need their hands free to cast --
    ineligible for both shield and armor.
  - Archers need both hands to draw a bow -- ineligible for a shield only.
  - Pixies are "no taller than a human hand" -- too small for standard-scale
    gear, ineligible for both.

The starter weapon table reuses item_system.weapon_bonus()'s existing
per-class name/weapon_class affinities instead of inventing new proficiency
data -- each pick below is a weapons.json entry that already lines up with
that class's bonus condition.
"""
import random
from typing import Optional

from base_classes import PlayerClass, PlayerRace, PlayerStat
from items import Item, ItemCategory, Weapon

_SHIELD_INELIGIBLE_CLASSES = {PlayerClass.WIZARD, PlayerClass.ARCHER}
_ARMOR_INELIGIBLE_CLASSES = {PlayerClass.WIZARD}
_EQUIPMENT_INELIGIBLE_RACES = {PlayerRace.PIXIE}

# weapons.json "number" -> class.  Picks line up with item_system.weapon_bonus():
_STARTER_WEAPON_BY_CLASS = {
    PlayerClass.WIZARD:   3,   # WOOD STAFF   -- "TAFF" match  (+2 hit / +1 dmg)
    PlayerClass.DRUID:    27,  # WOODEN CLUB  -- "CLUB" match  (+1 / +1)
    PlayerClass.FIGHTER:  1,   # LONG SWORD   -- flat class bonus (+2 / +1)
    PlayerClass.PALADIN:  8,   # MORNING STAR -- flat class bonus (+0 / +1)
    PlayerClass.RANGER:   5,   # SLING        -- projectile, no penalty
    PlayerClass.THIEF:    7,   # DAGGER       -- poke/jab match (+1 / +1)
    PlayerClass.ARCHER:   6,   # LONG BOW     -- " BOW" match   (+2 / +2)
    PlayerClass.ASSASSIN: 18,  # NASTY KNIFE  -- poke/jab match (+2 / +1)
    PlayerClass.KNIGHT:   43,  # SABRE        -- "ABRE" match   (+2 / +3)
}

_INTACTNESS_MIN = 10
_INTACTNESS_MAX = 69  # "<70%" per spec

# objects.json #4 "small shield" -- cheapest shield item (price 2), used as
# the beginner shield so a real, identifiable item backs player.shield's
# condition rating (needed for per-item shield_proficiency tracking; see
# player.py's active_shield_id / gain_shield_proficiency()).
STARTER_SHIELD_ITEM_NUMBER = 4

# objects.json #2 "cloth armor" -- cheapest armor item (price 2), same
# reasoning as the shield above. Added 2026-08-08 alongside the per-item
# durability redesign: previously a starting character's player.armor was
# just a bare rolled number with no item behind it at all (unlike
# player.shield, which already had STARTER_SHIELD_ITEM_NUMBER) -- harmless
# under the old flat-rating model, but under the new one a rating with no
# equipped_entry() to point at gets zeroed the moment combat tries to
# degrade it, instead of gradually wearing down like everything else.
STARTER_ARMOR_ITEM_NUMBER = 2


def _roll_intactness() -> int:
    return random.randint(_INTACTNESS_MIN, _INTACTNESS_MAX)


def roll_shield(char_class, char_race) -> Optional[int]:
    """Return an intactness rating (10-69) on a successful 50/50 roll for an
    eligible class/race, else None (no shield)."""
    if char_class in _SHIELD_INELIGIBLE_CLASSES or char_race in _EQUIPMENT_INELIGIBLE_RACES:
        return None
    return _roll_intactness() if random.random() < 0.5 else None


def roll_armor(char_class, char_race) -> Optional[int]:
    """Return an intactness rating (10-69) on a successful 50/50 roll for an
    eligible class/race, else None (no armor)."""
    if char_class in _ARMOR_INELIGIBLE_CLASSES or char_race in _EQUIPMENT_INELIGIBLE_RACES:
        return None
    return _roll_intactness() if random.random() < 0.5 else None


def starter_weapon_number(char_class) -> Optional[int]:
    """Return the weapons.json 'number' for this class's starter weapon."""
    return _STARTER_WEAPON_BY_CLASS.get(char_class)


# ---------------------------------------------------------------------------
# Handing the gear over -- shared by character creation (commands/
# new_player.py's _assign_equipment()) and guests (outfit_guest(), below)
# ---------------------------------------------------------------------------

def _find_numbered(dicts, number) -> Optional[dict]:
    return next((d for d in dicts or [] if d.get('number') == number), None)


def issue_shield(player, server_items, condition: int) -> None:
    """Give *player* the starter shield, in use, at *condition* percent."""
    from item_system import ItemType
    shield_dict = _find_numbered(server_items, STARTER_SHIELD_ITEM_NUMBER)
    if shield_dict is not None:
        player.inventory.add(Item(
            id_number=shield_dict['number'],
            name=shield_dict['name'],
            category=ItemCategory.ARMOR,
            type=ItemType.SHIELD,
            condition=condition,
        ))
        # active_shield_id links player.shield's condition rating to a
        # real item so shield_proficiency (per-item, like
        # weapon_experience) has something to key off of.
        player.active_shield_id = shield_dict['number']
    player.shield = condition


def issue_armor(player, server_items, condition: int) -> None:
    """Give *player* the starter armor, worn, at *condition* percent."""
    from item_system import ItemType
    armor_dict = _find_numbered(server_items, STARTER_ARMOR_ITEM_NUMBER)
    if armor_dict is not None:
        player.inventory.add(Item(
            id_number=armor_dict['number'],
            name=armor_dict['name'],
            category=ItemCategory.ARMOR,
            type=ItemType.ARMOR,
            condition=condition,
        ))
        player.active_armor_id = armor_dict['number']
    player.armor = condition


def issue_weapon(player, server_weapons, char_class) -> Optional[Weapon]:
    """Give *player* their class's starter weapon and return it (None if the
    class has none, or it isn't in *server_weapons*). Doesn't ready it --
    see ready_starter_weapon()."""
    weapon_dict = _find_numbered(server_weapons, starter_weapon_number(char_class))
    if weapon_dict is None:
        return None
    weapon = Weapon(
        id_number=weapon_dict['number'],
        name=weapon_dict['name'],
        kind=weapon_dict.get('kind'),
        weapon_class=weapon_dict.get('weapon_class'),
        stability=weapon_dict.get('stability', 0),
        to_hit=weapon_dict.get('to_hit', 0),
        price=weapon_dict.get('price', 0),
        sound_effect=tuple(weapon_dict.get('sound_effect') or ('', '')),
        category=ItemCategory.WEAPON,
    )
    player.inventory.add(weapon)
    return weapon


def ready_starter_weapon(player, weapon) -> str:
    """Put *weapon* in the new player's hand, and return the line that says
    so (or says why not).

    Not part of original SPUR, where a new character has to know to READY
    their weapon: newcomers walked into their first fight barehanded. Two
    cases stay in the pack:
      - Strength under READY's own minimum.
      - a bow or sling. Nobody is issued ammunition, and an empty missile
        weapon misses every swing (combat/resolution.py's player_attacks()),
        which is worse than fighting with bare fists.
    """
    from commands.ready import _MIN_STR, _weapon_needs_ammo
    if _weapon_needs_ammo(weapon):
        return ("  It needs ammunition before you |command|READY|reset| it. Olly sells "
                "it in the Shoppe, |command|DOWN|reset| from the first room.")
    if int(player.stats.get(PlayerStat.STR, 0) or 0) < _MIN_STR:
        return ("  You're too weak to hold it yet. |command|REST|reset| or "
                "|command|EAT|reset|, then |command|READY|reset| it.")
    player.readied_weapon = weapon
    return "  It's in your hand, ready to use."


# ---------------------------------------------------------------------------
# Guests
# ---------------------------------------------------------------------------

# A guest skips character creation, so they get a ready-made Fighter: good
# enough to survive a first fight and see what the game is like. Fixed
# rather than rolled, so no guest is unlucky (Player's own default stats
# left about one in seven too weak to ready a weapon).
_GUEST_STATS = {
    PlayerStat.STR: 16, PlayerStat.DEX: 12, PlayerStat.CON: 15,
    PlayerStat.INT: 10, PlayerStat.WIS: 11, PlayerStat.EGY: 15,
    PlayerStat.CHR: 11,
}
_GUEST_HIT_POINTS = 20
_GUEST_CONDITION  = 60  # shield and armor, percent


def outfit_guest(player, server) -> None:
    """Turn a blank GuestPlayer into a Human Fighter with a sword in hand,
    a shield and armor."""
    player.char_class = PlayerClass.FIGHTER
    player.char_race  = PlayerRace.HUMAN
    player.stats.update(_GUEST_STATS)
    player.hit_points = _GUEST_HIT_POINTS

    server_items = getattr(server, 'items', None)
    issue_shield(player, server_items, _GUEST_CONDITION)
    issue_armor(player, server_items, _GUEST_CONDITION)
    weapon = issue_weapon(player, getattr(server, 'weapons', None), PlayerClass.FIGHTER)
    if weapon is not None:
        ready_starter_weapon(player, weapon)
