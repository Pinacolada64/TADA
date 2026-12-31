#!/usr/bin/env python3
"""tools/bot_tie_up.py — live check: TIE <monster> (combat/tie_up.py).

Starts a throwaway server with its own save folder, buys a rope in the
General Store as a Thief, then ties up the TROLL south of the Merchant
Lobby, as a Thief (TIE TROLL)
and as an Assassin (USE ROPE, with its tip box).

    .venv/bin/python3 tools/bot_tie_up.py [--port 34460] [--keep-dir]
"""
from __future__ import annotations

import argparse
import asyncio
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import bot_bang_markup as base
from bot_bang_markup import Bot, check, failures, joined, log, transcript
from bot_helpstaff import start_server
from bot_scenery_planks import edit_save, log_in

LOBBY = 1


def seed(save_dir: Path) -> None:
    from base_classes import PlayerClass
    from flags import PlayerFlags
    from inventory import Inventory
    from player import Player
    base.seed_accounts(save_dir)
    for name, char_class in (('botplain', PlayerClass.THIEF), ('botansi', PlayerClass.ASSASSIN)):
        player = Player(id=name, name=name)
        player.char_class = char_class
        player.food = player.drink = 5000
        player.stats['Dexterity'] = 25
        player.inventory = Inventory(capacity=10)
        if name == 'botplain':       # the other one gets the tip box
            player.set_flag(PlayerFlags.EXPERT_MODE)
        player.unsaved_changes = True
        if not player.save(force=True):
            raise RuntimeError(f'could not save {name}')
        edit_save(save_dir, name, map_room=LOBBY, silver={'IN_HAND': 500})


async def say(bot: Bot, command: str) -> str:
    await bot.send(command)
    seen = joined(await bot.settle(0.4))
    for _ in range(10):                       # the rest of a long page
        if ' -- ' not in bot.last_prompt and '-- End' not in bot.last_prompt:
            break
        await bot.send('')
        seen += ' ' + joined(await bot.settle(0.4))
    log(f'  [{bot.name}] prompt: {bot.last_prompt!r}')
    return seen


async def buy_rope(bot: Bot) -> None:
    await say(bot, 'down')
    seen = await say(bot, 'g')
    number = re.search(r'(\d+)\. rope', seen).group(1)
    check(f'{bot.name} buys a rope for 100 silver', 'You buy the rope for 100s.' in await say(bot, number))
    for _ in range(12):
        if bot.at_main():
            break
        await say(bot, 'q' if 'Shoppe' in bot.last_prompt else '')


async def tie_the_troll(bot: Bot, extra: str, command: str = 'tie troll') -> None:
    """Tie the troll up, sit out its turns, and win."""
    seen = await say(bot, 's')
    if bot.at_main():          # it didn't notice: start the fight with the rope
        seen = await say(bot, command)
    for _ in range(20):
        if 'You tie up the TROLL!' in seen:
            break
        seen += await say(bot, command)
    check(f'{bot.name} ties up the troll', 'It is helpless, for now.' in seen, seen)
    check(f'{bot.name} gets their extra', extra in seen, seen)
    check(f'{bot.name}: a tip box only for new players',
          ('TIE TROLL.' in seen) == (command == 'use rope'), seen)
    check(f'{bot.name}: the troll struggles', 'struggles, but the rope holds' in seen, seen)
    seen += await say(bot, 'x')
    seen += await say(bot, 'x')
    after = seen.rpartition('You tie up')[2]
    check(f'{bot.name}: no attacks while it is tied',
          'TROLL hits' not in after and 'TROLL misses' not in after, seen)
    check(f'{bot.name}: a warning first', 'working loose' in seen, seen)
    seen = await say(bot, 'x')
    check(f'{bot.name}: it breaks free', 'The TROLL breaks free!' in seen, seen)
    for _ in range(60):
        if bot.at_main():
            break
        await say(bot, 'n' if 'Y/N' in bot.last_prompt else 'a')
    check(f'{bot.name}: the fight ends', bot.at_main(), bot.last_prompt)


async def play(port: int) -> None:
    thief, assassin = Bot('botplain', 'P'), Bot('botansi', 'P')
    await log_in(port, thief, assassin)
    for bot, extra, command in ((thief, 'You go through its pockets', 'tie troll'),
                                (assassin, 'You pick your spot', 'use rope')):
        await buy_rope(bot)
        await tie_the_troll(bot, extra, command)
        await say(bot, 'n')
    for bot in (thief, assassin):
        await bot.quit()


def main() -> int:
    parser = argparse.ArgumentParser(description='Live check: TIE <monster>')
    parser.add_argument('--port', type=int, default=34460)
    parser.add_argument('--keep-dir', action='store_true')
    args = parser.parse_args()
    save_dir = Path(tempfile.mkdtemp(prefix='tada-tie-'))
    seed(save_dir)
    server = start_server(save_dir, args.port)
    try:
        asyncio.run(play(args.port))
    finally:
        server.terminate()
        server.wait(timeout=10)
        (save_dir / 'bot_tie_up.log').write_text('\n'.join(transcript) + '\n')
        if args.keep_dir:
            print(f'\nsave dir and log kept: {save_dir}')
        else:
            shutil.rmtree(save_dir, ignore_errors=True)
    print('\nall passed' if not failures else f'\n{len(failures)} failed: {failures}')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
