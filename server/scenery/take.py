"""scenery/take.py — GET for something that's part of the scenery, like the
key in a skeleton's hand. What there is to take is data: a "get key" in an
object's "do" block, with the number of the item it "gives" (README.md)."""
from __future__ import annotations

from items import Item, ItemCategory
from scenery.rules import find_action, happened
from scenery.state import set_state


async def take(ctx, target: str) -> bool:
    """GET <target>. False if the scenery has no such thing right now, so
    that GET can go on looking; True if this dealt with it."""
    from inventory import PACK_FULL_MESSAGE
    if target.split()[-1:] == ['rope']:
        return False   # rope.py's
    found = find_action(ctx, f'get {target.split()[-1]}') if target.split() else None
    if found is None:
        return False
    obj, action = found
    raw = next((it for it in ctx.server.items if it.get('number') == action['gives']), None)
    if raw is None:
        return False
    name, inv = raw['name'], getattr(ctx.player, 'inventory', None)
    from commands.get import _cursed_penalty, _is_cursed
    if _is_cursed(raw):
        # as with a cursed item on the ground: it hurts, and it's gone
        set_state(obj, action['become'], by=ctx.player.name)
        await happened(ctx, action)
        for line in _cursed_penalty(ctx.player, name, raw.get('price', 0)):
            await ctx.send(line)
        return True
    if inv is not None and inv.find(item_id=raw['number'], category=str(ItemCategory.ITEM)):
        await ctx.send(f'You already have the {name}.')
        return True
    if inv is None or not inv.add(Item(id_number=raw['number'], name=name,
                                       category=ItemCategory.ITEM)):
        await ctx.send(PACK_FULL_MESSAGE)
        return True
    ctx.player.unsaved_changes = True
    set_state(obj, action['become'], by=ctx.player.name)
    await happened(ctx, action)
    return True
