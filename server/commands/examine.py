"""commands/examine.py

ExamineCommand -- SPUR.MISC3.S's EXAMINE/X: inspect a specific item, or
(with no target) everything you're carrying and everything in the room.
Split out of look.py (Ryan's request) so LOOK stays a plain "show me
around" command and EXAMINE keeps SPUR's roll-based flavor-text/
"already examined" memory logic separate.

Not yet ported from SPUR.MISC3.S: the "hidden" probe branch's hardcoded
per-room item discoveries (its SPUR room numbers, e.g. level 6 room
752, don't match TADA's current level_6.json at all -- would need a
fresh data-driven redesign, not a literal port).
"""
from __future__ import annotations

import random

from base_classes import PlayerMoneyTypes, PlayerRace
from commands.base_command import Command, CommandResult, Mode
from commands.help import Help, HelpCategory
from flags import PlayerFlags
from items import Item, ItemCategory, Rations, Weapon
from network_context import GameContext
from quests.tuts_treasure import examine as tuts_treasure_examine, is_tuts_treasure
from survival import apply_disease
from tada_utilities import a_or_an, get_article_and_quantity, tip, is_or_are

# SPUR.MISC3.S exam2: a=(random(999)/10)+1; "if a>60 ... fails" -- so the
# roll is a 1-100 uniform draw and examination succeeds 60% of the time.
_EXAMINE_SUCCESS_PCT = 60

# SPUR.MISC3.S mon.dv: i=16:it$="COIN":iv=1 / a>40 "GOLD SACK":iv=3 /
# a>70 "DIAMOND":iv=4 / a>90 "SACK OF DIAMONDS":iv=6. None of those four
# names exist as their own objects.json entries in this port -- mapped
# onto the nearest existing treasure-tier items instead of inventing new
# data entries for names nothing else references. (threshold, item id, name)
_MONSTER_TREASURE_TIERS = [
    (90, 15, 'mound of jewels'),   # rarest -- "SACK OF DIAMONDS" equivalent
    (70, 22, 'diamonds'),          # "DIAMOND" equivalent
    (40, 27, 'diamond pile'),      # "GOLD SACK" equivalent
    (0,  11, 'gold coins'),        # most common -- "COIN" equivalent
]

# SPUR.MISC3.S mon.fd: fd=69:fd$=m$+" MEAT" -- rations.json #69 is
# literally "MONSTER MEAT", so this reuses that pool entry with a
# monster-specific display name instead of inventing a new one.
_MONSTER_MEAT_RATION_ID = 69

# SPUR.MISC3.S mon.dv: "if a<26" (dwarf treasure-spotting bonus).
_DWARF_TREASURE_CHANCE = 26
# SPUR.MISC3.S mon.des: "if a>2 return" -- a flat 2% disease chance from
# searching a corpse.
_DISEASE_CHANCE_PCT = 2

# objects.json "type" -> (singular, plural) noun phrase naming what kind of
# thing an item is, for EXAMINE's generic ("looks pretty ordinary..") flavor
# line -- Ryan's request that EXAMINE say what you're looking at, not just
# how unremarkable it looks. Both forms are needed: this_or_these()/
# is_or_are() already switch "this .. is" to "these .. are" for a plural
# item name (e.g. rations.json's "STANDARD RATIONS", "DRY BONES"), and a
# singular article stapled onto that ("These rations are a treasure.")
# reads as broken English -- see _item_type_phrase().
_OBJECT_TYPE_PHRASES = {
    'treasure':   ('a treasure', 'treasures'),
    'misc':       ('an item', 'items'),
    'book':       ('a book', 'books'),
    'ammunition': ('ammunition', 'ammunition'),
    'shield':     ('a shield', 'shields'),
    'armor':      ('a piece of armor', 'pieces of armor'),
    'cursed':     ('a cursed treasure', 'cursed treasures'),
    'power':      ('a power pak', 'power paks'),
    'container':  ('a container', 'containers'),
    'compass':    ('a compass', 'compasses'),
}


def _item_type_phrase(item, raw: dict | None, plural: bool) -> str | None:
    """Return a short noun phrase describing *item*'s type for EXAMINE's
    flavor line, or None if the type is unknown/unrepresented. *plural*
    should match this_or_these()/is_or_are()'s own verdict on the item's
    name (name.endswith('s')) so the noun phrase agrees with the rest of
    the sentence."""
    if isinstance(item, Weapon):
        is_magic = bool(raw and raw.get('kind') == 'magic')
        if plural:
            return 'magical weapons' if is_magic else 'weapons'
        return 'a magical weapon' if is_magic else 'a weapon'
    if isinstance(item, Rations) or getattr(item, 'category', None) in (
            ItemCategory.FOOD, ItemCategory.DRINK):
        kind = raw.get('kind') if raw else getattr(item, 'kind', None)
        if kind == 'food':
            return 'food'
        if kind == 'drink':
            return 'drinks' if plural else 'a drink'
        return None
    if raw:
        pair = _OBJECT_TYPE_PHRASES.get(raw.get('type'))
        return pair[1 if plural else 0] if pair else None
    return None


def _raw_item_data(ctx, item) -> dict | None:
    """Find *item*'s original objects.json/weapons.json/rations.json entry
    by id_number. EXAMINE flavor text lives in the data files themselves
    (an "examine" field) so new items don't need a code change to get
    their own description -- Ryan's request."""
    item_id = getattr(item, 'id_number', None)
    if item_id is None:
        return None
    if isinstance(item, Weapon):
        pool = getattr(ctx.server, 'weapons', None) or []
    elif isinstance(item, Rations) or getattr(item, 'category', None) in (
            ItemCategory.FOOD, ItemCategory.DRINK):
        pool = getattr(ctx.server, 'rations', None) or []
    else:
        pool = getattr(ctx.server, 'items', None) or []
    for raw in pool:
        if raw.get('number') == item_id:
            return raw
    return None


def this_or_these(name, capitalize=False) -> str:
    """Based on whether the string appears plural (ends in 's'), return:
    
     * if singular, 'this' or 'This' if **capitalize** is True
     * if plural, "these' or 'These' if **capitalize** is True."""
    if name.endswith('s'.lower()):
        return "These" if capitalize else "these"
    else:
        return "This" if capitalize else "this"


def _examine_item(ctx, name: str, item) -> str:
    """Return a one-line flavour description for *item*, mirroring
    SPUR.MISC3.S's exam.a/exam2/exam3.

    Items with their own "examine" text in the data file (STORM weapons,
    named treasures, potions, ...) always show it -- SPUR's exam3 branch
    has no random-failure gate. Magic weapons (weapons.json kind=="magic")
    and cursed treasures (objects.json type=="cursed") instead go through
    exam2's skill roll and its one-shot "already examined" memory (xz$ --
    see player.last_examined). SPUR rolls first and checks the memory
    second, so a failed roll re-fails even on a repeat examine; matched
    here for authenticity.

    A room statue (commands/get.py's is_statue pseudo-item, statues.py's
    add_statue()) isn't a real objects.json entry -- no id_number for
    _raw_item_data() to look up -- so it's special-cased here (Ryan's
    request) to name the petrified player and the monster responsible,
    rather than falling through to the generic "It looks pretty
    ordinary.." default.
    """
    if getattr(item, 'is_statue', False):
        victim  = getattr(item, 'victim', None) or 'someone'
        monster = getattr(item, 'monster', None) or 'Unknown'
        return (f'You inspect the statue of {victim}. At the base is a '
                f'small brass plaque which reads, "Artist: {monster}."')

    raw = _raw_item_data(ctx, item)
    if raw and raw.get('examine'):
        return raw['examine']

    kind = None
    if raw:
        if isinstance(item, Weapon) and raw.get('kind') == 'magic':
            kind = 'magic'
        elif raw.get('type') == 'cursed':
            kind = 'cursed'

    if kind in ('magic', 'cursed'):
        if random.randint(1, 100) > _EXAMINE_SUCCESS_PCT:
            return 'Your examination fails...'
        last_examined = getattr(ctx.player, 'last_examined', None)
        if last_examined is None:
            last_examined = ctx.player.last_examined = []
        if name in last_examined:
            return 'You have already examined this!'
        last_examined.append(name)
        plural = name.lower().endswith('s')
        if kind == 'magic':
            return f'{this_or_these(name, capitalize=True)} {name} {is_or_are(name)} Magical.'
        cursed_phrase = _OBJECT_TYPE_PHRASES['cursed'][1 if plural else 0]
        return f'{this_or_these(name, capitalize=True)} {name} {is_or_are(name)} {cursed_phrase}!'

    plural = name.lower().endswith('s')
    ordinary = 'They look pretty ordinary..' if plural else 'It looks pretty ordinary..'
    type_phrase = _item_type_phrase(item, raw, plural)
    if type_phrase:
        return (f'{this_or_these(name, capitalize=True)} {name} {is_or_are(name)} '
                f'{type_phrase}. {ordinary}')
    return ordinary


def _current_room(ctx):
    room_no  = int(getattr(ctx.client, 'room', 0) or 0)
    level    = int(getattr(ctx.player, 'map_level', 1) or 1)
    game_map = getattr(ctx.server, 'game_map', None)
    return game_map.get_room(level, room_no) if game_map and room_no else None


def room_monster(ctx) -> dict | None:
    """Return the room's monster dict, or None if there isn't one.

    Doesn't check dead_monsters -- callers decide what "examinable"
    means for their purposes (exam.mon's own md==0 refusal handles that
    for EXAMINE specifically).
    """
    room = _current_room(ctx)
    monster_no = int(getattr(room, 'monster', 0) or 0) if room else 0
    if not monster_no:
        return None
    from monsters import get_monster
    return get_monster(getattr(ctx.server, 'monsters', None) or [], monster_no)


def _player_has_item(player) -> bool:
    """SPUR's it$<>"" -- does the player already carry a non-food,
    non-weapon item? (SPUR's single item-slot model doesn't map exactly
    onto TADA's list inventory; "carrying any generic item" is the
    closest equivalent.)"""
    inv = getattr(player, 'inventory', None)
    if inv is None:
        return False
    return any(not isinstance(e.item, (Rations, Weapon)) for e in inv.entries())


def _player_has_food(player) -> bool:
    """SPUR's fd$<>"" -- does the player already carry food?"""
    inv = getattr(player, 'inventory', None)
    if inv is None:
        return False
    return any(isinstance(e.item, Rations) and getattr(e.item, 'kind', None) == 'food'
               for e in inv.entries())


def _monster_treasure(ctx) -> list[str]:
    """SPUR.MISC3.S mon.dv: search reveals a treasure item, awarded
    straight into the player's inventory (SPUR set it as the player's
    held item directly -- there's no separate "pick it up" step)."""
    roll = random.randint(1, 100)
    item_id, name = next((iid, n) for threshold, iid, n in _MONSTER_TREASURE_TIERS
                          if roll > threshold)
    item = Item(id_number=item_id, name=name, category=ItemCategory.ITEM)
    inv = getattr(ctx.player, 'inventory', None)
    if inv is not None:
        inv.add(item)
    return [f'Your search reveals {a_or_an(name)}!']


def _monster_food(ctx, monster: dict, has_food: bool) -> list[str]:
    """SPUR.MISC3.S mon.fd: race-modified roll for whether the corpse
    looks edible. Ogres/Orcs are more easily tempted (+25), Elves are
    disgusted by the idea (-25), Half-Elves mildly so (-12)."""
    from monsters import monster_display_name
    player   = ctx.player
    race     = getattr(player, 'char_race', None)
    raw_name = monster.get('name', 'monster')
    name     = monster_display_name(monster)
    roll     = random.randint(1, 100)
    if race in (PlayerRace.OGRE, PlayerRace.ORC):
        roll += 25
    elif race == PlayerRace.ELF:
        roll -= 25
    elif race == PlayerRace.HALF_ELF:
        roll -= 12

    lines: list[str] = []
    if roll < 1:
        lines.append('Your elvish eyes wrinkle in disgust.')
        roll = 0

    if roll < 50 or has_food:
        lines.append(f'Your search reveals nothing on {name}.')
        lines.extend(_monster_disease_check(player))
        return lines

    ration = Rations(number=_MONSTER_MEAT_RATION_ID, name=f'{raw_name} meat',
                     kind='food', price=25)
    inv = getattr(player, 'inventory', None)
    if inv is not None:
        inv.add(ration)
    lines.append(f'You decide {name} looks edible! (sort of..)')
    return lines


def _monster_disease_check(player) -> list[str]:
    """SPUR.MISC3.S mon.des: a flat 2% chance of catching a disease from
    searching the corpse -- see survival.py for the actual HP-drain tick."""
    if random.randint(1, 100) > _DISEASE_CHANCE_PCT:
        return []
    apply_disease(player)
    return ['Yuk! You picked up a disease from the thing!']


def _examine_monster(ctx, monster: dict) -> list[str]:
    """SPUR.MISC3.S's exam.mon/mon.dv/mon.fd/mon.des: search a monster
    for treasure or food, with a small chance of catching a disease.
    Only reaches the search rolls once the monster is in
    player.dead_monsters -- a still-live one just refuses to be examined
    (SPUR's md==0 case). A monster scared off by a loud weapon
    or by being surprised (monsters.monster_has_fled(), SPUR's md==2 "tracks" state) short-circuits
    before either of those -- tracks aren't lootable, so no search roll."""
    from monsters import monster_display_name, monster_has_fled
    player = ctx.player
    name   = monster_display_name(monster)
    monster_no = monster.get('number')

    is_fled = monster_has_fled(player, monster_no,
                               level=getattr(ctx.player, 'map_level', 1) or 1,
                               room_no=getattr(ctx.client, 'room', None))
    if is_fled:
        return [f'Yep, they are {monster.get("name", "monster")} tracks awright.']

    is_dead = monster_no in (getattr(player, 'dead_monsters', None) or [])
    if not is_dead:
        return [f"{monster_display_name(monster, capitalize=True)} doesn't like being examined!"]

    room  = _current_room(ctx)
    flags = set(getattr(room, 'flags', None) or [])

    roll = random.randint(1, 100)
    base_msg = f'Your search reveals nothing on {name}.'
    if 'water' in flags or 'water_with_rocks' in flags:
        base_msg = f'Fish are nibbling on {name}.'
    if 'snow' in flags:
        base_msg = f'{monster_display_name(monster, capitalize=True)} is quite frozen!'
    if roll > 40:
        base_msg = "Yep. It's dead awright.."
    if roll > 70:
        base_msg = f'{monster_display_name(monster, capitalize=True)} is quite ugly, actually..'

    has_item = _player_has_item(player)
    has_food = _player_has_food(player)

    if not has_item and getattr(player, 'char_race', None) == PlayerRace.DWARF:
        roll = random.randint(1, 100)
        if roll < _DWARF_TREASURE_CHANCE:
            return ['Your dwarvish eyes spot something!'] + _monster_treasure(ctx)

    roll = random.randint(1, 100)
    if roll > 70:
        return _monster_food(ctx, monster, has_food)

    roll = random.randint(1, 100)
    if roll > 15 or has_item:
        return [base_msg] + _monster_disease_check(player)

    # SPUR falls straight through to mon.dv here rather than taking an
    # explicit branch (exam.mon has no statement between this check and
    # the mon.dv label) -- matched for authenticity rather than adding a
    # branch SPUR itself doesn't have.
    return _monster_treasure(ctx)


def _room_players(ctx, exclude=None) -> list:
    """All GameContexts in the same place as ctx -- level, room and virtual
    area (room_notices.location_of()), so from the Inn you see the people in
    the Inn and not the ones in the lobby. Optionally excludes one."""
    from room_notices import location_of
    if getattr(ctx.client, 'room', None) is None:
        return []
    here = location_of(ctx.client)
    result = []
    for client in ctx.server.clients.values():
        c_ctx = getattr(client, 'ctx', None)
        if c_ctx is None or c_ctx is exclude:
            continue
        if location_of(client) == here:
            result.append(c_ctx)
    return result


def names_here(ctx) -> list[str]:
    """The name of everything LOOK and EXAMINE could find besides the
    scenery: what the player carries, and who and what is in the room."""
    from bar.allies import owned_allies
    from commands.get import _room_available_items
    inv = getattr(ctx.player, 'inventory', None)
    monster = room_monster(ctx)
    return [*(getattr(entry.item, 'name', '') for entry in (inv.entries() if inv is not None else [])),
            *(name for name, _entry, _remove_fn in _room_available_items(ctx)),
            *([monster.get('name', '')] if monster is not None else []),
            *(getattr(other.player, 'name', '') for other in _room_players(ctx, exclude=ctx)),
            *(ally.name for ally in owned_allies(ctx.player))]


# SPUR.MISC3.S rd.plyr: "n2$ looks like a{n} {tier}" -- yn>1/2/4/6 thresholds.
def _experience_tier(xp_level: int) -> str:
    word = 'a greenhorn'
    if xp_level > 1:
        word = 'an experienced'
    if xp_level > 2:
        word = 'a veteran'
    if xp_level > 4:
        word = 'an elite'
    if xp_level > 6:
        word = 'a deadly'
    return word


def _health_descriptor(hit_points: int) -> str:
    """SPUR's health line (rd.plyr: p2=yh+ce+cd, thresholds 44/59/74 ->
    poor/fair/good/excellent) is a percentage-like composite of three raw
    record fields with no confirmed TADA equivalent -- this port's
    player.hit_points is an uncapped raw number with no max_hit_points
    concept to compute a percentage against (checked; no such field
    exists anywhere). Thresholds below are new, not ported from SPUR --
    chosen to roughly bracket the observed low-level HP range (10
    starting, 30+xp_level after a Scroll of Endurance, commands/read.py:
    222). Flagging for Ryan to adjust rather than treating as final.
    """
    if hit_points < 15:
        return 'poor'
    if hit_points < 25:
        return 'fair'
    if hit_points < 40:
        return 'good'
    return 'excellent'


# SPUR.MISC3.S rd.plyr: purse/pouch descriptor, thresholds on yb (gold).
def _purse_descriptor(silver: int) -> str:
    word = 'flat'
    if silver > 100:
        word = 'slender'
    if silver > 200:
        word = 'modest'
    if silver > 500:
        word = 'goodly'
    if silver > 700:
        word = 'fat'
    return word


# SPUR.MISC3.S rd.plyr: shield descriptor, thresholds on ye.
def _shield_descriptor(shield: int) -> str:
    word = 'no'
    if shield > 0:
        word = 'a small'
    if shield > 25:
        word = 'a modest'
    if shield > 50:
        word = 'a fair sized'
    if shield > 75:
        word = 'a big'
    return word


# SPUR.MISC3.S rd.plyr: armor descriptor, thresholds on yf.
def _armor_descriptor(armor: int) -> str:
    word = 'no'
    if armor > 0:
        word = 'little'
    if armor > 40:
        word = 'a modest amount of'
    if armor > 70:
        word = 'a large amount of'
    return word


def _examine_player(target_ctx: 'GameContext') -> list[str]:
    """SPUR.MISC3.S rd.plyr/rd.plyr2: EXAMINE another player -- experience
    tier, gender, race, class, health, purse (silver in hand), shield,
    armor, and a list of carried weapons. SPUR reads the target's raw
    player record
    straight off disk; this port already holds a live Player object for
    an online target, so it reads the equivalent fields directly instead
    of reverse-engineering SPUR's byte-offset record layout (undocumented
    -- programming-notes/spur-variables.md has no "Y" section at all).
    """
    player = target_ctx.player
    name = player.name

    xp_level = int(getattr(player, 'xp_level', 1) or 1)
    tier = _experience_tier(xp_level)

    from base_classes import Gender
    gender = getattr(player, 'gender', None)
    gender_word = 'female' if gender == Gender.FEMALE else 'male'

    race = getattr(player, 'char_race', None)
    race_name = str(race).split('.')[-1].title() if race else 'Unknown'
    char_class = getattr(player, 'char_class', None)
    from tada_utilities import class_display_name
    class_name = class_display_name(char_class, getattr(player, 'gender', None)) if char_class else 'Unknown'

    health = _health_descriptor(int(getattr(player, 'hit_points', 0) or 0))

    silver = int(player.get_silver(PlayerMoneyTypes.IN_HAND)) if hasattr(player, 'get_silver') else 0
    purse = _purse_descriptor(silver)

    shield = _shield_descriptor(int(getattr(player, 'shield', 0) or 0))
    armor = _armor_descriptor(int(getattr(player, 'armor', 0) or 0))

    lines = [
        f'{name} looks like {tier} {gender_word} {race_name} {class_name} in {health} health,',
        f'carrying a {purse} gold pouch, {shield} shield and {armor} armor.',
    ]

    inv = getattr(player, 'inventory', None)
    weapon_names = [
        (getattr(e.item, 'name', '') or '').strip()
        for e in (inv.entries() if inv is not None else [])
        if isinstance(e.item, Weapon)
    ]
    if not weapon_names:
        weapon_list = 'no weapons.'
    else:
        weapon_list = ' and '.join(get_article_and_quantity(w) for w in weapon_names) + '.'
    lines.append(f'Looks like {name} is packing {weapon_list}')

    return lines


class ExamineCommand(Command):
    """Inspect a specific item, or (with no target) examine everything
    you're carrying and everything in the room -- SPUR.MISC3.S's EXAMINE."""

    name    = 'examine'
    aliases = ['x']
    modes   = {Mode.GAME}

    help = Help(
        summary     = 'Take a close look at an item -- may reveal something LOOK missed.',
        description = (
            'Without a target, examines everything you carry and everything '
            'in the room. With a target, examines just that item. Magic and '
            'cursed items only reveal their nature about 60% of the time -- '
            'a failed roll can simply be retried by examining again. Once a '
            "roll succeeds, though, re-examining the same item just tells "
            "you it's already been examined instead of re-rolling."
        ),
        category = HelpCategory.INTERACTION,
        usage    = [
            ('examine',          'Examine everything you carry and everything here.'),
            ('x',                'Shorthand for examine.'),
            ('examine <target>', 'Examine just that item.'),
        ],
        examples = [
            ('examine',        'EXAMINE checks an item for anything LOOK would miss -- '
                                'magic or curses in particular. With no target, it '
                                'examines everything you carry and everything in the room '
                                'at once, one line per item.'),
            ('examine sword',  'Naming an item examines just that one -- handy for '
                                'checking a specific weapon or treasure before deciding '
                                'whether to pick it up or wield it.'),
            ('examine silver', 'Allies and mounts can be examined too -- |command|examine silver|reset| '
                                'checks an ally/mount named Silver rather than an item.'),
            ('x',              "'x' is a shorter alias for examine -- both do exactly the "
                                'same thing.'),
        ],
    )

    async def execute(self, ctx: GameContext, *args) -> CommandResult:
        positional, _ = self.parse_args(*args)

        from commands.get import _room_available_items
        inv          = getattr(ctx.player, 'inventory', None)
        inv_entries  = list(inv.entries()) if inv is not None else []
        from light import too_dark
        dark         = too_dark(ctx)    # then it's only what they're carrying
        room_entries = [] if dark else list(_room_available_items(ctx))
        monster      = None if dark else room_monster(ctx)

        if not positional:
            # SPUR's "EXAMINE ALL" (exam.b/plyr.loc): everything carried,
            # then everything in the room, then the room's monster (if
            # any -- exam.mon itself handles a still-live one refusing);
            # "This area is empty.." if there was truly nothing at all.
            examined_any = False
            for entry in inv_entries:
                item  = entry.item
                iname = (getattr(item, 'name', '') or '').strip()
                if not iname:
                    continue
                await ctx.send(f"{iname}:")
                await self._describe_item(ctx, iname, item)
                examined_any = True
            for name, entry, _remove_fn in room_entries:
                await ctx.send(f"{name}:")
                await self._describe_item(ctx, name, entry.item)
                examined_any = True
            if monster is not None:
                await ctx.send(f"{monster['name']}:")
                await ctx.send(_examine_monster(ctx, monster))
                examined_any = True
            # SPUR.MISC3.S:539-559 ply.locD/ply.loc3, called with ch=2
            # from EXAMINE (ch=0 is LOOT's own call, already ported --
            # see commands/loot.py): every other player sharing the room
            # gets listed as "watches you.." or, if unconscious, "lies
            # unconscious.", sentence-cased per this port's convention.
            for other_ctx in [] if dark else _room_players(ctx, exclude=ctx):
                other_name = (getattr(other_ctx.player, 'name', '') or '').strip()
                if not other_name:
                    continue
                status = ('lies unconscious.' if other_ctx.player.query_flag(PlayerFlags.UNCONSCIOUS)
                          else 'watches you..')
                await ctx.send(f'{other_name} {status}')
                examined_any = True
            if dark:
                await ctx.send("It's too dark to see anything else.")
            elif not examined_any:
                await ctx.send('This area is empty..')
            return CommandResult.ok()

        target = ' '.join(positional).lower()

        # Scenery with exactly this name comes first, as in LOOK.
        from presence import current_area
        area = current_area(ctx.client)
        if not dark and not area:
            from scenery import named_look_text
            text = named_look_text(ctx, target)
            if text is not None:
                await ctx.send(text)
                return CommandResult.ok()

        for entry in inv_entries:
            item  = entry.item
            iname = (getattr(item, 'name', '') or '').strip()
            if target in iname.lower():
                await self._describe_item(ctx, iname, item)
                return CommandResult.ok()

        if dark:
            await ctx.send("It's too dark to see that.")
            return CommandResult.ok()

        for name, entry, _remove_fn in room_entries:
            if target in name.lower():
                await self._describe_item(ctx, name, entry.item)
                return CommandResult.ok()

        if monster is not None and target in monster.get('name', '').lower():
            await ctx.send(_examine_monster(ctx, monster))
            return CommandResult.ok()

        for other_ctx in _room_players(ctx, exclude=ctx):
            other_name = (getattr(other_ctx.player, 'name', '') or '').strip()
            if target in other_name.lower():
                await ctx.send(_examine_player(other_ctx))
                return CommandResult.ok()

        from bar.allies import owned_allies
        from commands.look import describe_ally
        for ally in owned_allies(ctx.player):
            if target in ally.name.lower():
                await describe_ally(ctx, ally)
                return CommandResult.ok()

        # Something in the room's own description that can change (scenery/).
        from scenery import look_text
        text = look_text(ctx, target) if not area else None
        if text is not None:
            await ctx.send(text)
            return CommandResult.ok()

        await ctx.send("You either spelled it wrong, or are seeing things..")
        await ctx.send('', tip(ctx, 'Examine Tip', "'X' examines everything you carry and everything here."))
        return CommandResult.ok()

    async def _describe_item(self, ctx: GameContext, name: str, item) -> None:
        item_id = getattr(item, 'id_number', None)
        if is_tuts_treasure(item_id):
            lines = tuts_treasure_examine(ctx.player)
            if lines is not None:
                await ctx.send(lines)
                return
            # Already examined -- SPUR falls through to the ordinary
            # flavor text on a repeat EXAMINE, so do the same here.
        await ctx.send(_examine_item(ctx, name, item))
