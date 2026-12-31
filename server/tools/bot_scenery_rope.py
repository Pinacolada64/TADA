#!/usr/bin/env python3
"""bot_scenery_rope.py -- live check of the rope at the level 8 oak
(scenery/rope.py), over real sockets. The planks are broken throughout.

Self-contained, same pattern as tools/bot_scenery_planks.py, whose helpers
it borrows.

  botplain  an Archer (later a Pixie) with a bow, arrows and a rope
  botansi   stands in room 5, watches, and climbs

Checks:
  A  SHOOT ROPE UP hangs the rope; both can climb it, unhurt
  B  botansi can't take it; botplain can, and then the way up is shut
  C  a Pixie flies up with the rope and ties it for botansi

Usage:
    .venv/bin/python tools/bot_scenery_rope.py [--port 34260] [--keep-dir]

Written 2026-12-31.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

_SERVER_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_SERVER_DIR))
sys.path.insert(0, str(_SERVER_DIR / 'tools'))

import bot_bang_markup as base
from bot_bang_markup import Bot, check, failures, joined, log, transcript
from bot_helpstaff import start_server
from bot_scenery_planks import GROUND, edit_save, log_in, say_to_game


def seed(save_dir: Path) -> None:
    from base_classes import PlayerClass
    from inventory import Inventory
    from items import Item, ItemCategory, Weapon
    base.seed_accounts(save_dir)
    pack = Inventory(capacity=10)
    pack.add(Weapon(id_number=6, name='LONG BOW', category=ItemCategory.WEAPON, kind='standard',
                    weapon_class='projectile', stability=50, to_hit=60, price=100,
                    sound_effect=['TWANG!', 'THUNK!']))
    pack.add(Item(id_number=100, name='arrows', category=ItemCategory.ITEM, price=1,
                  flags={'rounds': 10, 'damage': 1, 'used_with': ' bow'}))
    pack.add(Item(id_number=170, name='rope', category=ItemCategory.ITEM))
    for name in ('botplain', 'botansi'):
        edit_save(save_dir, name, map_level=8, map_room=GROUND, food=5000, drink=5000)
    # a new character's Strength is a roll, and a low one can't ready the bow
    stats = json.loads((save_dir / 'player-botplain.json').read_text())['stats']
    edit_save(save_dir, 'botplain', char_class=str(PlayerClass.ARCHER), inventory=pack.to_json(),
              stats={**stats, 'Strength': 15})
    (save_dir / 'scenery_state.json').write_text(
        json.dumps({'8/5/planks': {'state': 'broken', 'since': time.time()}}))


async def archer(port: int) -> None:
    robin, other = Bot('botplain', 'P'), Bot('botansi', 'A')
    await log_in(port, robin, other)
    log('\n== A: an Archer shoots the rope up')
    await say_to_game(robin, 'ready long bow')
    await say_to_game(robin, 'use arrows')
    seen = await say_to_game(robin, 'shoot rope up')
    check('A the rope goes up', 'the rope uncoils down the trunk' in seen, seen)
    heard = joined(await other.settle(0.4))
    check('A the watcher sees it', 'botplain shoots an arrow into the oak' in heard, heard)
    seen = await say_to_game(other, 'look')
    check('A it hangs beside the broken planks',
          'Splintered stubs' in seen and 'A rope hangs down the trunk.' in seen, seen)
    for bot in (other, robin):
        seen = await say_to_game(bot, 'up')
        check(f'A {bot.name} climbs up', 'You climb the rope.' in seen and 'PHANATON' in seen, seen)
        seen = await say_to_game(bot, 'down')
        check(f'A {bot.name} climbs down, unhurt',
              'You climb down the rope.' in seen and 'You lose' not in seen, seen)

    log('\n== B: taking it back')
    seen = await say_to_game(other, 'get rope')
    check("B it's not botansi's", 'That rope belongs to botplain.' in seen, seen)
    seen = await say_to_game(robin, 'get rope')
    check('B the Archer gets it back', 'coil it up' in seen, seen)
    seen = await say_to_game(other, 'up')
    check('B the way up is shut again', 'well out of your reach' in seen, seen)
    for bot in (robin, other):
        await bot.quit()


async def pixie(port: int) -> None:
    tink, other = Bot('botplain', 'P'), Bot('botansi', 'A')
    await log_in(port, tink, other)
    log('\n== C: a Pixie ties it at the top')
    await say_to_game(tink, 'fly up')
    seen = await say_to_game(tink, 'tie rope')
    check('C the rope is tied', 'You tie the rope to a sturdy branch' in seen, seen)
    seen = await say_to_game(other, 'up')
    check('C botansi climbs it', 'You climb the rope.' in seen and 'PHANATON' in seen
          and 'botplain is here' in seen, seen)
    for bot in (tink, other):
        await bot.quit()


def main() -> int:
    parser = argparse.ArgumentParser(description='Live check: the rope at the oak')
    parser.add_argument('--port', type=int, default=34260)
    parser.add_argument('--keep-dir', action='store_true')
    args = parser.parse_args()
    save_dir = Path(tempfile.mkdtemp(prefix='tada-rope-'))
    seed(save_dir)

    def run(scenario) -> None:
        server = start_server(save_dir, args.port)
        try:
            asyncio.run(scenario(args.port))
        finally:
            server.terminate()
            server.wait(timeout=10)

    try:
        run(archer)
        edit_save(save_dir, 'botplain', char_race='Pixie')
        run(pixie)
    finally:
        (save_dir / 'bot_scenery_rope.log').write_text('\n'.join(transcript) + '\n')
        if args.keep_dir:
            print(f'\nsave dir and log kept: {save_dir}')
        else:
            shutil.rmtree(save_dir, ignore_errors=True)

    print('\nall passed' if not failures else f'\n{len(failures)} failed: {failures}')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
