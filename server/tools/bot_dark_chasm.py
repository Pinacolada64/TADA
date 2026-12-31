#!/usr/bin/env python3
"""bot_dark_chasm.py -- live check of the dark chasm on level 1 (light.py,
scenery/level_1.json, commands/movement.py's _climb_into_bar), over real
sockets. Same pattern as tools/bot_scenery_rope.py.

  botplain  leads the way, with a rope and a little silver
  botansi   follows (FOLLOW ME)
  botdrink  sits in the bar the whole time

Checks:
  A  the General Store sells a torch
  B  no way down without a rope; TIE ROPE, and the bottom is pitch black
  C  LIGHT TORCH shows the skeleton to both; GET KEY empties its hand
  D  west comes up through the bar's floor, one way, and the drinker sees
     it; the follower joins with GO BAR
  E  the torch burns out by itself

Usage:
    .venv/bin/python tools/bot_dark_chasm.py [--port 34270] [--keep-dir]

Written 2026-12-31.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import sys
import tempfile
from pathlib import Path

_SERVER_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_SERVER_DIR))
sys.path.insert(0, str(_SERVER_DIR / 'tools'))

import bot_bang_markup as base
from bot_bang_markup import Bot, check, failures, joined, log, transcript
from bot_helpstaff import start_server
from bot_scenery_planks import edit_save, log_in, say_to_game

LEDGE, STREET = 39, 49


def seed(save_dir: Path) -> None:
    from base_classes import Gender, Guild, PlayerClass
    from flags import PlayerFlags
    from inventory import Inventory
    from items import Item, ItemCategory
    from player import Player
    base.seed_accounts(save_dir)
    for name in ('botplain', 'botansi', 'botdrink'):
        player = Player(id=name, name=name, char_class=PlayerClass.FIGHTER, gender=Gender.MALE,
                        map_level=1, map_room=STREET if name == 'botdrink' else LEDGE)
        player.creation_done = True
        player.hit_points = 500
        player.food = player.drink = 5000
        player.guild = Guild.CLAW
        player.set_flag(PlayerFlags.GUILD_FOLLOW_MODE)
        player.set_flag(PlayerFlags.EXPERT_MODE)   # no help pages in the bar and Shoppe
        if name == 'botplain':
            pack = Inventory(capacity=10)
            pack.add(Item(id_number=170, name='rope', category=ItemCategory.ITEM))
            pack.add(Item(id_number=171, name='torch', category=ItemCategory.ITEM))
            player.inventory = pack
        player.unsaved_changes = True
        if not player.save(force=True):
            raise RuntimeError(f'could not save {name}')
        # Player(...) picks up the save seed_accounts() just made, room and all
        edit_save(save_dir, name, map_room=STREET if name == 'botdrink' else LEDGE)
    login = json.loads((save_dir / 'net' / 'login-botplain.json').read_text())
    (save_dir / 'net' / 'login-botdrink.json').write_text(json.dumps(login))


async def explore(port: int) -> None:
    lead, other, drinker = Bot('botplain', 'P'), Bot('botansi', 'P'), Bot('botdrink', 'P')
    await log_in(port, lead, other, drinker)
    await drinker.send('n')
    seen = joined(await drinker.settle(0.6))
    check('  the drinker is in the bar', 'smoky bar' in seen, seen)

    log('\n== B: down the chasm')
    await say_to_game(lead, 'follow me')
    seen = await say_to_game(lead, 'down')
    check('B too sheer without a rope', 'You would need a rope.' in seen, seen)
    seen = await say_to_game(lead, 'tie rope')
    check('B the rope is tied', 'drop the end into the chasm' in seen, seen)
    seen = await say_to_game(lead, 'down')
    check('B it is pitch black', "It's pitch black. Something crunches under your foot." in seen
          and 'skeleton' not in seen, seen)
    heard = joined(await other.settle(0.4))
    check('B the follower comes too, and is in the dark', 'You follow botplain down.' in heard
          and 'pitch black' in heard, heard)
    seen = await say_to_game(lead, 'get key')
    check("B can't find anything", 'too dark to find' in seen, seen)

    log('\n== C: a light')
    seen = await say_to_game(lead, 'light torch')
    check('C the skeleton appears', 'one bony hand closed around a key' in seen, seen)
    seen = await say_to_game(other, 'look')
    check("C the follower sees by the leader's torch", 'one bony hand closed' in seen
          and 'botplain is here' in seen, seen)
    seen = await say_to_game(lead, 'get key')
    check('C the key', 'drops into your palm' in seen, seen)
    seen = await say_to_game(other, 'look')
    check('C the hand is empty', 'held out' in seen, seen)
    seen = await say_to_game(lead, 'inv')
    check('C INV shows the torch and the key', 'moves left' in seen and 'lit,' in seen
          and 'iron key' in seen, seen)

    log('\n== D: up through the floor')
    await drinker.settle(0.3)
    await lead.send('west')
    seen = joined(await lead.settle(0.8))
    check('D the leader is in the bar', 'heads pop up through the floor of the bar' in seen, seen)
    heard = joined(await drinker.settle(0.4))
    check('D the drinker sees it', 'A trap door creaks open' in heard, heard)
    heard = joined(await other.settle(0.4))
    check('D the follower comes up too', 'your head pops up through the floor' in heard, heard)
    await other.send('go bar')
    heard = joined(await other.settle(0.8))
    check('D GO BAR goes in', 'smoky bar' in heard, heard)
    await lead.send('q')
    seen = joined(await lead.settle(0.8))
    seen += await say_to_game(lead, 'east')
    check('D no way back down', "Can't go east." in seen, seen)

    log('\n== E: the torch burns out')
    for step in range(40):
        seen = await say_to_game(lead, 'south' if step % 2 == 0 else 'north')
        if 'burns out' in seen:
            break
        if not lead.at_main():         # north is the bar again
            await lead.send('q')
            seen = joined(await lead.settle(0.4))
    warned = any('Your torch sputters.' in line for line in lead.lines)
    check('E it warns, then burns out', warned and 'Your torch burns out.' in seen, seen)
    await lead.quit()


async def shop(port: int) -> None:
    buyer = Bot('botplain', 'P')
    await log_in(port, buyer)
    log('\n== A: the General Store')
    seen = ''
    for command, ready in (('down', 'Shoppe'), ('g', 'Item'), ('11', 'Item')):
        await buyer.send(command)
        seen = joined(await buyer.settle(0.5))
        while ready not in buyer.last_prompt:      # the rest of a long page
            log(f'  [botplain] prompt: {buyer.last_prompt!r}')
            await buyer.send('')
            seen += joined(await buyer.settle(0.5))
    check('A a torch for 20 silver', 'You buy the torch for 20s.' in seen, seen)
    await buyer.send('')


def main() -> int:
    parser = argparse.ArgumentParser(description='Live check: the dark chasm')
    parser.add_argument('--port', type=int, default=34270)
    parser.add_argument('--keep-dir', action='store_true')
    args = parser.parse_args()
    save_dir = Path(tempfile.mkdtemp(prefix='tada-chasm-'))
    seed(save_dir)

    def run(scenario) -> None:
        server = start_server(save_dir, args.port)
        try:
            asyncio.run(scenario(args.port))
        finally:
            server.terminate()
            server.wait(timeout=10)

    try:
        run(explore)
        edit_save(save_dir, 'botplain', map_room=1, silver={'IN_HAND': 500})
        run(shop)
    finally:
        (save_dir / 'bot_dark_chasm.log').write_text('\n'.join(transcript) + '\n')
        if args.keep_dir:
            print(f'\nsave dir and log kept: {save_dir}')
        else:
            shutil.rmtree(save_dir, ignore_errors=True)

    print('\nall passed' if not failures else f'\n{len(failures)} failed: {failures}')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
