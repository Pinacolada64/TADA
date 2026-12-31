#!/usr/bin/env python3
"""bot_scenery_planks.py -- live check of the level 8 planks (scenery/),
over real sockets.

Self-contained, same pattern as tools/bot_bang_markup.py: seeds two
throwaway characters into a fresh temporary save directory, starts its own
tools/run_throwaway_server.py on it, runs the scenario, shuts it down.

  botplain  climbs up and down between room 5 and room 252
  botansi   stands in room 5 and watches

Checks:
  A  the planks crack, then snap, by climbing until the dice say so; the
     description, LOOK, hit points and what botansi sees all follow
  B  after a restart the planks are still broken, and the way up is shut
  C  from the top, going down still works, and hurts
  E  a Pixie (botplain, with the race changed) flies past the broken
     planks both ways, unhurt; botansi, who isn't one, can't
  D  a day later (the saved time is moved back) they are mended
  F  a Pixie flies while an ally climbs behind: a cracked plank snaps
     under the ally, and after that neither gets up

Usage:
    .venv/bin/python tools/bot_scenery_planks.py [--port 34228] [--keep-dir]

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
from bot_helpstaff import start_server   # same throwaway-server launcher

GROUND, TREE = 5, 252


def edit_save(save_dir: Path, name: str, **changes) -> None:
    path = save_dir / f'player-{name}.json'
    path.write_text(json.dumps({**json.loads(path.read_text()), **changes}))


async def say_to_game(bot: Bot, command: str) -> str:
    await bot.send(command)
    lines = await bot.settle(0.4)
    for _ in range(5):
        if bot.at_main():
            break
        await bot.send('')
        lines += await bot.settle(0.4)
    return joined(lines)


async def climb_until(bot: Bot, words: str) -> str:
    """Go up and down until *words* turn up in what the climber reads."""
    for _ in range(80):
        seen = await say_to_game(bot, 'up')
        if words in seen:
            return seen
        await say_to_game(bot, 'down')
    return ''


async def log_in(port: int, *bots: Bot) -> None:
    for bot in bots:
        await bot.connect(port)
        await bot.settle(0.4)


async def break_them(port: int) -> None:
    climber, watcher = Bot('botplain', 'P'), Bot('botansi', 'A')
    await log_in(port, climber, watcher)

    log('\n== A: climb until a plank cracks, then until it snaps')
    room = await say_to_game(climber, 'look')
    check('A sound planks are described', 'A series of rickety wooden planks' in room, room)
    seen = await climb_until(climber, 'A plank cracks under your foot')
    check('A a plank cracks, and still holds', 'PHANATON SETTLEMENT' in seen, seen)
    await say_to_game(climber, 'down')
    room = await say_to_game(climber, 'look')
    check('A the description now shows the loose plank', 'hangs by a single nail' in room, room)
    closer = await say_to_game(climber, 'look planks')
    check('A LOOK PLANKS follows', 'split down the middle' in closer, closer)
    await watcher.settle(0.4)
    seen = await climb_until(climber, 'you tumble to the ground')
    check('A the plank snaps, hurts, and the climber stays down',
          'You lose' in seen and 'PHANATON' not in seen, seen)
    heard = joined(await watcher.settle(0.4))
    check('A the watcher sees the fall', 'botplain tumbles to the ground' in heard, heard)
    for bot in (climber, watcher):
        await bot.quit()


async def still_broken(port: int) -> None:
    climber, watcher = Bot('botplain', 'P'), Bot('botansi', 'A')
    await log_in(port, climber, watcher)
    log('\n== B: broken after a restart')
    room = await say_to_game(climber, 'look')
    check('B still broken', 'Splintered stubs of wood' in room, room)
    seen = await say_to_game(climber, 'up')
    check('B no way up', 'well out of your reach' in seen, seen)
    log('\n== C: down from the top')
    seen = await say_to_game(watcher, 'down')
    check('C going down works, and hurts',
          'drop the last stretch' in seen and 'You lose' in seen and 'FOREST' in seen, seen)
    for bot in (climber, watcher):
        await bot.quit()


async def fly_past(port: int) -> None:
    pixie, watcher = Bot('botplain', 'P'), Bot('botansi', 'A')
    await log_in(port, pixie, watcher)
    log('\n== E: a Pixie flies past the broken planks')
    seen = await say_to_game(pixie, 'fly up')
    check('E FLY UP reaches the settlement',
          'You fly up.' in seen and 'PHANATON' in seen, seen)
    seen = await say_to_game(pixie, 'fly down')
    check('E FLY DOWN is a soft landing',
          'You fly down.' in seen and 'You lose' not in seen and 'Splintered stubs' in seen, seen)
    heard = joined(await watcher.settle(0.4))
    check('E the watcher sees it', 'botplain flies up.' in heard, heard)
    seen = await say_to_game(watcher, 'fly up')
    check("E nobody else can", 'You flap your arms' in seen, seen)
    for bot in (pixie, watcher):
        await bot.quit()


async def mended(port: int) -> None:
    climber = Bot('botplain', 'P')
    await log_in(port, climber)
    log('\n== D: a day later')
    room = await say_to_game(climber, 'look')
    check('D the planks are mended', 'A series of rickety wooden planks' in room, room)
    await climber.quit()


async def lead_the_way(port: int) -> None:
    pixie, watcher = Bot('botplain', 'P'), Bot('botansi', 'A')
    await log_in(port, pixie, watcher)
    log('\n== F: a Pixie flies while an ally climbs')
    # with a cracked plank, about 1 climb in 3 falls
    climbed, seen = '', ''
    for _ in range(60):
        seen = await say_to_game(pixie, 'fly up')
        if 'tumbles to the ground' in seen:
            break
        climbed = seen
        await say_to_game(pixie, 'fly down')
    if climbed:   # skipped when the very first climb falls
        check('F the ally climbs behind', 'You fly up, while BILBO climbs behind you.' in climbed,
              climbed)
    check('F the plank snaps under the ally',
          'BILBO tumbles to the ground' in seen and 'BILBO loses' in seen
          and "You won't leave BILBO behind" in seen and 'PHANATON' not in seen, seen)
    heard = joined(await watcher.settle(0.4))
    check('F the watcher sees it', 'BILBO tumbles to the ground' in heard, heard)
    seen = await say_to_game(pixie, 'fly up')
    check('F broken planks stop them both', "BILBO jumps for the first plank" in seen
          and 'PHANATON' not in seen, seen)
    for bot in (pixie, watcher):
        await bot.quit()


def party_of_bilbo() -> list:
    from bar.ally_data import Ally, AllyStatus
    from party import Party
    bilbo = Ally('BILBO', 'm', 9, 4)
    bilbo.status, bilbo.owner, bilbo.hit_points = AllyStatus.SERVANT, 'botplain', 40
    return Party([bilbo]).to_json()


def main() -> int:
    parser = argparse.ArgumentParser(description='Live check: the level 8 planks')
    parser.add_argument('--port', type=int, default=34228)
    parser.add_argument('--keep-dir', action='store_true')
    args = parser.parse_args()

    save_dir = Path(tempfile.mkdtemp(prefix='tada-planks-'))
    state_file = save_dir / 'scenery_state.json'
    base.seed_accounts(save_dir)
    for name in ('botplain', 'botansi'):
        # Climbing until the dice come up is hungry work: without this, the
        # climber can starve to death before the plank snaps.
        edit_save(save_dir, name, map_level=8, map_room=GROUND, food=5000, drink=5000)

    def run(scenario) -> None:
        server = start_server(save_dir, args.port)
        try:
            asyncio.run(scenario(args.port))
        finally:
            server.terminate()
            server.wait(timeout=10)

    try:
        run(break_them)
        edit_save(save_dir, 'botansi', map_level=8, map_room=TREE)
        run(still_broken)
        edit_save(save_dir, 'botplain', char_race='Pixie')
        run(fly_past)
        saved = json.loads(state_file.read_text())
        saved['8/5/planks']['since'] -= 24 * 3600
        state_file.write_text(json.dumps(saved))
        run(mended)
        for name in ('botplain', 'botansi'):
            edit_save(save_dir, name, map_level=8, map_room=GROUND)
        edit_save(save_dir, 'botplain', party=party_of_bilbo())
        state_file.write_text(json.dumps({'8/5/planks': {'state': 'cracked', 'since': time.time()}}))
        run(lead_the_way)
    finally:
        (save_dir / 'bot_scenery_planks.log').write_text('\n'.join(transcript) + '\n')
        if args.keep_dir:
            print(f'\nsave dir and log kept: {save_dir}')
        else:
            shutil.rmtree(save_dir, ignore_errors=True)

    print('\nall passed' if not failures else f'\n{len(failures)} failed: {failures}')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
