#!/bin/env python3
"""
simple_server.py

Asyncio TCP server for TADA.

Connection lifecycle:
    TCP connect
        -> terminal negotiation   (GameContext.for_guest or PETSCIINetworkContext.for_guest)
        -> login                  (GuestPlayer -> real Player on success)
        -> game loop              (ctx drives all I/O)

Two ports:
    DEFAULT_PORT  (34083) — JSON wire protocol (Python client, ANSI terminals)
    PETSCII_PORT  (34064) — Raw PETSCII bytes  (Commodore 64/128)
"""

import asyncio
import contextvars
import logging
import random
import signal
from pathlib import Path
from typing import Optional

import net_common as nc
from net_client import Client
from network_context import GameContext, PETSCIINetworkContext, GuestPlayer
from formatting import flatten_send_args, format_lines, codec_for_settings, ANSI_COLOR_CODES
from tada_utilities import a_or_an, format_quote, grammatical_list, list_players_in_room, oxford_comma_list, is_or_are
from base_classes import Map, compass_txts
from items import Item, Rations, Weapon
from characters import Monster
from monsters import load_monsters, load_quotes, get_monster
from messages import load_messages, send_message
from commands.command_processor import create_command_processor
from commands.base_command import Mode
from commands.prefs import _MIN_COLS, _MAX_COLS, _MIN_ROWS, _MAX_ROWS
from screen_size import clamp
from terminal import Translation

DEFAULT_PORT = 34083
PETSCII_PORT = 34064

_DIRECTION_TO_SUFFIX = {'n': 'north', 's': 'south', 'e': 'east', 'w': 'west'}

# Ryan: track how many unrecognized commands a non-expert player types in
# a row (ctx.client.unknown_command_count, session-only -- never saved,
# so it doesn't carry across reconnects). At this many, offer a "Need a
# Hand?" tip box pointing at the help system, then reset the counter so
# it doesn't fire again on every single subsequent miss. Expert players
# are never tracked or shown this -- same "no beginner hints once you
# know the ropes" convention as Expert Mode everywhere else.
_UNKNOWN_COMMAND_HELP_THRESHOLD = 3

# Wild horse (monsters.json #136, a TADA extension -- no canonical SPUR
# placement exists) is randomized to one of these level-1 "Edge of Forest"
# rooms each time the server starts. Not persisted to level_1.json, so it
# moves on every restart. See MECHANICS.md's Horses section.
_WILD_HORSE_ROOMS = (30, 52, 68)
_WILD_HORSE_MONSTER_NUMBER = 136

# Matches encounters/dwarf.py's MONSTER_NUMBER -- not imported directly to
# avoid a load-time circular import (same reasoning as
# wild_horse_events.py's own copy of _WILD_HORSE_MONSTER_NUMBER).
_DWARF_MONSTER_NUMBER = 137

# How long an unauthenticated connection may go without answering a terminal-
# negotiation prompt before it's dropped. A real client (C64/SwiftLink or any
# ANSI terminal) auto-responds almost instantly, so this only ever fires on a
# connection that's dead/stuck at the socket level -- one that accepted the
# TCP handshake but never got (or sent) another byte. Without this, such a
# connection sits in server.clients forever showing as a bare "Guest" (found
# live 2026-08-25: a stalled connection sat at this exact prompt for 44
# minutes before finally erroring out), visible via 'who' as a phantom guest
# alongside whatever connection the same player used to actually log in.
_NEGOTIATION_TIMEOUT_SECONDS = 90

# Terminal-negotiation 'H<letter>' help text (Server._negotiate_terminal()) --
# an alpha tester reported being unsure which option to pick, so 'HA'/'HP'/
# 'HQ' explain each one, matching the h<key> convention used elsewhere
# (e.g. commands/prefs.py's prefs_menu()).
_TERMINAL_NEGOTIATION_HELP = {
    'A': (
        "ANSI color mode uses color and cursor formatting understood by "
        "most modern terminal emulators and telnet/SSH clients (PuTTY, "
        "iTerm2, Windows Terminal, the TADA prompt_toolkit client, etc). "
        "Pick this unless your screen fills with garbled text like "
        "'[33m' instead of actual color."
    ),
    'P': (
        "Plain text mode strips out all color and cursor formatting, "
        "showing only plain characters. Use this if ANSI mode showed "
        "garbled escape-code text, or if you're on a very old or basic "
        "terminal that doesn't understand ANSI codes."
    ),
    'Q': "Disconnects immediately without logging in.",
}

# Hidden exits (SPUR.MISC.S:419 "->"/"<-" markers): the marker itself only
# sets a boolean "exit exists" flag on the room, never a target, so the real
# destination has to be traced per-room against the SPUR source. Room.
# hidden_exit_east/west (base_classes.py) hold the *confirmed* destination
# once that tracing has been done. All 12 currently-known hidden-exit rooms
# are confirmed this way (see MECHANICS.md's Hidden exits entries) -- 10 via
# SPUR.MAIN.S:169-171's row arithmetic (cr +/-1, using each level's real row
# width from D.LEVEL{n}.TXT's header), one (level 1 room 89) via a hardcoded
# cross-level override, and one (level 5 room 140) kept as the well-evidenced
# cr+1 despite sitting on a row-arithmetic boundary -- see MECHANICS.md.
# _HIDDEN_EXIT_FLAGS/_HIDDEN_EXIT_DELTA and _hidden_exit_target() below
# remain only as a +/-1 guess fallback in case a new hidden-exit room turns
# up that hasn't been traced yet.
_HIDDEN_EXIT_FLAGS = {'e': 'hidden_exit_east', 'w': 'hidden_exit_west'}
_HIDDEN_EXIT_DELTA = {'e': 1, 'w': -1}

# Shown when an exit resolves to a room number with no actual data behind
# it (see Server._move()'s guard, and MECHANICS.md's "Flee / Travel" section
# for the level 3 rooms 39/86 rc/rt case this exists for) -- in-character
# flavor rather than a bare error, blaming SPUR's own legendary ineptitude
# as level architect rather than breaking immersion with a raw bug report.
_BLOCKED_ROOM_MESSAGES = [
    "A translucent hand reaches out of nowhere and gently pushes you back. "
    "\"Not that way just yet,\" booms a voice. \"One of my elves is still "
    "finishing the crayon work on that room.\" -- SPUR",
    "You feel a soft, ghostly resistance, like walking into a wall of "
    "pudding. \"Ah -- yes -- that passage,\" SPUR's voice mutters. \"We're "
    "aware of a 'computer programming bug,' whatever that is. The elves "
    "assure me it's nearly fixed.\"",
    "An invisible hand steadies you before you can wander off the edge of "
    "the known universe. \"Whoops!\" says SPUR. \"That room didn't survive "
    "the move to the new filing cabinet. Try the art gallery instead -- "
    "my crayon self-portrait is finally finished.\"",
]

# ---------------------------------------------------------------------------
# Per-connection logging context
# ---------------------------------------------------------------------------

# Set once per asyncio task; logging.Filter injects it into every LogRecord
# so the format string can show %(player)s without touching individual calls.
_player_ctx: contextvars.ContextVar[str] = contextvars.ContextVar('player', default='-')


class _PlayerFilter(logging.Filter):
    def filter(self, record):
        record.player = _player_ctx.get()
        return True


# ---------------------------------------------------------------------------
# Handshake Init object
# ---------------------------------------------------------------------------

class Init:
    """Exchanged between client and server to negotiate protocol version."""
    def __init__(self, server_id='test_server', server_key='test_key',
                 protocol_version=1, translation=Translation.ANSI,
                 columns=None, rows=None):
        self.type             = nc.MessageType.INIT
        self.server_id        = server_id
        self.server_key       = server_key
        self.protocol_version = protocol_version
        self.translation      = translation
        # Real terminal size, reported by JSON/ANSI clients that know their
        # own window size (e.g. tada_client.py via shutil.get_terminal_size()).
        # PETSCII clients don't send these -- their size comes from the
        # 40/80-column prompt in _negotiate_terminal() instead.
        self.columns           = columns
        self.rows              = rows


# ---------------------------------------------------------------------------
# Server
# ---------------------------------------------------------------------------

# graceful_shutdown()'s per-notify timeout -- a module constant (rather than
# inline in the method) so tests can shrink it instead of actually waiting
# out a real hang.
GRACEFUL_SHUTDOWN_SEND_TIMEOUT = 5.0


class Server:
    """Manages server state and all client connections."""

    def __init__(self, host: str,
                 port: int         = DEFAULT_PORT,
                 petscii_port: int = PETSCII_PORT):
        self.host         = host
        self.port         = port
        self.petscii_port = petscii_port
        self.clients: dict = {}   # addr -> Client
        # commands/helpstaff.py: requester name -> what they need help with
        self.pending_help_requests: dict = {}
        self.server         = None   # set in start(): the JSON asyncio.Server
        self.petscii_server = None   # set in start(): the PETSCII asyncio.Server

        self.server_init = Init()
        self._load_game_data()

    # -----------------------------------------------------------------------
    # Game data
    # -----------------------------------------------------------------------

    def _load_game_data(self):
        script_dir = Path(__file__).parent
        try:
            from banner import load_banner
            self.banner_ansi = load_banner(str(script_dir / 'graphics' / 'banner.ans'))
            self.banner_petscii = load_banner(str(script_dir / 'graphics' / 'banner-petscii.txt'))
        except Exception as e:
            logging.warning("Could not load banner: %s", e)
            self.banner_ansi = []
            self.banner_petscii = []
        try:
            self.game_map = Map()
            # SPUR shipped 7 dungeon levels; level 8 (Forest of Canolbarth /
            # Sulidam) is this port's addition, built from the 2014 source
            # by tools/build_level_8_json.py. The loop just skips any
            # level_<N>.json that isn't present.
            for lvl in range(1, 9):
                level_file = script_dir / f'level_{lvl}.json'
                if level_file.exists():
                    self.game_map.read_map(str(level_file), level=lvl)
        except Exception:
            logging.exception('Failed to load map')
            self.game_map = None

        try:
            from room_alignment import apply_overrides
            apply_overrides(self.game_map)
        except Exception:
            logging.exception('Failed to apply room alignment overrides')

        self.scenery = {}
        try:
            from scenery import load_scenery
            self.scenery = load_scenery(self.game_map)
        except Exception:
            logging.exception('Failed to load scenery')

        self._place_wild_horse()
        self._place_dwarf()

        try:
            from board.migration import migrate_if_needed
            migrate_if_needed()
        except Exception:
            logging.exception('Failed to migrate board data')

        def _try_load(cls, filename, method='read'):
            try:
                result = getattr(cls, method)(str(script_dir / filename))
                return result if result is not None else []
            except Exception as e:
                logging.warning("Could not load '%s' via %s.%s: %s", filename, cls.__name__, method, e)
                return []

        self.items    = _try_load(Item,    'objects.json')
        try:
            self.monsters = load_monsters(str(script_dir / 'monsters.json'))
        except Exception as e:
            logging.warning("Could not load 'monsters.json': %s", e)
            self.monsters = []
        self.weapons  = _try_load(Weapon,  'weapons.json',  'read_weapons')
        self.rations  = _try_load(Rations, 'rations.json',  'read_rations')
        try:
            self.monster_quotes = load_quotes(str(script_dir / 'monster_quotes.json'))
        except Exception as e:
            logging.warning("Could not load 'monster_quotes.json': %s", e)
            self.monster_quotes = {}
        try:
            self.messages = load_messages(str(script_dir / 'messages.json'))
        except Exception as e:
            logging.warning("Could not load 'messages.json': %s", e)
            self.messages = {}
        try:
            from books import load_books
            self.books = load_books(str(script_dir / 'books.json'))
        except Exception as e:
            logging.warning("Could not load 'books.json': %s", e)
            self.books = {}
        try:
            from combat.engine import load_all_statues
            self.statues = load_all_statues()
        except Exception:
            logging.exception("Could not load statue memorials")
            self.statues = {}
        # Items dropped by players during this session: room_number → list of InventoryEntry
        self.room_items: dict[int, list] = {}
        # Ye Olde Pawn Shoppe's buy-back stock this session: list of InventoryEntry,
        # fed by both players selling here (shoppe/pawn.py) and items sinking in
        # water rooms (commands/drop.py) -- once it's in the shop, it doesn't
        # matter where it came from. See shoppe/pawn.py's add_to_stock().
        self.pawn_stock: list = []
        logging.info('Map: %d rooms | %d monsters | %d items | %d weapons',
                     len(self.game_map.rooms) if self.game_map else 0,
                     len(self.monsters), len(self.items), len(self.weapons))

    def _place_wild_horse(self) -> None:
        """Randomize which level-1 room holds the wild horse this session.

        Mutates the live Room object only -- never written back to
        level_1.json, so the location resets on every server restart.
        """
        if not self.game_map:
            return
        room_no = random.choice(_WILD_HORSE_ROOMS)
        room = self.game_map.rooms.get(room_no)
        if room:
            room.monster = _WILD_HORSE_MONSTER_NUMBER
            logging.info('Wild horse this session: room %d (%s)', room_no, room.name)

    def _place_dwarf(self) -> None:
        """Place the Dwarf in a random eligible level-1 room at server
        boot -- see encounters/dwarf.py for the full mechanic (theft,
        periodic relocation, combat encounter, hoard payout on death).

        Unlike the wild horse, his room persists in run/server/
        dwarf_state.json across restarts (relocate() only re-rolls once
        the configured interval has actually elapsed), so this is a no-op
        placement call -- maybe_relocate() (per-move) handles the real
        first-time placement/relocation logic.
        """
        if not self.game_map:
            return
        from encounters.dwarf import current_room, relocate
        if current_room() == 0:
            relocate(self.game_map)
        else:
            # Restore his monster slot on the room he was already in --
            # game_map is freshly loaded from disk every restart, so the
            # in-memory room.monster mutation from a prior session is gone.
            from encounters.dwarf import DWARF_LEVEL, MONSTER_NUMBER
            room = self.game_map.get_room(DWARF_LEVEL, current_room())
            if room is not None and getattr(room, 'monster', 0) not in (0, MONSTER_NUMBER):
                # Someone else got there first this boot (e.g. the wild
                # horse, placed just before this) -- move him on rather
                # than overwrite it.
                relocate(self.game_map)
            elif room is not None:
                room.monster = MONSTER_NUMBER

    # -----------------------------------------------------------------------
    # Wire I/O (low-level — use ctx.send() in game code instead)
    # -----------------------------------------------------------------------

    async def send_message(self, writer, obj) -> None:
        """Serialize obj to JSON and write to writer. Used by GameContext."""
        try:
            data = nc.to_jsonb(obj)
            writer.write(data + b'\n')
            await writer.drain()
        except Exception:
            logging.exception('send_message failed')

    async def receive_message(self, reader) -> dict | None:
        """Read one newline-terminated JSON message from reader."""
        try:
            raw = await reader.readline()
            if not raw:
                return None
            return nc.from_jsonb(raw.strip())
        except asyncio.IncompleteReadError:
            return None
        except Exception:
            logging.exception('receive_message failed')
            return None

    # -----------------------------------------------------------------------
    # Connection entry point
    # -----------------------------------------------------------------------

    async def handle_connection(self, reader, writer):
        addr       = writer.get_extra_info('peername')
        local_port = writer.get_extra_info('sockname')[1]
        _player_ctx.set(str(addr))
        logging.debug('ENTER port=%d', local_port)
        logging.info('New connection from %s on port %d', addr, local_port)

        from datetime import datetime
        client = Client()
        client.addr         = addr
        client.reader       = reader
        client.writer       = writer
        client.server       = self
        # to track connect/idle time for WHO:
        client.connected_at = datetime.now()
        client.last_input   = datetime.now()

        # Choose context type based on which port was connected to
        is_petscii = (local_port == self.petscii_port)
        if is_petscii:
            ctx = PETSCIINetworkContext.for_guest(reader, writer, self, client)
            logging.info('%s: PETSCII connection', addr)
        else:
            ctx = GameContext.for_guest(reader, writer, self, client)
            logging.info('%s: ANSI/JSON connection', addr)

        client.ctx = ctx
        self.clients[addr] = client

        try:
            if not is_petscii:
                # JSON clients handshake first
                if not await self._handshake(ctx):
                    return

            if not await self._negotiate_terminal(ctx):
                return

            ctx.client.command_processor = create_command_processor(
                ctx.client,
                context={'is_authenticated': False},
                mode=Mode.LOGIN,
            )

            if await self._login(ctx):
                await self._game_loop(ctx)

        except asyncio.CancelledError:
            logging.warning('%s: connection task cancelled', addr)
        except Exception:
            logging.exception('%s: unexpected error', addr)
        finally:
            if addr in self.clients:
                del self.clients[addr]
            # Drain any output a turn buffered but never flushed because an
            # exception unwound past the normal end-of-dispatch flush.
            # paginate=False: never block for a keypress on a closing socket.
            try:
                await ctx.flush_turn(paginate=False)
            except Exception:
                pass
            # combat/duel.py's DuelSession.forfeit(): a duelist who
            # disconnects mid-fight (crash, abrupt close, or a graceful
            # quit) is treated as an automatic loss, mirroring
            # SPUR.DUEL.S's "dropped" label (a lost carrier goes straight
            # to hell2 -- the same consequences as being defeated fairly).
            player = getattr(ctx, 'player', None)
            # commands/helpstaff.py: a requester who leaves can't be helped,
            # so drop their open request rather than let a staffer accept it.
            pending_help = getattr(self, 'pending_help_requests', None)
            if pending_help and getattr(player, 'name', None) in pending_help:
                del pending_help[player.name]
            active_duel = getattr(player, 'active_duel', None)
            if active_duel is not None:
                try:
                    await active_duel.forfeit(player)
                except Exception:
                    logging.exception('%s: failed to forfeit duel on disconnect', addr)
            # SPUR.LOGON.S:384's LOGON.STAY: a FOLLOW ME leader logging off
            # (any exit path) drops carried guildmates here and releases
            # live ones; a live follower's leader is told they're gone.
            if player is not None:
                try:
                    import guild_follow
                    await guild_follow.drop_off_on_logoff(ctx)
                except Exception:
                    logging.exception('%s: failed guild-follow drop-off on disconnect', addr)
            # Belt-and-suspenders save for any exit path that *isn't* a
            # clean quit (an uncaught exception/CancelledError anywhere in
            # _login()/_game_loop(), a raw socket error, etc.) -- those
            # unwind straight past _player_quit() without ever calling
            # player.save(), which used to leave player.last_connection
            # (and, worse, command_settings.news.last_read) permanently
            # stuck at its previous value: every future login would then
            # treat all news posted since that stale point as "new" again,
            # forever. force is deliberately omitted -- _player_quit()
            # already force-saved and cleared unsaved_changes on a clean
            # quit, so this is a no-op there and only actually writes when
            # something really was left unsaved.
            if player is not None and not isinstance(player, GuestPlayer):
                try:
                    player.save()
                except Exception:
                    logging.exception('%s: failed to save player on connection close', addr)
            logging.info('%s: connection closed. Total clients: %d',
                         addr, len(self.clients))
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass

    # -----------------------------------------------------------------------
    # Handshake (JSON clients only)
    # -----------------------------------------------------------------------

    async def _handshake(self, ctx: GameContext) -> bool:
        """
        Exchange Init objects with a JSON client.
        Returns True on success, False on failure.
        PETSCII clients skip this entirely.
        """
        logging.debug('ENTER')
        try:
            await self.send_message(ctx.writer, self.server_init)

            try:
                data = await asyncio.wait_for(
                    self.receive_message(ctx.reader), timeout=_NEGOTIATION_TIMEOUT_SECONDS)
            except asyncio.TimeoutError:
                logging.info('%s: handshake timed out waiting for client Init',
                             getattr(ctx.client, 'addr', '?'))
                data = None
            if not data:
                logging.warning('no Init received')
                logging.debug('EXIT False (no Init received)')
                return False

            client_init = Init(**{k: v for k, v in data.items()
                                  if k in ('server_id', 'server_key',
                                           'protocol_version', 'translation',
                                           'columns', 'rows')})

            if client_init.server_id != self.server_init.server_id:
                logging.warning('handshake failed — server ID mismatch (got %r)', client_init.server_id)
                await ctx.send('Handshake failed: server ID mismatch.')
                logging.debug('EXIT False (server_id mismatch)')
                return False
            if client_init.server_key != self.server_init.server_key:
                logging.warning('handshake failed — server key mismatch')
                await ctx.send('Handshake failed: server key mismatch.')
                logging.debug('EXIT False (server_key mismatch)')
                return False

            # JSON/ANSI clients that know their real window size (e.g.
            # tada_client.py) report it here; apply it now so
            # _negotiate_terminal()'s ANSI branch doesn't have to fall back
            # to ClientSettings' 40x25 default. PETSCII clients don't send
            # these -- they set screen_columns via the 40/80-column prompt
            # in _negotiate_terminal() instead.
            # Same bounds as commands/prefs.py's "Custom" screen-size prompt
            # (_MIN_COLS/_MAX_COLS/_MIN_ROWS/_MAX_ROWS) so a client-reported
            # size can't produce a stored value manual entry would reject.
            # A window outside them gets the nearest size allowed: ignoring
            # it left a 200-column window with 40-column text.
            columns = clamp(client_init.columns, _MIN_COLS, _MAX_COLS)
            rows    = clamp(client_init.rows, _MIN_ROWS, _MAX_ROWS)
            if columns:
                ctx.player.client_settings.screen_columns = columns
            if rows:
                ctx.player.client_settings.screen_rows = rows
            # Read by commands/connect.py: a guest is asked if it's False.
            ctx.client.screen_size_known = bool(columns and rows)

            await self.send_message(
                ctx.writer,
                nc.Message(lines=['Handshake successful.'], mode=nc.Mode.login),
            )
            logging.info('handshake OK')
            logging.debug('EXIT True')
            return True

        except Exception:
            logging.exception('handshake error')
            logging.debug('EXIT False (exception)')
            return False

    # -----------------------------------------------------------------------
    # Terminal negotiation
    # -----------------------------------------------------------------------

    async def _negotiate_terminal(self, ctx: GameContext) -> bool:
        """
        Ask the player which terminal type / screen size they're using
        and update ctx.player.client_settings accordingly.

        PETSCII clients are already configured by PETSCIINetworkContext.for_guest();
        this step lets them confirm or adjust screen width (40 vs 80 col C128).

        Returns True to continue to login, False to disconnect immediately.
        """
        logging.debug('ENTER')
        translation = ctx.player.client_settings.translation

        async def _prompt(*args, **kwargs):
            """ctx.prompt(), but drop the connection if nothing comes back
            within _NEGOTIATION_TIMEOUT_SECONDS -- see that constant."""
            try:
                return await asyncio.wait_for(
                    ctx.prompt(*args, **kwargs), timeout=_NEGOTIATION_TIMEOUT_SECONDS)
            except asyncio.TimeoutError:
                logging.info('%s: terminal negotiation timed out', getattr(ctx.client, 'addr', '?'))
                return None

        if translation == Translation.PETSCII:
            while True:
                await ctx.send(
                    # Switch C64 to lowercase/uppercase character set so that
                    # bytes 0x41-0x5A display as lowercase a-z instead of
                    # uppercase A-Z (the default uppercase/graphics mode).
                    '|lowercase|TADA server',
                    '',
                    'Commodore client detected.',
                    '',
                    '4. 40 columns (C64 / C128 40-col)',
                    '8. 80 columns (C128 80-col)',
                    'Q. Quit',
                    ''
                    # TODO: in case client connected to wrong port or user's terminal in wrong mode,
                    #  offer option to switch to ASCII/ANSI
                )
                raw = await _prompt('Screen width [4/8]')
                if raw is None:
                    logging.debug('EXIT False (disconnect)')
                    return False
                if raw.strip() == '8':
                    ctx.player.client_settings.screen_columns = 80
                    await ctx.send('80 column mode set.')
                    logging.info('80-column PETSCII mode set.')
                    break
                elif raw.strip() == '4':
                    ctx.player.client_settings.screen_columns = 40
                    await ctx.send('40 column mode set.')
                    logging.info('40-column PETSCII mode set.')
                    break
                elif raw.strip().lower() == 'q':
                    await ctx.send('Disconnecting - hope to see you again soon!')
                    await self._graceful_close(ctx.writer)
                    logging.debug('EXIT False (quit)')
                    return False
        else:
            # For ANSI/JSON clients, offer ANSI vs plain
            await ctx.send(
                '',
                'TADA — Terminal negotiation',
                '  A.  ANSI color (default)',
                '  P.  Plain text (no color)',
                '  C.  Not sure? Run a color test',
                '  Q.  Quit',
                '',
                "  Type 'H' followed by a letter (e.g. HA) for more info on an option.",
                '',
                '  On a real Commodore 64/128? Disconnect and reconnect on port '
                f'{PETSCII_PORT} instead -- this port is for ANSI/plain-text '
                'terminals only.',
                '',
            )
            while True:
                raw = await _prompt('Terminal type [A/P/C/Q]')
                if raw is None:
                    logging.debug('EXIT False (disconnect)')
                    return False
                choice = raw.strip().upper()

                if len(choice) == 2 and choice[0] == 'H' and choice[1] in ('A', 'P', 'Q'):
                    await ctx.send(_TERMINAL_NEGOTIATION_HELP[choice[1]])
                    continue

                if choice == 'P':
                    try:
                        ctx.player.client_settings.translation = Translation.ASCII
                        await ctx.send('Plain text mode set.')
                        logging.info('Plain text mode set.')
                        break
                    except Exception:
                        pass
                elif choice == 'A':
                    try:
                        ctx.player.client_settings.translation = Translation.ANSI
                        await ctx.send('ANSI color mode set.')
                        logging.info('ANSI color mode set.')
                        break
                    except Exception:
                        pass
                elif choice == 'C':
                    await ctx.send(
                        '',
                        '|red|This line should be RED.|reset|',
                        '|green|This line should be GREEN.|reset|',
                        '|blue|This line should be BLUE.|reset|',
                        '',
                    )
                    color_raw = await _prompt('Did you see color above? (Y/N)')
                    if color_raw is None:
                        logging.debug('EXIT False (disconnect)')
                        return False
                    if color_raw.strip().lower().startswith('y'):
                        ctx.player.client_settings.translation = Translation.ANSI
                        await ctx.send('ANSI color mode set.')
                        logging.info('ANSI color mode set (via color test).')
                        break
                    else:
                        ctx.player.client_settings.translation = Translation.ASCII
                        await ctx.send('Plain text mode set.')
                        logging.info('Plain text mode set (via color test).')
                        break
                elif choice == 'Q':
                    await ctx.send('Disconnecting - hope to see you again soon!')
                    await self._graceful_close(ctx.writer)
                    logging.debug('EXIT False (quit)')
                    return False
        logging.debug('EXIT True')
        return True

    # -----------------------------------------------------------------------
    # Login
    # -----------------------------------------------------------------------

    async def _login(self, ctx: GameContext) -> bool:
        """
        Handle the login / character creation phase.
        Returns True if the player authenticated and should enter the game loop.
        Returns False on quit or disconnect.
        """
        logging.debug('ENTER')
        if ctx.player.client_settings.translation == Translation.PETSCII:
            banner = self.banner_petscii or self.banner_ansi
        else:
            banner = self.banner_ansi
        if banner:
            await ctx.send(*banner)
        await ctx.send(
            '',
            "Type |command|connect <username> <password>|reset| to log in.",
            "Type |command|connect guest|reset| to look around as a guest.",
            "Type |command|new|reset| to create a new character.",
            "Type |command|who|reset| to see who is online.",
            "Type |command|prefs|reset| to set terminal type, colors, and other display preferences.",
            "Type |command|help|reset| for help, |command|help about|reset| to learn what this is, or |command|quit|reset| to leave.",
            '',
        )

        processor = ctx.client.command_processor
        ctx.set_prompt('login')

        while True:
            raw = await ctx.prompt('login')
            if raw is None:
                logging.debug('EXIT False (disconnect)')
                return False                    # clean disconnect
            if not raw.strip():
                continue

            # First word only: the rest can be a password ('connect <name> <password>').
            logging.debug('login input: %r', raw.split()[0])
            result = await processor.process_input(raw, ctx=ctx)

            if not result.success and result.error == 'unknown_command':
                available = sorted(
                    f"|command|{name}|reset|" for name, cmd in processor.get_all_commands().items()
                    if cmd.is_available_in(processor.current_mode)
                )
                await ctx.send(
                    f"Unknown command '{raw.strip().split()[0]}'.",
                    f"Available commands: {', '.join(available)}",
                )
                continue

            # ConnectCommand (and future auth commands) signal success via data
            if result.data.get('authenticated'):
                processor.current_mode = Mode.GAME
                ctx.set_prompt('main')
                _player_ctx.set(getattr(ctx.player, 'name', str(ctx.client.addr)))
                logging.debug('EXIT True (authenticated)')
                return True

            # QuitCommand signals that we should drop the connection
            if result.data.get('quit'):
                logging.debug('EXIT False (quit)')
                return False

    async def _authenticate(self, ctx: GameContext,
                            username: str, password: str):
        """
        Verify credentials and return a Player on success, None on failure.
        Sends its own error message on failure so the caller can just check
        the return value.
        """
        logging.debug('ENTER username=%r', username)
        import json
        user_file = Path('run') / 'server' / 'net' / f'login-{username}.json'
        try:
            if not user_file.exists():
                await ctx.send('Invalid username or password.')
                logging.debug('EXIT None (no user file)')
                return None
            with open(user_file) as f:
                data = json.load(f)
            if data.get('password') != password:
                await ctx.send('Invalid username or password.')
                logging.debug('EXIT None (wrong password)')
                return None
            # Load or create the Player object
            from player import Player
            p = Player(name=username, id=username,
                       weapons_data=getattr(self, 'weapons', None))
            logging.info('authenticated as %s', username)
            logging.debug('EXIT Player(name=%r, hit_points=%r)', username, getattr(p, 'hit_points', '?'))
            return p
        except Exception:
            logging.exception('authentication error for %s', username)
            await ctx.send('Error accessing user data. Please try again.')
            logging.debug('EXIT None (exception)')
            return None

    # -----------------------------------------------------------------------
    # Game loop
    # -----------------------------------------------------------------------

    async def _game_loop(self, ctx: GameContext) -> None:
        """Main command loop for an authenticated (or guest) player."""
        logging.debug('ENTER')
        # From here on, ctx.send() buffers a turn's output and defers the
        # More-Prompt pagination decision to the combined total (see
        # network_context.flush_turn). Login/negotiation output above stays
        # on the old immediate-send path.
        ctx._buffering_enabled = True
        if not getattr(ctx.client, 'room', None):
            ctx.client.room = int(getattr(ctx.player, 'map_room', 1) or 1)

        # A pending Blue Djinn hit contract (bar/blue_djinn.py's HIRE flow)
        # ambushes the target here, before the room is shown -- see
        # bar/thug_attack.py. Runs before _show_room() so combat happens
        # first, room description second (like waking up mid-fight).
        from bar.thug_attack import maybe_trigger_thug_attack
        await maybe_trigger_thug_attack(ctx)
        if getattr(ctx.player, 'hit_points', 1) <= 0:
            logging.debug('death triggered by thug ambush')
            await self._player_dies(ctx)

        await self._show_room(ctx)

        processor = ctx.client.command_processor

        while True:
            raw, ctx.typed_ahead = ctx.typed_ahead, None
            if raw is None:
                raw = await ctx.prompt('main')
            if raw is None:                     # clean EOF / disconnect
                logging.debug('EXIT (disconnect)')
                await self._player_quit(ctx)
                return
            if not raw.strip():
                continue

            words = raw.split()
            typed = raw.strip()
            if words[0].lower() in ('connect', 'con', 'login', 'password', 'passwd'):
                typed = words[0]    # what follows can be a password: never log it
            logging.debug('command: %r hp=%r', typed, getattr(ctx.player, 'hit_points', '?'))
            from datetime import datetime
            ctx.client.last_input = datetime.now()
            result = await processor.process_input(raw, ctx=ctx)
            # End of dispatch: flush this turn's buffered send() output as
            # one screenful-aware block (see network_context.flush_turn).
            # Covers command paths that return without a further prompt
            # (e.g. 'quit'); the normal path re-flushes harmlessly at the
            # next ctx.prompt('main').
            await ctx.flush_turn()

            # QuitCommand sets data={'quit': True} to signal clean exit
            if result.data.get('quit'):
                logging.debug('EXIT (quit command)')
                await self._player_quit(ctx)
                return

            if not result.success and result.error == 'unknown_command':
                await ctx.send(f"Unknown command '{raw.strip().split()[0]}'. "
                               "Type |command|help|reset| for a list.")
                await self._maybe_offer_help(ctx)
            elif not result.success and result.error == 'command_error':
                # An uncaught exception in the command itself (see
                # command_processor.py's dispatch try/except) -- that
                # branch already logs the full traceback server-side, but
                # without this the player saw literally nothing at all,
                # confirmed live 2026-08-19 for a guest hitting an
                # AttributeError in inv/get: no error, no output, just
                # silence. Every other failure kind is left alone here
                # since ordinary business-logic commands already send
                # their own player-facing failure text before returning
                # CommandResult.fail(...) -- result.message there is
                # metadata/logging only, not meant for display.
                await ctx.send(result.message or 'Something went wrong with that command.')
            else:
                # Any recognized command (success or a different failure,
                # e.g. wrong mode) resets the streak -- only *consecutive*
                # unrecognized commands should trip the offer, not a
                # lifetime total spread across an otherwise normal session.
                ctx.client.unknown_command_count = 0

            # Hunger/thirst tick (SPUR.COMBAT.S:12-20) -- only on moves/
            # attacks (counts_as_move), not every command, so reading help
            # or chatting doesn't burn food/drink (see survival.py).
            if result.data.get('counts_as_move'):
                from survival import survival_tick
                warnings = survival_tick(ctx.player)
                if warnings:
                    await ctx.send(warnings)
                logging.debug('survival tick: hp=%r food=%r drink=%r',
                              getattr(ctx.player, 'hit_points', '?'),
                              getattr(ctx.player, 'food', '?'),
                              getattr(ctx.player, 'drink', '?'))
                from light import burn
                await burn(ctx)
                if getattr(ctx.player, 'hit_points', 1) <= 0:
                    logging.debug('death triggered')
                    await self._player_dies(ctx)

    # -----------------------------------------------------------------------
    # Unknown-command help offer
    # -----------------------------------------------------------------------

    async def _maybe_offer_help(self, ctx: GameContext) -> None:
        """Track consecutive unrecognized commands for a non-expert
        player (ctx.client.unknown_command_count); at
        _UNKNOWN_COMMAND_HELP_THRESHOLD, offer a "Need a Hand?" tip box
        pointing at the help system, then reset the counter so it
        doesn't fire again on every single subsequent miss.

        Called only from the 'unknown_command' branch of the main GAME
        loop -- see that call site's else-branch for where the streak
        gets reset back to 0 on any recognized command.
        """
        # GuestPlayer has no is_expert attribute -- confirmed live
        # 2026-08-19 that this crashed a guest's whole connection (an
        # uncaught AttributeError propagating out of handle_connection's
        # own try/except) just from typing three unrecognized commands
        # in a row. Treat a guest as a non-expert -- the help offer is
        # harmless, arguably more useful for someone who hasn't logged
        # in yet.
        if getattr(ctx.player, 'is_expert', False):
            return

        count = getattr(ctx.client, 'unknown_command_count', 0) + 1
        ctx.client.unknown_command_count = count
        if count < _UNKNOWN_COMMAND_HELP_THRESHOLD:
            return

        from formatting import titled_box
        tip_lines = titled_box(
            ctx, 'Need a Hand?',
            "Having trouble finding a command? Try |command|help|reset| for the full "
            "list, |command|help #search <word>|reset| to look something up by "
            "keyword, or |command|help #summary|reset| for one-line descriptions of "
            "everything.",
            frame_color='green', text_color='white', title_color='purple',
        )
        # Leading |reset| per tips.py's format_tip_box() convention -- see
        # commands/ready.py's Weapon Tip box for the same pattern.
        await ctx.send([f'|reset|{line}' for line in tip_lines])
        ctx.client.unknown_command_count = 0

    # -----------------------------------------------------------------------
    # Room display
    # -----------------------------------------------------------------------

    async def _show_room(self, ctx: GameContext) -> None:
        """Build and send the room description to ctx."""
        logging.debug('ENTER room=%r', getattr(ctx.client, 'room', '?'))
        lines = self._describe_room(ctx.client)
        await ctx.send(lines)
        logging.debug('EXIT room=%r lines=%d', getattr(ctx.client, 'room', '?'), len(lines))

    async def _show_room_then_encounter(self, ctx: GameContext, *, level: int, room_no: int) -> None:
        """Like _show_room(), but for a fresh room entry (move/teleport)
        where try_monster_encounter() also needs to run.

        SPUR.MISC4.S's rd.mons (surprise roll, charm roll, tactical/
        ally-shout, or a god/goddess "life force" line) prints all of its
        own messages *before* rd.mon3 finally prints the buffered "There
        is <monster> here" line (zw$) -- see rd.mon2's `gosub tactical`
        happening ahead of the caller's `if zw$<>"" print \\zw$`. Splitting
        the room description here so the monster line (and the "You see
        <items>" line right after it) prints after the encounter keeps
        that ordering, instead of showing the monster before an ally's
        warning shout about it.
        """
        head, _, _ = self._describe_room_parts(ctx.client)
        await ctx.send(head)
        from encounters.monster import try_monster_encounter
        await try_monster_encounter(ctx, level=level, room_no=room_no)
        _, monster_and_seen, tail = self._describe_room_parts(ctx.client)
        await ctx.send(monster_and_seen + tail)

    def _describe_room(self, client) -> list[str]:
        """Return a list of strings describing the client's current room."""
        head, monster_and_seen, tail = self._describe_room_parts(client)
        return head + monster_and_seen + tail

    def _describe_dark_room(self, client, room, lines: list[str]):
        """_describe_room_parts() for a player without a light (light.py):
        what they can feel and hear, and the ways out."""
        import scenery
        from room_notices import location_of
        ctx  = client.ctx
        here = location_of(client)
        level, room_no = int(ctx.player.map_level or 1), int(client.room)
        feel = scenery.describe_dark(self, level, room_no)
        lines += ['', f"It's pitch black. {feel}".strip()]
        tail = []
        if any(c is not client and location_of(c) == here for c in self.clients.values()):
            tail += ['', 'You hear someone breathing nearby.']
        exits_str = room.exits_txt(ctx)
        if exits_str:
            tail += ['', f'Ye may travel {exits_str}.']
        return lines, [], tail

    def _describe_room_parts(self, client) -> tuple[list[str], list[str], list[str]]:
        """Same content as _describe_room(), split into (head, monster_and_seen,
        tail) so _show_room_then_encounter() can print the monster/"you see
        <items>" section after an encounter's own messages instead of before."""
        logging.debug('ENTER room=%r', getattr(client, 'room', '?'))
        lines    = []
        room_no  = getattr(client, 'room', 1) or 1
        player   = getattr(getattr(client, 'ctx', None), 'player', None)
        level    = int(getattr(player, 'map_level', 1) or 1)
        room     = (self.game_map.get_room(level, int(room_no))
                    if self.game_map else None)
        if not room:
            return ['You are nowhere (map not loaded).'], [], []

        from base_classes import RoomAlignment, strip_legacy_alignment_suffix
        from formatting import guild_sigil_for
        clean_name, is_hq = strip_legacy_alignment_suffix(room.name)
        client_ctx = getattr(client, 'ctx', None)
        sigil = guild_sigil_for(client_ctx, getattr(room, 'alignment', None)) if client_ctx else None
        if is_hq and client_ctx:
            hq_sigil = guild_sigil_for(client_ctx, RoomAlignment.HQ)
            sigil = f'{sigil} {hq_sigil}' if sigil else hq_sigil

        debug_room_no = f'  [[{room_no}]]' if getattr(player, 'is_debug', False) else ''
        lines.append(f"{clean_name}{f'  {sigil}' if sigil else ''}{debug_room_no}")

        from light import can_see
        if not can_see(self, client, room):
            return self._describe_dark_room(client, room, lines)

        if getattr(room, 'desc', None):
            # Objects that change (scenery/) have their own line in here.
            import scenery
            lines += ['', scenery.describe(self, level, int(room_no), room.desc)]

        seen = []

        # Items: skip listing it in room contents if the item is already in the player's inventory.
        # Historically, this was the way The Land of Spur did it. It it makes even more sense in a multiplayer
        # game: one player could hoard an item and others wouldn't be able to acquire it.

        ration_history = getattr(player, 'ration_history', [])
        item_history   = getattr(player, 'item_history', [])
        inventory      = getattr(player, 'inventory', None)

        for attr, collection in (('item',    self.items),
                                  ('food',    self.rations),
                                  ('weapon',  self.weapons)):
            try:
                idx = int(getattr(room, attr, 0) or 0) - 1
                if 0 <= idx < len(collection):
                    raw     = collection[idx]
                    name    = (raw.get('name') if isinstance(raw, dict)
                               else getattr(raw, 'name', None))
                    item_id = (raw.get('id_number', idx + 1) if isinstance(raw, dict)
                               else getattr(raw, 'id_number', idx + 1))
                    # Inventory.find() always returns a list (empty when no
                    # match), never None -- `is not None` was always truthy
                    # here, so every room item silently vanished for any
                    # player with a real inventory. Bug found investigating
                    # Room 1's Adventurer's Guide never showing up.
                    in_inventory = (inventory is not None and
                                    bool(inventory.find(item_id=item_id)))
                    if in_inventory:
                        logging.debug(
                            "%s: has %s %s (id=%s) in inventory -- suppressing from room description",
                            getattr(player, 'name', '?'), 'ration' if attr == 'food' else 'item', name, item_id,
                        )
                    history = ration_history if attr == 'food' else item_history
                    if name and item_id not in history and not in_inventory:
                        seen.append(name)
            except Exception:
                pass

        # Items dropped by players this session
        for entry in self.room_items.get(int(room_no), []):
            name = getattr(entry.item, 'name', None)
            if name:
                seen.append(name)

        monster_and_seen = []
        try:
            mon_number = int(getattr(room, 'monster', 0) or 0)
            m = get_monster(self.monsters, mon_number) if mon_number else None
            if m is not None:
                name    = m.get('name') if isinstance(m, dict) else getattr(m, 'name', 'a monster')
                size    = m.get('size') if isinstance(m, dict) else getattr(m, 'size', None)
                flags   = (m.get('flags') or {}) if isinstance(m, dict) else {}
                mon_num = m.get('number') if isinstance(m, dict) else None
                player  = getattr(getattr(client, 'ctx', None), 'player', None)
                mk      = getattr(player, 'dead_monsters', []) if player else []
                cm      = getattr(player, 'charmed_monsters', []) if player else []
                from monsters import monster_has_fled
                fled    = monster_has_fled(player, mon_num, level=level, room_no=room_no)
                from spells.charm import charm_greeting_line
                greeting = (charm_greeting_line(player, int(room_no), level)
                            if player else None)
                if mon_num is not None and mon_num in cm:
                    # Charmed and recruited by this player -- room.monster
                    # is shared/global state (see charm.py's docstring), so
                    # this is a per-viewer check. SPUR.MISC4.S:64 (the
                    # rd.mons/claw subroutine, right after the d1$/d2$/d3$
                    # "is this ally's name" match): revisiting the room
                    # where an ally used to be the monster prints
                    # `zw$" LOOK"i$"AROUND NOSTALGICALLY.."` (i$="S " unless
                    # the name already ends in S) instead of the normal
                    # presence line -- ms=0 there also suppresses the
                    # encounter roll, this port's equivalent being
                    # encounters/monster.py's try_monster_encounter()
                    # already skipping charmed_monsters. Sentence-cased and
                    # the ".." kept literal per this port's convention
                    # (SPUR's own ALL-CAPS is a display-hardware artifact,
                    # not a style to preserve, but its ".." isn't -- see
                    # e.g. commands/drink.py's 'You kneel and drink your
                    # fill..').
                    verb = 'look' if is_or_are(name) == 'are' else 'looks'
                    monster_and_seen += ['', f'The {name} {verb} around nostalgically..']
                elif greeting is not None:
                    monster_and_seen += ['', greeting]
                elif fled:
                    # Monster fled this player's fight (loud weapon scared it
                    # off), or ran when they surprised it on the way in --
                    # SPUR's md==2 "tracks" state.
                    monster_and_seen += ['', f'You see {name} tracks here.']
                elif mon_num is not None and (
                        mon_num in mk
                        or getattr(player, 'slain_here', None) == (level, int(room_no), mon_num)):
                    # Monster is dead for this player
                    if flags.get('mechanical'):
                        monster_and_seen += ['', f'The wrecked remains of {name} lie here.']
                    else:
                        monster_and_seen += ['', f'You see a dead {name} here.']
                elif mon_num == _DWARF_MONSTER_NUMBER:
                    # SPUR.MAIN.S: "A short bearded person is here, with a
                    # pile of gold!" -- own flavor line instead of the
                    # generic "There is DWARF here." (gold -> silver, this
                    # port's own wording convention).
                    monster_and_seen += ['', 'A short bearded person is here, with a pile of silver!']
                else:
                    descr = f'{size} ' if size else ''
                    if is_or_are(name) == 'are':
                        monster_and_seen += ['', f'There are {descr}{name} here.']
                    else:
                        monster_and_seen += ['', f'There is {a_or_an(descr + name)} here.']

                # Non-expert nudge toward the SAY-riddle easter egg
                # (encounters/gollum.py) -- pure new content, no SPUR
                # precedent, so only shown to players who haven't turned
                # Expert Mode on (same gating convention as combat/engine.py's
                # "(You feel a bit wiser.)"), and only once per day so it
                # doesn't rebox itself on every look/room entry.
                from encounters.gollum import (
                    MONSTER_NUMBER as _GOLLUM_MONSTER_NUMBER,
                    should_show_riddle_hint, mark_riddle_hint_shown,
                )
                if (mon_num == _GOLLUM_MONSTER_NUMBER and mon_num not in mk
                        and mon_num not in cm and not fled and player is not None
                        and not player.is_expert
                        and should_show_riddle_hint(player)):
                    hint_ctx = getattr(client, 'ctx', None)
                    if hint_ctx:
                        from formatting import titled_box
                        monster_and_seen += [''] + titled_box(
                            hint_ctx, 'Tip', 'You can ask Gollum riddles.')
                        mark_riddle_hint_shown(player)

                # Statue (SPUR.MAIN.S's `statue` subroutine): shown
                # wherever a petrify monster is present, alive
                # or dead (not charmed away), reading the first name from
                # that monster's own memorial file -- see
                # combat.engine.first_statue_victim(). commands/get.py
                # blocks picking it up ("THE STATUE IS MUCH TOO HEAVY!");
                # this is the matching room-description half, so it's
                # actually visible before a player tries to GET it.
                if mon_num is not None and mon_num not in cm and flags.get('petrify'):
                    from combat.engine import first_statue_victim
                    victim = first_statue_victim(name)
                    if victim:
                        monster_and_seen += ['', f'There is a statue of {victim} here!']
        except Exception:
            pass

        if seen:
            monster_and_seen += ['', f"You see {grammatical_list(seen)}."]

        tail = []
        # Other players in the room -- fighters get called out by name against
        # the monster they're fighting, rather than blending into the plain
        # "X is here" list, so someone walking in immediately sees a fight
        # already in progress.
        try:
            # Same level too, not just the same room number -- see
            # room_notices.location_of().
            from room_notices import location_of
            here = (level, room_no, location_of(client)[2])
            others = []
            on_duty_names: set = set()   # helpstaff/duty.py tag, below
            for addr, c in self.clients.items():
                if c is client or location_of(c) != here:
                    continue
                if getattr(c, 'virtual_location', None):
                    continue
                # NOTE: named other_player, not player -- this used to
                # reassign the outer `player` (the viewer, set above at
                # this method's top) to whichever other client was seen
                # last in this loop, so anything read from `player` below
                # this block (e.g. the debug-mode flag check further
                # down) silently used a random *other* occupant's data
                # instead of the viewer's own, whenever the room wasn't
                # empty.
                other_player = getattr(getattr(c, 'ctx', None), 'player', None)
                name = getattr(other_player, 'name', None) or getattr(c, 'username', None) or 'someone'
                others.append((name, other_player))
                from helpstaff.duty import on_duty
                if on_duty(c):
                    on_duty_names.add(name)

            session = (getattr(self, 'active_combats', {}) or {}).get(room_no)
            fighting = set()
            if session and not session._done.is_set():
                for a_ctx in session.attackers:
                    a_name = getattr(getattr(a_ctx, 'player', None), 'name', None)
                    if a_name in (n for n, _ in others):
                        fighting.add(a_name)

            bystanders = [(n, p) for n, p in others if n not in fighting]
            if bystanders:
                # SPUR.DUEL2.S ply.loc: a duel loser's name gets an
                # "(Unconscious)" tag in room listings until they wake up
                # at next login (logon_events/unconscious_wake.py).
                # helpstaff/duty.py: an on-duty helpstaffer is tagged
                # "[Helpstaff]" so players can see who to ask. On duty is
                # per-connection (client.helpstaff_on_duty), not a flag.
                from flags import PlayerFlags
                from helpstaff.duty import HELPSTAFF_TAG
                display_names = []
                for n, p in bystanders:
                    if n in on_duty_names:
                        n = f'{n} {HELPSTAFF_TAG}'
                    if p is not None and p.query_flag(PlayerFlags.UNCONSCIOUS):
                        n = f'{n} (Unconscious)'
                    display_names.append(n)
                tail += ['', list_players_in_room(display_names)]
                # Each bystander's personal quote (SPUR.MAIN.S:398's
                # gosub ply.loc7, shown right under "X is here" there);
                # "$" in it becomes the *viewer's* name, not the author's.
                for n, p in bystanders:
                    quote = format_quote(getattr(p, 'quote', None), player.name)
                    if quote:
                        tail.append(f'{n}: {quote}')
            if fighting:
                from monsters import monster_display_name
                mname = monster_display_name(session.monster)
                verb  = 'is' if len(fighting) == 1 else 'are'
                tail += ['', f'{oxford_comma_list(sorted(fighting))} {verb} fighting {mname} here!']
        except Exception:
            pass

        # Items: skip listing it in room contents if the item is already in the player's inventory.
        # Historically, this was the way The Land of Spur did it. It makes even more sense in a multiplayer
        # game: one player could hoard an item and others wouldn't be able to acquire it.

        try:
            debug = getattr(player, 'is_debug', False)
            from encounters.desert import can_sense_direction, direction_loss_message
            if not can_sense_direction(player, room):
                tail += ['', direction_loss_message(player)]
            else:
                exits_str = room.exits_txt(client_ctx)
                if exits_str:
                    tail += ['', f"Ye may travel {exits_str}."]
            if debug:
                room_flags = getattr(room, 'flags', None) or []
                if room_flags:
                    tail.append(f"[DEBUG] Room flags: {', '.join(room_flags)}")
                for attr, label in (('hidden_exit_east', 'east'), ('hidden_exit_west', 'west')):
                    value = getattr(room, attr, None)
                    if value is not None:
                        tail.append(f"[DEBUG] Hidden exit {label} -> {value}")
        except Exception:
            pass

        logging.debug('EXIT room=%r lines=%d', room_no, len(lines) + len(monster_and_seen) + len(tail))
        return lines, monster_and_seen, tail

    # -----------------------------------------------------------------------
    # Movement
    # -----------------------------------------------------------------------

    async def _move(self, ctx: GameContext, direction: str) -> None:
        """Move the player one step in direction — normal map exits only.

        Special exits (shoppe elevator, bar) are handled in MoveCommand
        before this method is called.
        """
        logging.debug('ENTER direction=%r room=%r', direction, getattr(ctx.client, 'room', '?'))
        room_no = getattr(ctx.client, 'room', 1) or 1
        level   = int(getattr(ctx.player, 'map_level', 1) or 1)
        room    = (self.game_map.get_room(level, int(room_no))
                   if self.game_map else None)
        if not room:
            await ctx.send("Can't go there.")
            logging.debug('EXIT (no room) direction=%r', direction)
            return

        # Something in the room may get in the way (planks that snap, say).
        import scenery
        if not await scenery.before_move(ctx, direction, level=level, room_no=int(room_no)):
            logging.debug('EXIT (stopped by scenery) direction=%r room=%r', direction, room_no)
            return

        dest = room.get_exit(direction)
        target_level = level
        message_number = None
        if not dest:
            hidden = room.hidden_exit(direction, level)
            if hidden:
                target_level, dest, message_number = hidden.level, hidden.room, hidden.message_number
            else:
                dest = self._hidden_exit_target(room, direction, level)

        if not dest:
            # rc/rt transport system (see commands/movement.py's own rc/rt
            # comment): rc=1 -> Up, rc=2 -> Down, rt>0 -> real staircase to
            # that room number on the same level. rt==0 (shoppe elevator) is
            # intercepted before MoveCommand ever calls _move(), so only the
            # real-connection case reaches here.
            exits = getattr(room, 'exits', {})
            rc = int(exits.get('rc', 0) or 0)
            rt = int(exits.get('rt', 0) or 0)
            if rt and ((direction == 'u' and rc == 1) or (direction == 'd' and rc == 2)):
                dest = rt

        if not dest:
            # NO_ERROR_EXIT_<dir> (SPUR.MAIN.S's `]X` bypass): the room
            # explicitly permits *attempting* this direction without the
            # usual failure message, but it doesn't relocate the player --
            # see convert_from_gbbs_tool.py's RoomFlag.NO_ERROR_EXIT_* for
            # the full derivation. Matches SPUR's own travel1 (redisplays
            # the same room instead of erroring), including the vehicle
            # departure flavor if this room+direction also carries that.
            if self._room_has_flag(room, 'no_error_exit', direction):
                flavor = self._vehicle_departure_flavor(room, direction, level, ctx.player)
                if flavor:
                    await ctx.send(flavor)
                await self._show_room(ctx)
                logging.debug('EXIT (no-error-exit bypass) direction=%r room=%r', direction, room_no)
                return
            await ctx.send(f"Can't go {compass_txts[direction].lower()}.")
            logging.debug('EXIT (no exit) direction=%r room=%r', direction, room_no)
            return

        vehicle_flavor = self._vehicle_departure_flavor(room, direction, level, ctx.player)
        if vehicle_flavor:
            await ctx.send(vehicle_flavor)

        if not self.game_map.get_room(target_level, int(dest)):
            # Exit data points at a room number with no actual data behind
            # it (see MECHANICS.md's "Flee / Travel" section -- e.g. level 3
            # rooms 39/86's rc/rt targets, lost or broken in SPUR's own
            # original data decades ago). Block the move instead of leaving
            # the player stranded on a "You are nowhere" room they can only
            # escape via teleport.
            logging.warning(
                'Blocked move into room with no data: level=%r room=%r '
                '(player=%r, direction=%r, from room=%r)',
                target_level, dest, getattr(ctx.player, 'name', '?'), direction, room_no,
            )
            await ctx.send(random.choice(_BLOCKED_ROOM_MESSAGES))
            logging.debug('EXIT (blocked, no room data) direction=%r dest=%r', direction, dest)
            return

        self._leave_combat_on_move(ctx, room_no)
        ctx.player.slain_here = None    # a re_animates kill gets back up behind you
        ctx.player.fled_here  = None    # and one you scared off comes back

        from spells.charm import try_charm_join_offer
        await try_charm_join_offer(ctx, level=level, room_no=room_no)

        # Tell the room being left which way the player went, and (below)
        # the room reached where they came from -- see room_notices.py.
        # The departure has to go out before the move and the arrival
        # after (both go by the mover's *current* room).
        #
        # A FOLLOW ME leader (guild_follow.py) moves as one group with the
        # followers: the rooms hear "Rulan leaves north, with Frodo and Sam
        # following." / "Rulan arrives from the south, with ...", plus
        # "Rulan carries Bilbo, who is unconscious." for anyone carried;
        # the leader reads "You leave north, with ...". Followers aren't
        # sent those -- they get "You follow Rulan north." and the new room
        # once the leader is in it (show_followers). They're moved first,
        # silently, so the leader's own view of the new room lists them.
        import guild_follow
        from room_notices import (arrival_line, carry_line, departure_line,
                                  flight_line, group_arrival_line, group_departure_line,
                                  leader_departure_line, notify, notify_except,
                                  you_carry_line)
        group = guild_follow.gather_group(ctx, from_level=level, from_room=int(room_no))
        await guild_follow.lose_track(ctx, group)
        # A flying Pixie: those without wings climb or follow behind
        # (flight.py), and one of them carries anyone who's unconscious.
        from flight import flight_of
        flight = flight_of(ctx)
        carrier = flight.climbers[0] if flight and flight.climbers else ctx.player
        if flight:
            await ctx.send(flight_line(direction, flight.flyers, flight.climber_names))
            carrying = carry_line(carrier, group.unconscious)
            if carrying:
                await ctx.send(carrying)
            await notify_except(ctx, [flight_line(direction, flight.flyers, flight.climber_names,
                                                  leader=ctx.player.name),
                                      carrying],
                                group.clients)
        elif group:
            for line in (leader_departure_line(direction, group.following),
                         you_carry_line(group.unconscious)):
                if line:
                    await ctx.send(line)
            await notify_except(ctx, [group_departure_line(ctx.player, direction, group.following),
                                      carry_line(ctx.player, group.unconscious)],
                                group.clients)
        else:
            await notify(ctx, departure_line(ctx.player, direction))
        guild_follow.relocate_followers(ctx, group, from_room=int(room_no),
                                        to_level=target_level, to_room=int(dest))

        async def announce_arrival():
            if group:
                await notify_except(ctx, [group_arrival_line(ctx.player, direction, group.following),
                                          carry_line(carrier, group.unconscious)],
                                    group.clients)
            else:
                await notify(ctx, arrival_line(ctx.player, direction))

        if target_level != level:
            await self._teleport_to(ctx, target_level, int(dest), message_number=message_number,
                                    engage=False)
            await announce_arrival()
            await guild_follow.show_followers(ctx, group, direction)
            await self._monster_engages(ctx)
            return

        ctx.client.room = int(dest)
        ctx.player.map_room = int(dest)
        ctx.player.unsaved_changes = True
        await announce_arrival()
        await guild_follow.show_followers(ctx, group, direction)
        from visited_rooms import mark_visited
        mark_visited(ctx.player, level, int(dest))
        logging.debug('EXIT moved to room=%r', dest)
        await self._show_room_then_encounter(ctx, level=level, room_no=int(dest))
        from encounters.desert import try_desert_sweat
        await try_desert_sweat(ctx)
        from ally_events import try_ally_find_silver
        await try_ally_find_silver(ctx)
        from wild_horse_events import try_wandering_horse_encounter
        await try_wandering_horse_encounter(ctx)
        from encounters.dwarf import maybe_relocate, try_steal
        maybe_relocate(ctx)
        await try_steal(ctx)
        from encounters.little_girl import try_encounter as try_little_girl
        await try_little_girl(ctx)
        from encounters.meteor import try_encounter as try_meteor
        await try_meteor(ctx)
        from encounters.ringwraith import try_wraith_stalks
        await try_wraith_stalks(ctx)
        from encounters.galadriel import try_encounter as try_galadriel
        await try_galadriel(ctx)
        from encounters.djinn_sighting import try_encounter as try_djinn_sighting
        await try_djinn_sighting(ctx)
        from ally_events.starvation import try_encounter as try_ally_starvation
        await try_ally_starvation(ctx)
        await self._monster_engages(ctx)

    async def _monster_engages(self, ctx: GameContext) -> None:
        """A hostile monster queued on room entry (encounters/monster.py's
        try_monster_encounter()) starts its fight -- deliberately the last
        room-entry step, see try_monster_engage()'s docstring."""
        from encounters.monster import try_monster_engage
        await try_monster_engage(ctx)

    @staticmethod
    def _room_has_flag(room, flag_prefix: str, direction: str) -> bool:
        """True if *room*'s flags include '<flag_prefix>_<direction word>'
        (e.g. flag_prefix='no_error_exit', direction='e' ->
        'no_error_exit_east'). direction must be one of n/s/e/w -- up/down
        have no directional-flag equivalent, so always returns False."""
        suffix = _DIRECTION_TO_SUFFIX.get(direction)
        if not suffix:
            return False
        return f'{flag_prefix}_{suffix}' in (getattr(room, 'flags', None) or [])

    def _vehicle_departure_flavor(self, room, direction: str, level: int, player) -> Optional[str]:
        """SPUR.MAIN.S's travel1: VEHICLE_DEPARTURE_<dir> prints "get out
        of the vehicle" flavor when leaving *room* via *direction* -- no
        item check, no failure path (the room is already water/vacuum,
        always paired with a WATER flag in practice, so leaving it is
        assumed to require having already been using the vehicle). The
        item-gated sibling (VEHICLE_EXIT_*, which CAN block the move) is
        checked earlier, in commands/movement.py's own pre-move gate --
        see _check_vehicle_exit_gate() there."""
        if not self._room_has_flag(room, 'vehicle_departure', direction):
            return None
        return ('You get out of your spacesuit..' if level >= 6
                else 'You get out of the boat..')

    def _leave_combat_on_move(self, ctx: GameContext, room_no) -> None:
        """Drop *ctx* from an active fight's attacker list when they move
        away from the room it's in (bystanders only in practice -- the
        leader's connection is occupied by CombatSession._run_loop()'s
        own prompt for the fight's duration, so it can't normally reach
        _move() mid-fight). Without this, a bystander who joined then
        walked away stays in CombatSession.attackers -- e.g. still
        getting the "monster is slain!" notice, still eligible for a
        stray-round hit -- despite no longer being in the room.
        """
        active  = getattr(self, 'active_combats', {})
        session = active.get(room_no)
        if session and not session._done.is_set() and ctx in session.attackers:
            # Same exit as flee: out of the fight, which ends (and comes out
            # of active_combats) if they were the last one in it -- a fight
            # whose leader already left otherwise lingered, leaderless and
            # unfinished, with nobody to take it over.
            session._leave_fight(ctx)
            if session._done.is_set() and active.get(room_no) is session:
                del active[room_no]

    def _hidden_exit_target(self, room, direction: str, level: int) -> int | None:
        """Guess a hidden_exit_east/west flag's target room via +/-1 adjacency.

        Fallback only, for rooms that carry the legacy hidden_exit_east/west
        flag string but have no confirmed Room.hidden_exit_east/west field
        yet (see base_classes.py). Unverified against the SPUR source -- see
        _HIDDEN_EXIT_FLAGS/_HIDDEN_EXIT_DELTA above. Confirms the candidate
        room actually exists before allowing the move (level 1's numbering
        has real gaps).
        """
        flag = _HIDDEN_EXIT_FLAGS.get(direction)
        room_flags = getattr(room, 'flags', None) or []
        if not flag or flag not in room_flags:
            return None

        candidate = int(room.number) + _HIDDEN_EXIT_DELTA[direction]
        target = self.game_map.get_room(level, candidate) if self.game_map else None
        if target:
            logging.debug('Hidden exit %r found in room %s (level %s) -> room %s (guessed)',
                          direction, room.number, level, candidate)
            return candidate

        logging.debug('Hidden exit %r found in room %s (level %s), but guessed '
                      'target room %s does not exist -- blocking the move',
                      direction, room.number, level, candidate)
        return None

    async def _teleport_to(self, ctx: GameContext, target_level: int, target_room: int,
                            *, message_number: int | None = None, engage: bool = True) -> None:
        """Move the player to a confirmed cross-level hidden-exit destination.

        Prints the room's own pre-move message (e.g. level 1 room 89's
        message #18, server/messages.json) if any, then the same "YOU HAVE
        ENTERED <level>!" banner SPUR's travel4 always shows on a level
        change (SPUR.MISC.S:457-464).

        *engage* False defers a hostile monster's attack (_monster_engages())
        to the caller -- _move() passes it so its own arrival notices print
        before the fight starts.
        """
        if message_number is not None:
            await send_message(ctx, message_number)
        ctx.player.slain_here = None    # see _move()
        ctx.player.fled_here  = None
        ctx.player.map_level = target_level
        try:
            ctx.client.map_level = target_level
        except Exception:
            pass
        ctx.client.room = target_room
        ctx.player.map_room = target_room
        ctx.player.unsaved_changes = True
        from visited_rooms import mark_visited
        mark_visited(ctx.player, target_level, target_room)
        from shoppe.elevator import level_name
        name = level_name(target_level)
        if name:
            await ctx.send(f'You have entered {name}!')
        logging.debug('Cross-level hidden exit -> level=%s room=%s', target_level, target_room)
        await self._show_room_then_encounter(ctx, level=target_level, room_no=target_room)
        from encounters.desert import try_desert_sweat
        await try_desert_sweat(ctx)
        from ally_events import try_ally_find_silver
        await try_ally_find_silver(ctx)
        from wild_horse_events import try_wandering_horse_encounter
        await try_wandering_horse_encounter(ctx)
        from encounters.dwarf import maybe_relocate, try_steal
        maybe_relocate(ctx)
        await try_steal(ctx)
        from encounters.little_girl import try_encounter as try_little_girl
        await try_little_girl(ctx)
        from encounters.meteor import try_encounter as try_meteor
        await try_meteor(ctx)
        from encounters.ringwraith import try_wraith_stalks
        await try_wraith_stalks(ctx)
        from encounters.galadriel import try_encounter as try_galadriel
        await try_galadriel(ctx)
        from encounters.djinn_sighting import try_encounter as try_djinn_sighting
        await try_djinn_sighting(ctx)
        from ally_events.starvation import try_encounter as try_ally_starvation
        await try_ally_starvation(ctx)
        if engage:
            await self._monster_engages(ctx)

    # -----------------------------------------------------------------------
    # Broadcast
    # -----------------------------------------------------------------------

    @staticmethod
    async def _graceful_close(writer) -> None:
        """Flush pending writes and close the write-side of the socket.

        Calling writer.close() immediately after a send() can race with the
        client reading the last message: if there is still unread data in the
        receive buffer the OS may send RST instead of FIN, discarding data in
        the send buffer before the client sees it.  Draining then waiting for
        the close to complete gives the TCP stack time to deliver the farewell
        message before tearing down the connection.
        """
        try:
            await writer.drain()
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass

    async def broadcast(self, sender_addr, message_obj) -> None:
        """Send a Message to all clients except the sender."""
        for addr, client in list(self.clients.items()):
            if addr == sender_addr:
                continue
            # Prefer sending via the client's own ctx if available
            client_ctx = getattr(client, 'ctx', None)
            if client_ctx:
                await client_ctx.send(message_obj.lines)
            else:
                w = getattr(client, 'writer', None)
                if w:
                    await self.send_message(w, message_obj)

    # -----------------------------------------------------------------------
    # Player death
    # -----------------------------------------------------------------------

    async def _player_dies(self, ctx: GameContext) -> None:
        """Handle player death: send messages, strip penalties, respawn at room 1.

        Mirrors SPUR's DIE routine: player keeps their character but loses
        silver in hand and is returned to the starting room with minimum HP.
        Poison and disease are cleared (death cures everything).
        The game loop continues after this returns — no disconnect.
        """
        logging.debug('ENTER hp=%r', getattr(ctx.player, 'hit_points', '?'))
        player = ctx.player

        await ctx.send([
            '',
            '|red|* * * Y O U   H A V E   D I E D * * *|reset|',
            '',
        ])
        # Set by combat/engine.py's _player_dies(). Every other death
        # (poison, starvation, a curse...) says so just above.
        killed_by = getattr(ctx, 'killed_by', None)
        if isinstance(killed_by, str):
            await ctx.send(f'You were killed by {killed_by}.')
        ctx.killed_by = None

        # Lose all silver carried in hand (SPUR death penalty).
        try:
            from base_classes import PlayerMoneyTypes
            lost = player.get_silver(PlayerMoneyTypes.IN_HAND)
            if lost:
                player.set_silver_absolute(PlayerMoneyTypes.IN_HAND, 0)
                await ctx.send(f'You lost {lost:,} silver.')
        except Exception:
            logging.exception('could not strip silver')

        # Death cures poison and disease.
        from survival import cure_disease, cure_poison
        cure_poison(player)
        cure_disease(player)

        # Revive with minimum HP and full food/drink.
        player.hit_points = 10
        player.food       = 20
        player.drink      = 20

        # Respawn at room 1 -- the room left and the room reached hear about
        # it (room_notices.py).
        from room_notices import notify, who
        await notify(ctx, f"{who(player)}'s body fades away.")
        # Always level 1: room 1 of any other level isn't the entrance, and
        # its monsters are too much for somebody with 10 hit points.
        player.slain_here = None    # see _move()
        player.fled_here  = None
        player.map_level  = 1
        ctx.client.map_level = 1
        player.map_room   = 1
        ctx.client.room   = 1
        await notify(ctx, f'{who(player)} staggers in, confused but alive.')
        # GuestPlayer has no map_level (or anything else persistence-related)
        # -- confirmed via audit 2026-08-19 that this crashed the whole
        # connection for any guest who died in combat, same bug class as
        # _maybe_offer_help's ctx.player.is_expert (called outside
        # command_processor.py's try/except, from _game_loop's own direct
        # call chain). _player_quit uses this same isinstance guard already.
        if not isinstance(player, GuestPlayer):
            player.unsaved_changes = True
            from visited_rooms import mark_visited
            mark_visited(player, player.map_level, 1)

        # Stop here, or the new room's description scrolls the death off the
        # screen: an alpha tester never noticed what hit them. Everything
        # above is already done, in case they disconnect at this prompt.
        await ctx.prompt(f'Press {player.return_key}')

        await ctx.send('You wake up at the entrance, confused but alive.')
        logging.debug('EXIT (respawned at room 1)')
        await self._show_room(ctx)

    # -----------------------------------------------------------------------
    # Player quit
    # -----------------------------------------------------------------------

    async def _player_quit(self, ctx: GameContext) -> None:
        """Save player state and clean up on quit or disconnect."""
        logging.debug('ENTER hp=%r', getattr(ctx.player, 'hit_points', '?'))
        player = ctx.player
        # Out of any fight they'd joined as a bystander (a leader's own
        # round loop already took them out on disconnect).
        self._leave_combat_on_move(ctx, getattr(ctx.client, 'room', None))
        if player and not isinstance(player, GuestPlayer):
            try:
                # Sync room from client to player as a safety net in case any
                # movement path forgot to update player.map_room directly.
                current_room = getattr(ctx.client, 'room', None)
                if current_room is not None:
                    player.map_room = int(current_room)
                    from visited_rooms import mark_visited
                    mark_visited(player, player.map_level, player.map_room)
                player.unsaved_changes = True
                player.save(force=True)
                logging.info('player saved on quit')
            except Exception:
                logging.exception('failed to save player on quit')
        logging.debug('EXIT')

    async def graceful_shutdown(self) -> None:
        """SIGINT/SIGTERM handler (see __main__'s add_signal_handler calls):
        notify every logged-in player and save their state before the
        process exits.

        Ryan asked whether SIGKILL saves connected players -- it can't:
        SIGKILL terminates the process immediately at the OS level with no
        opportunity for any userspace code (Python, C, anything) to run,
        so there is no signal handler this or any process could install
        to catch it. This only covers SIGINT (Ctrl-C, what actually stops
        the server in normal use -- see tools/ or the sysop's own
        `screen`/shell workflow) and SIGTERM (`kill <pid>` with no flags,
        systemd/docker's default stop signal) -- both of which the OS
        delivers as an ordinary catchable signal, unlike SIGKILL.

        Every accepted connection gets explicitly closed here too, not
        just authenticated players -- __main__'s _run() cancels the
        listening task right after this returns, which exits start()'s
        `async with json_server, petscii_server:` block. That block's
        __aexit__ awaits Server.wait_closed(), which (per its own
        docstring) blocks until *every* accepted connection has actually
        dropped -- cancelling the listener never touches the separate
        per-connection handler tasks asyncio.start_server() spawned, so
        a connection sitting idle at a prompt (even just the login/
        terminal-negotiation screen, not yet an authenticated player)
        would otherwise block the whole process from ever exiting.
        Confirmed live: a stuck server sat for 39+ minutes after this
        method's own per-player loop had already finished, with no
        "Server shut down." log line ever appearing, until the
        connection was forced closed.
        """
        logging.info('graceful_shutdown: saving %d connected player(s)', len(self.clients))
        for addr, client in list(self.clients.items()):
            ctx = getattr(client, 'ctx', None)
            if not ctx:
                continue
            player = getattr(ctx, 'player', None)
            if not player or isinstance(player, GuestPlayer):
                self._close_connection(ctx, addr)
                continue
            name = getattr(player, 'name', 'Adventurer')

            # ctx.send()'s writer.drain() has no timeout of its own -- a
            # stalled/half-dead connection (peer stopped reading, network
            # dropped without a clean FIN/RST) would otherwise block
            # forever right here, wedging every *other* player's save
            # behind this one and never letting the process exit at all.
            # Bounded per-send timeouts keep the notify best-effort while
            # guaranteeing this loop always finishes; the actual save
            # below always still runs even if both notifies time out --
            # saving state matters more than delivering the notice.
            editor = getattr(getattr(ctx, 'client', None), 'active_editor', None)
            if editor is not None:
                try:
                    from text_editor import save_recovery_file
                    recovery_path = save_recovery_file(ctx, editor)
                    await asyncio.wait_for(ctx.send(
                        f'Your in-progress text has been saved to a temporary '
                        f'file ({recovery_path.name}) so it is not lost.'),
                        timeout=GRACEFUL_SHUTDOWN_SEND_TIMEOUT)
                except asyncio.TimeoutError:
                    logging.warning(
                        'graceful_shutdown: timed out notifying %s about their saved '
                        'editor buffer (connection unresponsive)', name)
                except Exception:
                    logging.exception(
                        'graceful_shutdown: failed to save in-progress editor buffer for %s', name)
            try:
                await asyncio.wait_for(
                    ctx.send(f'Emergency shutdown -- saving {name}. Bye.'),
                    timeout=GRACEFUL_SHUTDOWN_SEND_TIMEOUT)
            except asyncio.TimeoutError:
                logging.warning(
                    'graceful_shutdown: timed out notifying %s (connection unresponsive)', name)
            except Exception:
                logging.exception('graceful_shutdown: failed to notify %s', name)
            await self._player_quit(ctx)
            self._close_connection(ctx, addr)

    def _close_connection(self, ctx: GameContext, addr) -> None:
        """Close one connection's transport -- see graceful_shutdown()'s
        own docstring for why this must happen for *every* client, not
        just authenticated ones."""
        writer = getattr(ctx, 'writer', None)
        if writer is None:
            return
        try:
            writer.close()
        except Exception:
            logging.exception('graceful_shutdown: failed to close connection for %s', addr)

    # -----------------------------------------------------------------------
    # Server startup
    # -----------------------------------------------------------------------

    async def start(self) -> None:
        """Start both the JSON and PETSCII listeners."""
        try:
            json_server = await asyncio.start_server(
                self.handle_connection, self.host, self.port)
            petscii_server = await asyncio.start_server(
                self.handle_connection, self.host, self.petscii_port)
        except OSError:
            logging.exception('Failed to bind server')
            return

        # Exposed so callers/tests can discover the bound port (self.port may
        # be 0 for an ephemeral port) via self.server.sockets[0].getsockname().
        self.server         = json_server
        self.petscii_server = petscii_server

        logging.info('JSON server listening on %s:%d', self.host, self.port)
        logging.info('PETSCII server listening on %s:%d',
                     self.host, self.petscii_port)

        async with json_server, petscii_server:
            await asyncio.gather(
                json_server.serve_forever(),
                petscii_server.serve_forever(),
            )


# ---------------------------------------------------------------------------
# Entry point
async def run_until_stopped(server: 'Server', test_time: float = 0.0) -> None:
    """Run *server* until SIGINT/SIGTERM (graceful_shutdown() first) or
    until start() returns on its own.

    Shared by simple_server.py's own __main__ and run_server.py (what the
    live `tada` screen session actually runs) -- run_server.py used to do
    a bare asyncio.run(server.start()), so Ctrl-C only cancelled the main
    task: no shutdown notice, no graceful save, and start()'s
    wait_closed() then sat waiting for every idle connection to drop on
    its own (seen live 2026-10-07, a restart stalled minutes on one
    player idle 11h).

    test_time > 0 runs for that many seconds and exits (CI/diagnostics).
    """
    task = asyncio.create_task(server.start())

    if test_time > 0:
        await asyncio.sleep(test_time)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        return

    # SIGINT (Ctrl-C) / SIGTERM (`kill <pid>`, systemd/docker stop) --
    # registered on the running loop so graceful_shutdown() can still
    # await things (send to clients, save players) before the process
    # exits. This replaces the old bare `except KeyboardInterrupt`
    # below, which fired only *after* asyncio.run() had already torn
    # the loop down -- too late to await anything. See
    # Server.graceful_shutdown()'s own docstring for why SIGKILL can't
    # be handled this way (or any way).
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    installed = []
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
            installed.append(sig)
        except NotImplementedError:
            # Windows: add_signal_handler isn't supported. Ctrl-C
            # still raises KeyboardInterrupt the old way in that case
            # (see the bare except below) -- just without a graceful
            # save, same as before this feature existed.
            pass

    try:
        stop_waiter = asyncio.create_task(stop_event.wait())
        done, pending = await asyncio.wait(
            {task, stop_waiter}, return_when=asyncio.FIRST_COMPLETED)

        if stop_waiter in done and not task.done():
            await server.graceful_shutdown()
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        else:
            stop_waiter.cancel()
    finally:
        for sig in installed:
            loop.remove_signal_handler(sig)


# ---------------------------------------------------------------------------

if __name__ == '__main__':
    import argparse

    from config import config as server_config

    parser = argparse.ArgumentParser(description='TADA server')
    # Defaults come from server_config.json (config.py's ServerConfig,
    # editable via the in-game CONFIG command or setup/server_setup.py)
    # rather than the DEFAULT_PORT/PETSCII_PORT module constants directly,
    # so a sysop's saved ansi_port/petscii_port/host actually takes effect on
    # the next restart; --host/--port/--petscii-port still override for one run.
    parser.add_argument('--host',         default=server_config.host)
    parser.add_argument('--port',         type=int, default=server_config.ansi_port)
    parser.add_argument('--petscii-port', type=int, default=server_config.petscii_port,
                        dest='petscii_port')
    parser.add_argument('--test-time',    type=float, default=0.0,
                        help='If >0, run the server for this many seconds and exit (useful for CI/diagnostics)')
    args = parser.parse_args()

    logging.basicConfig(
        level  = logging.DEBUG,
        format = '%(asctime)s | %(levelname)-8s | %(player)-16s | %(module)s.%(funcName)s: %(message)s',
        force  = True,   # override any basicConfig() called by imported modules
    )
    logging.getLogger().handlers[0].addFilter(_PlayerFilter())

    server = Server(args.host, args.port, args.petscii_port)

    try:
        asyncio.run(run_until_stopped(server, test_time=args.test_time))
    except (KeyboardInterrupt, BrokenPipeError):
        pass
    logging.info('Server shut down.')
