"""light.py — dark rooms, and the torches and lanterns that light them.

New in TADA. (SPUR's level 2 talks about "your torch", but neither copy of
the source has one.) A room is dark if its "flags" in level_<N>.json
include "dark". Nobody sees anything in there without a light, but one
light is enough for everyone in the room. Orcs need none.

What's burning is player.lit_light, for this session only: logging off
puts it out. How much is left belongs to the item, as flags['fuel'], and
is saved with it. Torches stack, so a stack's fuel is that of the torch in
use; the others are new.
"""
from __future__ import annotations

import copy

from base_classes import PlayerRace
from items import ItemCategory

TORCH_ID   = 171
LANTERN_ID = 172
OIL_ID     = 173

# How many moves (or attacks) each burns for
FULL = {TORCH_ID: 30, LANTERN_ID: 100}
NAMES = {TORCH_ID: 'torch', LANTERN_ID: 'lantern'}
_WARN_AT = 5

_SEES_IN_THE_DARK = {PlayerRace.ORC}


# ---------------------------------------------------------------------------
# Seeing
# ---------------------------------------------------------------------------

def is_dark_room(room) -> bool:
    # isinstance: a bare test double's .flags isn't a real list
    flags = getattr(room, 'flags', None)
    return isinstance(flags, list) and 'dark' in flags


def carries_light(player) -> bool:
    """A burning torch or lantern, or the Wizard's Glow spell."""
    if lit_entry(player) is not None:
        return True
    glow = getattr(player, 'wizard_glow', None)
    return isinstance(glow, int) and glow > 0


def can_see(server, client, room) -> bool:
    """Can this client's player see what's in *room*, where they are?"""
    if not is_dark_room(room):
        return True
    player = getattr(getattr(client, 'ctx', None), 'player', None)
    if getattr(player, 'char_race', None) in _SEES_IN_THE_DARK or carries_light(player):
        return True
    from room_notices import room_of
    here = room_of(client)
    clients = getattr(server, 'clients', None)
    others = clients.values() if isinstance(clients, dict) else ()
    return any(room_of(other) == here
               and carries_light(getattr(getattr(other, 'ctx', None), 'player', None))
               for other in others if other is not client)


def too_dark(ctx) -> bool:
    """True if ctx's player can't see a thing where they are."""
    game_map = getattr(ctx.server, 'game_map', None)
    room_no = getattr(ctx.client, 'room', None)
    if not game_map or not room_no:
        return False
    level = int(getattr(ctx.player, 'map_level', 1) or 1)
    room = game_map.get_room(level, int(room_no))
    if not is_dark_room(room):
        return False
    return not (getattr(ctx.player, 'char_race', None) in _SEES_IN_THE_DARK
                or carries_light(ctx.player) or can_see(ctx.server, ctx.client, room))


# ---------------------------------------------------------------------------
# What's in the pack
# ---------------------------------------------------------------------------

def _entry(player, item_id: int):
    # id_number is only unique within a category (items.py)
    find = getattr(getattr(player, 'inventory', None), 'find', None)
    found = find(item_id=item_id, category=str(ItemCategory.ITEM)) if find else []
    return found[0] if isinstance(found, list) and found else None


def lit_entry(player):
    """The inventory entry that's burning, or None. Giving a lit torch away
    or dropping it puts it out."""
    lit = getattr(player, 'lit_light', None)
    return _entry(player, lit) if lit in FULL else None


def is_light(item) -> bool:
    return (getattr(item, 'category', None) == ItemCategory.ITEM
            and getattr(item, 'id_number', None) in FULL)


def fuel_left(item) -> int:
    flags = getattr(item, 'flags', None)
    fuel = flags.get('fuel') if isinstance(flags, dict) else None
    return fuel if isinstance(fuel, int) else FULL[item.id_number]


def _set_fuel(entry, fuel: int) -> None:
    # A new item, not a change to this one: a torch dropped or given from a
    # stack is still the same object, and shouldn't burn down along with it.
    item = copy.copy(entry.item)
    item.flags = {'fuel': fuel}
    entry.item = item


# ---------------------------------------------------------------------------
# LIGHT, DOUSE, FILL
# ---------------------------------------------------------------------------

async def light(ctx, item_id: int) -> bool:
    from room_notices import notify
    player, name = ctx.player, NAMES[item_id]
    entry = _entry(player, item_id)
    if entry is None:
        await ctx.send(f"You don't have a {name}.")
        return False
    if getattr(player, 'lit_light', None) == item_id:
        await ctx.send(f'Your {name} is already lit.')
        return False
    if fuel_left(entry.item) <= 0:
        await ctx.send(f'Your {name} is empty. |command|FILL LANTERN|reset| needs a flask of oil.')
        return False
    was_dark = too_dark(ctx)
    player.lit_light = item_id
    await ctx.send(f'You light your {name}.')
    await notify(ctx, f'{player.name} lights a {name}.')
    if was_dark:
        await ctx.server._show_room(ctx)
    return True


async def douse(ctx) -> bool:
    from room_notices import notify
    entry = lit_entry(ctx.player)
    if entry is None:
        await ctx.send("You aren't carrying anything that's lit.")
        return False
    name = NAMES[entry.item.id_number]
    ctx.player.lit_light = None
    await ctx.send(f'You put out your {name}.')
    await notify(ctx, f'{ctx.player.name} puts out a {name}.')
    if too_dark(ctx):
        await ctx.send("It's pitch black.")
    return True


async def fill_lantern(ctx) -> bool:
    player = ctx.player
    lantern, oil = _entry(player, LANTERN_ID), _entry(player, OIL_ID)
    if lantern is None:
        await ctx.send("You don't have a lantern to fill.")
        return False
    if fuel_left(lantern.item) >= FULL[LANTERN_ID]:
        await ctx.send('Your lantern is already full.')
        return False
    if oil is None:
        await ctx.send("You don't have any oil. The Shoppe's General Store sells it.")
        return False
    player.inventory.remove(oil.item)
    _set_fuel(lantern, FULL[LANTERN_ID])
    player.unsaved_changes = True
    await ctx.send('You fill your lantern to the brim.')
    return True


# ---------------------------------------------------------------------------
# Burning
# ---------------------------------------------------------------------------

async def burn(ctx) -> None:
    """One move's worth of fuel. Called wherever a move costs food and drink
    (simple_server.py), and for each follower a leader brings along."""
    from room_notices import notify
    player = ctx.player
    entry = lit_entry(player)
    if entry is None:
        if getattr(player, 'lit_light', None) is not None:
            player.lit_light = None    # given away, dropped or sold
        return
    item_id = entry.item.id_number
    name = NAMES[item_id]
    fuel = fuel_left(entry.item) - 1
    player.unsaved_changes = True
    if fuel > 0:
        _set_fuel(entry, fuel)
        if fuel == _WARN_AT:
            await ctx.send(f'Your {name} sputters.')
        return

    player.lit_light = None
    if item_id == TORCH_ID:
        if entry.quantity > 1:
            _set_fuel(entry, FULL[TORCH_ID])   # the next one is new
        player.inventory.remove(entry.item)
        await ctx.send('Your torch burns out.')
    else:
        _set_fuel(entry, 0)
        await ctx.send('Your lantern runs out of oil.')
    await notify(ctx, f"{player.name}'s {name} goes out.")
    if too_dark(ctx):
        await ctx.send("It's pitch black.")
