import json
import logging

monster_flags = [
    (';;',  'heavy_armor'),
    (';',   'light_armor'),
    ('>>',  'chance_find_gold_2x'),
    ('>',   'chance_find_gold'),
    ('++',  'cast_multiple_spells'),
    ('+',   'cast_one_spell'),
    (']',   'double_attacks'),
    (':',   'mechanical'),
    # Confirmed 7/16/26 by grepping every `instr(".",wy$)` site across all
    # SPUR .S source files (was previously guessed as 'increase_strength'
    # -- too narrow): blocks fleeing (SPUR.COMBAT.S:75 "BLOCKS THE PATH!"),
    # adds bonus attack damage (COMBAT.S:264,303), immune to the scare
    # check (COMBAT.S:428), immune to losing track of the player
    # (COMBAT.S:22/MAIN.S:32 skip the detection-loss roll entirely),
    # exempt from the monster-strength cap and gets +10 strength in
    # rd.mons (SPUR.MISC4.S:58-59), and can NEVER be charmed -- neither by
    # the spontaneous encounter roll (MISC4.S:126 `if not instr(".",wy$)
    # zq=1`) nor the CHARM POTION (SPUR.SUB.S:147 "is unaffected by the
    # charm potion!"). monsters.json's real 'increase_strength'==True set
    # is exactly the boss-tier roster (DRAGON, RINGWRAITH, SARUMAN,
    # GUARDIAN, KEEPER, WICKED WITCH, STONE GIANT, ...), confirming this.
    ('.',   'tough'),
    ('E',   'evil'),
    ('G',   'good'),
    ('<',   're_animates'),
    ('#',   'petrify'),
    ('*',   'poisonous_attack'),
    ('@',   'diseased_attack'),
    ('&',   'experience_drain'),
    ('%',   'magic_resistant'),
    ('~',   'appears_unaffected'),
    ('-',   'fire_attack'),
    ('X',   'no_gold'),
    ('$',   'multiple_monsters'),
    ('?',   'no_article'),
    ('AC',  'charmable'),
    ('!',   'has_quote'),
]

monster_flag_labels = {
    # flags with [?] are uncertain usage
    'heavy_armor':          'Heavy armor',
    'light_armor':          'Light armor',
    'chance_find_gold_2x':  '2x chance find gold',
    'chance_find_gold':     'Chance find gold',
    'cast_multiple_spells': 'Cast multiple spells',
    'cast_one_spell':       'Cast one spell',
    'double_attacks':       'Double attacks',
    'mechanical':           'Mechanical being',
    'tough':                'Tough (blocks fleeing, hits harder, always alert, immune to scare/charm)',
    'evil':                 'Evil',
    'good':                 'Good',
    're_animates':          'Re-animates',
    'petrify':   'Petrify',
    'poisonous_attack':     'Poisonous attack',
    'diseased_attack':      'Diseased attack',
    'experience_drain':     'Experience drain',
    'magic_resistant':      'Magic resistant',
    'appears_unaffected':   'Appears unaffected [?]',
    'fire_attack':          'Fire attack',
    'no_gold':              'No gold on body',
    'multiple_monsters':    'Multiple monsters',
    'no_article':           'No article (suppress THE) [?]',
    'charmable':            'Charmable',
    'has_quote':            'Has quote',
}

monster_sizes = {
    1: 'huge',
    2: 'large',
    3: 'big',
    4: 'man_sized',
    5: 'short',
    6: 'small',
    7: 'swift',
}

all_monster_keys = [v for _, v in monster_flags]

empty_monster_flags = {k: False for k in all_monster_keys}

def load_monsters(path: str) -> list[dict]:
    with open(path) as f:
        monsters = json.load(f)
    logging.info("Loaded %d monsters from '%s'", len(monsters), path)
    return monsters


def get_monster(monsters: list[dict], number: int) -> dict | None:
    """Look up a monster by its 'number' field.

    monsters.json's numbering has gaps (e.g. #135 doesn't exist), so a
    monster's position in the list doesn't equal number - 1 -- callers must
    not index the list positionally by a room's stored monster number.
    """
    return next((m for m in monsters if m.get('number') == number), None)


def monster_is_alive(monster: dict, player=None) -> bool:
    """True if *monster*'s hp is positive and, when *player* is given,
    the player hasn't already recorded it as killed.

    Not "monster.get('strength') or monster.get('hit_points') or 1" --
    0 is falsy, so that chain treats a dead (strength=0) monster as
    alive again. And hp alone isn't enough either: monsters.json's
    strength/hit_points is only the shared template -- combat/engine.py's
    CombatSession fights on its own dict(monster) copy, so a kill never
    actually zeroes the global entry. player.dead_monsters is this
    port's actual per-player "have I killed this one" gate (see
    combat/engine.py's _record_kill()), so it has to be checked too.
    """
    hp = monster.get('strength')
    if hp is None:
        hp = monster.get('hit_points', 1)
    if int(hp) <= 0:
        return False
    if player is not None:
        mon_number = monster.get('number')
        if mon_number is not None and mon_number in (getattr(player, 'dead_monsters', None) or []):
            return False
    return True


def monster_has_fled(player, monster_no, *, level, room_no) -> bool:
    """True if *player* should only find tracks where *monster_no* was
    (SPUR's md==2 state). Two ways to get there:

      - player.fled_monsters: a loud weapon scared it off mid-fight, for good
        (combat/engine.py's _record_flee()).
      - player.fled_here: it ran the moment the player surprised it
        (encounters/monster.py's _try_surprise()). It's only gone until the
        player leaves the room, as in SPUR, where rd.mons resets md=0 and
        reads the monster in again on every room entry.
    """
    if monster_no is None or player is None:
        return False
    if monster_no in (getattr(player, 'fled_monsters', None) or []):
        return True
    try:
        here = (int(level), int(room_no), monster_no)
    except (TypeError, ValueError):
        return False
    return getattr(player, 'fled_here', None) == here


def monster_display_name(monster: dict, capitalize: bool = False) -> str:
    """Return a monster's name with its leading article, honoring no_article.

    Monsters flagged no_article (e.g. GOLLUM, DRACULA) are proper names and
    should never be prefixed with "the"/"The".
    """
    name = monster.get('name', 'monster')
    if monster.get('flags', {}).get('no_article'):
        return name
    return f'{"The" if capitalize else "the"} {name}'


def save_monsters(monsters: list[dict], path: str):
    with open(path, 'w') as f:
        json.dump(monsters, f, indent=4)
    logging.info(f"Saved %d monsters to '%s'.", len(monsters), path)


def load_quotes(path: str) -> dict[int, str]:
    """Load monster_quotes.json into {number: quote} (SPUR.MISC4.S monster.quote file)."""
    try:
        with open(path) as f:
            data = json.load(f)
        logging.info("Loaded %d quotes from '%s'", len(data), path)
        return {q['number']: q['quote'] for q in data}
    except FileNotFoundError:
        logging.warning("'%s' not found, quotes unavailable.", path)
        return {}
