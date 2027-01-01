"""guild_hq/guildmaster_menu.py — the HQ's [G]uildmaster menu.

Any member can see who the Guildmaster is. Staff (Admins and Dungeon
Masters) can also stand in, turn an empty job down, step down, and see
members' status. The rules are in guild_hq/guildmaster.py.

Comes from v3.0 SPUR's GUILDMASTER.S (1987): List members, Status and
Resign. Its Cast Out is the HQ's own ban option (main._ban_management).
"""
from __future__ import annotations

from guild_hq import guildmaster
from presence import prompt_with_commands, prompt_with_talk


def _members(ctx, guild_key: str) -> list:
    """(name, is_online, data) for each member, by name. Saved characters
    come from their save files; someone online uses their live stats."""
    from guild_hq.main import _guild_key_for

    guild_name = guildmaster.GUILD_NAMES[guild_key]
    found = {data['name'].lower(): (data['name'], False, data)
             for data in guildmaster.saved_characters()
             if data.get('guild') == guild_name}
    for client in getattr(ctx.server, 'clients', {}).values():
        player = getattr(getattr(client, 'ctx', None), 'player', None)
        name = getattr(player, 'name', None)
        if not name:
            continue
        # They may have joined or left since their last save
        found.pop(name.lower(), None)
        if _guild_key_for(player) == guild_key:
            found[name.lower()] = (name, True, player)
    return [found[key] for key in sorted(found)]


def _status_lines(name: str, online: bool, source) -> list[str]:
    """One member's status. *source* is a live Player or a save file's data."""
    from base_classes import PlayerMoneyTypes

    if online:
        silver = {kind: source.get_silver(kind) for kind in
                  (PlayerMoneyTypes.IN_HAND, PlayerMoneyTypes.IN_BANK)}

        def get(key):
            return getattr(source, key, None)
    else:
        saved = source.get('silver') or {}
        silver = {kind: saved.get(kind.name, 0) for kind in
                  (PlayerMoneyTypes.IN_HAND, PlayerMoneyTypes.IN_BANK)}
        get = source.get

    def text(value) -> str:
        return str(getattr(value, 'value', value) or 'Unknown')

    return [
        '',
        f"{name}{' (online)' if online else ''}",
        '',
        f"  Level      : {get('xp_level') or 1}",
        f"  Class      : {text(get('char_class'))}",
        f"  Race       : {text(get('char_race'))}",
        f"  Hit points : {get('hit_points') or 0}",
        f"  Honor      : {get('honor') or 0}",
        f'  In hand    : {silver[PlayerMoneyTypes.IN_HAND]:,} silver',
        f'  In bank    : {silver[PlayerMoneyTypes.IN_BANK]:,} silver',
        '',
    ]


async def _list_members(ctx, guild_key: str) -> None:
    """List the members, then show the status of any the reader picks."""
    members = _members(ctx, guild_key)
    if not members:
        await ctx.send('This guild has no members.')
        return
    lines = ['', 'Members (* = online):', '']
    for number, (name, online, _) in enumerate(members, 1):
        lines.append(f"  {number:>3}.{'*' if online else ' '} {name}")
    lines.append('')
    await ctx.send(lines)

    while True:
        raw = await prompt_with_talk(ctx, 'Status of member #', preamble_lines=[
            f'(1-{len(members)}, or {ctx.player.return_key} to go back)'])
        if raw is None or not raw.strip():
            return
        choice = raw.strip()
        if not choice.isdigit() or not 1 <= int(choice) <= len(members):
            await ctx.send(f'Please enter a number from 1 to {len(members)}.')
            continue
        await ctx.send(_status_lines(*members[int(choice) - 1]))


def _options(record: dict, player) -> list[tuple[str, str]]:
    """The (key, label) choices this player has right now."""
    options = []
    if guildmaster.is_staff(player):
        options.append(('L', 'List members and their status'))
        if record['kind'] != guildmaster.STANDIN:
            options.append(('S', 'Stand in as Guildmaster'))
        if (record['kind'] == guildmaster.EMPTY
                and not guildmaster.has_declined(record, player.name)):
            options.append(('T', 'Turn the job down'))
        if (record['kind'] == guildmaster.STANDIN
                and record['name'].lower() == player.name.lower()):
            options.append(('R', 'Resign as Guildmaster'))
    options.append(('Q', 'Go back'))
    return options


async def main(ctx, player, state: dict, info: dict) -> None:
    """Called from the HQ menu like its other rooms (see main._HANDLERS)."""
    from guild_hq.state import add_log
    key = info['key']

    while True:
        record = guildmaster.current(key)
        lines = ['', guildmaster.describe(record)]
        if record['kind'] == guildmaster.EMPTY and guildmaster.is_staff(player):
            days = guildmaster.days_left(record)
            lines.append(f"Someone else will be found in {days} day{'' if days == 1 else 's'}.")
        await ctx.send(lines)

        options = _options(record, player)
        if len(options) == 1:       # only 'Go back'
            return

        raw = await prompt_with_commands(ctx, 'Guildmaster', own_words=('list', 'quit'), preamble_lines=[
            '', *(f'  [{k}] {label}' for k, label in options), ''])
        if raw is None:
            return
        choice = raw.strip().upper()[:1]
        if not choice or choice == 'Q':
            return
        if choice not in [k for k, _ in options]:
            await ctx.send('Please choose from the list.')

        elif choice == 'L':
            await _list_members(ctx, key)

        elif choice == 'S':
            # Somebody else may have stood in while this prompt was open
            if guildmaster.stand_in(key, player.name):
                add_log(state, player.name, 'IS NOW', 'standing in as Guildmaster')
                await ctx.send(f"Lurch bows. 'We are honored, {player.name}.'")
            else:
                await ctx.send('Someone else has just taken the job.')

        elif choice == 'T':
            record = guildmaster.turn_down(key, player.name)
            await ctx.send("Lurch nods. 'I quite understand.'")
            if record['kind'] == guildmaster.NPC:
                add_log(state, record['name'], 'IS NOW', 'Guildmaster')

        elif choice == 'R':
            raw = await prompt_with_talk(ctx, 'Resign? y/[N]')
            if raw is None or raw.strip().upper() != 'Y':
                continue
            record = guildmaster.step_down(key, player.name)
            add_log(state, player.name, 'RESIGNED', 'as Guildmaster')
            if record['kind'] == guildmaster.NPC:
                add_log(state, record['name'], 'IS NOW', 'Guildmaster')
            await ctx.send("Lurch sighs. 'The guild thanks you for your service.'")
