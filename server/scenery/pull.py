"""scenery/pull.py — PULL for something that's part of the scenery, like the
lever in the mine. What there is to pull is data: a "pull lever" in an
object's "do" block (README.md)."""
from __future__ import annotations

from scenery.rules import find_action, happened, look_text
from scenery.state import set_state


async def pull(ctx, thing: str) -> bool:
    """PULL <thing>. True if it moved."""
    from light import too_dark
    from presence import current_area
    indoors = current_area(ctx.client)
    if not indoors and too_dark(ctx):
        await ctx.send("It's too dark to find anything to pull.")
        return False
    found = None if indoors else find_action(ctx, f'pull {thing}')
    if found is None:
        if not indoors and look_text(ctx, thing) is not None:
            await ctx.send("You pull, and nothing happens.")
        else:
            await ctx.send(f'You don\'t see any "{thing}" to pull here.')
        return False
    obj, action = found
    set_state(obj, action['become'], by=ctx.player.name)
    await happened(ctx, action)
    if action.get('elsewhere'):
        await _tell_the_other_rooms(ctx, obj, action['elsewhere'])
    return True


async def _tell_the_other_rooms(ctx, obj, text: str) -> None:
    """Send *text* to everyone in another room with the same object in it
    (a "same_as"), where something has just changed."""
    from presence import current_area
    rooms = {other.room for others in ctx.server.scenery.values() for other in others
             if other.key == obj.key and other.room != obj.room}
    for client in list(ctx.server.clients.values()):
        there = getattr(client, 'ctx', None)
        if (there is not None and getattr(client, 'room', None) in rooms
                and int(getattr(there.player, 'map_level', 1) or 1) == obj.level
                and not current_area(client)):
            await there.send(text)
