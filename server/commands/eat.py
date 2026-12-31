"""commands/eat.py — Eat a food item from inventory."""
import random

from commands.base_command import Command, CommandResult, Mode
from commands.help import Help, HelpCategory
from flags import PlayerFlags
from network_context import GameContext
from survival import (apply_disease, cure_disease, food_would_strengthen, ration_restore,
                      restore_food, strength_from_food)


def _food_entries(player):
    inv = getattr(player, 'inventory', None)
    if inv is None:
        return []
    return [e for e in inv.entries() if getattr(e.item, 'kind', '') == 'food']


class EatCommand(Command):
    name    = 'eat'
    aliases = []
    modes   = {Mode.GAME}

    help = Help(
        summary  = 'Eat to satisfy your hunger and get some Strength back.',
        category = HelpCategory.GENERAL,
        usage    = [
            ('eat',         'List carried food and choose one'),
            ('eat <name>',  'Eat the food matching name'),
        ],
        notes    = [
            'The better the food, the more it fills you, and the more '
            'Strength it gives back: up to 18, or 22 for an Ogre. Druids '
            'get a little extra.',
            "You can't eat on a full stomach, unless you're weak.",
        ],
        see_also = ['drink', 'rest'],
    )

    async def execute(self, ctx: GameContext, *args) -> CommandResult:
        args, _ = self.parse_args(*args)
        player  = ctx.player
        entries = _food_entries(player)

        if not entries:
            await ctx.send('You have no food to eat.')
            return CommandResult.ok()

        from config import config
        food_max = config.survival_max
        food_now = getattr(player, 'food', food_max)
        # Weakness is reason enough to eat, even on a full stomach.
        if food_now >= food_max and not food_would_strengthen(player):
            await ctx.send("You're not hungry.")
            return CommandResult.ok()

        if args:
            pattern = ' '.join(args).lower()
            matches = [e for e in entries
                       if pattern in (getattr(e.item, 'name', '') or '').lower()]
            if not matches:
                await ctx.send(f'You are not carrying any food matching "{" ".join(args)}".')
                return CommandResult.ok()
            entry = matches[0]
        else:
            lines = ['Food you carry:', '']
            for i, e in enumerate(entries, 1):
                lines.append(f'  {i:>2}. {getattr(e.item, "name", "?")}')
            lines.append('')
            await ctx.send(lines)
            raw = await ctx.prompt(preamble_lines=f'(1-{len(entries)}, {ctx.player.return_key} to cancel)',
                                   prompt_text="Eat which item")
            if not raw or not raw.strip():
                return CommandResult.ok()
            try:
                choice = int(raw.strip()) - 1
                if not (0 <= choice < len(entries)):
                    raise ValueError
            except ValueError:
                await ctx.send('Invalid selection.')
                return CommandResult.ok()
            entry = entries[choice]

        item   = entry.item
        name   = getattr(item, 'name', '?')
        uname  = name.upper()

        from ally_events import try_hungry_ally
        if await try_hungry_ally(ctx, item, 'HUNGRY'):
            return CommandResult.ok()

        inv = getattr(player, 'inventory', None)
        if inv is not None:
            inv.remove(item)
        from room_notices import notify, the, who
        await notify(ctx, f'{who(player)} eats {the(name)}.')

        # Monster meat — restores food; diseased monster's meat has 30% chance to infect
        # (SPUR.MISC3.S:369 fd=69 fd$=m$+" MEAT"; mon.des disease check).
        if uname.endswith(' MEAT'):
            if getattr(item, 'diseased_meat', False) and random.randint(1, 10) < 3:
                apply_disease(player)
                await ctx.send([f'You eat the {name}.', 'Yuck! You picked up a disease from the thing!'])
            else:
                restore_food(player, random.randint(2, 6))
                await ctx.send([f'You eat the {name}.  (Tastes like chicken.)',
                                *strength_from_food(player, ration_restore(item))])
            return CommandResult.ok()

        # OLD HAMBURGER — causes disease (SPUR.SUB.S old subroutine).
        if 'OLD ' in uname:
            apply_disease(player)
            await ctx.send([f'You eat the {name}.', 'GROSS! Now you are diseased!!'])
            return CommandResult.ok()

        # BLUE PILL — cures disease (SPUR.SUB.S pill subroutine).
        if 'PILL' in uname:
            await ctx.send([f'You eat the {name}.', 'Yech, gross!',
                            'Disease - gone!' if not player.query_flag(PlayerFlags.DISEASE)
                            else '(You were not diseased.)'])
            cure_disease(player)
            return CommandResult.ok()

        gs     = ration_restore(item)
        amount = (random.randint(0, gs) % 8) + 1
        restore_food(player, amount)
        new_food = getattr(player, 'food', food_max)

        satisfied = ('Your appetite is satisfied.' if new_food >= 15
                     else 'Your hunger lessens.')
        await ctx.send([f'You eat the {name}.', *strength_from_food(player, gs), satisfied])

        return CommandResult.ok()
