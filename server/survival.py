"""survival.py — Hunger, thirst, poison, and disease tick mechanics.

Mirrors SPUR.COMBAT.S lines 12-20 and SPUR.MAIN.S lines 13-22/227.

player.food/player.drink both run 0-config.survival_max (default 20,
sysop-tunable -- see config.py's SETTINGS_METADATA). (Note: SPUR's own
`ps`/`pe` are player Strength/Energy, not food/drink -- corrected here
after an earlier wrong guess.)
Each qualifying action (a command with counts_as_move=True -- compass
movement, attack, flee, cast, lasso, lurk; see base_command.py) depletes
food/drink by 1. Non-move commands (help, look, inventory, chat, etc.)
never deplete either meter, so a player who stops to read help text or
socialize isn't punished for it (redesigned 2026-08-25 -- the previous
scheme depleted on every command, qualifying or not, which made survival
feel arbitrary rather than tied to player action). Setting
config.survival_tick_interval to -1 disables depletion entirely (Ryan's
call, for a sysop who doesn't want this feature at all) -- food/drink
stay wherever they are; poison/disease/starvation checks below are
unaffected, since those are independent of the passive depletion step.
Poison deals -2 HP per tick (30% chance); disease deals -1 HP per tick
(30% chance).  Warnings are shown whenever either drops below threshold
-- those thresholds (3/7/4) are still fixed absolute numbers, not scaled
to survival_max, so a sysop raising the max well past 20 will see the
"hungry"/"thirsty" warnings fire much later relative to a full meter than
at the default.
Both food and drink reaching 0 is fatal.

Admins and Dungeon Masters are immune to the whole tick (Ryan's call) --
no depletion, no poison/disease damage, no starvation -- so a sysop
debugging live doesn't have to babysit their own hunger/thirst meter.
"""

from __future__ import annotations
import random


def survival_tick(player) -> list[str]:
    """Decrement food/drink by 1; apply poison/disease; return warnings.

    Call once per qualifying action (counts_as_move=True commands --
    movement/attack/flee/cast/lasso/lurk; see simple_server.py's game
    loop, gated on CommandResult.data['counts_as_move']). Returns a
    (possibly empty) list of strings to send to the player.  Sets
    player.hit_points = 0 and appends a death line when the player
    starves or is killed by poison. Admins/DMs are immune -- see module
    docstring -- and return [] without touching food/drink/hit_points.
    """
    from config import config
    from flags import PlayerFlags

    if player.query_flag(PlayerFlags.ADMIN) or player.query_flag(PlayerFlags.DUNGEON_MASTER):
        return []

    max_value = config.survival_max

    if config.survival_tick_interval != -1:
        player.food  = max(0, getattr(player, 'food',  max_value) - 1)
        player.drink = max(0, getattr(player, 'drink', max_value) - 1)
        player.unsaved_changes = True

    food  = getattr(player, 'food',  max_value)
    drink = getattr(player, 'drink', max_value)

    # Keep the boolean HUNGER/THIRST flags (flags.py, shown by editplayer/
    # STATS) in sync with the actual counters -- same < 7 threshold as the
    # warning messages below. Nothing else in the codebase ever set these;
    # they'd stay permanently "No" regardless of real hunger/thirst.
    (player.set_flag if food  < 7 else player.clear_flag)(PlayerFlags.HUNGER)
    (player.set_flag if drink < 7 else player.clear_flag)(PlayerFlags.THIRST)

    msgs: list[str] = []

    # Ring of invisibility: 10% chance per tick, drains Constitution/Wisdom/
    # Intelligence instead of HP (SPUR.COMBAT.S:14; toggled by commands/wear.py).
    if player.query_flag(PlayerFlags.RING_WORN) and random.randint(1, 10) == 5:
        stats = getattr(player, 'stats', None) or {}
        drain = getattr(player, 'ring_drain', None) or {}
        if int(stats.get('Constitution', 10)) > 5:
            stats['Constitution'] -= 2
            drain['Constitution'] = drain.get('Constitution', 0) + 2
            msgs.append('THE RING WEAKENS YOU!')
        if int(stats.get('Wisdom', 10)) > 5:
            stats['Wisdom'] -= 1
            drain['Wisdom'] = drain.get('Wisdom', 0) + 1
        if int(stats.get('Intelligence', 10)) > 5:
            stats['Intelligence'] -= 1
            drain['Intelligence'] = drain.get('Intelligence', 0) + 1
        player.stats = stats
        player.ring_drain = drain
        player.unsaved_changes = True

    # Poison: 30% chance per tick, -2 HP (SPUR.COMBAT.S:15).
    if player.query_flag(PlayerFlags.POISON) and random.randint(1, 10) < 4:
        player.hit_points = getattr(player, 'hit_points', 0) - 2
        player.unsaved_changes = True
        msgs.append('THE POISON WEAKENS YOU!')
        if player.hit_points < 1:
            player.hit_points = 0
            return msgs + ['You have succumbed to the poison!']

    # Disease: 30% chance per tick, -1 HP (SPUR.COMBAT.S:16).
    if player.query_flag(PlayerFlags.DISEASE) and random.randint(1, 10) < 4:
        player.hit_points = getattr(player, 'hit_points', 0) - 1
        player.unsaved_changes = True
        msgs.append('THE DISEASE WEAKENS YOU!')
        if player.hit_points < 1:
            player.hit_points = 0
            return msgs + ['You have succumbed to the disease!']

    # Starvation: both completely exhausted (SPUR.COMBAT.S:12).
    if food < 1 and drink < 1:
        player.hit_points = 0
        player.unsaved_changes = True
        return msgs + ['YE HAVE STARVED TO DEATH!!']

    # Faint warning takes priority over individual messages (SPUR line 19).
    if food < 3 or drink < 3:
        msgs.append('YOU ARE BECOMING FAINT!')
    else:
        if drink < 7:
            msgs.append("YOU'RE THIRSTY." if drink >= 4 else "YOU'RE VERY THIRSTY!")
        if food < 7:
            msgs.append("YOU'RE HUNGRY." if food >= 4 else "YOU'RE VERY HUNGRY!")

    return msgs


def restore_food(player, amount: int) -> None:
    """Add *amount* to player.food, capped at config.survival_max."""
    from config import config
    player.food = min(config.survival_max, getattr(player, 'food', 0) + amount)
    player.unsaved_changes = True


def restore_drink(player, amount: int) -> None:
    """Add *amount* to player.drink, capped at config.survival_max."""
    from config import config
    player.drink = min(config.survival_max, getattr(player, 'drink', 0) + amount)
    player.unsaved_changes = True


def strength_limit(player) -> int:
    """How much Strength food can bring back (SPUR.SUB.S eat: `zz=18:if pr=2
    zz=22`, pr=2 being an Ogre)."""
    from base_classes import PlayerRace
    return 22 if getattr(player, 'char_race', None) == PlayerRace.OGRE else 18


def food_would_strengthen(player) -> bool:
    """Is *player* weak enough for a meal to give back some Strength?"""
    from base_classes import PlayerStat
    stats = getattr(player, 'stats', None)
    return bool(stats) and int(stats.get(PlayerStat.STR, 0) or 0) < strength_limit(player)


def strength_from_food(player, quality: int) -> list[str]:
    """A meal gives back some Strength, up to strength_limit(); returns the
    line(s) to show, if any.

    SPUR.SUB.S eat: `a=random(gs*100):a=a/100+1:a=a mod 8:if ps<zz then
    ps=ps+a:print "(Some strength returns..)":if pc=2 print "(Druid; heals
    even more!)":ps=ps+2`. *quality* is SPUR's gs (ration_restore()). SPUR's
    own roll can come to 0 while still printing the message, and can go past
    the limit; here it's always at least 1, and stops at the limit.
    """
    from base_classes import PlayerClass, PlayerStat
    if not food_would_strengthen(player):
        return []
    stats, limit = player.stats, strength_limit(player)
    now  = int(stats.get(PlayerStat.STR, 0) or 0)
    gain = max(1, random.randint(1, max(1, quality)) % 8)
    msgs = ['(Some strength returns.)']
    if getattr(player, 'char_class', None) == PlayerClass.DRUID:
        gain += 2
        msgs.append('(Druid: you heal even more!)')
    stats[PlayerStat.STR] = min(limit, now + gain)
    player.unsaved_changes = True
    return msgs


def ration_restore(item) -> int:
    """Return how many points a ration item restores (1-9).

    Mirrors SPUR's gs variable (item quality).  Derived from price since
    rations.json has no explicit quality field.
    """
    price = getattr(item, 'price', 10) or 10
    return max(1, min(9, price // 10))


def serve_drink(player, item) -> int:
    """Restore player.drink for *item*, quality-scaled by its price.

    Single source of truth for "drinking a ration item restores this much"
    (SPUR.SUB.S) -- the DRINK command and any NPC/vendor that hands a
    carried-style drink item to a player (e.g. Mae's bar menu) should call
    this rather than re-deriving the gs/amount formula themselves, so a
    tuning change to the formula only has to happen in one place. Returns
    the amount actually restored.
    """
    gs     = ration_restore(item)
    amount = (random.randint(0, gs) % 6) + 1
    restore_drink(player, amount)
    return amount


def serve_food(player, item) -> int:
    """Restore player.food for *item*, quality-scaled by its price.

    Food counterpart of serve_drink() -- same rationale.
    """
    gs     = ration_restore(item)
    amount = (random.randint(0, gs) % 6) + 1
    restore_food(player, amount)
    return amount


def apply_poison(player) -> None:
    from flags import PlayerFlags
    player.poisoned = True
    player.set_flag(PlayerFlags.POISON)
    player.unsaved_changes = True


def cure_poison(player) -> None:
    from flags import PlayerFlags
    player.poisoned = False
    player.clear_flag(PlayerFlags.POISON)
    player.unsaved_changes = True


def full_restore(player) -> bool:
    """Full HP heal, cure poison/disease, and undo Ring of Invisibility
    stat drain -- the Fountain of Youth / Galadriel's Vial effect
    (SPUR.SUB.S 'fountain'/'vial' labels: zz=26+xp, if hp<zz hp=zz;
    ps/pt/pi/pe/pw/pd floored to 26; gosub cure.p:gosub cure.d).

    This port has no separate base-stat value to restore drained stats
    toward (SPUR's fixed floor of 26 doesn't map onto this port's ~3-18
    stat scale), so instead of a fixed floor this undoes whatever the
    Ring of Invisibility curse (this module's RING_WORN tick, above) has
    drained -- the only stat-drain mechanic that currently exists. The HP
    target matches commands/read.py's Scroll of Endurance (30 + xp_level)
    for consistency with this port's other full-heal mechanic.

    Returns True if anything was actually restored (for flavor-text gating).
    """
    from flags import PlayerFlags

    changed = False

    xp_level = int(getattr(player, 'xp_level', 1) or 1)
    target_hp = 30 + xp_level
    if getattr(player, 'hit_points', 0) < target_hp:
        player.hit_points = target_hp
        changed = True

    if getattr(player, 'poisoned', False):
        cure_poison(player)
        changed = True
    if getattr(player, 'diseased', False):
        cure_disease(player)
        changed = True

    drain = getattr(player, 'ring_drain', None) or {}
    if any(drain.values()):
        stats = getattr(player, 'stats', None) or {}
        for stat, amount in drain.items():
            if amount:
                stats[stat] = stats.get(stat, 0) + amount
        player.stats = stats
        player.ring_drain = {}
        changed = True

    player.unsaved_changes = True
    return changed


def apply_disease(player) -> None:
    from flags import PlayerFlags
    player.diseased = True
    player.set_flag(PlayerFlags.DISEASE)
    player.unsaved_changes = True


def cure_disease(player) -> None:
    from flags import PlayerFlags
    player.diseased = False
    player.clear_flag(PlayerFlags.DISEASE)
    player.unsaved_changes = True
