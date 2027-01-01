#!/bin/env python3
"""
network_context.py

Context objects passed to all commands and editor functions.

Hierarchy:
    BaseContext          — interface only: send(), send_room(), prompt()
        TerminalContext  — local terminal (print/input), in terminal_context.py
        NetworkContext   — JSON wire protocol (Python client, web client)
            PETSCIINetworkContext  — raw bytes (Commodore 64/128 client)

All subclasses satisfy the same interface so game code never needs to know
which transport it is talking to.

Import order (no circular imports):
    net_common           <- no TADA imports
    net_client           <- net_common only
    formatting           <- no TADA imports
    terminal             <- formatting
    terminal_context     <- formatting, terminal
    context              <- net_common, net_client, formatting, terminal
                           (TYPE_CHECKING only: simple_server)
    simple_server        <- context, net_common, net_client, terminal, ...
"""

import asyncio
import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import net_common as nc
from flags import PlayerFlags
from formatting import (
    format_lines, codec_for_settings, flatten_send_args,
    ansi_encode_lines, petscii_encode_lines, ANSICodec, PlainCodec,
)
from player import Player

if TYPE_CHECKING:
    # These are only needed for type annotations, never at runtime.
    # Keeping them here breaks the circular import:
    #   simple_server -> context -> simple_server
    from simple_server import Server
    from net_client import Client


# ---------------------------------------------------------------------------
# GuestPlayer — pre-login stand-in
# ---------------------------------------------------------------------------

class GuestPlayer(Player):
    """
    A player who hasn't authenticated (or never will). A real, fully
    populated Player -- rolled stats, starting silver, a working
    Inventory/Party/flags, see Player.__init__'s "not loaded" branch --
    rather than an unrelated stub with a handful of hand-picked
    attributes. That used to mean every command needing its own
    defensive getattr/hasattr guard against whatever GuestPlayer hadn't
    bothered to define, and still crashed repeatedly in practice
    (is_expert, map_level, party, record_item_pickup/record_ration_pickup,
    ... found live 2026-08-19) whenever a new code path reached one it
    didn't have.

    Never gets an `id` (see __init__ below) -- Player.save() no-ops
    whenever self.id is None (player.py:1090-1092), so nothing a guest
    does is ever written to disk, matching "Your session will not be
    saved." to the player. Ryan's call: persistence is naturally a
    per-Player-instance thing once GuestPlayer IS a Player, so there's
    no need to separately block things like item pickup for guests any
    more -- whatever they do just lives as long as this object does
    (the connection) and is discarded on disconnect like everything
    else about a guest.
    """
    def __init__(self):
        super().__init__(name='Guest')

    def __str__(self):
        return f'{self.name} <Guest>'


# ---------------------------------------------------------------------------
# BaseContext — shared interface
# ---------------------------------------------------------------------------

class BaseContext:
    """
    Abstract base defining the interface all context objects must provide.
    Game code should type-hint against BaseContext (or GameContext for
    server-side code that needs server/client access).
    """

    # Set once the player is leaving -- a JSON client's Mode.bye message,
    # or QUIT confirmed from inside a fight (combat/engine.py). From then
    # on every prompt() returns None, the same as a dropped connection, so
    # whatever loop is waiting on input (a fight, a menu, the main command
    # loop) unwinds and Server._game_loop() reaches _player_quit() to save.
    # Deliberately a plain class attribute, not annotated: GameContext is a
    # dataclass, and this shouldn't become one of its fields.
    closing = False

    # A command typed at a fight's prompt after somebody else had already
    # finished the fight (combat/engine.py). The main command loop runs it
    # next, instead of asking for one. A plain class attribute, like closing.
    typed_ahead = None

    async def send(self, *lines) -> None:
        """Send lines to the player, paginating automatically if they exceed screen height."""
        raise NotImplementedError

    async def send_room(self, *lines, exclude_self: bool = False) -> None:
        raise NotImplementedError

    async def prompt(self,
                     prompt_text:    str            = '',
                     preamble_lines: list[str] | None = None) -> str:
        raise NotImplementedError

    async def flush_turn(self, *, paginate: bool = True) -> None:
        """Emit any output buffered during the current turn. No-op by
        default; GameContext overrides it to make the combined-output
        "-- More --" pagination decision. Safe to call on any context so
        the server loop needn't special-case the transport."""
        return None

    def _pop_pending_pages(self) -> list[str]:
        """Pop and format any pages queued while this player was busy (in
        combat -- see commands/messaging.py's is_in_combat() and
        commands/page.py). Called at the top of prompt() in both
        GameContext and PETSCIINetworkContext so queued pages surface with
        the next prompt instead of interrupting mid-exchange."""
        pending = getattr(self.player, 'pending_pages', None)
        if not pending:
            return []
        lines = [f'[PAGE] {msg}' for msg in pending]
        pending.clear()
        return lines


# ---------------------------------------------------------------------------
# GameContext — JSON wire protocol
# ---------------------------------------------------------------------------

@dataclass
class GameContext(BaseContext):
    """
    Context for a connected player using the JSON wire protocol.
    Used by Python clients, web clients, and ANSI terminals that
    speak the TADA JSON Message format.

    Attributes:
        player:  Player object (or GuestPlayer before login)
        reader:  asyncio.StreamReader
        writer:  asyncio.StreamWriter
        server:  Server instance  (type-checked only, no runtime import)
        client:  Client object    (type-checked only, no runtime import)
    """
    player: 'Player | GuestPlayer'
    reader: object      # asyncio.StreamReader
    writer: object      # asyncio.StreamWriter
    server: 'Server'    # no runtime import — see TYPE_CHECKING above
    client: 'Client'    # no runtime import — see TYPE_CHECKING above

    _prompt: str = field(default='> ', repr=False)

    # A flight.Flight, only while a FLY command is moving the player.
    flying = None

    # --- Per-turn output buffering (see flush_turn) -----------------------
    # send() accumulates a turn's output here instead of sending each call
    # immediately, so the "-- More --" pagination decision is made once
    # against the cumulative total rather than per send() call. See
    # ALPHA_TESTERS.md, "More Prompt doesn't trigger when output is split
    # across separate send() calls".
    #
    # Plain class attributes rather than dataclass fields on purpose: a few
    # tests build a context via GameContext.__new__() without running
    # __init__, and prompt()/send() must still work then (buffer just stays
    # inert). _turn_buffer is lazily replaced with a per-instance list on
    # first use, so the None default is never mutated.
    _turn_buffer = None
    _in_turn     = False   # armed by prompt() while a command runs
    _paginating  = False   # guard: _paginate()'s own prompts don't re-buffer
    _buffering_enabled = False   # set True once in the game loop; login/negotiation
                                 # output keeps its old immediate-send behavior
                                 # (it has its own e2e pagination-drain helpers)

    # -----------------------------------------------------------------------
    # Core I/O
    # -----------------------------------------------------------------------

    async def send(self, *lines, flush: bool = False) -> None:
        """
        Format and send text to this player over the JSON wire.
        Lines are word-wrapped and bracket-highlighted for this player's
        terminal settings before being packed into a Message.
        Automatically paginates when output exceeds the player's screen height.

        While a command is running (self._in_turn, armed by prompt()) the
        formatted lines are appended to a per-turn buffer instead of being
        sent right away; the buffer is flushed -- and the pagination
        decision made against its cumulative length -- at the next prompt()
        or an explicit flush_turn(). Pass flush=True to force this call
        (and anything already buffered) out immediately, e.g. for a
        long-running command that wants incremental output while it runs.
        """
        from formatting import (
            format_lines, codec_for_settings, flatten_send_args,
            ansi_encode_lines, plain_encode_lines, petscii_encode_lines, ANSICodec, PlainCodec,
        )
        from tada_utilities import substitute_tokens
        raw = [substitute_tokens(line, self.player) for line in flatten_send_args(*lines)]
        codec = codec_for_settings(self.player.client_settings)
        formatted = format_lines(raw, self.player.client_settings, codec)
        if isinstance(codec, ANSICodec):
            formatted = ansi_encode_lines(formatted, reset_color=codec.reset(),
                                          command_color=codec.command_color)
        elif isinstance(codec, PlainCodec):
            formatted = plain_encode_lines(formatted)

        if self._in_turn and not self._paginating:
            if self._turn_buffer is None:
                self._turn_buffer = []
            self._turn_buffer.extend(formatted)
            if flush:
                await self.flush_turn()
            return
        await self._emit(formatted)

    async def _emit(self, formatted: list[str]) -> None:
        """Send formatted lines now, paginating if they exceed a screenful
        and More Prompt is on. The single choke point both send() (when not
        buffering) and flush_turn() funnel through."""
        page_size = max(1, self.player.client_settings.screen_rows - 1)
        if self._wants_pagination(formatted, page_size):
            await self._paginate(formatted, page_size)
        else:
            await self._send_formatted(formatted)

    async def flush_turn(self, *, paginate: bool = True) -> None:
        """Emit everything send() buffered during this turn as one combined
        block, so the "-- More --" pagination decision is made against the
        cumulative total instead of per send() call (ALPHA_TESTERS.md:
        "More Prompt doesn't trigger when output is split across separate
        send() calls").

        Called at the natural end-of-turn points: the top of prompt(), and
        explicitly after each command dispatch in simple_server's login /
        game loops. paginate=False drains the buffer without ever showing a
        More prompt -- used on the disconnect path, where blocking for a
        keypress on a closing socket makes no sense.
        """
        if not self._turn_buffer:
            return
        buf, self._turn_buffer = self._turn_buffer, []
        if paginate:
            await self._emit(buf)
        else:
            await self._send_formatted(buf)

    def _wants_pagination(self, formatted: list[str], page_size: int) -> bool:
        """Whether output should pause between screenfuls (PlayerFlags.MORE_PROMPT)
        instead of being sent all at once regardless of length."""
        return (
            len(formatted) > page_size
            and self.player.query_flag(PlayerFlags.MORE_PROMPT)
        )

    async def _send_formatted(self, formatted: list[str]) -> None:
        """Send pre-formatted lines over the JSON wire without pagination.

        A leading blank line separates this output from the player's typed
        command echoed at the previous prompt, so the transcript doesn't
        run the two together.
        """
        if formatted:
            formatted = [''] + formatted
        msg = nc.Message(
            lines=formatted,
            type=nc.MessageType.REGULAR,
            mode=nc.Mode.app,
            prompt=self._prompt,
        )
        await self.server.send_message(self.writer, msg)

    async def _paginate(self, formatted: list[str], page_size: int) -> None:
        """Send formatted lines one screenful at a time with navigation.

        Enter / empty — next page
        B or -        — previous page
        Q             — stop reading early
        """
        self._paginating = True   # our own prompt() calls below must not re-buffer or re-flush
        try:
            await self._paginate_loop(formatted, page_size)
        finally:
            self._paginating = False

    async def _paginate_loop(self, formatted: list[str], page_size: int) -> None:
        total      = len(formatted)
        total_pgs  = max(1, (total + page_size - 1) // page_size)
        idx        = 0

        while True:
            page   = formatted[idx:idx + page_size]
            await self._send_formatted(page)

            at_end  = idx + len(page) >= total
            cur_pg  = (idx // page_size) + 1
            label   = 'End' if at_end else 'More'

            # Non-experts get a '[?=help]' hint pointing at the keystroke
            # listing below; experts already know the keys, so it's
            # dropped to keep the prompt inside the C64's 40 columns.
            status = f'-- {label} [{cur_pg}/{total_pgs}]'
            if not self.player.is_expert:
                status += ' [?=help]'
            status += ' --'

            opts: list[str] = []
            if not at_end:
                opts.append(f'{self.player.return_key} = Continue')
            if idx > 0:
                opts.append('B/- = Back a page')
            opts.append('Q = Quit')

            while True:
                ui = await self.prompt(status)
                if ui is None:
                    return
                ui = ui.lower().strip()
                if ui != '?':
                    break
                await self._send_formatted([', '.join(opts)])

            if ui == 'q':
                return
            elif ui in ('b', '-') and idx > 0:
                idx = max(0, idx - page_size)
            elif at_end:
                return
            else:
                idx += page_size

    async def send_room(self, *lines, exclude_self: bool = False) -> None:
        """Send text to all players in the same room via each recipient's ctx.

        Dispatching through ctx.send() ensures each client gets the right
        encoding (JSON for ANSI clients, raw PETSCII bytes for C64 clients).
        Same room means same level and same virtual area too -- room
        numbers repeat on every level, and the Shoppe shares its room
        number with the lobby above it (see room_notices.location_of()).
        """
        from room_notices import location_of
        here = (int(getattr(self.player, 'map_level', 1) or 1),
                getattr(self.client, 'room', None),
                location_of(self.client)[2])       # the virtual area, if any
        for addr, other_client in self.server.clients.items():
            if exclude_self and other_client is self.client:
                continue
            if location_of(other_client) != here:
                continue
            other_ctx = getattr(other_client, 'ctx', None)
            if other_ctx:
                await other_ctx.send(*lines)

    async def prompt(self,
                     prompt_text:    str            = '',
                     preamble_lines: str| list[str] | None = None) -> str:
        """
        Send optional preamble + a prompt, then await a single-line
        JSON response. Returns the stripped response string.
        """
        import datetime
        from net_common import from_jsonb
        from formatting import format_player_time

        if self.closing:
            return None

        pending = self._pop_pending_pages()
        if pending:
            preamble_lines = pending + list(preamble_lines or [])

        if preamble_lines:
            await self.send(preamble_lines)

        # End of the previous turn: flush its buffered output (deciding
        # pagination against the cumulative total) and disarm buffering
        # while we block for input, so out-of-band sends from other players
        # (say/page/wall) still reach this client immediately. _paginate()'s
        # own prompt() calls set self._paginating and skip all of this.
        if not self._paginating:
            await self.flush_turn()
            self._in_turn = False

        from tada_utilities import substitute_tokens
        prompt_text = substitute_tokens(prompt_text, self.player)

        if self.player.query_flag(PlayerFlags.HOURGLASS):
            clock = format_player_time(datetime.datetime.now(), self.player)
            prompt_text = f"[{clock}] {prompt_text}"
        msg = nc.Message(lines=[], prompt=f"{prompt_text}> " or '> ')
        await self.server.send_message(self.writer, msg)

        try:
            raw = await self.reader.readline()
            if not raw:
                return None     # EOF — client disconnected cleanly
            obj = from_jsonb(raw)
            if isinstance(obj, dict) and obj.get('mode') == 'bye':
                # The client is leaving (client.py sends this on quit). It
                # used to be read as an ordinary empty answer -- harmless at
                # the main prompt (blank input is skipped), but mid-fight a
                # blank answer means Attack, so a quitting player swung
                # once more on their way out.
                self.closing = True
                return None
            if isinstance(obj, dict):
                lines = obj.get('lines')
                if isinstance(lines, list) and lines:
                    text = str(lines[0]).strip()
                else:
                    text = str(obj.get('text', '')).strip()
            else:
                text = ''
        except asyncio.IncompleteReadError:
            return None         # EOF mid-stream — client dropped
        except Exception:
            logging.exception('GameContext.prompt: error reading response')
            return None         # treat unrecoverable errors as disconnect

        # Got real input: arm buffering so the resulting command's send()
        # calls accumulate into one screenful-aware block. Only in the game
        # loop -- login/negotiation output streams immediately as before.
        if not self._paginating and self._buffering_enabled:
            self._in_turn = True
        return text

    # -----------------------------------------------------------------------
    # Helpers
    # -----------------------------------------------------------------------

    def set_prompt(self, text: str) -> None:
        """Update the prompt string appended to each send()."""
        self._prompt = text

    @classmethod
    def for_guest(cls, reader, writer, server, client) -> 'GameContext':
        """
        Create a GameContext with a GuestPlayer stub for the pre-login phase.
        Replace ctx.player with a real Player after authentication.
        """
        return cls(
            player = GuestPlayer(),
            reader = reader,
            writer = writer,
            server = server,
            client = client,
        )


# ---------------------------------------------------------------------------
# PETSCII input helpers
# ---------------------------------------------------------------------------

def _petscii_input_to_ascii(data: bytes) -> str:
    """Convert raw PETSCII keyboard bytes to an ASCII string.

    cbmcodecs2 maps 0x41-0x5A to lowercase letters in petscii_c64en_lc,
    which is correct for display but wrong for keyboard input (the C64
    unshifted keys always send 0x41-0x5A regardless of charset mode).
    This function handles the six relevant ranges:
      0x20-0x5A  space, punctuation, digits, and unshifted A-Z
      0x5E       up-arrow key (the '^' printed on that keycap) -> '^'
      0x61-0x7A  a-z (shifted in uppercase charset / unshifted in some modes)
      0xA0       Shift+Space -> '_' (underscore). This is the real,
                 unmodified KERNAL keyboard-decode table's own value for
                 that key combo -- verified via py65 disassembly of this
                 project's actual kernal-901246-01.bin: matrix position
                 60 (the space bar) is $20 in the unshifted table
                 ($EB81+60) and $A0 in the shift table ($EBC2+60), no
                 client-side keyboard-table patch needed. See
                 assembly-language/client/keyboard.asm for the verified
                 table addresses/offsets. The back-arrow key ($5F, '←')
                 deliberately does NOT mean underscore -- that glyph is
                 reserved for the map/overview display's directional
                 arrows (Ryan's call), so it's left unhandled/discarded
                 here like any other unmapped control/graphics byte.
      0xC1-0xDA  A-Z shifted in lowercase charset (0xC1 = 'A', 0xDA = 'Z')
      0xDD       Shift+'-' -> '|'. Verified the same way as 0xA0 above --
                 py65 disassembly of kernal-901246-01.bin: matrix position
                 43 (the '-' key) is $2D in the unshifted table ($EB81+43)
                 and $DD in the shift table ($EBC2+43). Conveniently the
                 exact same byte formatting.py's _PETSCII_RAW_BYTE_OVERRIDES
                 sends back out for '|' (the box-drawing vertical bar,
                 '│') -- input and output round-trip through the identical
                 wire byte. Before this branch existed, 0xDD fell through
                 every case here undetected: 'say "|"'/'say "||"' silently
                 became 'say ""' server-side (empty message, "Say what?"),
                 and mid-message pipes vanished outright, well before
                 petscii_encode() or say.py's escape handling ever saw
                 them -- confirmed live 9/19/26.
    Everything else (control codes, graphics) is discarded. 0x5E is
    outside 0x20-0x40 because cbmcodecs2 decodes it to the UPWARDS ARROW
    glyph (U+2191), not '^' -- see formatting.py's
    _PETSCII_RAW_BYTE_OVERRIDES for the matching server -> C64 direction
    of the '^' mapping (the '_' output direction uses raw wire byte
    0xE4, which round-trips through CHROUT to screen code 0x64 -- the
    real underline-ish glyph -- not 0x64 itself; screen codes and
    PETSCII/CHROUT transmission codes are different numbering spaces for
    the same glyph).

    NOTE: two earlier versions of this function got the input byte for
    underscore wrong in two different ways: first raw byte 0x64
    (mistakenly labeled "Commodore+@"), which collided with plain
    lowercase 'd' and broke typing 'd' on the Gadget client; then the
    back-arrow key (0x5F), which works but claims a glyph/key needed
    elsewhere for map-overview arrows. Shift+Space (0xA0) has neither
    problem and needs no client-side change at all.
    """
    chars = []
    for b in data:
        if 0x20 <= b <= 0x40:          # space, punctuation, digits
            chars.append(chr(b))
        elif 0x41 <= b <= 0x5A:        # unshifted letter keys → lowercase a-z
            chars.append(chr(b + 0x20))
        elif b == 0x5E:                # up-arrow key
            chars.append('^')
        elif b == 0xA0:                # Shift+Space
            chars.append('_')
        elif b == 0xDD:                # Shift+'-'
            chars.append('|')
        elif 0x61 <= b <= 0x7A:        # a-z (some terminal modes)
            chars.append(chr(b))
        elif 0xC1 <= b <= 0xDA:        # shifted A-Z in lowercase charset → uppercase
            chars.append(chr(b - 0x80))
    return ''.join(chars)


# ---------------------------------------------------------------------------
# PETSCIINetworkContext — raw bytes for Commodore clients
# ---------------------------------------------------------------------------

class PETSCIINetworkContext(GameContext):
    """
    GameContext variant for Commodore 64/128 clients.

    Sends raw PETSCII bytes directly instead of JSON Message objects.
    |token| color sequences are spliced in as raw control bytes;
    text is encoded via cbmcodecs2.
    """

    LINE_ENDING: bytes = b'\r'          # Commodore CR
    CODEC_NAME:  str   = 'petscii_c64en_lc'
    _status_clock_shown = False     # prompt() sent a non-empty Hourglass
                                    # clock stream that hasn't been cleared

    async def send(self, *lines, flush: bool = False) -> None:
        """Encode and send as raw PETSCII bytes — no JSON envelope.
        Automatically paginates when output exceeds the player's screen height.

        Like GameContext.send(): buffers into the per-turn buffer while a
        command runs (see flush_turn); flush=True forces it out now."""
        from formatting import codec_for_settings
        from tada_utilities import substitute_tokens
        raw       = [substitute_tokens(line, self.player) for line in flatten_send_args(*lines)]
        codec     = codec_for_settings(self.player.client_settings)
        formatted = format_lines(raw, self.player.client_settings, codec)

        if self._in_turn and not self._paginating:
            if self._turn_buffer is None:
                self._turn_buffer = []
            self._turn_buffer.extend(formatted)
            if flush:
                await self.flush_turn()
            return
        await self._emit(formatted)

    def _text_codec_name(self) -> str:
        """Codec name for encoding this player's outgoing text.

        A real Commodore connection normally wants CODEC_NAME
        ('petscii_c64en_lc', translating characters to actual C64 screen
        codes). But a player who's set Translation.ASCII via PREFS wants
        literal ASCII bytes instead -- the whole point of that choice is
        receiving plain ASCII despite being on Commodore hardware, not
        PETSCII-transliterated text with the color codes merely stripped.
        Python's builtin 'ascii' codec (also used by petscii_encode's own
        no-cbmcodecs2 fallback) does exactly that.
        """
        from terminal import Translation
        if self.player.client_settings.translation == Translation.ASCII:
            return 'ascii'
        return self.CODEC_NAME

    def _line_ending_bytes(self) -> bytes:
        """Player's PREFS 'L' (Line Ending) choice, encoded to bytes -- falls
        back to LINE_ENDING (Commodore CR) if unset/unencodable, e.g. a
        GuestPlayer stub that hasn't gone through client_settings setup."""
        raw = getattr(self.player.client_settings, 'line_ending', None)
        if not raw:
            return self.LINE_ENDING
        try:
            return raw.encode('ascii')
        except (AttributeError, UnicodeEncodeError):
            return self.LINE_ENDING

    async def _send_formatted(self, formatted: list[str]) -> None:
        """Send pre-formatted lines as raw PETSCII bytes without pagination."""
        from formatting import codec_for_settings, PETSCIICodec, plain_encode_lines
        codec = codec_for_settings(self.player.client_settings)
        reset_color = codec.reset_color if isinstance(codec, PETSCIICodec) else None
        command_color = codec.command_color if isinstance(codec, PETSCIICodec) else None
        codec_name = self._text_codec_name()
        if codec_name == 'ascii':
            # petscii_encode() always interprets surviving |token| color
            # markup into raw PETSCII control bytes (0x1C, 0x92, ...) --
            # PlainCodec only blanks the [bracket]-highlight path via
            # format_lines(), not explicit |red|/|reset| tokens. Strip
            # those here too, or ASCII translation would still leak
            # non-ASCII control bytes into otherwise-plain text.
            formatted = plain_encode_lines(formatted)
        encoded = petscii_encode_lines(formatted,
                                       codec_name      = codec_name,
                                       line_ending     = self._line_ending_bytes(),
                                       screen_columns  = self.player.client_settings.screen_columns,
                                       reset_color     = reset_color,
                                       command_color   = command_color,
                                       apply_overrides = codec_name != 'ascii')
        try:
            self.writer.write(encoded)
            await self.writer.drain()
        except Exception:
            logging.exception('PETSCIINetworkContext._send_formatted: write error')

    async def send_raw(self, data: bytes) -> None:
        """Write *data* straight to the socket -- no PETSCII encoding, no
        line formatting, no pagination. For out-of-band binary payloads
        (e.g. sid_engine's streamed SID register-write frames) that ride
        the same connection as the text protocol but aren't text."""
        try:
            self.writer.write(data)
            await self.writer.drain()
        except Exception:
            logging.exception('PETSCIINetworkContext.send_raw: write error')

    async def prompt(self,
                     prompt_text:    str            = '',
                     preamble_lines: list[str] | None = None) -> str:
        """Send raw PETSCII prompt, read CR-terminated response."""
        import datetime
        from formatting import petscii_encode, format_player_time, codec_for_settings, PETSCIICodec
        if self.closing:
            return None
        pending = self._pop_pending_pages()
        if pending:
            preamble_lines = pending + list(preamble_lines or [])
        if preamble_lines:
            await self.send(preamble_lines)
        # End of the previous turn -- see GameContext.prompt() for the full
        # rationale: flush its buffered output as one screenful-aware block,
        # then disarm buffering while we block for input.
        if not self._paginating:
            await self.flush_turn()
            self._in_turn = False
        from tada_utilities import substitute_tokens
        prompt_text = substitute_tokens(prompt_text, self.player)
        # Hourglass clock: a PETSCII-translation connection gets it on the
        # right side of the C64 client's status row (a framed stream, see
        # commands/c64_display.py's encode_clock()) rather than prefixed
        # onto the prompt. ASCII translation keeps the old inline prefix --
        # that player has asked for plain text, not framed binary.
        hourglass    = self.player.query_flag(PlayerFlags.HOURGLASS)
        status_clock = self._text_codec_name() != 'ascii'
        if hourglass:
            clock = format_player_time(datetime.datetime.now(), self.player)
            if status_clock:
                from commands.c64_display import encode_clock
                self.writer.write(encode_clock(
                    petscii_encode(clock, self._text_codec_name(), apply_overrides=False)))
                self._status_clock_shown = True
            else:
                prompt_text = f"[{clock}] {prompt_text}"
        if status_clock and not hourglass and self._status_clock_shown:
            # Hourglass just turned off -- clear the clock once.
            from commands.c64_display import encode_clock
            self.writer.write(encode_clock(b''))
            self._status_clock_shown = False
        if prompt_text:
            codec = codec_for_settings(self.player.client_settings)
            reset_color = codec.reset_color if isinstance(codec, PETSCIICodec) else None
            command_color = codec.command_color if isinstance(codec, PETSCIICodec) else None
            codec_name = self._text_codec_name()
            out_text = prompt_text + ' > '
            if codec_name == 'ascii':
                # Same reasoning as _send_formatted() -- strip any
                # surviving |token| markup instead of letting
                # petscii_encode() turn it into raw PETSCII control bytes.
                from formatting import plain_encode
                out_text = plain_encode(out_text)
            # No leading CR needed — petscii_encode_lines() now always
            # terminates each send() with CR, so the cursor is already
            # on a fresh line.
            self.writer.write(petscii_encode(out_text, codec_name, reset_color=reset_color,
                                             command_color=command_color,
                                             apply_overrides=codec_name != 'ascii'))
            await self.writer.drain()
        try:
            raw = await self.reader.readuntil(b'\r')
            text = _petscii_input_to_ascii(raw.rstrip(b'\r\x00')).strip()
            # Echo input back so the player sees what they typed.
            # Use petscii_encode so lowercase letters send PETSCII bytes
            # 0x41-0x5A, which display correctly in lowercase charset mode.
            # Disabled: the C64 client already echoes each keystroke locally
            # as the player types, so re-sending it here just duplicated the
            # line on screen right after Enter.
            # from formatting import petscii_encode
            # self.writer.write(petscii_encode(text, self.CODEC_NAME) + self.LINE_ENDING)
            # await self.writer.drain()
            if not self._paginating and self._buffering_enabled:
                self._in_turn = True   # arm buffering for the resulting command (game loop only)
            return text
        except asyncio.IncompleteReadError:
            return None         # EOF — Commodore client disconnected
        except Exception:
            logging.exception('PETSCIINetworkContext.prompt: read error')
            return None

    async def send_room(self, *lines, exclude_self: bool = False) -> None:
        """Broadcast via each recipient's own ctx so encoding is correct.
        Same room, level and virtual area -- see GameContext.send_room()."""
        from room_notices import location_of
        here = (int(getattr(self.player, 'map_level', 1) or 1),
                getattr(self.client, 'room', None),
                location_of(self.client)[2])       # the virtual area, if any
        for addr, other_client in self.server.clients.items():
            if exclude_self and other_client is self.client:
                continue
            if location_of(other_client) != here:
                continue
            other_ctx = getattr(other_client, 'ctx', None)
            if other_ctx:
                await other_ctx.send(*lines)

    @classmethod
    def for_guest(cls, reader, writer, server, client,
                  screen_columns: int = 40) -> 'PETSCIINetworkContext':
        """Create with a 40-col PETSCII GuestPlayer for a Commodore client."""
        from terminal import Translation
        guest = GuestPlayer()
        guest.client_settings.translation    = Translation.PETSCII
        guest.client_settings.screen_columns = screen_columns
        guest.client_settings.screen_rows    = 25
        guest.client_settings.return_key     = 'Return'
        return cls(
            player = guest,
            reader = reader,
            writer = writer,
            server = server,
            client = client,
        )
