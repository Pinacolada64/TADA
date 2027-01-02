#!/usr/bin/env python3
"""bot_mine_lift.py -- live check of the lift in level 1's mine
(commands/pull.py, scenery/level_1.json), over real sockets. Same pattern
as tools/bot_level_1_scenery.py.

  botplain  pulls the lever in the Control Room (58)
  botansi   waits in the Smoky Room (70), and rides down to the Pit (84)

Usage:
    .venv/bin/python tools/bot_mine_lift.py [--port 34290] [--keep-dir]

Written 2027-01-01.
"""
from __future__ import annotations

import argparse
import asyncio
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

CONTROL, SMOKY = 58, 70


async def ride(port: int) -> None:
    puller, rider = Bot('botplain', 'P'), Bot('botansi', 'P')
    await log_in(port, puller, rider)

    log('\n== A: no power')
    seen = await say_to_game(rider, 'down')
    check('A no way down', 'too far to jump' in seen, seen)
    seen = await say_to_game(rider, 'look chains')
    check('A LOOK CHAINS', 'hang slack' in seen, seen)
    seen = await say_to_game(puller, 'look lever')
    check('A LOOK LEVER', 'NOT THIS ONE' in seen, seen)

    log('\n== B: the lever')
    await rider.settle(0.3)
    seen = await say_to_game(puller, 'pull the big lever')
    check('B PULL LEVER', 'The dials jump' in seen, seen)
    heard = joined(await rider.settle(0.4))
    check('B heard in the Smoky Room', 'shudders into motion' in heard, heard)

    log('\n== C: the ride')
    seen = await say_to_game(rider, 'look')
    check('C the cage', 'rattles up and down through it' in seen, seen)
    seen = await say_to_game(rider, 'down')
    check('C down', 'drops into the smoke' in seen and 'bones of mine workers' in seen, seen)
    seen = await say_to_game(rider, 'up')
    check('C up', 'hauls you up' in seen and 'large hole' in seen, seen)

    log('\n== D: off again')
    await say_to_game(rider, 'down')
    await say_to_game(puller, 'pull lever')
    heard = joined(await rider.settle(0.4))
    check('D heard in the Pit', 'groans, and stops' in heard, heard)
    seen = await say_to_game(rider, 'up')
    check('D no way up', "The cage doesn't move" in seen, seen)
    seen = await say_to_game(rider, 'north')
    check('D but nobody is trapped', 'small opening' in seen, seen)


def main() -> int:
    parser = argparse.ArgumentParser(description='Live check: the mine lift')
    parser.add_argument('--port', type=int, default=34290)
    parser.add_argument('--keep-dir', action='store_true')
    args = parser.parse_args()
    save_dir = Path(tempfile.mkdtemp(prefix='tada-lift-'))
    base.seed_accounts(save_dir)
    for name, room in (('botplain', CONTROL), ('botansi', SMOKY)):
        edit_save(save_dir, name, map_room=room, food=5000, drink=5000,
                  dead_monsters=[8, 31])   # the skeleton and the spider who live there
    server = start_server(save_dir, args.port)
    try:
        asyncio.run(ride(args.port))
    finally:
        server.terminate()
        server.wait(timeout=10)
        (save_dir / 'bot_mine_lift.log').write_text('\n'.join(transcript) + '\n')
        if args.keep_dir:
            print(f'\nsave dir and log kept: {save_dir}')
        else:
            shutil.rmtree(save_dir, ignore_errors=True)
    print('\nall passed' if not failures else f'\n{len(failures)} failed: {failures}')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
