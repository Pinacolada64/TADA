"""shoppe/haggle.py — haggling over a shop's price.

Ported from Ryan's Commodore 64 armory, {:sub.haggle} and the lines around
it in text-listings/t_ma_armory.lbl. Name a price below the one asked and
the shopkeeper may take it, or come down a little and wait for a better
offer, until he runs out of patience. Name a higher price and he takes it
gladly. New here is the listing's own todo: Charisma sways him.

The numbers to adjust are all at the top. To add haggling to another shop,
replace its "Confirm (Y/N)" question with:

    price = await haggle(ctx, price, 'small shield')
    if price is None:
        continue        # the player decided not to buy

Check what the same thing sells for first! Olly's ammunition sells at the
Pawn Shoppe for exactly what Olly asks, so a discount there would be free
money. (The armory's _sell() never pays more than a haggled price.)
"""
import math
import random
import re

from bar.charisma import get_charisma
from base_classes import PlayerMoneyTypes
from presence import prompt_with_talk

# The chance, in percent, that he takes an offer: this much at Charisma 10,
# more or less for each point above or below that, and less for each
# percent the offer is below what he's asking.
_BASE_CHANCE = 30
_CHANCE_PER_CHARISMA = 5
_CHANCE_PER_PERCENT_BELOW = 3
_MIN_CHANCE, _MAX_CHANCE = 5, 95

# The most he'll ever take off the listed price, in percent: this much for
# each point of Charisma, within these limits.
_DISCOUNT_PER_CHARISMA = 1.5
_MIN_DISCOUNT, _MAX_DISCOUNT = 3, 25

# Offers under this percent of the listed price are only laughed at.
_PALTRY_PERCENT = 50

# What he says to each offer he refuses, in the Commodore 64 order. He comes
# down in price when the line has a {price} in it.
_REFUSALS = [
    '"I ask but {price} for this. \'Tis well-forged!"',
    '"Not so cheap, my friend! But I\'d take {price}."',
    '"Hmm... such fine workmanship! I could not part with this for less than {price}."',
    '"Blackheart! Thou takest food from my children\'s mouths! No less than {price}."',
    '"This be sacrilegious! No less than {price}."',
    '"Thou art a hard bargainer, {name}!"',
    '"Perchance thou wouldst not have this at all!"',
    '"Dost thou take me for a dolt!"',
    '"Ha! \'Tis less than I paid for it!"',
]


def lowest_price(list_price: int, charisma: int) -> int:
    """The least he'll ever accept, which the player isn't told."""
    percent_off = max(_MIN_DISCOUNT, min(_MAX_DISCOUNT, _DISCOUNT_PER_CHARISMA * charisma))
    # Rounded up, so a discount is never more than percent_off
    return math.ceil(list_price * (100 - percent_off) / 100)


def accept_chance(offer: int, asking: int, charisma: int) -> float:
    """Percent chance that he takes *offer* when he's asking *asking*.
    (haggle() has already ruled out offers below lowest_price().)"""
    percent_below = (asking - offer) * 100 / asking
    chance = (_BASE_CHANCE + _CHANCE_PER_CHARISMA * (charisma - 10)
              - _CHANCE_PER_PERCENT_BELOW * percent_below)
    return max(_MIN_CHANCE, min(_MAX_CHANCE, chance))


def patience(charisma: int) -> int:
    """How many offers he refuses before he's had enough."""
    return min(len(_REFUSALS), 2 + max(0, charisma) // 3)


def _come_down(asking: int, list_price: int, charisma: int) -> int:
    """His next, lower price: between 1 and (Charisma / 4) percent less."""
    percent = random.uniform(1, max(1, charisma / 4))
    return asking - max(1, round(list_price * percent / 100))


def _parse_offer(text: str) -> int | None:
    """'1,200', '90s' or '90 silver' as a number, or None if it isn't one."""
    match = re.fullmatch(r'(-?\d[\d,]{0,11})\s*(s|silver)?', text.strip().lower())
    return int(match[1].replace(',', '')) if match else None


async def haggle(ctx, list_price: int, item_name: str) -> int | None:
    """Ask the player to pay *list_price* or offer something else. Returns
    the price agreed on, which they can afford, or None for no sale. Taking
    the silver is left to the caller.

    He'll haggle over each thing once a day, so that walking away and
    starting again isn't a way around his patience.
    """
    player = ctx.player
    charisma = get_charisma(player)
    lowest = lowest_price(list_price, charisma)
    asking = list_price
    last_offer = 0
    refused = 0

    once = getattr(player, 'once_per_day', None)
    if once is None:
        player.once_per_day = once = []
    key = f'haggle:{item_name}'
    may_haggle = key not in once

    while True:
        choices = f'[Y]es for {asking} silver, [N]o'
        choices += ', or offer another price.' if may_haggle else '.'
        raw = await prompt_with_talk(ctx, 'Buy it?', preamble_lines=[choices])
        if raw is None:
            return None
        offer = asking if raw.strip().upper() in ('Y', 'YES') else _parse_offer(raw)
        if offer is None:
            return None

        if offer < 0:
            await ctx.send('"What\'s this?" the shopkeeper growls. '
                           '"Thou triest to pay me less than nothing?!"')
            continue
        if offer == 0:
            await ctx.send('The shopkeeper nods sympathetically. "Canst not decide, eh? '
                           'I knowest how thou feel, they all art great choices!"')
            return None
        if offer > player.get_silver(PlayerMoneyTypes.IN_HAND):
            await ctx.send(['You do not have enough silver.',
                            'The shopkeeper scowls at you. "We dost nay operate on credit here!"'])
            continue

        if offer > asking:
            await ctx.send(f'The shopkeeper stares at you, and then cries, "Sold!" He grasps '
                           f'your hand and shakes it warmly. "Congratulations! Thou art now '
                           f'the proud owner of the {item_name}!"')
            return offer
        if offer == asking:
            return offer

        if not may_haggle:
            await ctx.send('"We have haggled over this already today. My price stands!"')
            continue
        if key not in once:
            once.append(key)
            player.unsaved_changes = True

        if offer >= lowest and random.uniform(0, 100) < accept_chance(offer, asking, charisma):
            await ctx.send(f'The shopkeeper beams at you, and then cries, "Sold!" '
                           f'The {item_name} is yours for {offer} silver.')
            return offer

        refused += 1
        if refused > patience(charisma):
            await ctx.send('"I wish for no more of thine hectoring! BEGONE!"')
            return None

        if offer * 100 < list_price * _PALTRY_PERCENT:
            await ctx.send('"I laugh at thy paltry offer!"')
        elif offer <= last_offer:
            await ctx.send(f'"Fool or knave, {player.name}! Make an offer higher than thy last!"')
        else:
            line = _REFUSALS[refused - 1]
            if '{price}' in line:
                # Never down to an offer he has just turned down
                asking = min(asking, max(lowest, offer + 1,
                                         _come_down(asking, list_price, charisma)))
            await ctx.send(line.format(price=asking, name=player.name))
        last_offer = max(last_offer, offer)
