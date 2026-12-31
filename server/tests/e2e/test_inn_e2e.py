"""tests/e2e/test_inn_e2e.py — live end-to-end check of the inn
(shoppe/inn.py): with a real Server and socket, a player walks down to
the Shoppe, rents a bed, is disconnected with the rest saved to disk, and
is turned away when they log back in and try again the same day.
"""
import asyncio
import json

import pytest

from conftest import perform_login, seed_test_account

# Starts a real Server + real sockets -- slow, excluded from local
# default runs (pyproject.toml addopts -m "not e2e"); CI overrides with
# -m "".
pytestmark = pytest.mark.e2e

_USERNAME = 'e2einn'
_PASSWORD = 'e2epass'


def test_rest_saves_disconnects_and_is_once_a_day(tmp_path):
    import net_common
    run_dir = tmp_path / 'run' / 'server'
    net_common.run_server_dir = str(run_dir)
    seed_test_account(_USERNAME, _PASSWORD)     # level 1, room 1: Shoppe is down
    save_file = run_dir / f'player-{_USERNAME}.json'
    data = json.loads(save_file.read_text())
    data['hit_points'] = 20
    data['stats']['Strength'] = 10
    data['silver']['IN_HAND'] = 500
    save_file.write_text(json.dumps(data))

    from simple_server import Server
    server = Server('127.0.0.1', 0, 0)
    result = {}

    async def run_scenario():
        from net_common import Message, Mode
        from simple_client import receive_message, send_message

        server_task = asyncio.create_task(server.start())
        for _ in range(200):
            if getattr(server, 'server', None) and server.server.sockets:
                break
            await asyncio.sleep(0.01)
        port = server.server.sockets[0].getsockname()[1]

        async def visit(*steps):
            """Log in, then for each (command, next prompt) step send the
            command and read until that prompt, or until the server hangs
            up. Returns (all text seen, whether the server hung up)."""
            reader, writer = await asyncio.open_connection('127.0.0.1', port)
            assert await perform_login(reader, writer, _USERNAME, _PASSWORD)
            text, closed = [], False
            for command, next_prompt in steps:
                await send_message(writer, Message(lines=[command], mode=Mode.app))
                while True:
                    msg = await asyncio.wait_for(receive_message(reader), timeout=5)
                    if not msg:
                        closed = True
                        break
                    text.extend(str(x) for x in (msg.get('lines') or []))
                    prompt = str(msg.get('prompt') or '')
                    if '[?=help]' in prompt:    # -- More -- / -- End --
                        await send_message(writer, Message(lines=[''], mode=Mode.app))
                    elif next_prompt and next_prompt in prompt:
                        break
                if closed:
                    break
            writer.close()
            return '\n'.join(text), closed

        result['first'] = await visit(
            ('d', 'Shoppe'), ('inn', 'R/B'), ('r', 'Y/N'), ('y', None))
        result['saved'] = json.loads(save_file.read_text())
        result['second'] = await visit(
            ('d', 'Shoppe'), ('inn', 'R/B'), ('r', 'Shoppe'))

        server_task.cancel()
        try:
            await server_task
        except asyncio.CancelledError:
            pass

    asyncio.run(asyncio.wait_for(run_scenario(), timeout=30))

    text, closed = result['first']
    assert 'Sleep well, mighty Adventurer!' in text, text
    assert 'It is written!' in text
    assert closed, text
    # Nothing else is drawn for a player who has gone to sleep
    assert 'Merchant Shoppe:' not in text.split('It is written!')[1]
    saved = result['saved']
    assert 20 <= saved['hit_points'] <= 26
    assert saved['stats']['Strength'] == 25
    assert 'INN' in saved['once_per_day']

    text, closed = result['second']
    assert 'already slept here today' in text, text
    assert not closed
