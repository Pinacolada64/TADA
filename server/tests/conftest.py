# conftest.py
# Ensure the project server directory is on sys.path for pytest runs.
import sys
from pathlib import Path

# The tests directory is <repo>/server/tests; we want to add <repo>/server to sys.path
_this_tests_dir = Path(__file__).resolve().parent
_server_dir = _this_tests_dir.parent
sys.path.insert(0, str(_server_dir))

# run/ is gitignored, so a fresh checkout (GitHub's, or a new worktree) doesn't
# have it. ServerConfig._save_config() only warns when it can't write, so
# without this the tests/admin/test_config_* "persists across instances" tests
# failed until some other test happened to create the directory.
(_server_dir / 'run' / 'server').mkdir(parents=True, exist_ok=True)

# Optionally configure logging for tests
import logging
logging.basicConfig(level=logging.WARNING)


# ---------------------------------------------------------------------------
# Global mail isolation
# ---------------------------------------------------------------------------
# combat/duel.py's DuelSession._end() now sends the loser a mail notice on
# every decisive duel (mail.add_system_message() -- see combat/duel.py,
# ported from SPUR.DUEL2.S's sendmail). mail.MAIL_DIR defaults to a real
# run/server/mail/ path, and plenty of duel tests across tests/combat/
# run a session to a decisive result without knowing anything about mail
# -- without this, they'd silently write real files into that directory
# every time the suite runs (caught live: a single `pytest
# tests/combat/test_duel.py` run created ardent.json/belwin.json there).
# Session-scoped autouse fixture so no test anywhere needs to opt in; a
# test that wants to inspect its own mail (tests/social/test_mail.py and
# friends) just patches mail.MAIL_DIR again on top of this one -- patches
# nest fine, the more specific one just wins for its own duration.
import pytest


@pytest.fixture(scope='session', autouse=True)
def _isolate_mail_dir():
    import tempfile
    from pathlib import Path
    from unittest.mock import patch

    with tempfile.TemporaryDirectory() as tmp:
        with patch('mail.MAIL_DIR', Path(tmp)):
            yield


# ---------------------------------------------------------------------------
# Global news isolation
# ---------------------------------------------------------------------------
# commands/new_player.py's _announce_new_recruit() posts a real 'once' news
# item on every completed character creation, and several tests/new-player/
# tests (test_new_player_prompts.py, test_new_player_virtual_location.py)
# run main_flow() to completion for a character named 'Thorgar' without
# knowing anything about news.py -- without this, every full pytest run
# appended another "Thorgar ... has joined" item to the real
# run/server/news.json. Caught live 2026-08-20: 18 days of repeated test
# runs had silently accumulated 1622 duplicate entries there, which is what
# actually caused the reported "NEWS repeats/accumulates forever" symptom
# (on top of the separate last-read-cursor bug fixed the same day -- see
# date_cursor.py/command_settings.news). Session-scoped autouse fixture,
# same pattern as _isolate_mail_dir() above; a test that wants to inspect
# its own news (tests/logon_events/test_news_login.py and friends) just
# patches news.NEWS_FILE again on top of this one.
@pytest.fixture(scope='session', autouse=True)
def _isolate_news_file():
    import tempfile
    from pathlib import Path
    from unittest.mock import patch

    with tempfile.TemporaryDirectory() as tmp:
        with patch('news.NEWS_FILE', Path(tmp) / 'news.json'):
            yield


# ---------------------------------------------------------------------------
# Global Dwarf state isolation
# ---------------------------------------------------------------------------
# encounters/dwarf.py's _STATE_FILE is a fixed relative path
# (run/server/dwarf_state.json), not derived from net_common.run_server_dir,
# so without this every test that builds a Server (_place_dwarf()) or moves
# a player (maybe_relocate()) read -- and, once the relocation interval
# elapsed, rewrote -- the live game's own Dwarf location. That made
# tests/horses/test_wild_horse_placement.py fail intermittently whenever the
# live Dwarf happened to be standing in one of the wild horse's candidate
# rooms, and let a local test run relocate the Dwarf on the live server
# sharing this directory. Same session-scoped autouse pattern as the
# fixtures above; tests/combat/test_dwarf.py's own _isolated_state() patches
# over it per test.
@pytest.fixture(scope='session', autouse=True)
def _isolate_dwarf_state():
    import tempfile
    from pathlib import Path
    from unittest.mock import patch

    with tempfile.TemporaryDirectory() as tmp:
        with patch('encounters.dwarf._STATE_FILE', Path(tmp) / 'dwarf_state.json'):
            yield


# ---------------------------------------------------------------------------
# Global battle.log / credential-dir isolation
# ---------------------------------------------------------------------------
# net_common.append_battle_log() and user_dir() both resolve their path from
# net_common.run_server_dir at call time (see net_common.py's own comment),
# defaulting to the real run/server/ when unset. Plenty of individual test
# files already set this themselves in setUp() (test_new_player_prompts.py,
# tests/commands/test_logs.py, ...), and combat/duel.py callers mostly patch
# net_common.append_battle_log directly per-test -- but not every call site
# does, so runs of tests/combat/test_duel.py and test_galadriel.py in
# particular were still writing real "Ardent defeated Belwin"/"Testerson ...
# Test Of Galadriel" lines into the live run/server/battle.log on every
# pytest invocation (caught live 2026-08-20 investigating the news.json
# pollution above -- battle.log had grown to 4688 lines the same way).
# Session-scoped autouse fixture, same pattern as _isolate_mail_dir()/
# _isolate_news_file() above; a test that wants a specific run_server_dir
# of its own (or asserts append_battle_log's call args directly) just
# patches over this one -- patches nest fine.
@pytest.fixture(scope='session', autouse=True)
def _isolate_run_server_dir():
    import tempfile
    from unittest.mock import patch

    with tempfile.TemporaryDirectory() as tmp:
        with patch('net_common.run_server_dir', tmp):
            yield


# ---------------------------------------------------------------------------
# Network e2e test helpers
# ---------------------------------------------------------------------------
# Shared by tests/test_network_e2e_real_login.py, test_network_e2e_reconnect.py,
# test_move_south_room1.py, and test_abrupt_disconnect.py.

async def answer_terminal_negotiation(reader, writer, choice: str = 'A') -> None:
    """Send the ANSI/Plain terminal-negotiation answer right after handshake.

    simple_server._negotiate_terminal() re-prompts forever until it gets a
    valid A/P/Q answer -- added after these e2e tests were first written, so
    skipping this leaves the server hung waiting on a reply that never comes.
    """
    from simple_client import send_message
    from net_common import Message, Mode
    await send_message(writer, Message(lines=[choice], mode=Mode.app))


async def _skip_login_banner_pagination(reader, writer, timeout: float = 3.0) -> None:
    """Advance past the pre-login ANSI banner's '-- More/End [n/m] --' pages.

    f31b6e7 added a login banner long enough that _login()'s ctx.send(*banner)
    now paginates (network_context.py's _paginate()) before the
    'connect <user> <pass>' prompt ever appears -- each page blocks on its own
    ctx.prompt() read, waiting for literally any input to continue. Without
    this, a helper that fires 'connect ...' right after the terminal-type
    answer has that message silently consumed as a page-continue keystroke
    instead, and the real connect command is never seen -- the server then
    hangs forever on the next prompt() read, which is what timed out here.

    There's also a stale message to drain first: answer_terminal_negotiation()
    never reads back ctx.prompt()'s own 'Terminal type [A/P/C/Q]' message (it
    only sends 'A' and moves on), so that message is always still sitting
    unread in the socket when this is called. We can't just stop at the
    first non-pagination message either -- 'ANSI color mode set.' and the
    banner art itself are non-pagination messages that arrive before the
    pagination prompts do. Instead, keep draining until we've seen the
    login menu text ("Type 'connect ...") and then the one real login
    prompt that follows it.

    Bounded by `timeout` overall: receive_message()'s underlying
    reader.readline() has no timeout of its own and only returns on a
    clean socket close, so if the expected banner/pagination text is ever
    reworded and stops matching, this would otherwise hang forever instead
    of failing the test.
    """
    import asyncio
    import time
    from simple_client import send_message, receive_message
    from net_common import Message, Mode

    seen_login_menu = False
    start = time.time()
    while True:
        remaining = timeout - (time.time() - start)
        if remaining <= 0:
            return
        try:
            msg = await asyncio.wait_for(receive_message(reader), timeout=remaining)
        except asyncio.TimeoutError:
            return
        if not msg:
            return
        lines = msg.get('lines') if isinstance(msg, dict) else None
        prompt = msg.get('prompt') if isinstance(msg, dict) else None

        if isinstance(prompt, str) and ('-- More' in prompt or '-- End' in prompt):
            await send_message(writer, Message(lines=[''], mode=Mode.app))
            continue

        if lines and any(isinstance(ln, str) and "Type 'connect" in ln for ln in lines):
            seen_login_menu = True
            continue

        if seen_login_menu:
            return


async def perform_login_as_guest(reader, writer, timeout: float = 3.0) -> str | None:
    """Complete handshake + terminal negotiation, then log in as a guest.

    Returns the assigned guest username (e.g. 'Guest 1', 'Guest 2'), or None
    if the server never confirmed the connection within `timeout` seconds.
    'connect guest' is the real command -- bare 'guest' isn't registered.

    Success is detected from the 'Welcome, <name>!' line commands/connect.py's
    _handle_guest() actually sends over the wire -- CommandResult.message
    (e.g. 'Connected as <name>.') is never relayed to the client, so matching
    on that (as this helper used to) waits forever.

    Also drains any post-login '-- More/End --' pagination before
    returning, same as perform_login() -- see _wait_for_game_prompt()'s
    docstring for why stopping at the first 'Welcome' sighting isn't
    enough on its own.
    """
    from simple_client import perform_handshake, send_message
    from net_common import Message, Mode

    await perform_handshake(reader, writer)
    await answer_terminal_negotiation(reader, writer)
    await _skip_login_banner_pagination(reader, writer, timeout=timeout)
    await send_message(writer, Message(lines=['connect guest'], mode=Mode.login))

    assigned_username_holder: list[str] = []

    def _capture_welcome(msg) -> bool:
        lines = msg.get('lines') if isinstance(msg, dict) else None
        if not lines:
            return False
        for ln in lines:
            if isinstance(ln, str) and ln.startswith('Welcome, ') and ln.endswith('!'):
                assigned_username_holder.append(ln[len('Welcome, '):-1])
                return True
        return False

    reached_prompt = await _wait_for_game_prompt(reader, writer, timeout=timeout,
                                                  success_check=_capture_welcome)
    if not reached_prompt or not assigned_username_holder:
        return None
    return assigned_username_holder[0]


def seed_test_account(username: str, password: str, *,
                       map_room: int = 1, map_level: int = 1) -> None:
    """Create a real, saved account for e2e login/persistence tests.

    Writes the login-<username>.json credential file and a matching
    player-<username>.json save file so commands/connect.py's real
    'connect <username> <password>' path has something to load. Guest
    sessions are intentionally never saved (see perform_login_as_guest()),
    so tests that check persistence need a real account instead.

    Caller must set net_common.run_server_dir (to an isolated tmp_path)
    before calling this, same as Player._json_path()/net_common.user_dir().
    """
    import json
    from net_common import hash_password, user_dir
    from player import Player

    udir = user_dir()
    udir.mkdir(parents=True, exist_ok=True)
    (udir / f'login-{username}.json').write_text(
        json.dumps({'password': hash_password(password)}, indent=2)
    )

    player = Player(name=username, id=username)
    player.map_room  = map_room
    player.map_level = map_level
    player.unsaved_changes = True
    assert player.save(force=True), f'failed to seed player save file for {username!r}'


async def _wait_for_game_prompt(reader, writer, *, timeout: float,
                                success_check) -> bool:
    """Drain messages until the real 'main> ' game-loop prompt arrives,
    auto-continuing past any '-- More/End [n/m] --' pagination along the
    way, and return whether `success_check(msg)` matched at any point.

    simple_server._login() returns as soon as ConnectCommand reports
    `authenticated`, and simple_server._game_loop() then sends its own
    ctx.prompt('main') -- but everything ConnectCommand/connect.py send
    in between (welcome block, tips, last-connected date, status lines,
    ...) is real content the player's own MORE_PROMPT setting can
    paginate, exactly like _skip_login_banner_pagination() already has to
    handle for the pre-login ANSI banner. A caller that stops reading the
    instant it spots the 'Welcome, <name>!' line -- instead of waiting
    for the actual 'main> ' prompt -- can leave a live '-- More --' page
    sitting unread; the next thing it sends (e.g. a movement command)
    then gets silently consumed as that page's continue keystroke instead
    of ever reaching the game loop. This bit tests/movement/test_move_
    south_room1.py live: MORE_PROMPT is on by default for a fresh account, and
    whether the post-login welcome content actually exceeds page_size
    varies with things like today's date string and which daily tip
    happened to be picked, so this can start failing (or passing) again
    on its own with no code change at all -- draining to the real prompt
    sidesteps the line-count race entirely rather than chasing it.

    Bounded by `timeout` overall, same reasoning as
    _skip_login_banner_pagination(): if the expected prompt text is ever
    reworded and stops matching, this fails instead of hanging forever.
    """
    import asyncio
    import time
    from simple_client import send_message, receive_message
    from net_common import Message, Mode

    matched = False
    start = time.time()
    while True:
        remaining = timeout - (time.time() - start)
        if remaining <= 0:
            return matched
        try:
            msg = await asyncio.wait_for(receive_message(reader), timeout=remaining)
        except asyncio.TimeoutError:
            return matched
        if not msg:
            return matched

        if success_check(msg):
            matched = True

        prompt = msg.get('prompt') if isinstance(msg, dict) else None
        if isinstance(prompt, str) and ('-- More' in prompt or '-- End' in prompt):
            await send_message(writer, Message(lines=[''], mode=Mode.app))
            continue

        # Suffix match, not equality: PlayerFlags.HOURGLASS prefixes a
        # '[HH:MM] ' clock onto every prompt (network_context.py's
        # GameContext.prompt()), same reasoning as bot_epic_battle.py's
        # own is_main_prompt() helper.
        if isinstance(prompt, str) and prompt.rstrip().endswith('main>'):
            return matched


async def perform_login(reader, writer, username: str, password: str,
                         timeout: float = 3.0) -> bool:
    """Complete handshake + terminal negotiation, then log in with real credentials.

    Returns True once the server confirms the login (its 'Welcome, <name>!' line)
    AND the connection has actually reached the real game-loop prompt --
    see _wait_for_game_prompt()'s docstring for why the second half matters.
    """
    from simple_client import perform_handshake, send_message
    from net_common import Message, Mode

    await perform_handshake(reader, writer)
    await answer_terminal_negotiation(reader, writer)
    await _skip_login_banner_pagination(reader, writer, timeout=timeout)
    await send_message(writer, Message(lines=[f'connect {username} {password}'], mode=Mode.login))

    def _is_welcome(msg) -> bool:
        lines = msg.get('lines') if isinstance(msg, dict) else None
        return bool(lines) and any(
            isinstance(ln, str) and ln.startswith(f'Welcome, {username}') for ln in lines
        )

    return await _wait_for_game_prompt(reader, writer, timeout=timeout, success_check=_is_welcome)

