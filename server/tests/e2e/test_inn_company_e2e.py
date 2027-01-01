"""tests/e2e/test_inn_company_e2e.py -- two players over real sockets meet in
the Inn (level 1, down from room 1, then INN): each is told about the other,
SAY is heard, and leaving is noticed. See presence.py's visit_area().
"""
import asyncio
import time

import pytest

from conftest import perform_login, seed_test_account

# Real Server + real sockets: skipped by a plain local pytest run
pytestmark = pytest.mark.e2e

_PASSWORD = 'e2epass'


def test_two_players_talk_in_the_inn(tmp_path):
    import net_common
    net_common.run_server_dir = str(tmp_path / 'run' / 'server')
    for name in ('e2eann', 'e2ebob'):
        seed_test_account(name, _PASSWORD, map_room=1)

    from simple_server import Server
    server = Server('127.0.0.1', 0, 0)

    async def scenario():
        from net_common import Message, Mode
        from simple_client import receive_message, send_message

        async def read_until(player, wanted, max_wait=8.0) -> str:
            """Read until *wanted* shows up in a line or a prompt (prompts
            arrive in "prompt", not "lines"), pressing Return at any
            "-- More --" or "-- End --" page; returns everything read."""
            reader, writer = player
            seen, deadline = '', time.time() + max_wait
            while wanted not in seen:
                left = deadline - time.time()
                assert left > 0, f'never saw {wanted!r} in:\n{seen}'
                try:
                    msg = await asyncio.wait_for(receive_message(reader), timeout=left)
                except asyncio.TimeoutError:
                    continue
                assert msg, f'connection closed waiting for {wanted!r}:\n{seen}'
                seen += '\n'.join([*map(str, msg.get('lines') or []),
                                   str(msg.get('prompt') or '')]) + '\n'
                if '[?=help]' in str(msg.get('prompt') or ''):
                    await send(writer, '')
            return seen

        async def send(writer, text):
            await send_message(writer, Message(lines=[text], mode=Mode.app))

        async def enter_inn(name):
            reader, writer = await asyncio.open_connection('127.0.0.1', port)
            writers.append(writer)
            assert await perform_login(reader, writer, name, _PASSWORD)
            await send(writer, 'd')
            await read_until((reader, writer), 'Shoppe> ')
            await send(writer, 'inn')
            player = reader, writer
            return player, await read_until(player, 'Inn> ')

        writers = []
        server_task = asyncio.create_task(server.start())
        for _ in range(200):
            if getattr(server, 'server', None) and server.server.sockets:
                break
            await asyncio.sleep(0.01)
        port = server.server.sockets[0].getsockname()[1]
        try:
            ann, text = await enter_inn('e2eann')
            assert 'Also here' not in text
            bob, text = await enter_inn('e2ebob')
            assert 'Also here: e2eann' in text
            await read_until(ann, 'e2ebob steps into the Inn.')

            await send(bob[1], 'say Hello there!')
            await read_until(ann, 'e2ebob exclaims, "Hello there!"')
            await send(ann[1], '"Well met')
            await read_until(bob, 'e2eann says, "Well met"')

            await send(bob[1], 'look')      # the inn, not the Merchant Lobby
            text = await read_until(bob, 'Inn> ')
            if 'Innkeeper stands ready' not in text:    # rest of SAY's own output
                text += await read_until(bob, 'Inn> ')
            assert 'Innkeeper stands ready' in text and 'Also here: e2eann' in text
            assert 'LOBBY' not in text.upper()

            await send(bob[1], '')
            await read_until(ann, 'e2ebob steps out of the Inn.')
        finally:
            for writer in writers:      # or the server waits for them forever
                writer.close()
            server_task.cancel()
            try:
                await server_task
            except (asyncio.CancelledError, Exception):
                pass

    asyncio.run(asyncio.wait_for(scenario(), timeout=60))
