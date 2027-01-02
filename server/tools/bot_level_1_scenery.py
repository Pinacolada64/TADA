#!/usr/bin/env python3
"""bot_level_1_scenery.py -- live check of level 1's scenery
(scenery/level_1.json), over real sockets. Same pattern as
tools/bot_dark_chasm.py.

  botplain  does everything
  botansi   stands in the same room, and sees it happen

Checks:
  A  LOOK SAND is the sand and not the sand crab; hopping across it
  B  the torch by the hearth, once
  C  the blue gem, which is cursed
  D  a stalactite comes down, and the room shows it
  E  the strange door leads to the bar

Usage:
    .venv/bin/python tools/bot_level_1_scenery.py [--port 34280] [--keep-dir]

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


async def until(bot: Bot, words: str, there: str, back: str) -> str:
    """Walk there and back until *words* turn up."""
    for _ in range(60):
        seen = await say_to_game(bot, there)
        if words in seen:
            return seen
        await say_to_game(bot, back)
    return ''


async def sand(port: int) -> None:
    bot = Bot('botplain', 'P')
    await log_in(port, bot)
    log('\n== A: sand')
    seen = await say_to_game(bot, 'look sand')
    check('A LOOK SAND', 'too hot to stand on' in seen, seen)
    seen = await say_to_game(bot, 'x sand')
    check('A EXAMINE SAND', 'too hot to stand on' in seen, seen)
    seen = await say_to_game(bot, 'look sand crab')
    check('A the crab is still there', 'too hot to stand on' not in seen and "don't see" not in seen, seen)
    check('A hopping', bool(await until(bot, 'saying "ow"', 'east', 'west')))
    await bot.quit()


async def hearth(port: int) -> None:
    bot, other = Bot('botplain', 'P'), Bot('botansi', 'P')
    await log_in(port, bot)
    await log_in(port, other)
    log('\n== B: the torch')
    seen = await say_to_game(bot, 'look')
    check('B the room shows it', 'A torch lies beside the hearth.' in seen, seen)
    await other.settle(0.3)
    seen = await say_to_game(bot, 'get torch')
    check('B GET TORCH', 'tar on your fingers' in seen, seen)
    heard = joined(await other.settle(0.4))
    check('B the other player sees it', 'botplain picks up the torch' in heard, heard)
    seen = await say_to_game(other, 'get torch')
    check("B there's only one", 'tar on your fingers' not in seen, seen)
    await other.quit()
    await bot.quit()


async def gem(port: int) -> None:
    bot = Bot('botplain', 'P')
    await log_in(port, bot)
    log('\n== C: the gem')
    seen = await say_to_game(bot, 'get gem')
    check('C it is cursed', 'pops out into your hand' in seen and 'is Cursed!' in seen, seen)
    seen = await say_to_game(bot, 'look')
    check('C and gone', 'blue gem' not in seen, seen)
    await bot.quit()


async def stalactite(port: int) -> None:
    bot = Bot('botplain', 'P')
    await log_in(port, bot)
    log('\n== D: a stalactite')
    seen = await until(bot, 'smashes on the spot', 'west', 'east')
    check('D one falls', bool(seen), seen)
    seen = await say_to_game(bot, 'east')
    check('D the pieces', 'lies in pieces' in seen, seen)
    await say_to_game(bot, 'west')
    log('\n== E: the door')
    await bot.send('north')
    seen = joined(await bot.settle(0.8))
    check('E it creaks', 'The door creaks open' in seen, seen)


async def run_all(top: Path, port: int) -> None:
    """Each scenario has a server of its own, so they can run side by side.
    (A server uses two ports: the second is for PETSCII clients.)"""
    servers, running = [], []
    try:
        for offset, (scenario, room) in enumerate(
                ((sand, 6), (hearth, 103), (gem, 47), (stalactite, 50))):
            save_dir = top / scenario.__name__
            base.seed_accounts(save_dir)
            for name in ('botplain', 'botansi'):
                edit_save(save_dir, name, map_room=room, food=5000, drink=5000)
            servers.append(start_server(save_dir, port + 2 * offset))
            running.append(scenario(port + 2 * offset))
        await asyncio.gather(*running)
    finally:
        for server in servers:
            server.terminate()
        for server in servers:
            server.wait(timeout=10)


def main() -> int:
    parser = argparse.ArgumentParser(description="Live check: level 1's scenery")
    parser.add_argument('--port', type=int, default=34280)
    parser.add_argument('--keep-dir', action='store_true')
    args = parser.parse_args()
    top = Path(tempfile.mkdtemp(prefix='tada-level-1-'))
    asyncio.run(run_all(top, args.port))
    (top / 'bot_level_1_scenery.log').write_text('\n'.join(transcript) + '\n')
    if args.keep_dir:
        print(f'\nsave dirs and log kept: {top}')
    else:
        shutil.rmtree(top, ignore_errors=True)
    print('\nall passed' if not failures else f'\n{len(failures)} failed: {failures}')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
