#!/usr/bin/env python3
"""Log in as botdummy and exercise the consolidated PREFS submenus live
(Colors & Graphics 'C', Terminal Settings 'T', Date & Time 'D')."""
import asyncio
import json
from bot_credentials import load_password

HOST = '127.0.0.1'
PORT = 34083


async def _send(writer, obj):
    writer.write(json.dumps(obj).encode() + b'\n')
    await writer.drain()


async def _recv(reader, timeout=3.0):
    try:
        raw = await asyncio.wait_for(reader.readline(), timeout=timeout)
        if not raw:
            return None
        return json.loads(raw.strip())
    except asyncio.TimeoutError:
        return None


async def _recv_all(reader, timeout=1.5):
    msgs = []
    while True:
        msg = await _recv(reader, timeout=timeout)
        if msg is None:
            break
        msgs.append(msg)
        lines = msg.get('lines') or []
        if not lines and msg.get('prompt'):
            break
    return msgs


def _print(msgs):
    for m in msgs:
        lines = m.get('lines', [])
        if isinstance(lines, str):
            lines = [lines]
        for l in lines:
            print(l)
        if m.get('prompt'):
            print(f'  [{m["prompt"]}]')


async def main():
    reader, writer = await asyncio.open_connection(HOST, PORT)
    init = await _recv(reader, timeout=5.0)
    await _send(writer, {'server_id': init.get('server_id', 'test_server'),
                          'server_key': init.get('server_key', 'test_key')})
    while True:
        msgs = await _recv_all(reader, timeout=3.0)
        if not msgs:
            break
        last = next((m.get('prompt', '') for m in reversed(msgs) if m.get('prompt')), '')
        if last == 'login> ':
            break
        if 'terminal type' in last.lower():
            await _send(writer, {'lines': ['A'], 'mode': 'login'})

    script = [
        (f'connect botdummy {load_password("botdummy")}', 'login'),
        ('prefs', 'game'),          # root menu -- should show just 7 rows now
        ('c', 'game'),               # open Colors & Graphics
        ('hs', 'game'),              #   help for Menu Colors
        ('ha', 'game'),              #   help for Table Colors
        ('hg', 'game'),              #   help for Graphics Test
        ('g', 'game'),               #   run the graphics test (special glyphs box)
        ('', 'game'),                # back out of Colors & Graphics
        ('t', 'game'),               # open Terminal Settings
        ('ht', 'game'),              #   help for Client Type
        ('hk', 'game'),              #   help for Tab Key
        ('hl', 'game'),              #   help for Line Ending
        ('', 'game'),                # back out of Terminal Settings
        ('d', 'game'),               # open Date & Time
        ('hz', 'game'),              #   help for Timezone
        ('hh', 'game'),              #   help for Hourglass Display
        ('', 'game'),                # back out of Date & Time
        ('', 'game'),                # exit prefs
        ('quit', 'game'),
        ('Y', 'game'),
    ]
    for cmd, mode in script:
        print(f"\n=== -> {cmd!r} ===")
        await _send(writer, {'lines': [cmd], 'mode': mode})
        msgs = await _recv_all(reader, timeout=4.0)
        _print(msgs)

    writer.close()
    try:
        await writer.wait_closed()
    except Exception:
        pass


if __name__ == '__main__':
    asyncio.run(main())
