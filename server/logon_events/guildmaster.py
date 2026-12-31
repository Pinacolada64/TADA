"""logon_events/guildmaster.py — login check on the guilds' Guildmasters.

Every login brings the three guilds' records up to date (an empty job goes
to an NPC once staff have had their time to answer, see
guild_hq/guildmaster.py). Dungeon Masters are also reminded of any empty
job they haven't answered yet. Called from commands/connect.py.
"""
from __future__ import annotations

from guild_hq import guildmaster


def reminder_lines(player) -> list[str]:
    from flags import PlayerFlags

    records = guildmaster.refresh_all()
    if not player.query_flag(PlayerFlags.DUNGEON_MASTER):
        return []
    lines = []
    for key, record in records.items():
        if (record['kind'] == guildmaster.EMPTY
                and not guildmaster.has_declined(record, player.name)):
            days = guildmaster.days_left(record)
            lines.append(f"  {guildmaster.GUILD_NAMES[key]}: "
                         f"{days} day{'' if days == 1 else 's'} left to answer")
    if not lines:
        return []
    return ['', '|yellow|These guilds need a Guildmaster:|reset|', *lines,
            'To stand in or turn it down, visit their HQ and choose G.']
