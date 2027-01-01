#!/usr/bin/env python3
"""bot_live_guest.py -- stay logged in as a guest, and play by hand from
outside: one process holds the connection, other commands feed it lines.

    .venv/bin/python tools/bot_live_guest.py --dir /tmp/guest [--port 34083]
    echo 'say Hello!' >> /tmp/guest/in
    tail -f /tmp/guest/out

Everything the server sends goes to out, with the time. Add 'quit' to in to
log off; the connection also closes when this process is stopped.

Written 2026-12-31, to talk to somebody in the Inn on the live server.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import time
from pathlib import Path


def plain(text: str) -> str:
    return re.sub(r'\x1b\[[0-9;]*m', '', text)


async def run(port: int, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    inbox, out = folder / 'in', (folder / 'out').open('a', buffering=1)
    inbox.write_text('')

    def log(text: str) -> None:
        out.write(f'{time.strftime("%H:%M:%S")} {text}\n')

    reader, writer = await asyncio.open_connection('127.0.0.1', port)

    def send(text: str) -> None:
        log(f'-> {text}')
        writer.write(json.dumps({'lines': [text], 'mode': 'game'}).encode() + b'\n')

    init = json.loads(await reader.readline())
    writer.write(json.dumps({'server_id': init['server_id'], 'server_key': init['server_key'],
                             'columns': 100, 'rows': 50}).encode() + b'\n')

    async def feed() -> None:
        """Send each complete new line of the in file."""
        done = 0
        while True:
            *lines, _unfinished = inbox.read_text().split('\n')
            for line in lines[done:]:
                send(line)
                await asyncio.sleep(0.3)
            done = len(lines)
            await asyncio.sleep(0.2)

    feeder = None
    while raw := await reader.readline():
        msg = json.loads(raw)
        lines = msg.get('lines') or []
        for line in [lines] if isinstance(lines, str) else lines:
            if plain(line).strip():
                log(plain(line))
        prompt = plain(msg.get('prompt') or '')
        if lines or not prompt:
            continue          # only a prompt sent with no lines wants an answer
        log(f'[prompt] {prompt}')
        if 'Terminal type' in prompt:
            send('A')
        elif 'login' in prompt and feeder is None:
            send('connect guest')
        elif '-- ' in prompt:
            send('')
        elif 'main' in prompt and feeder is None:
            feeder = asyncio.create_task(feed())
    log('*** disconnected')
    if feeder:
        feeder.cancel()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--dir', type=Path, required=True)
    parser.add_argument('--port', type=int, default=34083)
    args = parser.parse_args()
    asyncio.run(run(args.port, args.dir))
