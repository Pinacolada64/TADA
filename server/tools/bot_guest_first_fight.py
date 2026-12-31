#!/usr/bin/env python3
"""bot_guest_first_fight.py -- live check of a guest's first five minutes,
over real sockets.

Self-contained, same pattern as tools/bot_bang_markup.py: starts its own
tools/run_throwaway_server.py on a fresh temporary save directory, plays,
shuts it down. Guests connect one after another; each reads the Guide, walks
south into the TROLL and attacks it until one of them is dead. The last one
never hits back, so that there's a death to look at.

Checks:
  A  the guest is told the story and the first steps, has the sword in hand,
     and can read the Adventurer's Guide
  B  no guest dies in the first turn of the fight
  C  a guest who dies is told what killed them, and nothing more is shown
     until they press a key; then they wake up at the entrance
  D  REST gives back Strength and hit points

Usage:
    .venv/bin/python tools/bot_guest_first_fight.py [--port 34238]
        [--guests 12] [--keep-dir]

Written 2026-12-31.
"""
from __future__ import annotations

import argparse
import asyncio
import re
import shutil
import sys
import tempfile
from pathlib import Path

_SERVER_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_SERVER_DIR))
sys.path.insert(0, str(_SERVER_DIR / 'tools'))

from bot_bang_markup import Bot, check, failures, joined, log, transcript
from bot_helpstaff import start_server   # same throwaway-server launcher

HITS = re.compile(r'hits you for (\d+) damage')


async def say(bot: Bot, command: str) -> str:
    """Send *command*, page through whatever comes back, stop at a prompt
    that isn't just paging."""
    await bot.send(command)
    lines = await bot.settle(0.3)
    while '-- more' in bot.last_prompt.lower() or '-- end' in bot.last_prompt.lower():
        await bot.send('')
        lines += await bot.settle(0.3)
    return joined(lines)


async def one_guest(port: int, first: bool, pacifist: bool) -> str:
    """Returns 'won', 'died' or 'neither'."""
    guest = Bot('guest', 'P')
    await guest.connect(port)
    await guest.settle(0.4)
    if first:
        log('\n== A: what a guest is told')
        seen = joined(guest.lines)
        check('A the story', 'Welcome to the Land of SPUR!' in seen)
        check('A the first steps', 'Your first steps' in seen and 'FLEE' in seen)
        check('A the sword is readied', 'LONG SWORD' in (await say(guest, 'stat')).upper())
        await say(guest, 'get guide')
        read = await say(guest, 'read guide')
        check("A the Guide can be read", 'Not smart' not in read and len(read) > 80, read[:200])

    seen = await say(guest, 'south')
    log(f'      first turn: {HITS.findall(seen)} damage')
    fight = seen
    check('B alive after the first turn', 'HAVE DIED' not in seen.replace('   ', ' ')
          and 'slain by' not in seen, '' if 'slain by' not in seen else seen)
    for _ in range(100):
        if guest.at_main() or 'Press ' in guest.last_prompt:
            break
        seen = await say(guest, 'x' if pacifist else 'a')
        fight += seen
        if 'have slain' in seen:
            break

    outcome = 'neither'
    if 'Press ' in guest.last_prompt:
        outcome = 'died'
        check('C told what killed them', 'You were killed by' in seen, seen)
        check('C and nothing else yet', 'wake up' not in seen, seen)
        seen = await say(guest, '')
        check('C then wakes at the entrance', 'You wake up at the entrance' in seen
              and 'MERCHANT LOBBY' in seen, seen)
        seen = await say(guest, 'rest')
        check('D REST helps', '+4 hit points' in seen, seen)
    elif 'have slain' in fight:
        outcome = 'won'
    await guest.quit()
    return outcome


async def scenario(port: int, guests: int) -> None:
    outcomes = []
    for number in range(guests):
        log(f'\n== guest {number + 1} of {guests}')
        outcomes.append(await one_guest(port, first=number == 0, pacifist=number == guests - 1))
    check('C somebody died, so that was tested', 'died' in outcomes)
    log('\nOutcomes: ' + ', '.join(f'{outcomes.count(o)} {o}' for o in ('won', 'died', 'neither')))


def main() -> int:
    parser = argparse.ArgumentParser(description="Live check: a guest's first fight")
    parser.add_argument('--port', type=int, default=34238)
    parser.add_argument('--guests', type=int, default=12)
    parser.add_argument('--keep-dir', action='store_true')
    args = parser.parse_args()

    save_dir = Path(tempfile.mkdtemp(prefix='tada-guest-'))
    server = start_server(save_dir, args.port)
    try:
        asyncio.run(scenario(args.port, args.guests))
    finally:
        server.terminate()
        server.wait(timeout=10)
        (save_dir / 'bot_guest_first_fight.log').write_text('\n'.join(transcript) + '\n')
        if args.keep_dir:
            print(f'\nsave dir and log kept: {save_dir}')
        else:
            shutil.rmtree(save_dir, ignore_errors=True)

    print('\nall passed' if not failures else f'\n{len(failures)} failed: {failures}')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
