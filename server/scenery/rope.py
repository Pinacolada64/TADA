"""scenery/rope.py — tying a rope where people can climb it, and taking it back.

New in TADA. Where a rope can go is data: a "rope" object in a level's
scenery file whose states have a "do" block (README.md here). This is the
part that's the same everywhere: who can do it, and with what.

  SHOOT ROPE UP   an Archer, with a bow, a loaded arrow and a rope
  TIE ROPE        anyone with a rope, where there's something to tie it to
  GET ROPE        whoever put it there
"""
from __future__ import annotations

from items import Item, ItemCategory
from scenery.rules import find_action, happened
from scenery.state import changed_by, set_state

ROPE_ID = 170   # rope (objects.json) -- Jake's Stable and the General Store
_ROPE_ACTIONS = ('shoot rope', 'tie rope')


def carried_rope(player):
    """The rope in *player*'s pack, or None. id_number is only unique within
    a category (items.py), so the category has to match too."""
    inv = getattr(player, 'inventory', None)
    for entry in inv.entries() if inv is not None else []:
        item = entry.item
        if (getattr(item, 'id_number', None) == ROPE_ID
                and getattr(item, 'category', None) == ItemCategory.ITEM):
            return item
    return None


def _busy_fighting(ctx) -> bool:
    active = getattr(ctx.server, 'active_combats', None)
    session = active.get(getattr(ctx.client, 'room', None)) if isinstance(active, dict) else None
    return (session is not None and not session._done.is_set()
            and ctx in session.attackers)


async def _hang(ctx, rope, obj, action: dict) -> None:
    ctx.player.inventory.remove(rope)
    ctx.player.unsaved_changes = True
    set_state(obj, action['become'], by=ctx.player.name)
    await happened(ctx, action)


async def shoot_rope(ctx, direction: str) -> bool:
    """SHOOT ROPE <direction>. True if the rope is up."""
    from base_classes import PlayerClass
    player = ctx.player
    if _busy_fighting(ctx):
        await ctx.send("Not in the middle of a fight!")
        return False
    rope = carried_rope(player)
    if rope is None:
        await ctx.send("You don't have a rope.")
        return False
    if getattr(player, 'char_class', None) != PlayerClass.ARCHER:
        await ctx.send("It would take an Archer to make that shot.")
        return False
    bow = (getattr(getattr(player, 'readied_weapon', None), 'name', '') or '').upper()
    # ' BOW', like the arrows' own "used_with": a crossbow fires bolts, too
    # short to tie a rope to, and a STORM BOW doesn't fire arrows at all.
    if ' BOW' not in f' {bow}' or 'STORM' in bow:
        await ctx.send('You need a bow that shoots arrows. |command|READY|reset| one first.')
        return False
    if int(getattr(player, 'ammo_rounds', 0) or 0) < 1:
        await ctx.send('Your bow has no arrows. |command|USE|reset| some to load it.')
        return False
    from light import too_dark
    if too_dark(ctx):
        await ctx.send("It's too dark to see what you're shooting at.")
        return False
    found = find_action(ctx, f'shoot rope {direction}')
    if found is None:
        await ctx.send(_why_not(ctx, 'There is nothing that way for the arrow to catch.'))
        return False
    player.ammo_rounds -= 1
    await _hang(ctx, rope, *found)
    return True


async def tie_rope(ctx) -> bool:
    """TIE ROPE. True if the rope is up."""
    if _busy_fighting(ctx):
        await ctx.send("Not in the middle of a fight!")
        return False
    rope = carried_rope(ctx.player)
    if rope is None:
        await ctx.send("You don't have a rope.")
        return False
    found = find_action(ctx, 'tie rope')
    if found is None:
        await ctx.send(_why_not(ctx, 'There is nothing here worth tying a rope to.'))
        return False
    await _hang(ctx, rope, *found)
    return True


def _why_not(ctx, otherwise: str) -> str:
    return 'A rope already hangs here.' if find_action(ctx, 'get rope') else otherwise


async def take_rope(ctx) -> bool:
    """GET ROPE. False if there's no rope hanging here, so that GET can go
    on looking; True if this dealt with it, whether or not they got it."""
    from inventory import PACK_FULL_MESSAGE
    found = find_action(ctx, 'get rope')
    if found is None:
        return False
    obj, action = found
    owner = changed_by(obj)
    if owner and owner != ctx.player.name:
        await ctx.send(f'That rope belongs to {owner}.')
        return True
    rope = Item(id_number=ROPE_ID, name='rope', category=ItemCategory.ITEM)
    inv = getattr(ctx.player, 'inventory', None)
    if inv is None or not inv.add(rope):
        await ctx.send(PACK_FULL_MESSAGE)
        return True
    ctx.player.unsaved_changes = True
    set_state(obj, action['become'])
    await happened(ctx, action)
    return True
