"""tests/e2e/test_guildmaster_e2e.py — live end-to-end check of the
Guildmaster job: with a real Server and socket, a Dungeon Master is
reminded at login, walks into another guild's HQ and stands in.
"""
import asyncio
import json

import pytest

from conftest import perform_login, seed_test_account

# Starts a real Server + real sockets -- slow, excluded from local
# default runs (pyproject.toml addopts -m "not e2e"); CI overrides with
# -m "".
pytestmark = pytest.mark.e2e

_USERNAME = 'e2emaster'
_PASSWORD = 'e2epass'


def test_dungeon_master_stands_in_at_another_guilds_hq(tmp_path):
    import net_common
    run_dir = tmp_path / 'run' / 'server'
    net_common.run_server_dir = str(run_dir)
    # Room 47 is just east of the Claw's HQ door (room 46)
    seed_test_account(_USERNAME, _PASSWORD, map_room=47)
    save_file = run_dir / f'player-{_USERNAME}.json'
    data = json.loads(save_file.read_text())
    data['flags']['Dungeon Master']['status'] = True
    save_file.write_text(json.dumps(data))

    from simple_server import Server
    server = Server('127.0.0.1', 0, 0)
    text = []

    async def run_scenario():
        from net_common import Message, Mode
        from simple_client import receive_message, send_message

        server_task = asyncio.create_task(server.start())
        for _ in range(200):
            if getattr(server, 'server', None) and server.server.sockets:
                break
            await asyncio.sleep(0.01)
        port = server.server.sockets[0].getsockname()[1]
        reader, writer = await asyncio.open_connection('127.0.0.1', port)
        assert await perform_login(reader, writer, _USERNAME, _PASSWORD)

        for command, next_prompt in (('w', 'CLAW'), ('g', 'Guildmaster'),
                                     ('s', 'Guildmaster'), ('q', 'CLAW'),
                                     ('v', 'CLAW')):
            await send_message(writer, Message(lines=[command], mode=Mode.app))
            while True:
                msg = await asyncio.wait_for(receive_message(reader), timeout=5)
                assert msg, '\n'.join(text)
                text.extend(str(x) for x in (msg.get('lines') or []))
                prompt = str(msg.get('prompt') or '')
                if '[?=help]' in prompt:    # -- More -- / -- End --
                    await send_message(writer, Message(lines=[''], mode=Mode.app))
                elif next_prompt in prompt:
                    break
        writer.close()
        server_task.cancel()
        try:
            await server_task
        except asyncio.CancelledError:
            pass

    asyncio.run(asyncio.wait_for(run_scenario(), timeout=30))

    seen = ' '.join(' '.join(text).split())     # undo the line wrapping
    print('\n'.join(text))
    assert 'visiting as staff' in seen
    assert "Guildmaster's chair is empty" in seen
    assert 'is standing in as Guildmaster.' in seen
    assert 'IS NOW standing in as Guildmaster' in seen      # the guild log
    records = json.loads((run_dir / 'guildmasters.json').read_text())
    assert records['CLAW']['kind'] == 'standin'
    assert records['CLAW']['name'].lower() == _USERNAME
    assert records['SWORD']['kind'] == records['FIST']['kind'] == 'empty'
