#!/usr/bin/env python3
"""tada_client.py — prompt_toolkit-based async client for the TADA server (Totally Awesome Dungeon Adventure).

Layout
------
┌─────────────────────────────────────────┐
│  output area  (scrollable, PgUp/PgDn) ▒│
├─────────────────────────────────────────┤
│  status bar   (connection / mode)       │
├─────────────────────────────────────────┤
│  input line   (dedicated prompt area)   │
└─────────────────────────────────────────┘

The asyncio receive loop appends incoming lines to the output buffer while
the player types freely in the input line — no blocking on input().
"""

import argparse
import asyncio
import getpass
import json
import logging
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

from prompt_toolkit import Application
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.document import Document
from prompt_toolkit.filters import Condition, is_done
from prompt_toolkit.formatted_text import ANSI, to_formatted_text
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout.containers import (
    HSplit, VSplit, Window, WindowAlign, ConditionalContainer, Float, FloatContainer)
from prompt_toolkit.layout.controls import BufferControl, FormattedTextControl
from prompt_toolkit.layout.margins import ScrollbarMargin
from prompt_toolkit.layout.dimension import Dimension
from prompt_toolkit.layout.layout import Layout
from prompt_toolkit.layout.processors import BeforeInput, Processor, Transformation
from prompt_toolkit.lexers import Lexer
from prompt_toolkit.styles import Style
from prompt_toolkit.widgets import Button, Checkbox, Dialog, Label, TextArea

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Style
# ---------------------------------------------------------------------------

# commands/connect.py sends "Welcome, <name>!" (or "Welcome, <name>,
# Wraith Master of Spur!" for that title) on successful login, and
# "Welcome, <guest name>!" for guests -- stop at the first ',' or '!' so
# both forms yield just the name.
_WELCOME_RE = re.compile(r'^Welcome, ([^,!]+)')

_STYLE = Style.from_dict({
    'output-field':        'bg:#1a1a2e #e0e0e0',
    # Scrollbar: the track, the part that moves, and the arrows at each end
    'scrollbar.background': 'bg:#2c2c4a',
    'scrollbar.button':     'bg:#a0c4ff',
    'scrollbar.arrow':      'bg:#2c2c4a #a0c4ff bold',
    'status-bar':          'bg:#16213e #a0c4ff bold',
    'status-bar-logging':  'bg:#16213e #f0a500 bold',
    'input-field':         'bg:#0f3460 #e0e0e0',
    'prompt-mark':         '#f0a500 bold',
    # F1 settings window -- these names are prompt_toolkit's own
    # (except setting-focused and hint).
    'dialog.body':              'bg:#c8ccd8 #1a1a2e',
    'dialog.body frame.border': '#3f51a0',
    'dialog.body frame.label':  'bg:#f0a500 #000000 bold',
    # where the shadow falls on the output area; has to come after output-field
    'shadow output-field':      'bg:#08080f #555566',
    'button':                   'bg:#3f51a0 #ffffff',
    'button.focused':           'bg:#f0a500 #000000 bold',
    'setting-focused':          'bg:#ffffff #000000 bold',
    'hint':                     '#555b70',
})

# ---------------------------------------------------------------------------
# ANSI lexer for the output buffer
# ---------------------------------------------------------------------------

class _AnsiLexer(Lexer):
    """Interpret ANSI escape sequences stored in the output Buffer per line."""
    def lex_document(self, document):
        lines = document.lines
        def get_line(lineno):
            if 0 <= lineno < len(lines):
                try:
                    return list(to_formatted_text(ANSI(lines[lineno])))
                except Exception:
                    return [('', lines[lineno])]   # fall back to plain text
            return []
        return get_line

# ---------------------------------------------------------------------------
# Config file
# ---------------------------------------------------------------------------
# What the client remembers between runs, in a small text file you can open
# in any editor. It looks like this:
#
#     {
#       "echo_input": false,
#       "characters": ["railbender", "alexa"]
#     }
#
# That format is called JSON. Python's json module turns it into a dictionary
# (json.loads) and back into text (json.dumps).
#
# Passwords are never saved here: anyone who can open the file could read
# them.

_CONFIG_PATH = Path.home() / '.tada_client.json'   # in your home folder
_MAX_CHARACTERS = 9     # so each name can be picked with one digit


def _load_config(path: Path) -> dict:
    """Read the config file. Anything missing or wrong gets its normal value,
    so the client always starts, even if the file was edited by mistake."""
    config = {}
    try:
        config = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(config, dict):
            raise ValueError('expected { ... }')
    except FileNotFoundError:
        pass            # the first run: there's no file yet
    except OSError as e:
        log.warning("can't read %s: %s", path, e)
    except ValueError as e:
        # Not valid JSON. Move it aside instead of saving over it later.
        config = {}
        log.warning('%s is damaged, starting a new one: %s', path, e)
        try:
            path.replace(path.with_suffix('.bad'))
        except OSError:
            pass

    if not isinstance(config.get('echo_input'), bool):
        config['echo_input'] = False
    names = config.get('characters')
    if not isinstance(names, list):
        names = []
    config['characters'] = [n for n in names if isinstance(n, str) and n][:_MAX_CHARACTERS]
    return config


def _save_config(path: Path, config: dict) -> bool:
    """Write the config file. Returns False if it couldn't be saved."""
    # Write a second file, then swap it in. If the computer stops halfway,
    # the old file is still whole.
    new_file = path.with_suffix('.new')
    try:
        new_file.write_text(json.dumps(config, indent=2) + '\n', encoding='utf-8')
        new_file.replace(path)
        return True
    except OSError as e:
        log.warning("can't save %s: %s", path, e)
        return False


def _remember_echo(path: Path, echo: bool) -> bool:
    # Read the file again first, in case another open client changed it.
    config = _load_config(path)
    config['echo_input'] = echo
    return _save_config(path, config)


def _remember_character(path: Path, name: str) -> bool:
    """Put *name* at the top of the list of characters."""
    config = _load_config(path)
    others = [n for n in config['characters'] if n.lower() != name.lower()]
    config['characters'] = [name] + others[:_MAX_CHARACTERS - 1]
    return _save_config(path, config)


def _ask_username(characters: list[str]) -> str:
    """Ask who to log in as: a number from the list, or any name."""
    if not characters:
        return input("Username [Enter: 'Guest']: ").strip() or 'guest'
    print('Your characters:')
    for number, name in enumerate(characters, start=1):
        print(f'  {number}. {name}')
    answer = input("Number or username [Enter: 'Guest']: ").strip()
    if answer.isdecimal() and 1 <= int(answer) <= len(characters):
        return characters[int(answer) - 1]      # lists count from 0
    return answer or 'guest'


# ---------------------------------------------------------------------------
# Application state
# ---------------------------------------------------------------------------

class ClientState:
    def __init__(self, debug: bool = False, config_path: Path | None = None):
        self.mode            = 'init'
        self.user_id         = None
        self.character_name  = None   # set once login succeeds -- see _receive_loop()
        self.connected       = False
        self.host            = ''
        self.port            = 0
        self.debug           = debug
        self.prompt_text     = '> '   # updated from each Message's 'prompt' field
        self.command_history: list[str] = []   # most-recent first -- see
                                                  # _HISTORY_RECALL_RE / _input_loop
        # Settings the player changes in the F1 window (see _build_app()).
        # Kept in the config file; with no config_path (as in most tests),
        # nothing is read or saved.
        self.config_path     = config_path
        self.echo_input      = False  # show '> look' in the output area
        if config_path:
            self.echo_input  = _load_config(config_path)['echo_input']
        self.login_name      = None   # who we're logging in as, until it works
        self.settings_open   = False  # is the F1 window on screen?

    @property
    def status_text(self) -> str:
        # Before login succeeds (character_name unknown yet), show the
        # original connection/mode status.
        if not self.character_name:
            conn = f'{self.host}:{self.port}' if self.connected else 'disconnected'
            user = self.user_id or '(not logged in)'
            return f' TADA  {conn}  |  {user}  |  {self.mode} '

        # Logged in: simple "TADA | host:port | character" line. Mode is
        # only shown with --debug, since it's not something a player needs
        # to see day to day.
        text = f' TADA | {self.host}:{self.port} | {self.character_name} '
        if self.debug:
            text = text.rstrip() + f' | {self.mode} '
        return text


# ---------------------------------------------------------------------------
# Clean shutdown helper
# ---------------------------------------------------------------------------

def _force_quit(app: 'Application', writer: asyncio.StreamWriter | None = None) -> None:
    """Cancel all blocking waits and exit the app in one shot.

    Cancels the pending input future  → _input_loop wakes and breaks.
    Closes the writer (transport)     → reader.readline() returns b'' → _receive_loop breaks.
    Calls app.exit()                  → app.run_async() returns.
    """
    fut = getattr(app, '_input_future', None)
    if fut and not fut.done():
        try:
            fut.get_loop().call_soon_threadsafe(fut.cancel)
        except Exception:
            pass
    w = writer or getattr(app, '_writer', None)
    if w:
        try:
            w.close()
        except Exception:
            pass
    try:
        app.exit()
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Output buffer helpers
# ---------------------------------------------------------------------------

_SCROLLBACK = 2000   # maximum lines kept in the output buffer
_SCROLLBAR_WIDTH = 1 # columns the scrollbar takes from the output area

# Set by main() when --log is passed. Every line that ever reaches the
# output buffer (server output and disconnect notices), and '> <text>' for
# what the player typed (see _log_typed()), is
# also written here, so --log captures the actual gameplay session, not
# just this module's own internal logging.warning()/error() calls (which
# is all logging.basicConfig's filename= arg alone ever captured -- found
# live 2026-08-27, Ryan expected --log to be a full session transcript).
_transcript_fp = None

def _logging_indicator_fragments():
    """Status bar's right-edge "Logging" indicator -- visible only while
    --log has a transcript file open. A trailing space keeps it off the
    pane's hard right edge. A plain function (not a closure over
    _build_app's locals) so it's unit-testable on its own."""
    return [('class:status-bar-logging', 'Logging ' if _transcript_fp is not None else '')]

# Passwords never go in the transcript, which players are asked to share.
_HIDDEN = '(password hidden)'
# Commands that can have a password after them: 'connect alexa ...'
_PASSWORD_COMMAND_RE = re.compile(
    r'^((?:connect|con|login|new|create|newplayer|password|passwd)\s+\S+\s+)\S.*$', re.IGNORECASE)
# The server makes one up if you ask it to (commands/new_player.py)
_RANDOM_PASSWORD_RE = re.compile(r'(random password is: ).*', re.IGNORECASE)

def _at_password_prompt(state: ClientState) -> bool:
    """Is the server asking for a password ('Choose a password', 'Confirm
    new password', ...)?"""
    return 'password' in state.prompt_text.lower()

def _hide_password(state: ClientState, text: str) -> str:
    """What the player typed, in a form that's safe to show or save."""
    if text and _at_password_prompt(state):
        return _HIDDEN
    return _PASSWORD_COMMAND_RE.sub(lambda match: match.group(1) + _HIDDEN, text)

def _log_typed(text: str) -> None:
    """Add what the player typed to the --log transcript. It may not be echoed
    on screen (see _show_typed()), but the log makes no sense without it."""
    if _transcript_fp is not None:
        _transcript_fp.write(f'> {text}\n')
        _transcript_fp.flush()

def _append_output(output_buffer: Buffer, lines: list[str]) -> None:
    """Append lines to the output buffer, trimming old content if needed."""
    if _transcript_fp is not None and lines:
        _transcript_fp.write('\n'.join(
            _RANDOM_PASSWORD_RE.sub(lambda match: match.group(1) + _HIDDEN, line)
            for line in lines) + '\n')
        _transcript_fp.flush()
    text = output_buffer.text
    existing = text.split('\n') if text else []
    existing.extend(lines)
    if len(existing) > _SCROLLBACK:
        existing = existing[-_SCROLLBACK:]
    new_text = '\n'.join(existing)
    # Cursor at end: BufferControl auto-scrolls to keep cursor in view,
    # which pins the output to the bottom — exactly like a terminal.
    #
    # Position ON the last character (len - 1), not past it (len). When
    # the final line's visible width exactly fills the wrapped window
    # width, a cursor position past the last character reads to
    # prompt_toolkit as sitting on that line's wrapped continuation row —
    # a row that doesn't actually contain any text — which auto-scroll
    # then pulls into view as a phantom blank line at the bottom.
    cursor = max(0, len(new_text) - 1)
    output_buffer.set_document(Document(new_text, cursor), bypass_readonly=True)


def _show_typed(output_buffer: Buffer, state: ClientState, text: str) -> None:
    """Echo what the player typed into the output area, if the F1 setting is
    on. The --log transcript gets it exactly once either way. Passwords are
    hidden in both."""
    text = _hide_password(state, text)
    if state.echo_input:
        _append_output(output_buffer, [f'> {text}'])   # also writes the log
    else:
        _log_typed(text)


# ---------------------------------------------------------------------------
# Wire protocol  (newline-delimited JSON, matching simple_server.py)
# ---------------------------------------------------------------------------

async def _recv_message(reader: asyncio.StreamReader) -> dict | None:
    try:
        raw = await reader.readline()
        if not raw:
            return None
        return json.loads(raw.strip().decode('utf-8'))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        log.warning('recv decode error: %s', e)
        return None
    except Exception:
        return None


async def _send_message(writer: asyncio.StreamWriter, obj: dict) -> None:
    data = json.dumps(obj).encode('utf-8') + b'\n'
    writer.write(data)
    await writer.drain()


# ---------------------------------------------------------------------------
# Receive coroutine — runs concurrently with the prompt_toolkit event loop
# ---------------------------------------------------------------------------

async def _receive_loop(
    reader:        asyncio.StreamReader,
    output_buffer: Buffer,
    state:         ClientState,
    app:           Application,
) -> None:
    """Read messages from the server and push them into the output buffer."""
    while True:
        msg = await _recv_message(reader)
        if msg is None:
            _append_output(output_buffer, ['', '[disconnected from server]'])
            state.connected = False
            app.invalidate()
            _force_quit(app)   # unblock _input_loop so the TaskGroup can exit
            break

        try:
            lines = msg.get('lines', [])
            if isinstance(lines, str):
                lines = [lines]

            if lines:
                _append_output(output_buffer, lines)
                for line in lines:
                    match = _WELCOME_RE.match(line)
                    if match:
                        state.character_name = match.group(1)
                        # The login worked, so this name is worth keeping.
                        if state.config_path and state.login_name:
                            _remember_character(state.config_path, state.login_name)
                        state.login_name = None
                        break

            if 'mode' in msg:
                state.mode = msg['mode']

            # A real prompt comes in a message of its own, with no lines.
            # Messages with lines have a 'prompt' too, but it's only the
            # server's short name for where you are ('main'). Using that
            # turned '[5:04 PM] main> look' into 'mainlook' whenever
            # somebody spoke while you were typing.
            if msg.get('prompt') and not lines:
                state.prompt_text = msg['prompt']

            if 'user_id' in msg:
                state.user_id = msg['user_id']

            if msg.get('mode') == 'bye':
                state.connected = False
                _force_quit(app)   # unblock _input_loop so the TaskGroup can exit
        except Exception:
            log.exception('_receive_loop: error processing message: %r', msg)

        app.invalidate()


# ---------------------------------------------------------------------------
# Build the prompt_toolkit Application
# ---------------------------------------------------------------------------

_INPUT_MAX_ROWS = 5  # how tall the input line can grow; longer text scrolls

def _build_app(state: ClientState) -> tuple[Application, Buffer, Buffer]:
    """Return (app, output_buffer, input_buffer)."""

    # --- output area (ANSI-aware, scrollable) ---
    # BufferControl auto-scrolls by keeping cursor in view. _AnsiLexer
    # interprets ANSI escape sequences so colours render correctly.
    output_buffer = Buffer(name='output', read_only=True)

    output_window = Window(
        content=BufferControl(
            buffer=output_buffer,
            lexer=_AnsiLexer(),
            focusable=False,
        ),
        wrap_lines=True,
        style='class:output-field',
        # Shows where you are in the scrollback. It takes the last column, so
        # _login() tells the server the screen is that much narrower.
        right_margins=[ScrollbarMargin(display_arrows=True)],
    )

    # --- status bar ---
    def _status_text():
        return [('class:status-bar', state.status_text)]

    status_window = VSplit([
        Window(content=FormattedTextControl(_status_text), height=1, style='class:status-bar'),
        Window(content=FormattedTextControl(_logging_indicator_fragments), height=1,
               style='class:status-bar', align=WindowAlign.RIGHT, dont_extend_width=True),
    ], height=1, style='class:status-bar')

    # --- input area ---
    input_buffer = Buffer(name='input', multiline=False)

    # Long input wraps onto more rows instead of sliding sideways. In a
    # one-row window, prompt_toolkit slides the text left to make room but
    # doesn't slide it back when you delete some, so the start stayed hidden
    # with empty space beside it. And a prompt as wide as the screen left no
    # room to see any typing at all.
    input_window = Window(
        content=BufferControl(
            buffer=input_buffer,
            focusable=True,
            # Part of the text, so a long prompt wraps too.
            input_processors=[
                BeforeInput(lambda: [('class:prompt-mark', state.prompt_text)])],
        ),
        height=Dimension(min=1, max=_INPUT_MAX_ROWS),
        wrap_lines=True,
        dont_extend_height=True,    # only as tall as the text needs
        style='class:input-field',
    )

    # --- settings window (F1) ---
    # tools/popup_demo.py is a small, commented version of this to learn from.
    settings_open = Condition(lambda: state.settings_open)

    echo_checkbox = Checkbox(text='Echo typed input in output')
    echo_checkbox.show_scrollbar = False   # one line has nothing to scroll
    echo_checkbox.select_character = 'X'
    # Light up the option while the keyboard is on it, like the buttons do.
    echo_checkbox.window.style = lambda: (
        'class:setting-focused' if layout.has_focus(echo_checkbox) else '')

    def _close_settings():
        state.settings_open = False
        layout.focus(input_window)

    def _save_settings():
        state.echo_input = echo_checkbox.checked
        if state.config_path and not _remember_echo(state.config_path, state.echo_input):
            _append_output(output_buffer, [
                f"[couldn't save {state.config_path}, so this lasts until you quit]"])
        _close_settings()

    settings_dialog = Dialog(
        title='Settings',
        body=HSplit([
            echo_checkbox,
            Label(''),
            Label('Tab: next   Space: change   Esc: cancel', style='class:hint'),
            Label('You can click things, too.', style='class:hint'),
        ]),
        buttons=[
            Button('Save', handler=_save_settings),
            Button('Cancel', handler=_close_settings),
        ],
    )

    layout = Layout(
        FloatContainer(
            content=HSplit([
                output_window,
                status_window,
                input_window,
            ]),
            floats=[Float(ConditionalContainer(settings_dialog, filter=settings_open))],
        ),
        focused_element=input_window,
    )

    # --- key bindings ---
    kb = KeyBindings()

    @kb.add('c-c')
    @kb.add('c-q')
    def _exit(event):
        _force_quit(event.app)

    # Ctrl-O as well, because some terminals (GNOME Terminal, for one) keep
    # F1 for their own help.
    @kb.add('f1', filter=~settings_open)
    @kb.add('c-o', filter=~settings_open)
    def _open_settings(event):
        echo_checkbox.checked = state.echo_input
        state.settings_open = True
        event.app.layout.focus(echo_checkbox)

    @kb.add('escape', filter=settings_open)
    def _cancel_settings(event):
        _close_settings()

    @kb.add('pageup')
    def _page_up(event):
        # Move the cursor up by one page; BufferControl scrolls to follow it.
        #
        # step must be the FULL window_height, not window_height - 2: the
        # cursor starts at the last visible line (bottom of the viewport),
        # so a jump of only window_height - 2 lines still lands inside the
        # *current* viewport -- prompt_toolkit only scrolls when the cursor
        # actually leaves the visible range, so that first press was a
        # silent no-op and the viewport only caught up on the second press.
        # A full-window_height jump always lands at least one line outside
        # the old viewport, so every press scrolls immediately.
        info = output_window.render_info
        step = info.window_height if info else 10
        doc  = output_buffer.document
        # Count back `step` newlines from the current cursor position
        before = doc.text[:doc.cursor_position]
        lines  = before.split('\n')
        target = '\n'.join(lines[:-step]) if len(lines) > step else ''
        output_buffer.set_document(Document(doc.text, len(target)), bypass_readonly=True)

    @kb.add('pagedown')
    def _page_down(event):
        # Move the cursor down by one page; clamp to end of buffer.
        # See _page_up's comment: must be a full window_height, not
        # window_height - 2, or the first press is a silent no-op.
        info = output_window.render_info
        step = info.window_height if info else 10
        doc  = output_buffer.document
        before = doc.text[:doc.cursor_position]
        after  = doc.text[doc.cursor_position:]
        down_lines = after.split('\n')
        if len(down_lines) <= step:
            new_pos = len(doc.text)   # already at or near bottom
        else:
            new_pos = doc.cursor_position + len('\n'.join(down_lines[:step]))
        output_buffer.set_document(Document(doc.text, new_pos), bypass_readonly=True)

    @kb.add('enter', filter=~settings_open)
    def _send(event):
        # Handled in the main loop via input_buffer.on_text_changed / asyncio
        # We just signal the waiting coroutine via a Future stored on the app.
        text = input_buffer.text
        input_buffer.reset()
        if hasattr(event.app, '_input_future') and event.app._input_future and \
                not event.app._input_future.done():
            event.app._input_future.get_loop().call_soon_threadsafe(
                event.app._input_future.set_result, text
            )

    app = Application(
        layout=layout,
        key_bindings=kb,
        style=_STYLE,
        full_screen=True,
        # Only while the settings window is open. Otherwise the terminal
        # keeps the mouse, so selecting text to copy works as usual.
        mouse_support=settings_open,
    )
    app._input_future = None
    return app, output_buffer, input_buffer


# ---------------------------------------------------------------------------
# Input helper — waits for the user to press Enter
# ---------------------------------------------------------------------------

async def _get_input(app: Application) -> str | None:
    """Suspend until the user presses Enter; returns the typed text."""
    loop = asyncio.get_event_loop()
    fut  = loop.create_future()
    app._input_future = fut
    try:
        return await fut
    except asyncio.CancelledError:
        return None
    finally:
        app._input_future = None


# ---------------------------------------------------------------------------
# Login flow
# ---------------------------------------------------------------------------

# simple_server.py's _negotiate_terminal() answer for each --translation
# choice this client supports -- PETSCII isn't one of them: that's a raw-
# byte wire protocol on an entirely different port (see the "On a real
# Commodore 64/128?" notice in the negotiation prompt itself), not
# something this JSON client can answer with here.
_TRANSLATION_ANSWER = {'ANSI': 'A', 'ASCII': 'P'}


async def _login(
    reader:        asyncio.StreamReader,
    writer:        asyncio.StreamWriter,
    output_buffer: Buffer,
    state:         ClientState,
    app:           Application,
    user_id:       str,
    password:      str,
    translation:   str = 'ANSI',
) -> bool:
    """Handshake, negotiate terminal type, then send credentials.

    The server parks at an interactive "Terminal type [A/P/C/Q]" prompt
    (simple_server.py's _negotiate_terminal()) right after the handshake
    -- sending 'connect ...' before answering it gets rejected as an
    "Unknown command" and login never actually happens, even though the
    client itself "sent" the command successfully. This is why --user/
    --password used to look accepted but never logged a character in.

    Returns True once credentials have been sent, False if the server
    closed the connection before login could proceed.
    """
    # Report our real window size so the server doesn't fall back to its
    # 40x25 ClientSettings default -- see simple_server.py's _handshake().
    #
    # Report one column narrower than the real width, not the literal
    # value. The output pane renders with wrap_lines=True, and
    # prompt_toolkit gives a display line that exactly fills the window
    # width a wrapped continuation row with no characters in it --
    # structurally, independent of cursor placement -- which reads as a
    # blank line under any server-formatted output that happens to fill
    # the screen exactly (box-drawing borders in particular, since
    # frame_text() sizes them to screen_columns on the nose). Reporting
    # one fewer keeps every server-wrapped line and border strictly
    # narrower than the real window, so that phantom row never occurs --
    # cheaper and less fragile than trying to patch already-formatted
    # lines back apart client-side after the fact.
    #
    # And one fewer again, because the scrollbar uses the last column.
    term_size = shutil.get_terminal_size(fallback=(80, 25))
    report_columns = max(1, term_size.columns - 1 - _SCROLLBAR_WIDTH)
    await _send_message(writer, {
        'mode':             'init',
        'server_id':        'test_server',
        'server_key':       'test_key',
        'protocol_version': 1,
        'translation':      translation,
        'columns':          report_columns,
        'rows':             term_size.lines,
    })
    _append_output(output_buffer, [f'Connecting to {state.host}:{state.port}...'])
    app.invalidate()

    answer = _TRANSLATION_ANSWER.get(translation, 'A')
    while True:
        msg = await _recv_message(reader)
        if msg is None:
            _append_output(output_buffer, ['', '[disconnected during login]'])
            app.invalidate()
            return False
        lines = msg.get('lines', [])
        if isinstance(lines, str):
            lines = [lines]
        if lines:
            _append_output(output_buffer, lines)
            app.invalidate()
        if 'Terminal type' in (msg.get('prompt') or ''):
            await _send_message(writer, {'mode': 'login', 'type': 'command', 'text': answer})
            break
        # Anything received before the negotiation prompt (the
        # handshake's own "Handshake successful." reply, etc.) is just
        # displayed above and drained -- keep waiting for the prompt.

    # Credentials — server's login flow prompts "connect <user> <pass>" as a text command
    if user_id == 'guest':
        await _send_message(writer, {'mode': 'login', 'type': 'command', 'text': 'connect guest'})
    else:
        await _send_message(writer, {'mode': 'login', 'type': 'command', 'text': f'connect {user_id} {password}'})

    state.user_id = user_id
    state.login_name = None if user_id.lower() == 'guest' else user_id
    state.mode    = 'login'
    return True


# ---------------------------------------------------------------------------
# Main input loop — runs inside app.run_async()
# ---------------------------------------------------------------------------

# '^N' recalls the Nth-most-recent SENT command (0 = the last one); '^^' is
# an alias for '^0' (repeat the last command). Ryan's request -- '^' rather
# than csh's '!' since '!' isn't free for this (used elsewhere in SPUR
# command syntax). Resolves against state.command_history, most-recent
# first (see ClientState.__init__ and the insert(0, ...) below).
_HISTORY_RECALL_RE = re.compile(r'^\^(\d+|\^)$')
_HISTORY_MAX = 50   # cap growth, same spirit as _SCROLLBACK above

# Logging in by hand, such as after a mistyped password: 'connect alexa ...'
# ('con' and 'login' are the same command -- see commands/connect.py).
_CONNECT_RE = re.compile(r'^(?:connect|con|login)\s+(\S+)', re.IGNORECASE)

def _note_login_name(state: ClientState, text: str) -> None:
    """Before login, keep track of which name the player is trying."""
    if state.character_name:
        return
    match = _CONNECT_RE.match(text)
    if match:
        name = match.group(1)
        state.login_name = None if name.lower() == 'guest' else name
    elif text.lower() == 'new':
        state.login_name = None     # a new character; its name comes later

async def _input_loop(
    writer:        asyncio.StreamWriter,
    output_buffer: Buffer,
    state:         ClientState,
    app:           Application,
) -> None:
    """Read lines from the input area and send them to the server."""
    while state.connected:
        text = await _get_input(app)
        if text is None:
            break
        text = text.strip()

        if text:
            _show_typed(output_buffer, state, text)
            app.invalidate()
        # A password is sent as it is: '^1' isn't a recall there, and '^^'
        # later on mustn't repeat it on screen.
        is_password = _at_password_prompt(state)
        history_match = None if is_password else _HISTORY_RECALL_RE.match(text)
        if history_match:
            token = history_match.group(1)
            index = 0 if token == '^' else int(token)
            if index >= len(state.command_history):
                _append_output(output_buffer, [f'[no command #{index} in history]'])
                app.invalidate()
                continue
            # Resolve to the actual command text, not the '^N' trigger --
            # otherwise recalling twice in a row would recall '^N' itself
            # rather than the original command it pointed to.
            text = state.command_history[index]
            _append_output(output_buffer, [f'[repeating: {_hide_password(state, text)}]'])
            app.invalidate()
            state.command_history.insert(0, text)
            del state.command_history[_HISTORY_MAX:]
        elif text and not is_password:
            state.command_history.insert(0, text)
            del state.command_history[_HISTORY_MAX:]

        _note_login_name(state, text)

        # 'quit' is sent through like any other command, not special-cased
        # here -- commands/quit.py's QuitCommand asks a "Leave SPUR
        # [Y/N]?" confirmation and only sets data={'quit': True} (which
        # makes the server actually close the connection) once the client
        # answers 'Y'. Breaking out of this loop right after sending
        # 'quit' (as this used to do) meant that confirmation answer
        # never got sent -- the server sat forever in ctx.prompt()
        # waiting for it, while this client's _receive_loop sat forever
        # waiting for more server output that would never come, deadlocked
        # on each other. Real disconnection is already detected via EOF in
        # _receive_loop() (see _force_quit()), once the server actually
        # closes the socket after a completed quit.
        await _send_message(writer, {'mode': state.mode, 'type': 'command', 'text': text})

    # _receive_loop() may have already called _force_quit() (and thus
    # app.exit()) concurrently -- e.g. the server's 'bye' reply to our own
    # 'quit' command, or an EOF, can land before we get here. Application
    # only tolerates one exit() call and raises on the second, so guard it
    # the same way _force_quit() does.
    try:
        app.exit()
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

async def run(host: str, port: int, user_id: str, password: str, debug: bool = False,
              translation: str = 'ANSI', config_path: Path | None = None) -> None:
    state = ClientState(debug=debug, config_path=config_path)
    state.host = host
    state.port = port

    try:
        reader, writer = await asyncio.open_connection(host, port)
        state.connected = True
    except OSError as e:
        print(f'Cannot connect to {host}:{port} -- the server may not be running. ({e})',
              file=sys.stderr)
        return

    app, output_buffer, input_buffer = _build_app(state)
    app._writer = writer   # lets _force_quit close the transport from key bindings

    _append_output(output_buffer, [
        ' ╔══════════════════════════════════════════════════╗',
        ' ║  TADA — Totally Awesome Dungeon Adventure        ║',
        ' ║  prompt_toolkit client                           ║',
        ' ║                                                  ║',
        ' ║  PgUp / PgDn  scroll output                      ║',
        ' ║  F1 / Ctrl-O  settings                           ║',
        ' ║  Ctrl-C / Ctrl-Q  quit   •   or type: quit       ║',
        ' ╚══════════════════════════════════════════════════╝',
        '',
    ])

    await _login(reader, writer, output_buffer, state, app, user_id, password, translation)

    async def _run_app_safe():
        try:
            await app.run_async()
        except Exception:
            log.exception('app.run_async() raised')

    async with asyncio.TaskGroup() as tg:
        tg.create_task(_receive_loop(reader, output_buffer, state, app))
        tg.create_task(_input_loop(writer, output_buffer, state, app))
        tg.create_task(_run_app_safe())

    try:
        writer.close()
        await writer.wait_closed()
    except Exception:
        pass


def main() -> int:
    parser = argparse.ArgumentParser(description='TADA prompt_toolkit client')
    # Default to the public alpha server so a freshly-downloaded standalone
    # build (see tada-client.spec) connects with no arguments. Pass a host
    # (and optionally port) to point somewhere else, e.g. `tada-client
    # localhost` during local development.
    parser.add_argument('host',         nargs='?', default='tada.servegame.com')
    parser.add_argument('port',         nargs='?', type=int, default=34083)
    parser.add_argument('--username',   default='', help='Auto-login username')
    parser.add_argument('--password',   default='',
                         help='Auto-login password (prompted securely if --username is given without this)')
    parser.add_argument('--translation', default='ANSI', type=str.upper,
                         choices=['ANSI', 'ASCII'],
                         help="Terminal type to negotiate on login: ANSI color or plain ASCII "
                              "(default: ANSI). PETSCII isn't offered here -- a real Commodore "
                              "64/128 connects on a separate raw-byte port instead.")
    parser.add_argument('--guest',      action='store_true')
    parser.add_argument('--debug',      action='store_true')
    parser.add_argument('--log',        action='store_true',
                         help="Save the full gameplay session (everything shown "
                              "on screen, plus what you typed) to a timestamped "
                              "file, tada_client_<timestamp>.log")
    args = parser.parse_args()

    log_filename = (f'tada_client_{datetime.now().strftime("%Y%m%d_%H%M%S")}.log'
                     if args.log else 'tada_client.log')
    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.WARNING,
        filename=log_filename,
    )

    if args.log:
        # See _append_output()'s _transcript_fp comment -- this is the
        # actual gameplay transcript (server output + your own typed
        # input), independent of the internal logging.basicConfig() call
        # above, which by itself only ever wrote this module's own
        # logging.warning()/error() calls (there's no log.debug()/info()
        # anywhere in this file), so plain --log alone produced an
        # effectively empty file.
        global _transcript_fp
        _transcript_fp = open(log_filename, 'a', encoding='utf-8')
        _transcript_fp.write(f'\n=== session start {datetime.now().isoformat()} ===\n')
        _transcript_fp.flush()

    if args.guest:
        user_id  = 'guest'
        password = 'guest'
    elif args.username and args.password:
        # Both given up front -- skip every interactive prompt so this
        # can drive a fully unattended auto-login (e.g. from a script or
        # another tool's launch step).
        user_id  = args.username
        password = args.password
    else:
        user_id  = args.username or _ask_username(_load_config(_CONFIG_PATH)['characters'])
        password = getpass.getpass('Password: ') if user_id.lower() != 'guest' else 'guest'

    try:
        asyncio.run(run(args.host, args.port, user_id, password, debug=args.debug,
                        translation=args.translation, config_path=_CONFIG_PATH))
    except KeyboardInterrupt:
        pass

    return 0


if __name__ == '__main__':
    sys.exit(main())
