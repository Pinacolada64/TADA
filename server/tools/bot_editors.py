#!/usr/bin/env python3
"""bot_editors.py -- live check of editscenery and editdialogue, over real
sockets, with its own throwaway server (see bot_scenery_planks.py).

  botplain  an Admin in level 8 room 5, who edits while the game runs
  botansi   an ordinary player in the same room, who sees the result

The editors write to the real scenery and dialogue files, so this puts
them back afterwards. Don't run it while you have an editor open.

Usage:
    .venv/bin/python tools/bot_editors.py [--port 34240]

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
from bot_bang_markup import Bot, check, failures, joined, log
from bot_helpstaff import start_server
from bot_scenery_planks import edit_save, log_in, say_to_game

SCENERY = _SERVER_DIR / 'scenery' / 'level_8.json'
DIALOGUE = _SERVER_DIR / 'inn_chatter.json'


async def type_in(bot: Bot, *answers: str) -> str:
    """Type each answer at whatever prompt is showing. Returns all it saw."""
    seen = []
    for answer in answers:
        await bot.send(answer)
        seen += await bot.settle(0.3)
    return joined(seen)


async def read_on(bot: Bot, *answers: str) -> str:
    """type_in(), then Enter through every page until a menu or a question."""
    seen = await type_in(bot, *answers)
    while any(words in bot.last_prompt.lower() for words in ('-- more', '-- end', 'to go back')):
        seen += ' ' + await type_in(bot, '')
    return seen


async def scenario(port: int) -> None:
    admin, player = Bot('botplain', 'P'), Bot('botansi', 'A')
    await log_in(port, admin, player)

    log('\n== an ordinary player is turned away')
    for command in ('editscenery', 'editdialogue'):
        seen = await say_to_game(player, command)
        check(f'{command} is for Admins', "don't have permission" in seen, seen)

    log('\n== the guide, an object in plain words, and the list of state names')
    seen = await read_on(admin, 'editscenery', '?')
    check('the guide shows its example', 'Try it: a branch that breaks' in seen, seen)
    seen = await read_on(admin, 'r', '1', 'e')
    check('planks are explained', 'it turns "cracked" (10 times in 100)' in seen, seen)
    seen = await read_on(admin, 'a')
    check('state names are listed', 'burned out' in seen, seen)
    await type_in(admin, '', '', '', '')
    check('back in the game', admin.at_main())

    log('\n== add a hook to the oak')
    seen = await type_in(admin, 'editscenery', 'r', 'a', 'hook', 'rusty',
                         'A rusty hook juts out of the oak.', 'It is 100% rust.')
    check('the new object has a menu', 'State: rusty (start)' in seen, seen)
    seen = await type_in(admin, '', '', 's')
    check('it is saved', 'Your changes are in the game now.' in seen, seen)
    await type_in(admin, '')
    seen = await say_to_game(player, 'look')
    check('another player sees it straight away', 'A rusty hook juts out' in seen, seen)
    seen = await say_to_game(player, 'look hook')
    check('and can LOOK at it', 'It is 100% rust.' in seen, seen)

    log('\n== a new line for the bard')
    seen = await read_on(admin, 'ed', 'h')
    check('h opens the guide', 'Try it: a new line for the bard' in seen, seen)
    await type_in(admin, '')
    seen = await type_in(admin, 'ed', '1', 'a', 'The bard bows.', '', 's')
    check('it is saved', 'Saved inn_chatter.json' in seen, seen)
    check('the file has it', 'The bard bows.' in DIALOGUE.read_text(encoding='utf-8'))
    await type_in(admin, '')
    check('back in the game', admin.at_main())


def main() -> int:
    parser = argparse.ArgumentParser(description='Live check: the in-game editors')
    parser.add_argument('--port', type=int, default=34240)
    args = parser.parse_args()

    save_dir = Path(tempfile.mkdtemp(prefix='tada-editors-'))
    originals = {path: path.read_bytes() for path in (SCENERY, DIALOGUE)}
    base.seed_accounts(save_dir)
    from flags import PlayerFlags
    from player import Player
    admin = Player(id='botplain', name='botplain')
    admin._load()
    admin.set_flag(PlayerFlags.ADMIN)
    admin.save(force=True)
    for name in ('botplain', 'botansi'):
        edit_save(save_dir, name, map_level=8, map_room=5)
    server = start_server(save_dir, args.port)
    try:
        asyncio.run(scenario(args.port))
    finally:
        server.terminate()
        server.wait(timeout=10)
        for path, content in originals.items():
            path.write_bytes(content)
        shutil.rmtree(save_dir, ignore_errors=True)

    print('\nall passed' if not failures else f'\n{len(failures)} failed: {failures}')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
