"""commands/get.py — Pick up an item from the current room."""
import logging
import random

from commands.base_command import Command, CommandResult, Mode
from commands.help import Help, HelpCategory
from inventory import InventoryEntry
from item_system import ItemType
from items import Item, ItemCategory
from network_context import GameContext
from quests.tuts_treasure import get as tuts_treasure_get, is_tuts_treasure

# Weapon id_numbers for fireballs and staves (weapons.json)
_FIREBALL_IDS = {14, 15, 39}   # FIREBALL, LARGE FIREBALL, SMALL FIREBALL
_STAFF_IDS    = {3, 47}         # WOOD STAFF, STORM STAFF
_GAUNTLETS_ID = 68              # gauntlets (objects.json)

# Special item id_numbers (objects.json)
_BOOBY_TRAP_IDS = {70, 72}     # strange weapon, funny doll — explode on pickup (SPUR.MISC.S:282)
_PANDORAS_BOX   = 71            # Pandora's box (SPUR.MISC.S:283)
_GOLD_ROSE      = 41            # gold rose — poisoned stickers (SPUR.MISC.S get.itm)
_FIREPLACE      = 81            # fireplace — USE only (SPUR.MISC.S:285)
_OBELISK        = 139           # huge black obelisk — too large (SPUR.MISC.S:287)


def _hp5_effect(player) -> tuple[str, ...]:
    """SPUR hp.5: reduce INT by 5, reduce HP to 5. Returns message lines."""
    msgs = []
    stats = getattr(player, 'stats', None) or {}
    pi = int(stats.get('Intelligence', 10))
    if pi > 5:
        stats['Intelligence'] = pi - 5
        player.stats = stats
        msgs.append('You feel dumber!')
    hp = int(getattr(player, 'hit_points', 1) or 1)
    if hp > 5:
        msgs.append(f'You take {hp - 5} damage!')
        player.hit_points = 5
    player.unsaved_changes = True
    return tuple(msgs)


def _raw_item_data(ctx, item) -> dict | None:
    """Find *item*'s original objects.json/weapons.json/rations.json entry
    by id_number.

    Deliberately separate from commands/look.py's identical-looking
    helper of the same name: that one keys off isinstance(item, Weapon)/
    isinstance(item, Rations), but every room item constructed here
    (_room_available_items()) is a plain items.Item tagged with an
    ItemCategory, never an actual Weapon/Rations subclass instance -- so
    look.py's version would always fall through to the objects.json pool
    and silently miss weapon/food data. Keys off item.category instead.
    """
    item_id = getattr(item, 'id_number', None)
    if item_id is None:
        return None
    category = getattr(item, 'category', None)
    if category == ItemCategory.WEAPON:
        pool = getattr(ctx.server, 'weapons', None) or []
    elif category in (ItemCategory.FOOD, ItemCategory.DRINK):
        pool = getattr(ctx.server, 'rations', None) or []
    else:
        pool = getattr(ctx.server, 'items', None) or []
    for raw in pool:
        if raw.get('number') == item_id:
            return raw
    return None


def _is_cursed(raw: dict | None) -> bool:
    """objects.json marks a cursed item via "type": "cursed"; weapons.json/
    rations.json (no "type" field) use "kind" for the same purpose --
    e.g. rations.json's EMBALMING FLUID/POISON APPLE/THE APPLE OF EVE."""
    if not raw:
        return False
    return raw.get('type') == 'cursed' or raw.get('kind') == 'cursed'


def _cursed_penalty(player, name: str, price: int) -> list[str]:
    """SPUR.MISC.S 'cursed' subroutine (get.itm/get.wpn/get.fd's
    i1$/wt$/ft$="C" checks, all three routed to the same 'cursed' label):
    getting a cursed item/weapon/food always inflicts damage split
    between Intelligence and HP, scaled by the item's own value (or a
    flat 10 if it has none) -- regardless of whether it was examined
    first. EXAMINE (commands/look.py's _examine_item()) only reveals the
    "This X is Cursed" flavor text in advance so a player can choose not
    to GET it; it doesn't set any flag that reduces or prevents this
    penalty. Can be fatal if HP drops to 0 (SPUR's dead2 branch) --
    mirrors survival.py's own inline pattern for non-combat death (set
    hit_points=0, return a death message) rather than combat/engine.py's
    CombatEngine._player_dies(), which is tied to a live monster
    encounter this isn't part of.

    The cursed item is never added to inventory either way (SPUR's
    'cursed' subroutine returns without reaching the normal add-to-
    inventory code) -- the caller should not call inventory.add() for it.
    """
    severity = int(price) or 10
    intel_loss = random.randint(0, severity - 1)
    hp_loss    = severity - intel_loss

    lines = [f'{name} is Cursed!']

    stats = getattr(player, 'stats', None) or {}
    intel = int(stats.get('Intelligence', 10))
    stats['Intelligence'] = max(0, intel - intel_loss)
    player.stats = stats

    hp = int(getattr(player, 'hit_points', 1) or 1)
    player.hit_points = hp - hp_loss
    player.unsaved_changes = True

    if player.hit_points <= 0:
        player.hit_points = 0
        lines.append('You have been slain by the curse!')
        return lines

    lines.append('You feel dumber..')
    lines.append('(Try examining things first!)')
    return lines


# SPUR.MISC.S get.itm: instr("COIN"/"DIAMOND"/"GOLD"/"SILVER"/"JEWEL", it$)
# checked in exactly this order -- a name matching more than one keyword
# (e.g. "gold coins") uses whichever is checked first, same as SPUR. Ported
# here gated on objects.json's own "type": "treasure" tag instead of SPUR's
# raw substring match (Ryan's call) -- avoids false positives like "gold
# shield" (type: shield) or "gold coffin" (type: cursed, see _is_cursed())
# that happen to share a keyword but were never meant to convert. Every
# current "type": "treasure" item matches one of these five keywords.
_TREASURE_MULTIPLIER_RANGES = (
    ('COIN', 1, 20),
    ('DIAMOND', 1, 30),
    ('GOLD', 1, 15),
    ('SILVER', 1, 10),
    ('JEWEL', 1, 8),
)


def _is_treasure(raw: dict | None) -> bool:
    """objects.json marks a treasure item via "type": "treasure"."""
    return bool(raw) and raw.get('type') == 'treasure'


def _treasure_gold_multiplier(name: str) -> int:
    """See _TREASURE_MULTIPLIER_RANGES's comment. Falls back to the
    SILVER range (1-10, the middle of the pack) for a hypothetical future
    treasure item that matches none of the five keywords, rather than
    crashing or converting for 0."""
    upper = name.upper()
    for keyword, lo, hi in _TREASURE_MULTIPLIER_RANGES:
        if keyword in upper:
            return random.randint(lo, hi)
    return random.randint(1, 10)


def _treasure_conversion(player, name: str, price: int) -> list[str]:
    """SPUR.MISC.S get.itm4: a treasure item never occupies an inventory
    slot -- getting one converts straight to silver in hand instead,
    amount = the item's own price times a random multiplier (see
    _treasure_gold_multiplier()). SPUR's own gold pool (gh/gl, via
    add.gold) maps onto this codebase's player.silver[IN_HAND].

    Caller must also mark the item picked_up (see GetCommand._pick_up()'s
    remove_fn() call) -- without that, a static room treasure would stay
    listed as available and could be "gotten" over and over for
    unlimited silver, since it's never actually added to inventory.
    """
    from base_classes import PlayerMoneyTypes

    multiplier = _treasure_gold_multiplier(name)
    amount = int(price) * multiplier

    current = player.get_silver(PlayerMoneyTypes.IN_HAND)
    player.set_silver_absolute(PlayerMoneyTypes.IN_HAND, current + amount)
    player.unsaved_changes = True

    total = player.get_silver(PlayerMoneyTypes.IN_HAND)
    return [f'(worth {amount:,} sp) You now have {total:,} silver in hand.']


def _monster_in_room(ctx: GameContext) -> dict | None:
    """Return the monster dict for the current room, or None if none present."""
    game_map = getattr(ctx.server, 'game_map', None)
    monsters = getattr(ctx.server, 'monsters', [])
    if not game_map or not monsters:
        return None
    room_no = getattr(ctx.client, 'room', None)
    if room_no is None:
        return None
    level   = int(getattr(ctx.player, 'map_level', 1) or 1)
    room    = game_map.get_room(level, int(room_no))
    if not room:
        return None
    mon_number = int(getattr(room, 'monster', 0) or 0)
    if not mon_number:
        return None

    from encounters.dwarf import MONSTER_NUMBER as _DWARF_MONSTER_NUMBER, visible_to
    if mon_number == _DWARF_MONSTER_NUMBER and not visible_to(ctx.player):
        return None

    from monsters import get_monster
    return get_monster(monsters, mon_number)


def _players_in_room(ctx: GameContext) -> list:
    """Return player objects for other players sharing this room."""
    my_room = getattr(ctx.client, 'room', None)
    results = []
    for client in ctx.server.clients.values():
        if client is ctx.client:
            continue
        if getattr(client, 'room', None) != my_room:
            continue
        p = getattr(client, 'player', None)
        if p:
            results.append(p)
    return results


def _room_available_items(ctx: GameContext) -> list[tuple]:
    """Return (display_name, InventoryEntry, remove_fn) for items the player can pick up.

    Static map items already in the player's ration/item history ring buffers
    (see Player.ration_history / Player.item_history) are hidden, as are
    static items the player is already carrying -- SPUR.MAIN.S:244's single
    check (`instr(a$,i$)) or (instr(a$,xt$))`, inventory or history) zeroes
    the room's item before either the description or GET sees it, and the
    room description (simple_server.py) already hid carried ones.
    remove_fn() records the pickup for static items; pops the entry for dropped items.
    """
    server  = ctx.server
    player  = ctx.player
    room_no = getattr(ctx.client, 'room', None)
    level   = int(getattr(player, 'map_level', 1) or 1)
    room    = (server.game_map.get_room(level, int(room_no))
               if server.game_map and room_no else None)
    if not room:
        return []

    ration_history = getattr(player, 'ration_history', [])
    item_history = getattr(player, 'item_history', [])
    inventory = getattr(player, 'inventory', None)
    available = []

    # Static room items (item / weapon / food are 1-based indices into server collections)
    for attr, collection, category in (
        ('item',   server.items,   ItemCategory.ITEM),
        ('weapon', server.weapons, ItemCategory.WEAPON),
        ('food',   server.rations, ItemCategory.FOOD),
    ):
        idx = int(getattr(room, attr, 0) or 0) - 1
        if not (0 <= idx < len(collection)):
            continue
        raw = collection[idx]
        name = (raw.get('name') if isinstance(raw, dict)
                else getattr(raw, 'name', None))
        if not name:
            continue
        item_id = (raw.get('id_number', idx + 1) if isinstance(raw, dict)
                   else getattr(raw, 'id_number', idx + 1))

        history = ration_history if attr == 'food' else item_history
        if item_id in history:
            logging.debug(
                "%s: skipping %s %s (id=%s) -- already in %s history this session",
                player.name, attr, name, item_id,
                'ration' if attr == 'food' else 'item',
            )
            continue

        # rations.json entries carry their own "kind" (food/drink/cursed)
        # -- commands/eat.py and commands/drink.py both filter inventory
        # by item.kind, so it has to survive the pickup, and a "drink"
        # ration (e.g. MINERAL WATER) needs ItemCategory.DRINK rather than
        # the FOOD category this loop defaults every server.rations entry
        # to, or 'drink' would never find it either.
        item_kind = raw.get('kind') if isinstance(raw, dict) else getattr(raw, 'kind', None)
        item_category = category
        if attr == 'food' and item_kind == 'drink':
            item_category = ItemCategory.DRINK

        # Already carrying one (see docstring). category is part of the
        # match -- id_number alone isn't unique across weapons/items/rations
        # (same reason as _pick_up()'s own "You already have" check).
        if inventory is not None and inventory.find(
                item_id=item_id, category=str(item_category)):
            logging.debug(
                "%s: skipping %s %s (id=%s) -- already carrying one",
                player.name, attr, name, item_id,
            )
            continue

        # rations.json's "price" doubles as survival.ration_restore()'s
        # quality signal -- a room-found ration needs it carried onto the
        # Item just like kind above, or EAT/DRINK falls back to the
        # lowest quality tier (price=10) for every free floor pickup
        # regardless of what it's actually worth.
        item_price = raw.get('price') if isinstance(raw, dict) else getattr(raw, 'price', None)

        if attr == 'weapon':
            from items import build_weapon_from_raw
            item = build_weapon_from_raw(raw, id_number=item_id)
        else:
            item = Item(id_number=item_id, name=name, category=item_category,
                        kind=item_kind, price=item_price)
        # Preserve objects.json's own "type" field (e.g. "book") as a real
        # ItemType -- read.py's book list keys off this, and without it a
        # room-found book (a scroll, say) would never show up there at all;
        # weapon/ration dicts have no comparable "type" key, so this is a
        # harmless no-op for those.
        raw_type = raw.get('type') if isinstance(raw, dict) else None
        if raw_type:
            try:
                item.type = ItemType(raw_type)
            except ValueError:
                pass
        entry = InventoryEntry(item=item)

        def _record(iid=item_id, p=player, is_ration=(attr == 'food'), item_name=name):
            # GuestPlayer has no record_ration_pickup/record_item_pickup
            # (those anti-hoarding history ring buffers are Player-only,
            # see player.py) -- a guest picking up an item shouldn't blow
            # up just because there's nothing to record it into.
            if not hasattr(p, 'record_ration_pickup'):
                return
            if is_ration:
                p.record_ration_pickup(iid)
            else:
                p.record_item_pickup(iid)
            logging.debug(
                "%s: recorded %s (id=%s) in %s history",
                p.name, item_name, iid, 'ration' if is_ration else 'item',
            )

        available.append((name, entry, _record))

    # Statue (SPUR.MAIN.S's `statue` subroutine -- shown wherever a
    # petrify monster is present, alive or dead, reading the
    # first name from that monster's own memorial file; see
    # combat.engine.first_statue_victim()). Never actually removable, so
    # remove_fn is a no-op -- see GetCommand._pick_up()'s is_statue check,
    # which blocks the pickup outright instead of calling it. victim/
    # monster carried on the Item itself (not re-looked-up) so
    # commands/look.py's plaque flavor text doesn't need its own query
    # with its own chance to disagree about which monster matched.
    mon_number = int(getattr(room, 'monster', 0) or 0)
    if mon_number:
        from combat.engine import first_statue_victim
        from monsters import get_monster
        monster = get_monster(getattr(server, 'monsters', []), mon_number)
        charmed = mon_number in (getattr(player, 'charmed_monsters', None) or [])
        if monster and not charmed and (monster.get('flags', {}) or {}).get('petrify'):
            mname  = monster.get('name', 'The monster')
            victim = first_statue_victim(mname)
            if victim:
                statue_item = Item(name='a statue', category=ItemCategory.ITEM, is_statue=True,
                                   victim=victim, monster=mname)
                available.append(('a statue', InventoryEntry(item=statue_item), lambda: None))

    # Items dropped by players this session (global — real transfers between players)
    dropped = server.room_items.get(int(room_no) if room_no else -1, [])
    for i, entry in enumerate(dropped):
        name = getattr(entry.item, 'name', '?')
        captured_i       = i
        captured_room_no = int(room_no)
        def _remove_dropped(ri=captured_i, rn=captured_room_no):
            lst = server.room_items.get(rn, [])
            if ri < len(lst):
                lst.pop(ri)
        available.append((name, entry, _remove_dropped))

    return available


class GetCommand(Command):
    name    = 'get'
    aliases = ['g', 'pick']
    modes   = {Mode.GAME}

    help = Help(
        summary  = 'Pick up an item from the room.',
        category = HelpCategory.INTERACTION,
        usage    = [
            ('get',        'List items in the room'),
            ('get <name>', 'Pick up a specific item by name'),
        ],
        examples = [
            ('get',        'GET picks up an item lying in the room. With no name given, '
                            'it lists everything available here (items, weapons, food, '
                            "and anyone dropped this session) instead of guessing what "
                            "you want."),
            ('get sword',  'Naming an item (a partial match works) picks it up directly. '
                            'Worth EXAMINEing first if you suspect it might be cursed -- '
                            'GET on a cursed item unexamined carries a real penalty.'),
            ('get rope',   'Also takes down a rope you tied or shot somewhere yourself '
                            '(see |command|TIE|reset| and |command|SHOOT|reset|).'),
        ],
    )

    async def execute(self, ctx: GameContext, *args) -> CommandResult:
        args, _switches = self.parse_args(*args)
        player    = ctx.player
        inventory = getattr(player, 'inventory', None)

        # The Inn, the bar...: what's lying around is in the map room outside.
        from presence import current_area
        if current_area(ctx.client):
            await ctx.send("I wouldn't touch that if I were you.")
            return CommandResult.ok()

        from light import too_dark
        if too_dark(ctx):
            await ctx.send("It's too dark to find anything.")
            return CommandResult.ok()

        available = _room_available_items(ctx)

        if args:
            target = ' '.join(args).lower()
            matches = [(name, entry, rm) for name, entry, rm in available
                       if target in name.lower()]

            # A rope somebody hung up here (scenery/rope.py)
            if not matches and target in ('rope', 'the rope'):
                from scenery.rope import take_rope
                if await take_rope(ctx):
                    return CommandResult.ok()

            # Something that's part of the scenery (scenery/take.py)
            if not matches:
                from scenery.take import take
                if await take(ctx, target):
                    return CommandResult.ok()

            # No item matched — check for a monster or other player by that name
            if not matches:
                return await self._try_get_living(ctx, target)

            if len(matches) == 1:
                return await self._pick_up(ctx, inventory, *matches[0])
            available = matches

        if not available:
            # "get" with no args and nothing on the ground — mention monster/players too
            await self._try_get_living(ctx, '*')
            if not _monster_in_room(ctx) and not _players_in_room(ctx):
                await ctx.send('There is nothing here to pick up.')
            return CommandResult.ok()

        lines = ['You see:', '']
        for i, (name, entry, _) in enumerate(available, 1):
            lines.append(f'  {i:>2}. {name}')
        lines.append('')
        await ctx.send(lines)

        raw = await ctx.prompt(preamble_lines=f"(1-{len(available)}, or {ctx.player.return_key} to cancel)",
                               prompt_text=f'Get which item')
        if not raw or not raw.strip():
            return CommandResult.ok()

        try:
            choice = int(raw.strip()) - 1
            if not (0 <= choice < len(available)):
                raise ValueError
        except ValueError:
            await ctx.send('Invalid selection.')
            return CommandResult.ok()

        return await self._pick_up(ctx, inventory, *available[choice])

    async def _try_get_living(self, ctx: GameContext, target: str) -> CommandResult:
        """Handle attempts to GET a monster or another player (SPUR.MISC.S get.b / get.plyr)."""
        from inventory import InventoryEntry
        matched = False

        # Monster
        monster = _monster_in_room(ctx)
        if monster:
            mname = monster.get('name', 'the monster')
            if target == '*' or target in mname.lower():
                matched = True
                from monsters import monster_display_name, monster_has_fled, monster_is_alive
                mdisp = monster_display_name(monster).upper()
                mon_num = monster.get('number')
                if monster_has_fled(ctx.player, mon_num,
                                    level=getattr(ctx.player, 'map_level', 1) or 1,
                                    room_no=getattr(ctx.client, 'room', None)):
                    # Scared off by a loud weapon, or by being surprised (SPUR's md==2 "tracks"
                    # state) -- nothing there to get, SPUR.MISC.S:227/233.
                    await ctx.send(f'YOU HEAR LAUGHTER AS YOU TRY TO GET THE {mname.upper()}')
                elif monster_is_alive(monster, ctx.player):
                    await ctx.send(f'{mdisp} WON\'T LET YOU!')
                else:
                    await ctx.send(f'YOU HACK UP {mdisp} INTO {mname.upper()} STEAKS..')
                    # Add meat to room so it can be picked up and eaten (SPUR.MISC3.S:369)
                    room_no = getattr(ctx.client, 'room', None)
                    if room_no is not None:
                        is_diseased = bool((monster.get('flags') or {}).get('diseased_attack'))
                        meat = Item(
                            id_number = 69,
                            name      = f'{mname} MEAT',
                            kind      = 'food',
                            category  = ItemCategory.FOOD,
                            diseased_meat = is_diseased,
                        )
                        meat_entry = InventoryEntry(item=meat)
                        room_items = getattr(ctx.server, 'room_items', None)
                        if room_items is not None:
                            room_items.setdefault(int(room_no), []).append(meat_entry)

        # Other players in room
        for other in _players_in_room(ctx):
            pname = getattr(other, 'name', 'Someone')
            if target == '*' or target in pname.lower():
                matched = True
                from flags import PlayerFlags
                if other.query_flag(PlayerFlags.UNCONSCIOUS):
                    await ctx.send(f"{pname} won't fit in your sack..")
                else:
                    await ctx.send(f'{pname} scuttles out of reach!')

        if not matched and target != '*':
            await ctx.send(f'You do not see any "{target}" here.')

        return CommandResult.ok()

    async def _pick_up(self, ctx: GameContext, inventory,
                       name: str, entry: InventoryEntry, remove_fn) -> CommandResult:
        player  = ctx.player
        item_id = getattr(entry.item, 'id_number', None)
        # id_number is only unique within its own category (weapons/items/
        # rations each number independently -- see items.py:364); every
        # special-id check below (Gollum's ring, Tut's Treasure, booby
        # traps, Pandora's Box, gold rose, fireplace, obelisk, staff) is
        # keyed off objects.json's own numbering and must be guarded with
        # this, or it collides with an unrelated weapon/ration sharing the
        # same number (e.g. ration #39 TOMATOES vs weapon #39 SMALL FIREBALL).
        item_cat = getattr(entry.item, 'category', None)

        # --- Statue: permanently too heavy to take (SPUR.MISC.S get.b:
        # instr("STATUE",i$)/instr("#",wy$)) -- checked before anything
        # else since it's not a real catalog item (no id_number, no price,
        # nothing to add to inventory or convert to gold).
        if getattr(entry.item, 'is_statue', False):
            await ctx.send('The statue is much too heavy!')
            return CommandResult.ok()

        # --- Gollum's ring: he won't let it go while he's alive
        # (encounters/gollum.py) -- checked before anything else touches
        # the item, since a successful guard means no pickup happens at all.
        from encounters.gollum import guards_ring, QUOTE
        room_monster = _monster_in_room(ctx)
        if item_cat == ItemCategory.ITEM and guards_ring(item_id, room_monster, player):
            await ctx.send([
                f'Gollum hisses, "{QUOTE}"',
                "He won't let you! He attacks!",
            ])
            from combat import enter_combat
            await enter_combat(ctx, room_monster)
            return CommandResult.ok()

        # --- Tut's Treasure: quest #16 (quests/tuts_treasure.py) -- checked
        # before the "inventory full" guard below, since a successful GET
        # here converts straight to gold and never actually needs a slot ---
        if item_cat == ItemCategory.ITEM and is_tuts_treasure(item_id):
            outcome = tuts_treasure_get(player)
            for line in outcome.lines:
                await ctx.send(line)
            if outcome.remove_from_room:
                remove_fn()
            return CommandResult.ok()

        # Anti-hoarding: block if already in inventory OR already picked up this session.
        # category must be part of the match too -- id_number alone isn't unique
        # across weapons/items/rations (see item_cat comment above), so without
        # it e.g. a room-found "steel armor" (object #3) would be blocked as
        # "You already have..." by an unrelated WOOD STAFF (weapon #3) in inventory.
        if item_id and inventory is not None and inventory.find(
                item_id=item_id, category=str(item_cat) if item_cat else None):
            await ctx.send(f'You already have {name}.')
            return CommandResult.ok()

        if inventory is not None and inventory.is_full():
            await ctx.send('You can carry no more.')
            return CommandResult.ok()

        # --- Fireplace: USE only (SPUR.MISC.S:285) ---
        if item_cat == ItemCategory.ITEM and item_id == _FIREPLACE:
            await ctx.send('You can only |command|USE|reset| this..')
            return CommandResult.ok()

        # --- Obelisk: too large to move (SPUR.MISC.S:287) ---
        if item_cat == ItemCategory.ITEM and item_id == _OBELISK:
            await ctx.send(f'The {name} is MUCH too large to get!')
            return CommandResult.ok()

        # --- Cursed item/weapon/food: INT+HP damage, never added to inventory
        # (SPUR.MISC.S's i1$/wt$/ft$="C" checks -- see _cursed_penalty()).
        # Removed from the room after triggering once, matching this file's
        # own established precedent for the booby trap/Pandora's Box below
        # rather than SPUR's leave-it-in-the-room-forever original behavior.
        raw = _raw_item_data(ctx, entry.item)
        if _is_cursed(raw):
            remove_fn()
            for msg in _cursed_penalty(player, name, raw.get('price', 0)):
                await ctx.send(msg)
            return CommandResult.ok()

        # --- Treasure: converts straight to silver, never added to inventory
        # (SPUR.MISC.S get.itm4 -- see _treasure_conversion()). remove_fn()
        # marks it picked_up (GetCommand._room_available_items()'s _record()
        # closure), so it can't be re-gotten for unlimited silver farming --
        # same anti-hoarding mechanism every other static room item relies on.
        if _is_treasure(raw):
            remove_fn()
            for msg in _treasure_conversion(player, name, raw.get('price', 0)):
                await ctx.send(msg)
            return CommandResult.ok()

        # --- Booby trap: explodes on pickup (SPUR.MISC.S strange, items 70/72) ---
        if item_cat == ItemCategory.ITEM and item_id in _BOOBY_TRAP_IDS:
            remove_fn()
            await ctx.send('ARGG!!  It is booby trapped!  It blows up!')
            await ctx.send('BOOOMM!!')
            for msg in _hp5_effect(player):
                await ctx.send(msg)
            return CommandResult.ok()

        # --- Pandora's Box: smoke, XP/CON/INT/HP penalties (SPUR.MISC.S pandora) ---
        if item_cat == ItemCategory.ITEM and item_id == _PANDORAS_BOX:
            remove_fn()
            await ctx.send("FOOL!!  YOU SHOULD NOT DO THAT!!")
            await ctx.send('STRANGE SMOKE BILLOWS OUT!')
            ep = int(getattr(player, 'experience', 0) or 0)
            if ep > 100:
                await ctx.send(f'You lose {ep - 100} experience!')
                player.experience = 100
            stats = getattr(player, 'stats', None) or {}
            pt = int(stats.get('Constitution', 10))
            if pt > 5:
                stats['Constitution'] = 5
                player.stats = stats
                await ctx.send('Your constitution is reduced to 5!')
            for msg in _hp5_effect(player):
                await ctx.send(msg)
            return CommandResult.ok()

        # --- Gold Rose: poisoned stickers — DEX check (SPUR.MISC.S rose) ---
        if item_cat == ItemCategory.ITEM and item_id == _GOLD_ROSE:
            pd  = int((getattr(player, 'stats', None) or {}).get('Dexterity', 10))
            roll = random.randint(1, 16) + 12   # random(16)+12, SPUR range ~12-27
            if pd > roll:
                await ctx.send('Whew!  You are dextrous enough to avoid the poisoned stickers!')
            else:
                await ctx.send('Akk!  You prick your finger!')
                await ctx.send('Poison!!')
                hp = int(getattr(player, 'hit_points', 1) or 1)
                player.hit_points = max(0, hp - 5)
                player.unsaved_changes = True
                from survival import apply_poison
                apply_poison(player)
            # item still picked up regardless

        # --- Fireball: burns non-Wizards unless gauntlets are worn (SPUR.WEAPON.S:30) ---
        # id_number is only unique within its own category (weapons/items/rations
        # each number independently -- see items.py:364), so this must also check
        # category==WEAPON or it collides with e.g. ration #39 TOMATOES.
        if item_cat == ItemCategory.WEAPON and item_id in _FIREBALL_IDS:
            from base_classes import PlayerClass
            if getattr(player, 'char_class', None) != PlayerClass.WIZARD:
                # find() returns a list -- take the first match, not the list itself.
                gauntlet_matches = (inventory.find(item_id=_GAUNTLETS_ID, category=str(ItemCategory.ITEM))
                                    if inventory else [])
                if gauntlet_matches:
                    await ctx.send('THE GAUNTLETS TAKE THE HEAT..')
                    if random.randint(1, 10) == 1:
                        inventory.remove(gauntlet_matches[0].item)
                        await ctx.send('THE GAUNTLETS ARE DESTROYED!!')
                else:
                    dmg = random.randint(1, 4)
                    hp  = int(getattr(player, 'hit_points', 1) or 1)
                    player.hit_points = max(0, hp - dmg)
                    player.unsaved_changes = True
                    await ctx.send(f'Yelp!  You burn your fingers!  (-{dmg} HP)')

        inventory.add(entry.item,
                      quantity=getattr(entry, 'quantity', 1))

        remove_fn()
        await ctx.send(f'You pick up {name}.')
        # This command had no send_room() at all -- bystanders never saw
        # an item get picked up off the ground. Ryan's request.
        pself = getattr(player, 'name', 'Someone')
        await ctx.send_room(f'{pself} picks up {name}.', exclude_self=True)

        # --- Staff: Wizards get a reminder that it enhances spellcasting (SPUR.MISC3.S:47) ---
        if item_cat == ItemCategory.WEAPON and item_id in _STAFF_IDS:
            from base_classes import PlayerClass
            if getattr(player, 'char_class', None) == PlayerClass.WIZARD:
                await ctx.send('(This staff will enhance your spell casting!)')

        return CommandResult.ok()
