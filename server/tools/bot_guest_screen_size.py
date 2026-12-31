#!/usr/bin/env python3
"""bot_guest_screen_size.py -- live check that a guest whose client doesn't
report a screen size is asked for it (screen_size.py), over real sockets.

Starts its own tools/run_throwaway_server.py on a temporary save directory.
Each guest pretends to have a screen of a given size: it lays out what the
server sends as that screen would, then answers by following the on-screen
instructions, never by looking at the size it was given.

Checks:
  A  the answers work out to the real size, and the server confirms it
  B  the long text after that fits the width
  C  a guest whose client reports its size isn't asked
  D  Return skips it, leaving 40 x 25 even after a wider guest

Usage:
    .venv/bin/python tools/bot_guest_screen_size.py [--port 34196]

Written 2026-12-31.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import tempfile
from pathlib import Path

_SERVER_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_SERVER_DIR))
sys.path.insert(0, str(_SERVER_DIR / 'tools'))

from bot_helpstaff import start_server   # same throwaway-server launcher

failures: list[str] = []


def check(label: str, ok: bool, detail: str = '') -> None:
    print(f'{"PASS" if ok else "FAIL"}  {label}' + (f'\n      {detail}' if detail else ''))
    if not ok:
        failures.append(label)


def plain(line: str) -> str:
    return re.sub(r'\x1b\[[0-9;]*m', '', line)


class Guest:
    def __init__(self, columns: int, rows: int, *, reports=False, skips=False):
        self.columns, self.rows = columns, rows
        self.reports, self.skips = reports, skips
        self.screen: list[str] = []     # every row shown, as this screen wraps it
        self.lines: list[str] = []      # every line received, unwrapped
        self.asked: list[str] = []

    def show(self, line: str) -> None:
        line = plain(line)
        self.lines.append(line)
        self.screen += [line[i:i + self.columns]
                        for i in range(0, max(len(line), 1), self.columns)]

    async def recv(self) -> str | None:
        """Read one message; returns its prompt, or None at a disconnect."""
        raw = await asyncio.wait_for(self.reader.readline(), timeout=10)
        if not raw:
            return None
        msg = json.loads(raw)
        lines = msg.get('lines') or []
        for line in [lines] if isinstance(lines, str) else lines:
            self.show(line)
        # Ordinary output carries a prompt too; only one sent with no lines is
        # waiting for an answer. Replying to both puts the answers out of step.
        if lines:
            return ''
        # Without the clock a guest's prompts start with: '[15:38] main> '.
        return re.sub(r'^\[[^]]*:\d\d[^]]*\] ', '', msg.get('prompt') or '').strip()

    async def send(self, text: str) -> None:
        self.writer.write(json.dumps({'lines': [text], 'mode': 'game'}).encode() + b'\n')
        await self.writer.drain()

    def read_columns(self) -> str:
        """'Take the last number that fits, and add 1 for each character
        after it.'"""
        row = next(r for r in reversed(self.screen) if r.startswith('....5'))
        last = max(n for n in range(5, 200, 5) if f'.{n}' in row)
        return str(last + len(row) - row.rindex(str(last)) - len(str(last)))

    def read_rows(self) -> str:
        """'Which number is at the top?' -- the prompt takes the last row."""
        return self.screen[-(self.rows - 1):][0]

    async def play(self, port: int) -> None:
        self.reader, self.writer = await asyncio.open_connection('127.0.0.1', port)
        init = json.loads(await self.reader.readline())
        hello = {'server_id': init['server_id'], 'server_key': init['server_key']}
        if self.reports:
            hello.update(columns=self.columns, rows=self.rows)
        self.writer.write(json.dumps(hello).encode() + b'\n')
        for _ in range(80):
            prompt = await self.recv()
            if prompt is None:
                raise RuntimeError('disconnected before reaching the game')
            if prompt.startswith('main'):
                break
            if prompt.startswith('Terminal type'):
                await self.send('A')
            elif prompt.startswith('login'):
                await self.send('connect guest')
            elif prompt.startswith('Columns'):
                self.asked.append(prompt)
                await self.send('' if self.skips else self.read_columns())
            elif prompt.startswith('Rows'):
                self.asked.append(prompt)
                await self.send('' if self.skips else self.read_rows())
            elif prompt.startswith('--'):
                await self.send('')
        else:
            raise RuntimeError('never reached the main prompt')
        self.writer.close()

    def confirmed(self) -> str:
        return next((line for line in self.lines if line.startswith('Screen size:')), '')


async def scenario(port: int) -> None:
    for columns, rows in ((40, 25), (79, 24), (80, 24), (97, 33), (132, 50)):
        guest = Guest(columns, rows)
        await guest.play(port)
        said = guest.confirmed()
        check(f'A  {columns} x {rows} is measured correctly',
              said.startswith(f'Screen size: {columns} columns by {rows} rows'), said)
        check('   each question asked once', len(guest.asked) == 2, str(guest.asked))
        after = guest.lines[max(i for i, line in enumerate(guest.lines)
                                if line.startswith('Screen size:')) + 1:]
        widest = max(map(len, after))
        check(f'B  text after it fits {columns} columns', widest <= columns,
              f'widest line: {widest}')

    guest = Guest(100, 30, reports=True)
    await guest.play(port)
    check('C  not asked when the client reports its size', not guest.asked)

    guest = Guest(80, 24, skips=True)
    await guest.play(port)
    said = guest.confirmed()
    check('D  Return keeps 40 x 25', said.startswith('Screen size: 40 columns by 25'), said)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--port', type=int, default=34196)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='tada-screen-size-') as folder:
        server = start_server(Path(folder), args.port)
        try:
            asyncio.run(scenario(args.port))
        finally:
            server.terminate()
            server.wait(timeout=15)
    print(f'\n{len(failures)} failed' if failures else '\nAll passed')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
