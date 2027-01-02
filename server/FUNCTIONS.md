# TADA functions

Every module in the server, and the functions and classes in it that other
code can use. To learn how the pieces fit together, or how to add something,
start with [`PROGRAMMERS_GUIDE.md`](PROGRAMMERS_GUIDE.md).

Last checked against the code: 2027-01-01.

## How to read this

- `ctx` is the player's connection. `await name(...)` means the function has
  to be called with `await`.
- `Table.render(...)` is a method of the class `Table`. A name with no
  parentheses is a class, or a value you read, such as `player.return_key`.
- Names that start with an underscore (`_like_this`) are for use inside their
  own module, so most of them aren't listed.
- "SPUR" is the original Apple II game. `SPUR.MISC.S:384` is a line in its
  source code, in `SPUR-code/`.

## Keeping it up to date

After you add, remove or rename a function or a command, run this:

```
.venv/bin/python tools/update_functions_md.py
```

It adds and removes rows, corrects the arguments, and rebuilds the command
list. A new row's text comes from the function's docstring. Anything you
write by hand in the right-hand column stays. `--check` only says what's out
of date.

## The server and connections

Getting lines from players to your code, and back.

### `simple_server.py`

The server: connections, the game loop, moving about, dying and quitting. Also the program you run to start it. A few functions that start with an underscore are listed here because so much goes through them.

| Name | What it does |
|---|---|
| `class Init` | Exchanged between client and server to negotiate protocol version. |
| `class Server` | Manages server state and all client connections. |
| `Server._load_game_data()` | Read every data file into the server when it starts. |
| `await Server.send_message(writer, obj)` | Serialize obj to JSON and write to writer. Used by GameContext. |
| `await Server.receive_message(reader)` | Read one newline-terminated JSON message from reader. |
| `await Server.handle_connection(reader, writer)` | One player's whole visit: handshake, screen settings, login, game, goodbye. |
| `await Server._handshake(ctx)` | Exchange Init objects with a JSON client. Returns True on success, False on failure. PETSCII clients skip this entirely. |
| `await Server._negotiate_terminal(ctx)` | Ask the player which terminal type / screen size they're using and update ctx.player.client_settings accordingly. |
| `await Server._login(ctx)` | Handle the login / character creation phase. Returns True if the player authenticated and should enter the game loop. Returns False on quit or disconnect. |
| `await Server._game_loop(ctx)` | Main command loop for an authenticated (or guest) player. |
| `await Server._show_room_then_encounter(ctx, *, level, room_no)` | Like _show_room(), but for a fresh room entry (move/teleport) where try_monster_encounter() also needs to run. |
| `Server._describe_room(client)` | Return a list of strings describing the client's current room. |
| `await Server._move(ctx, direction)` | Move the player one step in direction — normal map exits only. |
| `await Server._monster_engages(ctx)` | A hostile monster queued on room entry (encounters/monster.py's try_monster_encounter()) starts its fight -- deliberately the last room-entry step, see try_monster_engage()'s docstring. |
| `await Server._teleport_to(ctx, target_level, target_room, *, message_number=None, engage=True)` | Move the player to a confirmed cross-level hidden-exit destination. |
| `await Server.broadcast(sender_addr, message_obj)` | Send a Message to all clients except the sender. |
| `await Server._player_dies(ctx)` | Handle player death: send messages, strip penalties, respawn at room 1. |
| `await Server._player_quit(ctx)` | Save player state and clean up on quit or disconnect. |
| `await Server.graceful_shutdown()` | SIGINT/SIGTERM handler (see __main__'s add_signal_handler calls): notify every logged-in player and save their state before the process exits. |
| `await Server.start()` | Start both the JSON and PETSCII listeners. |
| `await run_until_stopped(server, test_time=0.0)` | Run *server* until SIGINT/SIGTERM (graceful_shutdown() first) or until start() returns on its own. |

### `network_context.py`

What `ctx` is. `GameContext` is for the JSON clients, `PETSCIINetworkContext` is for Commodores, and both have the same functions, so you never have to ask which one you've got.

| Name | What it does |
|---|---|
| `class GuestPlayer` | A player who hasn't authenticated (or never will). |
| `class BaseContext` | Abstract base defining the interface all context objects must provide. Game code should type-hint against BaseContext (or GameContext for server-side code that needs server/client access). |
| `await BaseContext.send(*lines)` | Send lines to the player, paginating automatically if they exceed screen height. |
| `await BaseContext.send_room(*lines, exclude_self=False)` | What every kind of connection has to provide. |
| `await BaseContext.prompt(prompt_text='', preamble_lines=None)` | What every kind of connection has to provide. |
| `await BaseContext.flush_turn(*, paginate=True)` | Emit any output buffered during the current turn. No-op by default; GameContext overrides it to make the combined-output "-- More --" pagination decision. |
| `class GameContext` | Context for a connected player using the JSON wire protocol. Used by Python clients, web clients, and ANSI terminals that speak the TADA JSON Message format. |
| `await GameContext.send(*lines, flush=False)` | Format and send text to this player over the JSON wire. Lines are word-wrapped and bracket-highlighted for this player's terminal settings before being packed into a Message. |
| `await GameContext.flush_turn(*, paginate=True)` | Emit everything send() buffered during this turn as one combined block, so the "-- More --" pagination decision is made against the cumulative total instead of per send() call (ALPHA_TESTERS.md: "More Prompt doesn't trigger when output is split across separate send() calls"). |
| `await GameContext.send_room(*lines, exclude_self=False)` | Send text to all players in the same room via each recipient's ctx. |
| `await GameContext.prompt(prompt_text='', preamble_lines=None)` | Send optional preamble + a prompt, then await a single-line JSON response. Returns the stripped response string. |
| `GameContext.set_prompt(text)` | Update the prompt string appended to each send(). |
| `GameContext.for_guest(reader, writer, server, client)` | Create a GameContext with a GuestPlayer stub for the pre-login phase. Replace ctx.player with a real Player after authentication. |
| `class PETSCIINetworkContext` | GameContext variant for Commodore 64/128 clients. |
| `await PETSCIINetworkContext.send(*lines, flush=False)` | Encode and send as raw PETSCII bytes — no JSON envelope. Automatically paginates when output exceeds the player's screen height. |
| `await PETSCIINetworkContext.send_raw(data)` | Write *data* straight to the socket -- no PETSCII encoding, no line formatting, no pagination. |
| `await PETSCIINetworkContext.prompt(prompt_text='', preamble_lines=None)` | Send raw PETSCII prompt, read CR-terminated response. |
| `await PETSCIINetworkContext.send_room(*lines, exclude_self=False)` | Broadcast via each recipient's own ctx so encoding is correct. Same room, level and virtual area -- see GameContext.send_room(). |
| `PETSCIINetworkContext.for_guest(reader, writer, server, client, screen_columns=40)` | Create with a 40-col PETSCII GuestPlayer for a Commodore client. |

### `net_common.py`

Passwords, the battle log, and the JSON message that the server and the clients send each other (`Message`). `run_server_dir` is the folder everything is saved in. Tests and throwaway servers change it, so read it when you need it (`net_common.run_server_dir`), and don't import it by name.

| Name | What it does |
|---|---|
| `user_dir()` | Directory holding per-account login-\<username>.json credential files. |
| `append_battle_log(entry)` | Append a timestamped line to battle.log in the current run directory. |
| `petscii_unsafe_password_chars(password)` | Return the distinct characters in *password* outside PETSCII_SAFE_PASSWORD_CHARS, in first-seen order. Empty result means the password is safe to set/type identically from any client type. |
| `hash_password(password)` | Hash *password* for storage in a login-\<username>.json credential file. |
| `verify_password(password, stored)` | Check *password* against *stored*, from a credential file. |
| `class K` | Choices: `id`, `password`, `code`, `hash`, `salt`, `invite`, `user`, `translation`. |
| `class Mode` | Choices: `init`, `guest`, `new_player`, `login`, `app`, `bye`. |
| `class MessageType` | Choices: `INIT`, `SYSTEM`, `ANNOUNCEMENT`, `REGULAR`, `shout`, `page`, `say`, `mumble`, `emote`, `whisper`. |
| `to_jsonb(obj)` | Serialize an object to JSON bytes. Enums are converted to their names. Dataclasses are converted to dicts. |
| `from_jsonb(b)` | Deserialize JSON bytes to Python object (usually dict). Returns None on empty input. |
| `class Message` | Fields: `lines`, `changes`, `choices`, `prompt`, `error`, `error_line`, `mode`, `type`. |
| `class ClientInfo` | Information about a connected client. |
| `class ClientManager` | Manages connected clients and handles broadcasting messages. |
| `ClientManager.add_client(user_id, handler)` | Add a new client to the manager. |
| `ClientManager.remove_client(user_id)` | Remove a client from the manager. |
| `ClientManager.update_activity(user_id)` | Note that a client has just done something. |
| `ClientManager.get_online_client_info()` | Who's connected. |
| `ClientManager.broadcast(message, exclude_user_ids=set())` | Broadcast a message to all connected clients, excluding specified user IDs. |

### `net_client.py`

`Client` holds what the server knows about a connection: `ctx.client.room`, `ctx.client.mode` and so on. The rest is an old client program that the game doesn't use.

| Name | What it does |
|---|---|
| `class Init` | Fields: `id`, `key`, `mode`, `protocol`. |
| `class Client` | Information about clients connecting to the TADA server. |
| `Client.set_user(user_id)` | Set the current user ID. |
| `Client.set_password(password)` | Set the current password. |
| `Client.connect(host, port, server_id, server_key, protocol_version, translation)` | Start the client and connect to the server. |
| `Client.default(command)` | Send a command to the server. |
| `Client.close()` | Close the client connection and clean up resources. |
| `Client.init_success_lines(request)` | Show the first lines after connecting. |
| `Client.process_request(request)` | Process a request from the server. |
| `class CommodoreClient` | Client that sends just lines of text for Commodore clients. |
| `get_input(prompt, hidden=False)` | Get input from user, optionally hiding the input. |
| `main()` | The old client program. It doesn't work any more. |

### `config.py`

The settings for the whole server (`from config import config`), saved in `server_config.json`.

| Name | What it does |
|---|---|
| `class SettingInfo` | One SETTINGS_METADATA entry: value type, admin-facing description, and a human-readable display label (Ryan: map the raw snake_case key to a proper string for display -- 'victory_item_number' shows as 'Victory Item', not the bare key). |
| `setting_label(key)` | Display label for *key*, falling back to a Title Case guess (underscores -> spaces) for anything missing from SETTINGS_METADATA -- shouldn't normally happen, but keeps callers crash-free. |
| `format_value(value)` | Render a config value for display (On/Off for bools, str() otherwise). |
| `parse_value(key, raw)` | Parse a raw string into the type SETTINGS_METADATA declares for *key*. Raises ValueError with a player/sysop-facing message on a bad value; callers don't need to add their own type-error text. |
| `resolve_key(partial)` | Resolve a (possibly abbreviated) setting name against SETTINGS_METADATA. |
| `class ServerConfig` | Manages server configuration including optional features like invites. |
| `ServerConfig.get(key, default=None)` | Get a configuration value. |
| `ServerConfig.set(key, value)` | Set a configuration value and save to file. |
| `ServerConfig.set_validated(key, value)` | Set a value by SETTINGS_METADATA key, going through this class's own @property setter when one exists (e.g. victory_type's validation, session_time_limit_minutes' clamping) and falling back to set() otherwise. |
| `ServerConfig.require_invites` | Whether invites are required for registration. |
| `ServerConfig.dwarf_silver` | Silver The Dwarf has stolen so far, server-wide (see _default_config's comment). Awarded in full to whoever kills him. |
| `ServerConfig.dwarf_move_interval_minutes` | Minutes between the Dwarf relocating to a new level-1 room (encounters/dwarf.py's maybe_relocate()). |
| `ServerConfig.survival_tick_interval` | Commands between each hunger/thirst depletion step (survival.py's survival_tick()). |
| `ServerConfig.survival_max` | Maximum (and starting) value for the food/drink hunger/thirst counters (survival.py's old hardcoded _MAX=20) -- also the upper bound commands/editplayer.py's Food/Drink editors clamp to. |
| `ServerConfig.game_name` | Display name for this game instance (SPUR.CONTROL.S config2). |
| `ServerConfig.session_time_limit_minutes` | Per-session time limit in minutes (SPUR.CONTROL.S time.set), 0-90, 0 meaning unlimited. |
| `ServerConfig.victory_type` | What escaping via the level 6 ladder up (room 117, "Shimmering Portal") requires to count as a win: 'silver' (victory_silver_amount in hand), 'item' (carrying victory_item_number), or 'both' (SPUR.CONTROL.S's object label, go=1/2/3). |
| `ServerConfig.victory_silver_amount` | Silver required in hand to win, when victory_type is 'silver' or 'both' (SPUR's oh/ol, here as a single amount). |
| `ServerConfig.victory_item_number` | objects.json Treasure item number required to win, when victory_type is 'item' or 'both' (SPUR's og); 0 = none set. |
| `ServerConfig.ansi_port` | Listen port for the JSON/ANSI wire protocol (simple_server.py's DEFAULT_PORT). Changing this has no effect until the server restarts. |
| `ServerConfig.petscii_port` | Listen port for raw PETSCII byte connections (simple_server.py's PETSCII_PORT). Changing this has no effect until the server restarts. |
| `ServerConfig.host` | Server listen host/interface, shared by both ports. Changing this has no effect until the server restarts. |
| `ServerConfig.server_timezone` | IANA zone name the server's own naive timestamps are considered to be in, or '' for "whatever the OS is set to" (see SETTINGS_METADATA's entry and formatting.format_player_datetime()). |
| `ServerConfig.birthday_greeting_enabled` | Whether logon_events/birthday.py's login-time birthday greeting runs at all (see SETTINGS_METADATA's entry). |
| `ServerConfig.nightly_recruit_digest_enabled` | Whether tools/nightly_recruit_digest.py's cron job runs at all (see SETTINGS_METADATA's entry). |
| `ServerConfig.nightly_guild_maintenance_enabled` | Whether tools/nightly_guild_maintenance.py's cron job runs at all (see SETTINGS_METADATA's entry). |

### `presence.py`

Who's in which indoor place, and letting ordinary commands work there. See the guide's [chapter 8](PROGRAMMERS_GUIDE.md#8-indoor-places).

| Name | What it does |
|---|---|
| `close_if_quit(ctx, result)` | Call with a command's result when running it from an area's prompt. |
| `await try_global_command(ctx, raw)` | Attempt to dispatch *raw* as a normal game command from inside a virtual area's own prompt loop (Olly's, the Bar, the Bank, etc.). |
| `await prompt_in_area(ctx, prompt_text, answers, preamble_lines=None)` | ctx.prompt(), but the player can also use ordinary commands (SAY, WHO, INV...) before answering; the question is then asked again. |
| `await prompt_with_talk(ctx, *args, **kwargs)` | ctx.prompt(), but SAY, POSE and WHISPER work and the question is then asked again. |
| `await prompt_with_commands(ctx, *args, own_words=(), **kwargs)` | ctx.prompt() for a menu that acts on the first letter typed: whole words that are commands ('who', 'look', 'say hello') run as commands, and the question is asked again. |
| `occupants(server, area)` | Return all server-side clients currently in *area*. |
| `others_present(ctx, area)` | Return names of other players in *area*, excluding the caller. |
| `await broadcast_area(ctx, area, message)` | Send *message* to every occupant of *area* (on the sender's level, in the sender's room) except the sender. |
| `await broadcast_open_room(ctx, message)` | Send *message* to players in the same map room who are NOT in any virtual sub-area. |
| `await broadcast_nearby(ctx, message)` | *message* to whoever can see the player right now: the occupants of the virtual area they're standing in (the Shoppe, when they step up to its elevator), or the open room if they aren't in one. |
| `current_area(client)` | The virtual area *client* is standing in, or None in an ordinary map room. (virtual_location won't do: reading news or editing text sets that as well.) |
| `describe_area(ctx, area)` | What the player sees in *area* -- LOOK's answer there, instead of the map room the area's entrance is in. |
| `await enter_area(ctx, area)` | Mark this client as being in *area* and notify other occupants. |
| `await leave_area(ctx, area)` | Put this client back where they were before enter_area() -- the enclosing area, or the open room -- and tell the area left and the place they're back in. |
| `await visit_area(ctx, area)` | Everything about a visit to *area* that concerns other players. |

### `room_notices.py`

What other players in a room are told when someone comes or goes, and who counts as "in the same room".

| Name | What it does |
|---|---|
| `room_of(client)` | (level, room) for a connected client. The level is the player's map_level (set on every level change, see Server._teleport_to); anything without one counts as level 1, the same default _move() uses. |
| `location_of(client)` | (level, room, area): room_of() plus the virtual area the client is standing in (presence.py's enter_area() -- the Shoppe, the elevator inside it, the bar, a guild), None for the open room. |
| `departure_line(player, direction)` | 'Ryan moves north.' / 'Ryan and his party move up.' None for a direction this doesn't know (nothing is said then). |
| `arrival_line(player, direction)` | *direction* is the way the player went: moving north, they enter from the south. Moving up, they arrive from below. None, like departure_line(), for an unknown direction. |
| `names_phrase(names)` | 'Frodo' / 'Frodo and Sam' / 'Frodo, Sam and Pippin'. |
| `group_departure_line(player, direction, following)` | 'Rulan leaves north, with Frodo and Sam following.' (the room left). With nobody conscious following, the plain departure_line(). |
| `leader_departure_line(direction, following)` | 'You leave north, with Frodo and Sam following.' -- the leader's own view; None when nobody conscious is following (a solo move says nothing to the mover). |
| `group_arrival_line(player, direction, following)` | 'Rulan arrives from the south, with Frodo and Sam following.' (the room reached; *direction* is the way they went, as in arrival_line()). With nobody conscious following, the plain arrival_line(). |
| `flight_line(direction, flyers, climbers, *, leader=None)` | 'You fly up, while Frodo and Sam climb behind you.' -- what a flying leader reads (flight.py). |
| `carry_line(player, unconscious)` | 'Rulan carries Bilbo, who is unconscious.' (plural: 'Bilbo and Frodo, who are unconscious'). None if nobody is being carried. |
| `you_carry_line(unconscious)` | 'You carry Bilbo, who is unconscious.' -- the leader's own view. |
| `await notify_except(ctx, lines, exclude_clients)` | Like notify(), but also leaves out *exclude_clients* (followers moving with the leader, who get their own "You follow ..." instead). |
| `await notify(ctx, line)` | ctx.send_room(*line*) to everyone else here, if there's a line. |
| `the(name)` | 'the leather armor', but 'The Howling' as-is -- a name that already starts with an article doesn't get a second one. |
| `who(player)` | The player's name for a notice ('Someone' if there isn't one). |
| `beam_out_line(player, malfunction=False)` | 'Ryan shimmers and fades away!' / 'Ryan flickers erratically and vanishes!' -- 'Ryan and his party shimmer and fade away!' etc. |
| `beam_in_line(player, malfunction=False)` | 'Ryan shimmers into view!' / 'Ryan flickers into view, looking dazed.' |
| `mount_line(player, mount_name)` | "Ryan climbs onto Shadowfax." |
| `dismount_line(player, mount_name=None)` | "Ryan dismounts Shadowfax." |
| `balk_dismount_line(player)` | The horse won't go in the water, so the rider gets off. |

### `command_version.py`

Per-command "last changed" info for #version/#ver.

| Name | What it does |
|---|---|
| `get_command_version(command)` | Return a human-readable "last changed" date for *command*'s own source file (a Command instance or class). |

## Text, color and menus

Everything about how the game looks.

### `formatting.py`

Turns plain text with color codes into what each kind of screen needs. `ctx.send()` uses it for you. What you'll want yourself is mostly `titled_box()`, `border_style_for_ctx()` and the date functions. `PETSCII_CONTROL_CODES` and `ANSI_COLOR_CODES` list the color names.

| Name | What it does |
|---|---|
| `class HasClientSettings` | Fields: `screen_columns`, `screen_rows`. |
| `class ColorCodec` | Translates abstract color/style tokens into terminal-specific strings. Implement one per translation target (ANSI, PETSCII, plain, etc.) |
| `ColorCodec.highlight_on()` | What starts a highlight on this kind of screen. |
| `ColorCodec.highlight_off()` | What ends it. |
| `ColorCodec.reset()` | What goes back to the player's normal color. |
| `class ANSICodec` | ANSI color codes via colorama. |
| `ANSICodec.highlight_on()` | The same, for a PC terminal. |
| `ANSICodec.highlight_off()` | The same, for a PC terminal. |
| `ANSICodec.reset()` | The same, for a PC terminal. |
| `class PlainCodec` | No color codes — plain ASCII output. |
| `PlainCodec.highlight_on()` | Nothing: plain text has no colors. |
| `PlainCodec.highlight_off()` | Nothing. |
| `PlainCodec.reset()` | Nothing. |
| `class PETSCIICodec` | Commodore PETSCII color/reverse codes. Reverse video is used for [bracket] highlighting since it works on all Commodore models without needing a specific color. |
| `PETSCIICodec.highlight_on()` | The same, for a Commodore. |
| `PETSCIICodec.highlight_off()` | The same, for a Commodore. |
| `PETSCIICodec.reset()` | The same, for a Commodore. |
| `petscii_encode(text, codec_name='petscii_c64en_lc', reset_color=None, command_color=None, ...)` | Encode a string for transmission to a Commodore client. |
| `petscii_encode_lines(lines, codec_name='petscii_c64en_lc', line_ending=b'\r', screen_columns=0, ...)` | Encode a list of formatted strings for a Commodore client. Each line is encoded via petscii_encode() and joined with the Commodore line ending (CR by default). |
| `ansi_encode(text, reset_color=None, command_color=None)` | Replace \|token\| color sequences with ANSI escape codes. Text passes through unchanged except for recognised \|token\| sequences. Unrecognised tokens are left as-is and logged at WARNING. |
| `ansi_encode_lines(lines, reset_color=None, command_color=None)` | Apply ansi_encode() to each line in a list. Use this in GameContext.send() after format_lines() for ANSI clients. |
| `plain_encode(text)` | Strip all \|token\| sequences for plain-text clients. An escaped \|\|token\|\| survives as the literal \|token\| it's meant to display -- see _TOKEN_RE's comment. |
| `plain_encode_lines(lines)` | Apply plain_encode() to each line. |
| `highlight_brackets(text, codec)` | Replace [bracketed text] with color-coded equivalents. Uses the codec's highlight_on/highlight_off to wrap matched text. |
| `wrap_text(text, width, initial_indent='', subsequent_indent='')` | Word-wrap a single string to `width` visible columns. `\|token\|` color sequences are treated as zero-width so they don't cause premature line breaks. Returns a list of wrapped lines. |
| `format_bullet(text, width)` | Format a bullet point, wrapping continuation lines with hanging indent. Input text should already have the '* ' prefix stripped. |
| `numbered_list(items, width)` | Format *items* as a numbered list (1., 2., 3., ...), wrapping continuation lines with a hanging indent so they align under the text rather than the number -- same idea as format_bullet(), but for a whole list of items at once instead of one already-numbered line. |
| `format_line(text, width, codec)` | Format a single line of text: 1. Apply bracket highlighting 2. Detect bullet points 3. Word-wrap to width |
| `format_lines(lines, settings, codec=None)` | Format a list of strings for output to a player's terminal. Applies bracket highlighting, bullet formatting, and word-wrapping. |
| `codec_for_settings(settings)` | Return the appropriate ColorCodec for a ClientSettings object. Falls back to PlainCodec if the translation type can't be determined. |
| `border_style_for_ctx(ctx)` | Return the right Table/make_box border style name for this context. |
| `format_player_datetime(dt, player)` | Render *dt* using *player*'s PREFS timezone/date-format choice (commands/prefs.py's 'Z'/'D' rows, ClientSettings.timezone/ date_format -- New in TADA). |
| `format_player_time(dt, player)` | Render *dt* (time-of-day only) using *player*'s PREFS timezone/ time-format choice (commands/prefs.py's 'Z'/'F' rows, ClientSettings.timezone/time_format -- New in TADA). |
| `hrule_char(ctx)` | Return the single horizontal-rule character for this client's border style. |
| `guild_sigil_for(ctx, alignment)` | Return a colorized guild-territory sigil for *alignment*, styled for ctx's terminal type. None for NEUTRAL/unset/unrecognized -- NEUTRAL means "no marker" (see base_classes.RoomAlignment's docstring). |
| `make_header(text, char='=')` | Return a two-line header: the text and an underline of equal length. |
| `underline(text, ctx)` | Return [text, rule] where the rule character matches the client's border style. |
| `make_rule(width, char='-')` | Return a horizontal rule string of `width` characters. |
| `make_box(lines, title='', width=60, codec=None, frame_color=None, title_color=None, ...)` | Wrap lines in a box with an optional title. |
| `make_box_for_settings(settings, lines, title='', width=None, frame_color=None, title_color=None, text_color=None)` | Convenience wrapper: build a box sized and styled for *settings*. |
| `titled_box(ctx, title, body, width=None, frame_color=None, title_color=None, text_color=None)` | Word-wrap *body* and wrap it in a titled, terminal-aware box via make_box_for_settings(). |
| `class Justification` | Choices: `LEFT`, `CENTER`, `RIGHT`, `EXPAND`, `PACK`, `INDENT`, `UN_INDENT`. |
| `class LineFlag` | Choices: `MUTABLE`, `IMMUTABLE`, `QUOTE`. |
| `class BorderRole` | Which part of a border box a Line represents. |
| `class Border` | Fields: `char`, `role`. |
| `class Line` | Fields: `text`, `justification`, `line_flag`, `border`. |
| `Line.render(width)` | Return this line padded/justified (and, if a Border tagged it, boxed) to `width` columns -- screen-width independent: storing *how* to justify, rather than baking padding into .text, means the same Line renders correctly for two players with different screen widths -- and the same reasoning extends to Border below. |
| `Line.to_dict()` | JSON-safe representation for persisting saved content (see serialize_lines()/deserialize_lines()) -- only non-default fields are included, so plain unformatted lines stay compact. |
| `Line.from_dict(d)` | A `Line` from a save file. |
| `serialize_lines(lines)` | Structured form of a Line list, JSON-safe -- what callers persisting saved content (e.g. news.py's item['body']) should store, instead of pre-rendered strings, so it can be re-rendered per-viewer later via render_lines() rather than being frozen at the author's own screen width/terminal type. |
| `deserialize_lines(data)` | Inverse of serialize_lines(). |
| `render_lines(lines, ctx, width)` | Render a full list of Lines to display strings, one output string per input Line (same length in and out -- callers can freely index into the result with whatever range they actually wanted, even a slice that only partly overlaps a box). |
| `flatten_send_args(*args)` | Flatten the variable args passed to ctx.send() into a single list of strings. Handles: single strings, multiple strings, lists of strings, mixed. Shared by GameContext.send() and TerminalContext.send(). |

### `markup_tokens.py`

Finds `|color|` codes in text.

| Name | What it does |
|---|---|
| `escaped_literal(match)` | What an escaped match ('\|\|red\|\|', '!!tab:2!!') displays as: the single-delimiter markup, same delimiter ('\|red\|', '!tab:2!'). |
| `displayed(text)` | *text* as it shows on screen: real tokens gone (zero width), escaped ones as their literal markup. |
| `strip_real(text)` | Drop real tokens but keep escaped ones exactly as written, so text passed on still *displays* them rather than turning into markup. |

### `table.py`

Draws tables that fit the player's screen.

| Name | What it does |
|---|---|
| `class Align` | Choices: `LEFT`, `CENTER`, `RIGHT`. |
| `class Border` | Line-drawing characters for table borders. |
| `class Column` | Header + display options for one column. |
| `class ZebraColors` | \|token\| color names for a table's alternating data rows. |
| `class Table` | Plain-text table with optional title, wrapping cells, per-column alignment. |
| `Table.add_row(row)` | Append a data row. Extra cells are ignored; missing cells become ''. |
| `Table.set_footer(text)` | Set an optional footer line shown below the last data row. |
| `Table.clear()` | Remove all data rows. |
| `Table.render(width=78)` | Render the table to a list of strings, each at most *width* chars. |
| `make_table(headers, rows, title='', width=78, **kwargs)` | One-shot helper: build a table and return rendered lines immediately. |

### `menu_system.py`

Menus with numbered choices. Start one with `run_menu()`.

| Name | What it does |
|---|---|
| `class MenuColor` | \|token\| color names for each part of a rendered menu. |
| `class MenuItem` | One entry in a Menu. |
| `MenuItem.is_header` | True if this item is a section header (no action or submenu). |
| `class Menu` | A titled list of MenuItems. |
| `Menu.rendered_title` | The title as it should look now, if it's a function. |
| `Menu.add_item(item)` | Add a `MenuItem` to the end. |
| `Menu.selectable` | Items that can be selected (not headers). |
| `format_menu_lines(ctx, menu)` | Return a list of formatted strings representing the menu. Screen width is read from ctx.player.client_settings.screen_columns. |
| `await print_menu(ctx, menu)` | Format and send the menu to the player via ctx.send(). |
| `await get_user_choice(ctx, menu, stack_depth=1)` | Prompt the player for a menu choice and return the selected MenuItem. |
| `await navigate_menu(ctx, menu_stack)` | Interactive async menu loop. Pushes submenus onto the stack; pops on empty input; exits when stack empty. |
| `await run_menu(ctx, menu_hierarchy)` | Entry point for running a menu hierarchy. |

### `text_editor.py`

The line editor that players write mail, news and board posts in. Start it with `run_editor()`.

| Name | What it does |
|---|---|
| `class DefaultLineRange` | What an omitted line range defaults to for a given dot-command. |
| `class CommandFlags` | Documents what a dot-command accepts, mirrored from the gist. |
| `class EditorMode` | Whether the editor is inserting, and whether it shows line numbers. |
| `class LineRange` | A 1-based, inclusive line range. Either end may be None (only when the owning command takes no range at all -- see DefaultLineRange.NONE). |
| `class Cursor` | Row/column position within the buffer -- not used by this line-at-a-time port yet, kept as a forward-compatible stub for a possible future full-screen editor over raw keystrokes (see the module docstring's "Not ported" section). |
| `class Buffer` | Fields: `lines`, `current_line`, `cursor`. |
| `Buffer.used_lines` | How many lines have been written. |
| `Buffer.line_slice(line_range)` | Convert a 1-based LineRange to a 0-based range() for indexing into self.lines, clamped to what's actually there. |
| `class DotCommand` | Fields: `command_key`, `command_text`, `default_line_range`, `flags`, `function_name`, `help_text`. |
| `process_line_range_string(range_str, buffer, default=DefaultLineRange.ALL_LINES)` | Parse an ed-style line range: `x`, `x-`, `x-y`, `-y`, `x-+n`, or empty (resolved against `default`). Out-of-range or reversed values are clamped into what the buffer actually has, rather than left invalid -- e.g. |
| `parse_multi_select(spec, count)` | Comma-separated multi-select over a 1-based list of *count* items, e.g. |
| `class Editor` | One writing session: the text, the undo history and the commands. |
| `Editor.is_admin()` | May this player use the file commands? |
| `Editor.find_command(key)` | The dot-command with this letter, or `None`. |
| `Editor.checkpoint()` | Push a snapshot of the buffer onto the undo stack, and clear the redo stack -- any new change invalidates whatever was previously redo-able. |
| `save_recovery_file(ctx, editor)` | Dump *editor*'s current (unsaved) buffer to a timestamped file under _recovery_dir(), structurally (formatting.serialize_lines()'s output -- same shape news.py/board.py store, so EDIT can reuse deserialize_lines()/render_lines() to show it back per-viewer). |
| `find_recovery_file(player_name)` | Most recent recovery file for *player_name*, if any -- filenames are `<safe_name>-<YYYYmmdd_HHMMSS>.json`, so lexical order is chronological order. |
| `delete_recovery_file(path)` | Discard a recovery file once its content has been resumed/handled. |
| `load_recovery_file(path)` | Parse a recovery file written by save_recovery_file(). |
| `await run_editor(ctx, initial_lines=None, activity_id=None, activity_label=None)` | Run an editing session. |

### `terminal.py`

A player's screen settings (`ClientSettings`), colors and keyboard codes. The menus near the end are left over from an older design. Players change their settings with `prefs`.

| Name | What it does |
|---|---|
| `class KeyboardKeyName` | Choices: `RETURN`, `ENTER`, `BACKSPACE`, `DELETE`, `INSERT`. |
| `class KeyboardKeyCodes` | Choices: `RETURN`, `ENTER`, `BACKSPACE`, `DELETE`, `INSERT`. |
| `class KeyCodes` | Choices: `RETURN`, `ENTER`, `BACKSPACE`, `DELETE`, `INSERT`, `ESCAPE`, `SPACE`, `CURSOR_LEFT`, `CURSOR_RIGHT`, `CURSOR_UP` and others. |
| `class CommodoreKeyCodes` | What a Commodore's special keys send. |
| `class ANSIGraphicsChars` | Choices: `CORNER_UPPER_LEFT`, `CORNER_UPPER_RIGHT`, `CORNER_LOWER_LEFT`, `CORNER_LOWER_RIGHT`, `HORIZONTAL_LINE`, `VERTICAL_LINE`, `TOP_TEE`, `BOTTOM_TEE`, `LEFT_TEE`, `RIGHT_TEE` and others. |
| `class CommodoreGraphicsChars` | Choices: `DISABLE_CASE_SWITCH`, `ENABLE_CASE_SWITCH`, `LOWERCASE`, `REVERSE_ON`, `REVERSE_OFF`, `UPPERCASE`, `CORNER_UPPER_LEFT`, `CORNER_UPPER_RIGHT`, `CORNER_LOWER_LEFT`, `CORNER_LOWER_RIGHT` and others. |
| `class LineEnding` | The ways to end a line: CR, LF or both. |
| `class ColorName` | Choices: `BLACK`, `WHITE`, `RED`, `CYAN`, `PURPLE`, `DARK_GREEN`, `DARK_BLUE`, `YELLOW`, `ORANGE`, `BROWN` and others. |
| `class ANSIColors` | The color codes for PC terminals. |
| `class CBMColors` | Choices: `BLACK`, `WHITE`, `RED`, `CYAN`, `PURPLE`, `DARK_GREEN`, `DARK_BLUE`, `YELLOW`, `ORANGE`, `BROWN` and others. |
| `class Translation` | Choices: `PETSCII`, `ASCII`, `ANSI`. |
| `class TabSettings` | How wide a tab is, and what the Tab key does. |
| `TabSettings.to_dict()` | Ready to save. |
| `TabSettings.from_dict(data)` | From a save file. |
| `class TerminalColors` | The colors a player has chosen. |
| `TerminalColors.to_dict()` | Ready to save. |
| `TerminalColors.from_dict(data)` | From a save file. |
| `class ClientSettings` | Fields: `screen_rows`, `screen_columns`, `translation`, `colors`, `border_style`, `has_color`, `start_underline`, `stop_underline`, `reverse_on`, `reverse_off` and others. |
| `ClientSettings.to_dict()` | Ready to save. |
| `ClientSettings.from_dict(data)` | From a save file. |
| `settings_menu(player)` | Left over from an older design. |
| `tab_edit(player)` | Left over from an older design. |
| `horizontal_ruler(player)` | Display a horizontal ruler for x-position debugging |
| `edit_screen_rows(player)` | Left over from an older design. |
| `keyboard_settings(player)` | Left over from an older design. |
| `color_settings(player)` | Left over from an older design. |
| `test_graphics_output(player)` | Left over from an older design. |
| `class CommodoreClient` | Fields: `name`, `rows`, `columns`, `translation`, `return_key`, `line_ending`, `tab`, `has_color`, `start_underline`, `stop_underline`. |
| `class Commodore128_40Col` | Settings for a Commodore 128 with a 40-column screen. |
| `class Commodore128_80Col` | Settings for a Commodore 128 with an 80-column screen. |
| `class Commodore64` | Settings for a Commodore 64. |
| `class Output` | Left over from an older design. |
| `Output.output(message)` | Left over from an older design. |
| `Output.process_message(player, message)` | Left over from an older design. |

### `screen_size.py`

Ask a guest how big their screen is, with rulers.

| Name | What it does |
|---|---|
| `clamp(value, low, high)` | *value* moved into range, or None if it isn't a usable size at all. |
| `ruler_across(width=MAX_COLS)` | '....5...10...15': each number ends in the column it names. |
| `ruler_down(below)` | Numbers counting down to the bottom of the screen. *below* is how many rows are printed under them, so the number left at the top of the screen is its height. |
| `await ask_screen_size(ctx)` | Measure the screen and set the player's columns and rows. Pressing Return at either question keeps what they have. |

### `banner.py`

Login banner display.

| Name | What it does |
|---|---|
| `load_banner(path)` | Load the banner file into a list of lines. Returns [] if missing. |
| `load_banner_for(ctx, ansi_path, petscii_path)` | Load the appropriate banner based on the client's terminal type. Falls back to the ANSI banner if the PETSCII banner is missing. |

### `tada_utilities.py`

Small helpers used everywhere: asking for input, pronouns, lists of names and finding players.

| Name | What it does |
|---|---|
| `await prompt_client(ctx, preamble_lines=None, prompt_text='')` | Send optional preamble lines and a prompt to the client, then await a single-line response. Returns the response string, or '' on failure. |
| `await header(ctx, header_text='')` | Display a section header with an underline, e.g.: |
| `await input_string(ctx, default='', prompt='', allow_empty=True, keep_msg=True, ...)` | Prompt for a string, returning ``default`` if the user hits Return. |
| `await input_number_range(ctx, default=None, prompt_msg='', min_value=1, max_value=10, out_of_bounds_msg=None)` | Ask for a whole number between two limits. **Crashes if the player disconnects while it waits**, so use `ctx.prompt()` and check for `None` instead. |
| `await input_yes_no(ctx, prompt, default=None)` | Prompt for a yes/no response, returning True for 'y' and False for 'n'. Loops until a valid response is given. |
| `await set_logging_level(ctx)` | Display the current logging level, prompt the user to select a new one, and apply the change. |
| `a_or_an(string, capitalize=False)` | Return 'a' or 'an' '\<string>' based on the first letter. |
| `get_article_and_quantity(item_name)` | Determines the correct article ('a', 'an', or 'some') for a given item name. Assumes plurality if the name ends in 's'. |
| `is_or_are(item_name)` | Return 'are' if *item_name* reads as plural, else 'is'. |
| `oxford_comma_list(items, conjunction='and')` | Return a grammatically correct comma-separated list with Oxford comma. |
| `grammatical_list(item_list)` | List items with correct articles and Oxford comma. |
| `list_players_in_room(player_list)` | List players in a room grammatically. |
| `format_quote(quote_text, reader_name)` | Format a player's personal quote for display to *reader_name*. |
| `bulleted_list_format(text, width, initial_indent='* ', subsequent_indent='  ')` | Format a paragraph as a wrapped bullet point. |
| `make_random_id()` | Return a random ID in the range [1, 65536]. |
| `get_pronoun(character, pronoun_type, capitalize=False)` | Returns the correct pronoun based on character and grammatical type. |
| `class_display_name(char_class, gender=None)` | Player-facing class name -- "Witch" for a female Wizard, the enum's plain value otherwise. |
| `player_class_display_name(player)` | class_display_name() for a Player/Ally/Monster-like object exposing .char_class/.gender, e.g. `player_class_display_name(ctx.player)`. |
| `substitute_tokens(text, subject, owner_pronoun='your')` | Replace %-tokens in *text* with attributes of *subject* (a Player, Ally, or Monster -- anything exposing .name/.gender/.char_class/.char_race). |
| `frame_text(ctx, text, title='')` | Wrap a string in a box using box-drawing characters. Returns a list of strings; does not send to player directly. |
| `tip(ctx, title, message)` | Return a formatted tip box, or [] if the player is in expert mode. Caller is responsible for sending the returned lines. |
| `await fileread(ctx, filename)` | Display a text file to the player. Pagination is handled automatically by ctx.send() when the file has more lines than the player's screen height. |
| `online_player_names(server)` | Return display names of all currently connected players. |
| `known_player_names()` | Return ids of all players that have a save file, online or not. |
| `is_online(server, name)` | Return True if a player with this name is currently connected. |
| `find_players(server, pattern)` | Return sorted names matching pattern, checking online clients then save files. |
| `player_exists(server, name)` | Return True if the name belongs to an online player or has a save file. |

### `date_cursor.py`

Asks how far back to show things, such as news since a date.

| Name | What it does |
|---|---|
| `parse_date_offset(text)` | Parse '+7' / '-3' as a signed day count. None if *text* isn't in that exact shape -- caller falls back to the other parse strategies. |
| `resolve_date_cursor(text, player, current)` | Parse *text* into a new cursor value. |
| `await prompt_date_cursor(ctx, player, current, *, label, note='')` | Prompt for and parse a new value for a date-cursor field named *label* (used in prompt/status text, e.g. 'news threshold'). |

### `parse_date.py`

Flexible date and date-range parser (dateutil-backed).

| Name | What it does |
|---|---|
| `parse_date(text, year=None)` | Parse a single date string. Returns a date or None on failure. |
| `parse_date_range(text, year=None)` | Parse a date range string into a (start, end) pair. |
| `parse_relative_date(text, today=None)` | Parse a relative shortcut ('week', '2 weeks', '3 months ago', 'year', ...) as *today* minus that amount, using calendar-correct month/year arithmetic (dateutil.relativedelta) rather than a flat 30-/365-day approximation -- '1 month ago' from March 31 lands on Feb 28/29, not 30 days back. |

### `petscii_editor/canvas.py`

The picture being edited in the Commodore screen editor, and how it travels to the Commodore and back.

| Name | What it does |
|---|---|
| `class Canvas` | A WIDTH x HEIGHT grid of (PETSCII char code, C64 color 0-15) cells, row-major. chars/colors default to a blank white screen. |
| `encode_download(canvas)` | Encode *canvas* as a complete STREAM_START+STREAM_CONFIRM + length-prefixed byte stream, for sending to the C64 client via ctx.send_raw(). |
| `decode_upload(data, width=WIDTH, height=HEIGHT)` | Decode a client-uploaded canvas stream (same wire format as encode_download()) back into a Canvas. Raises ValueError on a malformed stream (wrong markers, wrong body length). |
| `render_lines(canvas)` | Render *canvas* into this codebase's `{$xx}`/`\|token\|` text format (formatting.py's petscii_encode()) -- one line per row, a `{$xx}` raw-byte literal per cell (guarantees an exact round trip regardless of what the byte value is, including ones that would otherwise collide with '{', '}', '\|' in the text itself), with a `\|colorname\|` token spliced in only when the color actually changes from the previous cell (matches how hand-authored banner files already write color runs, not one token per character). |

### `petscii_editor/session.py`

One editing session: send the picture, wait for the edited one, and save it.

| Name | What it does |
|---|---|
| `await stream_canvas_edit(ctx, path, *, opening_msg, timeout_msg, cancelled_msg, saved_msg, log_label)` | Open the visual canvas editor on *ctx*'s real Commodore connection for the canvas saved at *path* (created fresh if *path* doesn't hold one yet), and save whatever comes back. |

### `petscii_editor/store.py`

Saves and loads the pictures.

| Name | What it does |
|---|---|
| `path_for(name)` | Resolve a named banner/canvas to its on-disk path under run/server/petscii_canvases/ (runtime data, gitignored -- same convention as board.py's BOARD_FILE/news.py's NEWS_FILE, not checked into the source tree), sanitizing *name* the same way text_editor.py's user files do. |
| `load(path)` | Return a Canvas for a `[raw_petscii]` file, or a list of text lines for a `[tokenized]` file (or one with no header tag at all -- legacy content). [] if *path* doesn't exist. |
| `save(path, canvas)` | Write *canvas* to *path* as a `[raw_petscii]` file. |
| `save_tokenized(path, lines)` | Write *lines* to *path* as a `[tokenized]` file -- used for round-tripping today's plain-text banner format through the same header convention (not currently exercised by the editor itself, which only ever writes `[raw_petscii]`, but keeps the two writers symmetric with load()). |

### `sid_engine/frames.py`

Packs up music so the Commodore client can play it.

| Name | What it does |
|---|---|
| `encode_frame(writes)` | Encode one tick's register writes as (reg, val) pairs + FRAME_END. |
| `encode_stream(tune)` | Encode a full tune (an iterable of per-tick write dicts) as one or more STREAM_START+STREAM_CONFIRM length-prefixed chunks, concatenated back-to-back. |

### `sid_engine/sid_dump.py`

Plays a tune on a pretend 6502, and records what it sends to the sound chip.

| Name | What it does |
|---|---|
| `class SidEmulationError` | A tune's init/play routine misbehaved (never returned inside the cycle budget) -- distinct from SidFileError (a bad/unsupported file). |
| `convert(sid, *, song=None, num_frames, max_cycles_per_call=1000000)` | Yield one frame dict per emulated play() call: register offset (0-24) -> the last value written to it during that call, in the same shape sid_engine.frames.encode_stream() expects. |

### `sid_engine/sid_file.py`

Reads `.sid` music files.

| Name | What it does |
|---|---|
| `class SidFileError` | The file isn't a valid/supported .sid file. |
| `class SidFile` | Fields: `version`, `load_address`, `init_address`, `play_address`, `num_songs`, `start_song`, `speed`, `name`, `author`, `released` and others. |
| `parse(raw)` | Read a tune from bytes. |
| `load(path)` | Read a tune from a file. |

### `sid_engine/stub_tune.py`

A built-in test tune.

| Name | What it does |
|---|---|
| `generate()` | Yield one dict per tick: voice 1's arpeggio plus a sustained two-voice chord underneath. |

## Commands

[`PROGRAMMERS_GUIDE.md`](PROGRAMMERS_GUIDE.md#4-how-to-write-a-command) explains how to
write one. These are all the commands the server loads. Words under "Also" do
the same thing.

<!-- commands: start -->

| Command | Also | File | What it does |
|---|---|---|---|
| `#` | `teleport` `t` | `commands/teleport.py` | Teleport to a room by number or name. |
| `ask` |  | `commands/ask.py` | Ask a question aloud, or ask Gollum a riddle in his cave. |
| `attack` | `kill` `fight` `k` | `commands/attack.py` | Attack the monster in your current room. |
| `ban` | `unban` | `commands/ban.py` | Ban or unban a player account. |
| `banner` |  | `commands/banner_edit.py` | Edit a PETSCII banner/screen on your Commodore 64. |
| `board` | `bb` | `commands/board/board.py` | Read and post to the threaded message board. |
| `cast` |  | `commands/cast.py` | Cast a spell you know. |
| `config` | `cfg` | `commands/config.py` | View or change server-wide configuration. Admin/Dungeon Master only. |
| `connect` | `con` `login` | `commands/connect.py` | Connect to the server and log in. |
| `credits` |  | `commands/help_menu.py` | Who made this thing. |
| `dbg` |  | `commands/dbg.py` | Toggle debug mode on/off. |
| `die` |  | `commands/die.py` | End your life voluntarily. |
| `dismount` |  | `commands/dismount.py` | Get off your horse. |
| `douse` | `extinguish` | `commands/light.py` | Put out your torch or lantern. |
| `drink` |  | `commands/drink.py` | Drink something from your inventory. |
| `drop` | `discard` | `commands/drop.py` | Drop an item from your inventory. |
| `duel` |  | `combat/duel.py` | Challenge another player in your room to a duel. |
| `eat` |  | `commands/eat.py` | Eat to satisfy your hunger and get some Strength back. |
| `edit` |  | `commands/edit.py` | Edit a personal text file, or resume unsaved work from a shutdown. |
| `editdialogue` | `ed` | `commands/editdialogue.py` | Open the dialogue editor (admin only). |
| `editmonsters` | `em` | `commands/editmonsters.py` | Open the monster editor (admin only). |
| `editplayer` | `ep` | `commands/editplayer.py` | Edit player attributes, flags, and settings. (Admin/Dungeon Master only) |
| `editscenery` | `es` | `commands/editscenery.py` | Open the scenery editor (admin only). |
| `examine` | `x` | `commands/examine.py` | Take a close look at an item -- may reveal something LOOK missed. |
| `fill` |  | `commands/light.py` | Fill your lantern with oil. |
| `flee` | `run` `escape` | `commands/flee.py` | Try to escape from a fight. |
| `fly` |  | `commands/fly.py` | Fly in a direction, if you have wings. |
| `follow` | `fl` | `commands/follow.py` | Toggle Guild Follow, or FOLLOW ME to lead guildmates. |
| `get` | `g` `pick` | `commands/get.py` | Pick up an item from the room. |
| `give` |  | `commands/give.py` | Give an item from your inventory to an ally, player, or monster. |
| `go` | `move` `n` `s` `e` `w` `u` `d` `a` `north` `south` `east` `west` `up` `down` | `commands/movement.py` | Move in a compass direction. |
| `groups` | `grp` `group` | `commands/groups.py` | Manage named groups for whisper and page targeting. |
| `guide` |  | `commands/help_menu.py` | A quick orientation popup -- what TADA is and the basic commands. |
| `help` | `h` `?` | `commands/help.py` | Display help for commands. |
| `helpstaff` |  | `commands/helpstaff.py` | Ask whoever's on helpstaff duty for a hand. |
| `history` |  | `commands/history.py` | List your recently-typed commands. |
| `inv` | `inventory` `i` | `commands/inv.py` | List items you are carrying. |
| `keys` | `shortcuts` | `commands/help_menu.py` | Keyboard shortcuts for editing the input line. |
| `lasso` |  | `commands/lasso.py` | Try to capture a wild horse as a mount during combat. |
| `light` |  | `commands/light.py` | Light a torch or a lantern. |
| `list` | `find` | `commands/list_locations.py` | List room locations of items/weapons across the map (admin/DM only). |
| `logs` | `log` | `commands/logs.py` | Browse server-side logs: system log, statue memorials, battle log (admin/DM only). |
| `look` | `l` | `commands/look.py` | Examine the current room, or inspect an object. |
| `loot` |  | `commands/loot.py` | Steal an item from another player in this room. |
| `lurk` |  | `commands/lurk.py` | Fire over your allies' shoulders instead of attacking directly. |
| `mail` |  | `commands/mail.py` | Compose, read, reply to, and delete your private mail. |
| `map` |  | `commands/map.py` | Ranger wilderness sense -- nearby rooms within a few steps. |
| `mount` |  | `commands/mount.py` | Climb onto your horse. |
| `mp` | `more` | `commands/more_prompt.py` | Quickly toggle More Prompt on/off. |
| `new` | `create` `newplayer` | `commands/new_player.py` | Create a new character account. |
| `news` |  | `commands/news.py` | Read the news / bulletin board. |
| `ooc` |  | `commands/ooc.py` | Step outside the fiction for a quick aside. |
| `order` |  | `commands/order.py` | Deploy your servants as Point Man, Flank Guard, or Rear Guard. |
| `page` | `tell` `msg` `p` | `commands/page.py` | Send a private message to one or more online players. |
| `password` | `passwd` | `commands/password.py` | Change your account login password. |
| `play` |  | `commands/play.py` | Play a SID tune on your Commodore 64. |
| `pm` | `promptmode` | `commands/prompt_mode.py` | Toggle Prompt Mode on/off. |
| `pose` | `:` `emote` `/me` | `commands/pose.py` | Emote an action to players in your room. |
| `pray` |  | `commands/pray.py` | Beg the Spirit of the Dungeons for a boost. |
| `prefs` | `preferences` `settings` | `commands/prefs.py` | Open the player preferences menu. |
| `pull` |  | `commands/pull.py` | Pull a lever, or something else in the room. |
| `quit` | `q` `exit` `bye` | `commands/quit.py` | Quit the game and disconnect. |
| `quote` |  | `commands/quote.py` | View or change your personal quote. |
| `read` |  | `commands/read.py` | Read a book from your inventory. |
| `ready` | `wield` `equip` | `commands/ready.py` | Ready a weapon from your inventory. |
| `reload` |  | `commands/reload.py` | Hot-reload command/support modules without restarting the server. |
| `rest` |  | `commands/rest.py` | Rest for a bit to get your strength back. |
| `say` | `"` | `commands/say.py` | Say something to players in your room. |
| `shoot` |  | `commands/shoot.py` | Shoot a rope up a tree or across a gap. |
| `shout` | `yell` | `commands/shout.py` | Shout a message to every connected player. |
| `shutdown` |  | `commands/shutdown.py` | Schedule or cancel a graceful server shutdown. (Admin only) |
| `stat` | `stats` `status` `score` | `commands/stats.py` | Show your current character stats |
| `stay` |  | `commands/stay.py` | Leave the guild members following you here. |
| `table` |  | `commands/example_commands.py` | Display a table of all available commands. |
| `take` |  | `commands/take.py` | Take an item back from a party ally. |
| `test` |  | `commands/example_commands.py` | Developer smoke-test for the command pipeline. |
| `tie` |  | `commands/tie.py` | Tie up a monster, or tie a rope where others can climb it. |
| `tips` | `tip` | `commands/tips.py` | Show a tip of the day. |
| `unready` | `unwield` | `commands/unready.py` | Unready your (or an ally's) readied weapon. |
| `unwear` | `remove` `doff` | `commands/unwear.py` | Take off equipped armor or a shield. |
| `use` |  | `commands/use.py` | Use an item from your inventory. |
| `wear` |  | `commands/wear.py` | Wear a piece of armor, or toggle the ring of invisibility. |
| `whereat` | `wa` | `commands/whereat.py` | Show where all online players are located. You may hide your location from other players if you wish. |
| `whisper` | `wh` | `commands/whisper.py` | Whisper a private message to one or more players in your room. |
| `who` |  | `commands/who.py` | List currently online players. |

<!-- commands: end -->

The rest of this chapter is the functions in those files that other code
uses, or can.

### `commands/base_command.py`

What every command is built from.

| Name | What it does |
|---|---|
| `class Mode` | Player / connection mode used to gate command availability. |
| `class CommandResult` | Returned by every Command.execute() call. |
| `CommandResult.to_dict()` | The result as a dictionary. |
| `CommandResult.ok(message='')` | The command worked. |
| `CommandResult.fail(message='', error='')` | The command didn't work. The player isn't told: send them the reason yourself. |
| `class Command` | Abstract base for all TADA commands. |
| `await Command.execute(ctx, *args)` | Run the command. |
| `Command.parse_args(*args)` | Split positional args from switch args (tokens starting with '#'). |
| `Command.is_available_in(mode)` | Return True if this command can be used in *mode*. |

### `commands/command_processor.py`

Finds the commands, and runs the one a player typed.

| Name | What it does |
|---|---|
| `class CommandProcessor` | Holds a registry of Command instances and dispatches input to them. |
| `CommandProcessor.clear()` | Empty the command/alias registry so discover() can be re-run. |
| `CommandProcessor.register_command(cmd)` | Register a command and all its aliases. |
| `CommandProcessor.find_command(token)` | Return *(command, is_alias)* for *token*, or *(None, False)*. |
| `CommandProcessor.get_all_commands()` | Return a dict of canonical-name → Command for every registered command. |
| `CommandProcessor.get_commands_by_category(category=None)` | Return commands grouped by HelpCategory. |
| `CommandProcessor.search_commands(term)` | Return commands whose name, aliases, or help text contains *term*. |
| `await CommandProcessor.process_input(raw, ctx=None)` | Parse *raw* input and dispatch to the matching command. |
| `await CommandProcessor.process_command(parts, ctx=None)` | Dispatch a pre-split token list. |
| `CommandProcessor.discover(package_name='commands')` | Scan *package_name* for Command subclasses and register them. |
| `create_command_processor(client=None, context=None, mode=Mode.GAME)` | Create a CommandProcessor, run auto-discovery, and return it. |

### `commands/help.py`

The `Help` object that every command has, the `help` command, and help topics that aren't commands.

| Name | What it does |
|---|---|
| `class HelpCategory` | Choices: `ADMINISTRATIVE`, `AUTHENTICATION`, `COMBAT`, `COMMUNICATION`, `CONCEPT`, `GENERAL`, `INTERACTION`, `MISCELLANEOUS`, `MOVEMENT`. |
| `class HelpSection` | A flag-gated block of a command's help -- e.g. the "Helpstaff" section of 'help helpstaff', with the switches only helpstaff members can use. |
| `HelpSection.visible_to(viewer_flags=(), is_privileged=False)` | May this viewer see the section? |
| `class Help` | Structured help metadata attached to a Command subclass. |
| `register_topic(*names, help_obj)` | Register a standalone help topic under one or more names/aliases. |
| `format_two_column(items, width)` | Render (left, right) pairs as an aligned two-column block. |
| `format_summary_table(items, width)` | Render (name, summary) pairs as a zebra-striped, borderless table. |
| `format_help(help_obj, command_name='', width=78, rule_char='-', is_privileged=False, is_petscii=False, ...)` | Format a Help instance into a display string. |

### `commands/messaging.py`

Finding other players by name, and groups of them. `say`, `page`, `whisper` and others use it.

| Name | What it does |
|---|---|
| `parse_targets(targets_str)` | Parse a comma- or space-delimited, optionally quoted name list. |
| `substitute_reply(targets, last_name)` | Replace any '#reply' / '#r' token in *targets* with *last_name*. |
| `record_message_target(history, name)` | Push *name* onto a '#last' history ring buffer, mutating it in place. |
| `render_last_history(history, limit, *, verb)` | Lines for 'page #last' / 'whisper #last'. *verb* is 'paged'/'whispered'. |
| `parse_last_limit(rest)` | Interpret the tokens after '#last'. |
| `expand_groups(player, targets)` | Replace #groupname tokens with the player's stored member lists. |
| `await find_online(ctx, target_names, *, same_room_only=False)` | Resolve target names to live GameContext objects. |
| `await prompt_player_choice(ctx, pattern='*', *, prompt_text='Choose a player')` | Show a numbered, wildcard-filtered player list and prompt for a choice. |
| `is_in_combat(ctx)` | Whether ctx's player is currently an active combat participant. |

### `commands/ban.py`

Admin ban/unban management.

| Name | What it does |
|---|---|
| `load_bans()` | Return the ban list dict (username → entry). Empty dict if file missing. |
| `save_bans(bans)` | Write the ban list to disk. |
| `is_banned(username)` | Check whether *username* is currently banned. |

### `commands/board/board.py`

The BOARD command: threaded message board.

| Name | What it does |
|---|---|
| `await toggle_prompt_mode(ctx)` | Flip PlayerFlags.PROMPT_MODE and report the new state -- same underlying toggle as the standalone 'pm' command (commands/ prompt_mode.py), reachable here too so a player can turn Prompt Mode on/off without leaving the BOARD listing prompt or the interactive reader's end-of-bulletin prompt (commands/board/reply.py). |
| `await resolve_anonymous(ctx, board_id=_DEFAULT_BOARD_ID)` | Whether a post/reply should be anonymous, per *board_id*'s own anonymous_mode setting (board.meta, changed per-board via 'board #edit' since Phase 2) -- 'yes'/'no' skip the prompt entirely; 'ask' (the default) prompts as before. |
| `await prompt_reply_title(ctx, default_title)` | Ask for this reply's own title, defaulting to "Re: \<default_title>" (the title of whatever's being replied to) on a bare Enter -- Ryan's call, so a reply can carry its own title instead of every reply in the [L]ist index/reader header just reading "Reply #3". |
| `await pick_board(ctx)` | Which (board_id, sig_id) a bare 'board'/'board post' should act on: (_DEFAULT_BOARD_ID, sig_id or None) with no picker shown at all when there's only one board to choose from (see _single_board_shortcut -- keeps today's single-board UX exactly unchanged for every install that hasn't touched 'board #edit' yet), otherwise a two-level SIG-then-board numbered picker (decision 8 in the sig-editor plan: menu-driven navigation only, no 'board 2.3' shorthand). sig_id is returned alongside board_id so _list() can offer '>'/'<'/'>>'/'<<' same-SIG/next-SIG navigation without re-deriving which SIG a (possibly shared) board came from. |

### `commands/board/edit.py`

'board #edit': admin-only SIG/board structural editor.

| Name | What it does |
|---|---|
| `await edit_board_settings(ctx)` | The 'board #edit' menu itself -- loops until the admin presses Enter at the top level, which is the only point either file actually gets written to disk. |

### `commands/board/reply.py`

Reads board messages one at a time, with a prompt after each.

| Name | What it does |
|---|---|
| `await read_thread_interactive(ctx, thread)` | Walk *thread* one message at a time (root, then each reply in posted order). Only called when PlayerFlags.PROMPT_MODE is on -- commands/board/board.py's _read_one() gates on that; this assumes it. |

### `commands/c64_display.py`

The Commodore 64's own pop-up window for its border, background and cursor.

| Name | What it does |
|---|---|
| `encode_apply(border_color, bg_color, blink_speed)` | Same framing as _encode_trigger, but with APPLY_STREAM_CONFIRM -- tada-client.asm applies the 3 values directly (VIC-II POKEs + blink mask) and keeps going, rather than loading the config_menu.asm overlay. |
| `encode_clock(clock)` | Same framing as encode_apply, with CLOCK_STREAM_CONFIRM: *clock* is the already PETSCII-encoded time-of-day text (b'' hides the clock), truncated to CLOCK_MAX bytes -- the client reserves exactly that many columns at the right end of its status row. |
| `encode_apply_for_player(player)` | encode_apply()'s 3 values straight from *player*'s saved display prefs -- used at login/reconnect (commands/connect.py) so a real Commodore client's saved border/background color and cursor blink speed take effect immediately, without the player having to reopen the Video Settings popup. |
| `await pick_c64_display(ctx)` | Open the native C64 display-settings popup and apply whatever the player saves. No-op (with an explanatory message) on anything that isn't a real Commodore connection. |

### `commands/cast.py`

The `cast` command.

| Name | What it does |
|---|---|
| `spell_list_lines(ctx)` | The player's spells, as lines to send. |
| `dissipate_wizard_glow(player)` | End a Wizard's Glow left over from a previous session -- SPUR's glow lasts one play session (SPUR.LOGON.S:238-240), so commands/connect.py calls this at login. True if one was active. |

### `commands/connect.py`

Logging in, and everything a player sees when they do.

| Name | What it does |
|---|---|
| `guild_welcome_line(guild)` | Return the one-line SPUR guild welcome message for *guild*, or None if *guild* has no welcome message (Civilian, Outlaw). |

### `commands/examine.py`

The `examine` command, and describing items.

| Name | What it does |
|---|---|
| `this_or_these(name, capitalize=False)` | Based on whether the string appears plural (ends in 's'), return: |
| `room_monster(ctx)` | Return the room's monster dict, or None if there isn't one. |
| `names_here(ctx)` | The name of everything LOOK and EXAMINE could find besides the scenery: what the player carries, and who and what is in the room. |

### `commands/help_menu.py`

The Commodore 64's own pop-up help window.

| Name | What it does |
|---|---|
| `await show_help_popup(ctx, page)` | Open the native popup on a real Commodore connection (starting on *page*); print the equivalent plain text everywhere else. |

### `commands/look.py`

The `look` command, and describing people.

| Name | What it does |
|---|---|
| `await describe_ally(ctx, ally)` | Shared LOOK/EXAMINE flavor for a party member -- both commands search owned_allies() by name and fall back to this same description, so an ally examined comes back identical to one looked at (Ryan's request to expand EXAMINE to cover allies too). |

### `commands/map.py`

MAP: the Ranger's wilderness sense.

| Name | What it does |
|---|---|
| `render_overview(ctx, game_map, level, player, allowed=None)` | Compressed birds-eye view of a level's grid: one reverse-video square per room (no monster/item/weapon/food markers -- see render_ansi_grid() for that), with arrow glyphs in the gap between each pair of grid-adjoining rooms showing whether north/east/south/ west exits connect them -- a double-headed arrow (ANSI clients only) if both rooms have an exit into the other, a single-direction one if only one does. |
| `render_ansi_grid(ctx, game_map, level, player, depth)` | Render the nearby-rooms BFS as a colored grid of boxes. |

### `commands/new_player.py`

Creating a character.

| Name | What it does |
|---|---|
| `validate_class_race_combo(ctx)` | Returns (ok, message). (True, None) — valid, or race not set yet (skipped) (False, str) — invalid combination; str is the Verus quip to send |
| `await main_flow(ctx, player=None, prefill_username=None, prefill_password=None, resume_step=0)` | Run the full creation sequence. Returns a CommandResult. |

### `commands/prefs.py`

The `prefs` command: every setting a player can change.

| Name | What it does |
|---|---|
| `await prefs_menu(ctx, from_new_player=False)` | Display and edit player preferences. |
| `await toggle_more_prompt(ctx)` | Toggle PlayerFlags.MORE_PROMPT; shared by the 'M' menu key and the standalone 'mp' quick-toggle command (commands/more_prompt.py). |

### `commands/quit.py`

Quit the game and disconnect.

| Name | What it does |
|---|---|
| `await sign_off(ctx)` | Everything that happens once a player is definitely leaving: the experience bonus, party farewells, +2 stat restoration and the closing messages. The caller still has to end the session. |

### `commands/quote.py`

The `quote` command: a line about yourself that others see.

| Name | What it does |
|---|---|
| `await confirm_dollar_quote(ctx, text)` | If *text* contains a "$", show a rendered preview (substituted with the player's own name, as a stand-in reader) and ask for confirmation before it's used -- the $-placement is easy to get subtly wrong (e.g. no space after it running two words together). |

### `commands/tie.py`

The `tie` command: a rope for others to climb, or a monster you're fighting.

| Name | What it does |
|---|---|
| `await use_rope_on_monster(ctx)` | USE ROPE (commands/use.py) with a monster here is TIE \<monster>. None if there's no monster, or nobody in the party has a rope. |

### `commands/use.py`

USE: activate or apply an item from inventory.

| Name | What it does |
|---|---|
| `is_ammo_item(flags)` | True if *flags* (an item's .flags) describe an ammo/power-pak item. |
| `ammo_load_error(weapon, flags)` | Validate loading ammo *flags* into an already-readied *weapon*. |

## Players

### `player.py`

`ctx.player`: who a player is, what they have, and saving and loading it. The guide's [chapter 6](PROGRAMMERS_GUIDE.md#6-the-player-and-what-gets-saved) explains saving.

| Name | What it does |
|---|---|
| `set_up_flags()` | The flags a new player starts with. |
| `make_random_id()` | A random number for a connection. |
| `make_random_stat()` | A random starting stat. |
| `set_up_client_settings()` | The screen settings a new player starts with. |
| `set_up_combinations()` | Random combinations for the castle, elevator and locker. |
| `set_up_rulan()` | A sample player, for tests. |
| `set_up_silver()` | The silver a new player starts with. |
| `set_up_stats()` | Random stats for a new player. |
| `longest_flag_name()` | Determine the length of the longest PlayerFlag string, so the calling routine can print the maximum number of ellipses to display (including some padding); e.g.: |
| `class Player` | Attributes, flags, and other stuff about players. |
| `Player.is_expert` | Check whether the player is in Expert Mode or not (more concise than "if player.query_flag(PlayerFlag.EXPERT_MODE)" all over the place) If so, extra prompts and information are displayed to help the player |
| `Player.is_debug` | Check whether the player is in Debug Mode or not: (same reasoning as above) If so, extra logging messages are displayed to help the programmer |
| `Player.return_key` | The player's negotiated Enter/Return key label (e.g. 'Enter' or 'Return'), for prompts like "(Enter: Attack)" or "press X to cancel". |
| `Player.is_future_expansion` | TODO: Another such shortcut, to be determined |
| `Player.monsters_killed` | Total kill count (STATS display, etc.) -- derived from kill_log, the lifetime per-kill log. |
| `Player.set_stat(ctx, stat, adj, verbose=False)` | Add *adj* to a stat. **Broken:** its message never appears (a missing `await`), and it doesn't set `unsaved_changes`. |
| `Player.has_item(*, name=None, item_id=None, category=None)` | True if the player's inventory has an entry matching all given criteria (see Inventory.find(), which this mirrors). |
| `Player.record_ration_pickup(item_id)` | Append to the ration ring buffer (SPUR xo/xo$), evicting the oldest entry once full. |
| `Player.record_item_pickup(item_id)` | Append to the item/weapon ring buffer (SPUR xt/xt$), evicting the oldest entry once full. |
| `Player.record_command(text)` | Append a typed command line to the command ring buffer, evicting the oldest entry once full. |
| `Player.look_at(item)` | Print a string that shows the name of the object. If the Player owns the item, or the Player's DEBUG or ADMIN flags are True, also show the ID prefix and number. |
| `Player.set_silver_absolute(kind, amount)` | Set amount of silver in PlayerMoneyType[kind] to an absolute value. To adjust by a relative amount, see adjust_silver_relative(). :param kind: PlayerMoneyTypes key :param amount: amount to set :return: None |
| `Player.get_silver(kind)` | Return the silver amount for the given PlayerMoneyTypes key. |
| `Player.subtract_silver(kind, amount)` | Deduct amount from the given silver pool if the player can afford it. |
| `Player.gain_weapon_experience(weapon_id_number)` | Increment battle experience for weapon_id_number by 1 (cap 99). |
| `Player.gain_shield_proficiency(shield_id_number)` | Increment shield_proficiency for shield_id_number by 1 (cap 99). |
| `Player.get_flag(flag_name)` | Given a PlayerFlag Enum, return the Flag object :param flag_name: name of flag :return: Flag object |
| `Player.set_flag(flag, verbose=False)` | Set a flag to True. Returns (True, message) if verbose, (True, None) otherwise. |
| `Player.clear_flag(flag, verbose=False)` | Set a flag to False. Returns (False, message) if verbose, (False, None) otherwise. |
| `Player.toggle_flag(flag, verbose=False)` | Toggle a flag. Returns (new_state, message) if verbose, (new_state, None) otherwise. |
| `Player.query_flag(flag)` | Return the boolean state of the named flag (delegates to flags.query_flag). |
| `Player.adjust_honor(adjustment)` | Adjust Honor rating, optionally notify player (if they are non-Expert Mode). self.unsaved_changes is set to True if an adjustment did happen. |
| `Player.set_stat_absolute(stat, value)` | Set a stat to exactly *value*, and mark the player as changed. It doesn't check limits. |
| `Player.get_stat(stat)` | if 'stat' is str: return value of single stat as str: 'stat' |
| `Player.get_one_stat(stat)` | :param stat: PlayerStat to retrieve :return: statistic value, or None if stat_list empty, or IndexError is encountered |
| `Player.print_stat(stat, abbreviated)` | Print player stat in title case: '\<Stat>: \<value>' on a single line. Cha: 10 |
| `Player.print_multiple_stats(stat_list, abbreviate)` | :param stat_list: list of PlayerStat(s) to report :param abbreviate: False: 'Int', 'Str', 'Wis', etc. True: 'Intelligence', 'Strength', 'Wisdom', etc. |
| `Player.get_birthday()` | get a character's birthday :return: str: "month/day" ("month/day/year" if age known) >>> test = Player() # birthday = datetime.now() |
| `Player.get_age()` | The character's age. |
| `Player.connect()` | Left over from an older design. |
| `Player.move(destination_room, direction=None)` | Left over from an older design. `Server._move()` moves players. |
| `Player.save(force=False)` | Persist player to disk. If force=True, ignore unsaved_changes. |
| `Player.quit()` | High-level quit helper: force-save the player and return. Note: actual disconnect mechanics are server-specific and not invoked here. |
| `equipped_entry(player, slot)` | Return the InventoryEntry backing the currently-equipped armor or shield (slot='armor'/'shield'), matched against active_armor_id/ active_shield_id. |
| `refresh_equipped_rating(player, slot)` | Recompute player.armor/player.shield from the equipped item's real condition, capped by class/race (commands/wear.py's _armor_cap() / commands/use.py's _shield_cap()). |
| `unequip_if_worn(player, item)` | Clear active_armor_id/active_shield_id (and refresh the mirrored rating) if *item* is the specific piece currently equipped in that slot. |
| `unworn_if_given_away(player, item)` | Clear whichever of player.readied_weapon / active_armor_id / active_shield_id currently points at *item*. |
| `unworn_notice(slot, name)` | Build the non-expert "(You are no longer ...)" hint for a slot unworn_if_given_away() just cleared, or None if nothing was cleared. |
| `apply_equipment_degradation(player, slot, degraded, destroyed)` | Apply combat degradation to the equipped armor/shield item's real .condition, and remove it from inventory entirely if destroyed. |

### `flags.py`

Everything about a player that's simply on or off (`PlayerFlags`).

| Name | What it does |
|---|---|
| `class PlayerFlags` | Names of flags |
| `class FlagDisplayTypes` | Different flag states should be displayed with different wording. Displaying "Dungeon Master: Yes" reads better than "Dungeon Master: True", even though that's how the flag state is represented internally. |
| `class TutTreasure` | Fields: `examined`, `taken`. |
| `class Flag` | Fields: `name`, `display_type`, `status`. |
| `ensure_player_flags(player)` | Ensure a player object has a populated flags mapping. |
| `set_flag(player, flag)` | Set the named flag on player to True (create it if missing). |
| `clear_flag(player, flag)` | Clear (set False) the named flag on player. |
| `toggle_flag(player, flag)` | Toggle the named flag and return the new boolean status. |
| `query_flag(player, flag)` | Return True/False for the given PlayerFlags member on the player. |
| `serialize_flags_for_save(player)` | Return a JSON-serializable mapping of flag-name -> {name,status} for saving. |

### `command_settings.py`

Per-player command preference settings.

| Name | What it does |
|---|---|
| `class TipsSettings` | commands/tips.py preferences -- see tips.py's next_tip(). |
| `class BoardSettings` | board.py / commands/board.py preferences. |
| `class NewsSettings` | news.py / logon_events/news.py's login-time news display preferences. |
| `class TeleportSettings` | commands/teleport.py preferences. |
| `class SaySettings` | commands/say.py preferences. |
| `class PageSettings` | commands/page.py preferences, namespaced as command_settings.page. |
| `class WhisperSettings` | commands/whisper.py preferences, namespaced as command_settings.whisper. |
| `class CommandSettings` | Player-controlled command preferences. |
| `CommandSettings.to_dict()` | The settings, ready to save. |
| `CommandSettings.from_dict(data)` | The settings, from a save file. |

### `starting_equipment.py`

Beginner shield/armor/weapon assignment at character creation.

| Name | What it does |
|---|---|
| `roll_shield(char_class, char_race)` | Return an intactness rating (10-69) on a successful 50/50 roll for an eligible class/race, else None (no shield). |
| `roll_armor(char_class, char_race)` | Return an intactness rating (10-69) on a successful 50/50 roll for an eligible class/race, else None (no armor). |
| `starter_weapon_number(char_class)` | Return the weapons.json 'number' for this class's starter weapon. |
| `issue_shield(player, server_items, condition)` | Give *player* the starter shield, in use, at *condition* percent. |
| `issue_armor(player, server_items, condition)` | Give *player* the starter armor, worn, at *condition* percent. |
| `issue_weapon(player, server_weapons, char_class)` | Give *player* their class's starter weapon and return it (None if the class has none, or it isn't in *server_weapons*). Doesn't ready it -- see ready_starter_weapon(). |
| `ready_starter_weapon(player, weapon)` | Put *weapon* in the new player's hand, and return the line that says so (or says why not). |
| `outfit_guest(player, server)` | Turn a blank GuestPlayer into a Human Fighter with a sword in hand, a shield and armor. |

### `survival.py`

Hunger, thirst, poison, and disease tick mechanics.

| Name | What it does |
|---|---|
| `survival_tick(player)` | Decrement food/drink by 1; apply poison/disease; return warnings. |
| `restore_food(player, amount)` | Add *amount* to player.food, capped at config.survival_max. |
| `restore_drink(player, amount)` | Add *amount* to player.drink, capped at config.survival_max. |
| `strength_limit(player)` | How much Strength food can bring back (SPUR.SUB.S eat: `zz=18:if pr=2 zz=22`, pr=2 being an Ogre). |
| `food_would_strengthen(player)` | Is *player* weak enough for a meal to give back some Strength? |
| `strength_from_food(player, quality)` | A meal gives back some Strength, up to strength_limit(); returns the line(s) to show, if any. |
| `ration_restore(item)` | Return how many points a ration item restores (1-9). |
| `serve_drink(player, item)` | Restore player.drink for *item*, quality-scaled by its price. |
| `serve_food(player, item)` | Restore player.food for *item*, quality-scaled by its price. |
| `apply_poison(player)` | Poison the player. |
| `cure_poison(player)` | Cure it. |
| `full_restore(player)` | Full HP heal, cure poison/disease, and undo Ring of Invisibility stat drain -- the Fountain of Youth / Galadriel's Vial effect (SPUR.SUB.S 'fountain'/'vial' labels: zz=26+xp, if hp\<zz hp=zz; ps/pt/pi/pe/pw/pd floored to 26; gosub cure.p:gosub cure.d). |
| `apply_disease(player)` | Give the player a disease. |
| `cure_disease(player)` | Cure it. |

### `visited_rooms.py`

Which rooms each player has been in, for `map`.

| Name | What it does |
|---|---|
| `grid_capacity(level)` | Total grid slots for *level* (SPUR's `nr` = ri*ri), or None if the level's grid width isn't known. |
| `mark_visited(player, level, room)` | Set the visited bit for (level, room). |
| `is_visited(player, level, room)` | Has the player been in this room? |
| `visited_room_numbers(player, level)` | Every room number marked visited on *level* -- used by `map #visited` to know which grid cells to render. |

### `victory.py`

Whether a player has won, and what happens then.

| Name | What it does |
|---|---|
| `class VictoryResult` | Fields: `won`, `lines`. |
| `evaluate_victory(player)` | Check the three win gates against *player*'s current state and config.py's victory_type/victory_silver_amount/victory_item_number. |
| `declare_victory(player)` | Apply win side effects (winners list, battle log, news) and return the celebration lines to show the player. Caller's job to have already confirmed evaluate_victory(player).won is True. |

### `winners.py`

The list of players who have won.

| Name | What it does |
|---|---|
| `load_winners()` | Everyone who has won, from disk. |
| `save_winners(winners)` | Write the list to disk. |
| `record_win(player)` | Add a player to the list. |

### `debug_tools.py`

Debug-mode prompts for tripping rare game options.

| Name | What it does |
|---|---|
| `await debug_confirm(ctx, question)` | Ask *question* as a Y/N prompt if the player is in debug mode; return False without prompting otherwise. |
| `await debug_toggle_once_per_day(ctx, key, label=None)` | Debug-mode helper: ask whether to add *key* to player.once_per_day (SPUR's ys$/"*XX" once-per-day flag family -- see bar/skip.py, shoppe/pawn.py, encounters/meteor.py, encounters/djinn_sighting.py, encounters/little_girl.py), and do it if confirmed. |

## The world: vocabulary, rooms and data

### `base_classes.py`

The game's vocabulary: races, classes, stats, guilds, money, rooms and the map.

| Name | What it does |
|---|---|
| `class Guild` | Guild name strings |
| `class Size` | Monster and Player sizes. These can be compared in combat to see if a taller monster misses over a shorter player's head, or vice versa |
| `class Alignment` | Player and Monster alignments |
| `class BaseCharacterRace` | Base class for all Races; subclass for e.g., Pixie |
| `class CombinationTypes` | Choices: `CASTLE`, `ELEVATOR`, `LOCKER`. |
| `class Combination` | Represents a three-digit combination where each digit is between 1 and 99. |
| `Combination.has_single_digit` | A property that checks if any number in the combination is less than 10. Returns True if a single-digit number is found, otherwise False. |
| `Combination.from_string(ans, combination_type=CombinationTypes.CASTLE)` | Turn text such as `12-34-56` into a `Combination`, or `None` if it isn't one. |
| `Combination.valid_combination(ans)` | Check if the provided answer matches the combination. :param ans: A tuple of three integers to check against the combination. :return: True if the answer matches the combination, False otherwise. |
| `class PlayerMoneyTypes` | Choices: `IN_HAND`, `IN_BANK`, `IN_BAR`. |
| `class PlayerMoneyCategory` | Choices: `IN_HAND`, `IN_BANK`, `IN_BAR`. |
| `class WeaponClass` | Choices: `ENERGY`, `BASH_SLASH`, `POKE_JAB`, `CLASS_4`, `POLE_RANGED`, `CLASS_6`, `CLASS_7`, `PROJECTILE`, `PROXIMITY`. |
| `class Gender` | Choices: `MALE`, `FEMALE`. |
| `class PronounType` | Defines the grammatical type of pronoun needed for Pronoun. |
| `class PlayerClass` | In the original Apple code, this was the variable 'pc' which could range from 1-9. The class number is in a comment. |
| `class PlayerClassText` | Choices: `WIZARD`, `DRUID`, `FIGHTER`, `PALADIN`, `RANGER`, `THIEF`, `ARCHER`, `ASSASSIN`, `KNIGHT`. |
| `class PlayerRace` | In the original Apple code, this was the variable 'pr' which could range from 1-9. The race number is in a comment. |
| `class HorseBreed` | Display-only flavor for a captured/purchased MOUNT ally (bar/ally_data.py's Ally, AllyFlags.MOUNT) -- has no mechanical effect on combat/movement. |
| `class HorseColor` | Coat colour for a MOUNT ally -- see HorseBreed's docstring. Also display-only, no mechanical effect. |
| `class PlayerRaceText` | Choices: `HUMAN`, `OGRE`, `PIXIE`, `ELF`, `HOBBIT`, `GNOME`, `DWARF`, `ORC`, `HALF_ELVES`. |
| `class_and_race_combinations(ctx)` | :param ctx: :return: True: indicates a valid class/race combination |
| `class PlayerStat` | Choices: `CHR`, `CON`, `DEX`, `INT`, `STR`, `WIS`, `EGY`. |
| `class PlayerRaceBonuses` | Choices: `HUMAN`, `OGRE`, `PIXIE`, `ELF`, `HOBBIT`, `GNOME`, `DWARF`, `ORC`, `HALF_ELF`. |
| `class PlayerRaceMaxHonor` | Starting/max Honor points, keyed by race. |
| `class PlayerClassBonuses` | Choices: `WIZARD`, `DRUID`, `FIGHTER`, `PALADIN`, `RANGER`, `THIEF`, `ARCHER`, `ASSASSIN`, `KNIGHT`. |
| `class RoomAlignment` | Territorial affiliation of a *room* -- distinct from Guild, which is a *player/NPC's* own guild membership. |
| `room_alignment_label(alignment)` | Human-readable label for *alignment*, or None if it shouldn't be shown. |
| `strip_legacy_alignment_suffix(name)` | Strip a baked-in legacy SPUR sigil suffix from *name*, if present. |
| `class HiddenExitTarget` | A confirmed hidden-exit destination -- see Room.hidden_exit(). |
| `class Room` | Fields: `number`, `name`, `desc`, `exits`, `monster`, `item`, `weapon`, `food`, `alignment`, `flags` and others. |
| `Room.hidden_exit(direction, current_level)` | Return a HiddenExitTarget for a *confirmed* hidden exit, or None. |
| `Room.get_exit(direction)` | Look up an exit room number by direction, short or full form. |
| `Room.exits_txt(ctx)` | Return exits as a comma-delimited string. |
| `guild_hq_key_for_room(room)` | Guild key ('FIST'/'CLAW'/'SWORD') if *room* is that guild's actual HQ entrance, else None. |
| `class Map` | Every room, by level: `levels[level][room_number]`. |
| `Map.read_map(filename, level=1)` | Data format on C64: * Room number (rm) * Location name (lo$) * items: monster, item, weapon, food * exits: north, east, south, west, RC (room command: 1=move up, 2=move down), RT (Room exit transports you to: <>0: room #, or 0=Shoppe) https://github.com/Pinacolada64/TADA/blob/master/text/s_t_level-1-data.txt |
| `Map.get_room(level, room_number)` | Look up a room on a specific dungeon level, or None if not loaded. |
| `class VinneyLoan` | A loan from Vinny: when it's due and how much. |
| `class InventoryItem` | Base class for all inventory items, such as weapons, armor, etc. It holds Item object and the quantity of the item. |
| `InventoryItem.find_item(item_name)` | Check if the item string matches the given name. :param item_name: The name of the item to check :return: True if the item matches, False otherwise |
| `InventoryItem.remove_item(item)` | Take one off the quantity. |

### `characters.py`

What each race and class adds to a new character's stats.

| Name | What it does |
|---|---|
| `class BaseCharacter` | Base class for all Characters, whether a Player, Monster or NPC, to hold common attributes. Override the class to display a different id_prefix. |
| `class Pixie` | Fields: `can_fly`, `size`, `max_inventory`. |
| `class Ally` | Fields: `inventory`, `abilities`, `flags`. |
| `class Monster` | A monster as a character. Fights use the plain dictionaries from `monsters.json` instead. |
| `Monster.load(json_filename)` | Read monsters from a JSON file. |
| `Monster.read_monsters(param)` | Read monsters from a JSON file. |
| `race_bonuses(race)` | Stat deltas for a race. Returns {} for unknown races. |
| `class_bonuses(char_class)` | Stat deltas for a class. Returns {} for unknown classes. |
| `base_stats_for(race, char_class)` | Full starting stat block for a race/class combination. |
| `apply_race_class_deltas(player)` | Add race and class stat deltas to whatever stats are already on the player. |
| `apply_creation_bonuses(player)` | Set player.stats to the race/class starting values. |
| `is_class_race_compatible(char_class, char_race)` | True if char_class/char_race is a sensible combination. |
| `natural_alignment_for_race(race)` | The natural alignment a given race implies (SPUR.MISC5.S:196-199). |
| `apply_natural_alignment(player)` | Recompute player.natural_alignment from their current char_race. |
| `birthday_for_age(age, month, day, today=None)` | Build a birthday consistent with age (year = current_year - age). |
| `parse_month(ans)` | Return 1-based month number from a typed number (1-12) or at least the first three letters of the month's name (case-insensitive, e.g. 'jan', 'March', 'septem...'), else None. |

### `messages.py`

The original game's numbered messages, from `messages.json`.

| Name | What it does |
|---|---|
| `load_messages(path)` | Load messages.json into {number: [paragraph, ...]}. |
| `get_message(ctx, number)` | Return message `number`'s paragraphs from ctx.server.messages, or None. |
| `await send_message(ctx, number, **context)` | Print message `number` to ctx, if loaded. Returns whether it was sent. |

### `books.py`

What's in the books, from `books.json`.

| Name | What it does |
|---|---|
| `load_books(path)` | Load books.json into {item_number: [paragraph, ...]}. |
| `prospecting_text()` | Item #61's text, reflecting config.py's current win condition(s) -- the same gates victory.py's evaluate_victory() actually checks (an item requirement with victory_item_number=0 is skipped there, so it's skipped here too). |
| `get_book_text(ctx, item_number)` | Return item_number's recovered book text from ctx.server.books, or None. |

### `light.py`

Dark rooms, and the torches and lanterns that light them.

| Name | What it does |
|---|---|
| `is_dark_room(room)` | Does the room need a light? |
| `carries_light(player)` | A burning torch or lantern, or the Wizard's Glow spell. |
| `can_see(server, client, room)` | Can this client's player see what's in *room*, where they are? |
| `too_dark(ctx)` | True if ctx's player can't see a thing where they are. |
| `lit_entry(player)` | The inventory entry that's burning, or None. Giving a lit torch away or dropping it puts it out. |
| `is_light(item)` | Is the item a torch or a lantern? |
| `fuel_left(item)` | How long it will still burn. |
| `await light(ctx, item_id)` | Light a torch or lantern. |
| `await douse(ctx)` | Put the light out. |
| `await fill_lantern(ctx)` | Fill the lantern with oil. |
| `await burn(ctx)` | One move's worth of fuel. Called wherever a move costs food and drink (simple_server.py), and for each follower a leader brings along. |

### `flight.py`

Who flies and who climbs when a Pixie leads the way.

| Name | What it does |
|---|---|
| `can_fly(player)` | Does this player's race have wings? |
| `class Climber` | Someone going along on foot. |
| `class Flight` | Fields: `flyers`, `climbers`, `carried`. |
| `Flight.climber_names` | The names of those who have to climb. |
| `Flight.is_flying(name)` | Is the person with this name flying? |
| `plan_flight(ctx)` | Sort everyone who goes along with ctx's player. |
| `flight_of(ctx)` | The flight under way, or None if ctx's player isn't flying. |

### `room_alignment.py`

Remembers which rooms a guild has captured in duels.

| Name | What it does |
|---|---|
| `load_overrides(level)` | Return {"\<room_number>": "\<RoomAlignment.value>"} for one level. |
| `save_overrides(level, overrides)` | Write a level's captured rooms to disk. |
| `record_capture(level, room_number, alignment)` | Persist a single room's new alignment (called after a live in-memory mutation, e.g. combat/duel.py's turf-capture on a decisive duel win). |
| `apply_overrides(game_map)` | Re-apply persisted captures onto the freshly-loaded Map at startup. |

### `scenery/data.py`

Read and check the scenery JSON files.

| Name | What it does |
|---|---|
| `class SceneryObject` | One object in one room. |
| `class SceneryError` | Something in a scenery file that can't be used. |
| `is_take(action)` | True for "get key" and the like, where a player ends up with an item. A rope is somebody's, and has rules of its own (rope.py). |
| `is_pull(action)` | True for "pull lever" and the like. |
| `load_level(level, rooms, raw_rooms, problems=None, *, quiet=False)` | Build one level's scenery from its parsed JSON. |
| `load_scenery(game_map, directory=None, problems=None)` | Read level_\<N>.json for every loaded level: {(level, room): [objects]}. |

### `scenery/rules.py`

What players see of an object, and what it does.

| Name | What it does |
|---|---|
| `describe(server, level, room_no, desc)` | *desc*, the room's own description, with each object's line in it. |
| `describe_dark(server, level, room_no)` | What someone without a light notices about the objects here. |
| `look_text(ctx, target)` | What LOOK or EXAMINE says about *target*, or None if it isn't scenery in this room. |
| `named_look_text(ctx, target)` | look_text(), for LOOK and EXAMINE to try before they search for part of a name: "sand" is the sand here, and not the sand crab. None if something else here has *target* as its whole name. |
| `find_action(ctx, action)` | (object, its rule) for something a player can do here right now, such as "tie rope" -- a key in the "do" block of the state an object is in. None if there's no such thing here. |
| `await happened(ctx, rule)` | Tell the player and the room about an action that worked. |
| `await before_move(ctx, direction, *, level, room_no)` | Apply the rules for leaving this way. False means the player stays. |

### `scenery/state.py`

Which objects have changed, and since when.

| Name | What it does |
|---|---|
| `current_state(obj)` | The name of the state *obj* is in now, mending it first if it's due. |
| `changed_by(obj)` | Who put *obj* into the state it's in, if set_state() was told. |
| `set_state(obj, state, *, by=None)` | Put *obj* into *state* from now on. *by* is the player responsible, for an object that is somebody's (a rope). |
| `forget_missing_states(scenery)` | Put an object back to how it starts if the state it was in is gone, because somebody renamed or removed it. Without this the object would have no text and no rules, and would seem to vanish. |

### `scenery/take.py`

Lets players `get` something that's part of the scenery, like the key in a skeleton's hand.

| Name | What it does |
|---|---|
| `await take(ctx, target)` | GET \<target>. False if the scenery has no such thing right now, so that GET can go on looking; True if this dealt with it. |

### `scenery/pull.py`

PULL for something that's part of the scenery, like the lever in the mine. What there is to pull is data: a "pull lever" in an object's "do" block (README.md).

| Name | What it does |
|---|---|
| `await pull(ctx, thing)` | PULL \<thing>. True if it moved. |

### `scenery/rope.py`

Tying a rope where people can climb it, and taking it back.

| Name | What it does |
|---|---|
| `carried_rope(player)` | The rope in *player*'s pack, or None. id_number is only unique within a category (items.py), so the category has to match too. |
| `await shoot_rope(ctx, direction)` | SHOOT ROPE \<direction>. True if the rope is up. |
| `await tie_rope(ctx)` | TIE ROPE. True if the rope is up. |
| `await take_rope(ctx)` | GET ROPE. False if there's no rope hanging here, so that GET can go on looking; True if this dealt with it, whether or not they got it. |

## Items

### `items.py`

The things a player can carry, and how to get them from the data files.

| Name | What it does |
|---|---|
| `class ItemCategory` | Choices: `ITEM`, `FOOD`, `DRINK`, `WEAPON`, `SPELL`, `ARMOR`, `CONTAINER`. |
| `class IDNumber` | Save from having to manually specify an ID# |
| `IDNumber.increment()` | Add one, and return it. |
| `class BoobyTrap` | Fields: `room`, `level`, `combination`, `buried_by`. |
| `class BaseItem` | Base class for all items |
| `class Item` | An ordinary item. |
| `Item.read(filename)` | Read items from a JSON file. |
| `class Weapon` | A weapon. |
| `Weapon.read_weapons(filename)` | Read weapons from a JSON file. |
| `Weapon.number` | The same as `id_number`. |
| `Weapon.sfx` | Return (miss_sfx, hit_sfx) for this weapon. |
| `Weapon.is_storm_weapon` | Is it one of the Storm weapons? |
| `Weapon.is_magic` | Is it magic? |
| `Weapon.needs_ammo` | Does it need ammunition? |
| `build_weapon_from_raw(raw, *, id_number, location=0)` | Construct a fully-populated Weapon from one weapons.json record. |
| `load_weapons(path)` | Load weapons.json and return a list of Weapon instances. |
| `await show_weapon(ctx, weapon)` | Display full stats for a single weapon. |
| `await list_weapons(ctx, weapon_list)` | Display a numbered list of weapons (e.g. the player's inventory). |
| `await ready_weapon(ctx, player, weapons_data)` | Interactive 'READY a weapon' flow — mirrors SPUR.WEAPON.S `rdy.wep`. |
| `resolve_weapon(id_number, name, weapons_data, *, flags=None, kind=None, location=0)` | Look up id_number in weapons_data and rebuild a real Weapon. |
| `class Rations` | Food, drink, or something cursed. `kind` says which. |
| `Rations.read_rations(filename)` | Read food and drink from a JSON file. |
| `class Spell` | A spell that can be cast, with a finite number of charges. |
| `Spell.use()` | Consume one charge. Returns False if already depleted. |
| `Spell.is_depleted` | Has it run out of charges? |
| `build_spell_from_raw(raw, *, id_number, charges=1, max_charges=1)` | Construct a fully-populated Spell from one shoppe/wizard.py SPELLS record. Mirrors shoppe/wizard.py's teaching-path construction exactly. |
| `resolve_spell(id_number, name, *, flags=None, charges=1, max_charges=1)` | Look up id_number in shoppe/wizard.py's SPELLS and rebuild a real Spell -- same case-insensitive name-match guard as resolve_weapon(), since numbering is only unique within its own category. |

### `item_system.py`

Item types and flags, and showing and listing items. Weapons are in `items.py`.

| Name | What it does |
|---|---|
| `class WeaponKind` | Choices: `MAGIC`, `STANDARD`, `CURSED`. |
| `class WeaponClass` | Choices: `ENERGY`, `BASH_SLASH`, `POKE_JAB`, `POLE_RANGE`, `PROJECTILE`, `PROXIMITY`, `UNKNOWN`. |
| `class ItemType` | Choices: `ARMOR`, `BOOK`, `COMPASS`, `CURSED`, `SHIELD`, `TREASURE`. |
| `class Item` | Represents one item (non-weapon object) loaded from objects.json. |
| `Item.is_ammo_carrier` | True if this item carries ammunition (has rounds/damage/used_with flags). |
| `load_items(path)` | Load objects.json and return a list of Item instances. |
| `victory_eligible_treasures(path=None)` | Treasure-type objects.json items eligible to be config.py's victory_item_number (SPUR.CONTROL.S's object label) -- every Treasure except the handful of names chk.obj rejected as too generic. |
| `format_victory_item_choices(items=None)` | Numbered '\<number>. \<name>' lines for every victory-eligible treasure, for a '?' listing prompt. Pass an already-loaded list to avoid re-reading objects.json when displaying this more than once. |
| `is_victory_item_number_valid(number, items=None)` | True if *number* is 0 (none set) or a victory-eligible treasure's item number. |
| `treasure_name_by_number(number, items=None)` | Title Case name of the victory-eligible treasure numbered *number*, or None if 0 or not found. |
| `format_victory_item_value(number, victory_type)` | Display string for config.py's victory_item_number setting: just the bare number normally, but "(N) Item Name" once victory_type is 'item' or 'both' -- Ryan: '(35) Sand Dollar' instead of a bare 35, since a raw objects.json number means nothing to a sysop on sight. |
| `weapon_sfx(weapon)` | Return (miss_sfx, hit_sfx) strings for a weapon. |
| `weapon_bonus(weapon, player_class, player_race)` | Calculate the (skill_bonus, damage_bonus) for a player using this weapon. |
| `active_item_flags(item)` | Return a human-readable list of active flags for an item. |
| `await show_item(ctx, item)` | Display details for a single non-weapon item. |
| `await list_items(ctx, item_list)` | Display a numbered list of items (e.g. the player's inventory). |

### `inventory.py`

What a player, an ally or a container carries. The same items stack, except armor and shields, because each one wears out on its own.

| Name | What it does |
|---|---|
| `class_inventory_limit(char_class)` | Return the default slot limit for a given PlayerClass (or class name string). |
| `class InventoryEntry` | Fields: `item`, `quantity`, `contents`. |
| `InventoryEntry.is_container` | Does it hold other things, like a Spell Book? |
| `InventoryEntry.to_json()` | The entry, ready to save. A new field on an item has to be added here *and* in `Inventory.from_json()`. |
| `class Inventory` | A player's (or container's) item collection. |
| `Inventory.add(item, quantity=1)` | Add item to inventory, stacking if an entry with the same id_number exists. |
| `Inventory.remove(item, quantity=1)` | Decrement quantity; remove entry when it reaches zero. |
| `Inventory.find(*, name=None, item_id=None, category=None)` | Return all entries matching the given criteria (AND logic). |
| `Inventory.entries(category=None)` | All entries, optionally filtered by category string. |
| `Inventory.sort(category_order=None)` | Reorder entries by category (in *category_order*, falling back to entries whose category isn't listed going last), then alphabetically by name within each category. |
| `Inventory.is_full()` | Is there no room for another kind of item? |
| `Inventory.slot_count()` | How many kinds of item it holds. |
| `Inventory.to_json()` | Everything in it, ready to save. |
| `Inventory.from_json(data, capacity=None, weapons_data=None)` | Reconstruct an Inventory from serialized data. |

### `inventory_select.py`

"Which one?": lets a player pick an item from their own pack or an ally's. `ready`, `use`, `drop`, `give` and others share it.

| Name | What it does |
|---|---|
| `class ItemChoice` | One selectable item, plus who owns it. |
| `ItemChoice.is_ally` | Does an ally carry it, rather than the player? |
| `ItemChoice.name` | The item's name. |
| `ItemChoice.owner_name` | The ally's name. |
| `same_item(a, b)` | True if *a* and *b* are the same item. |
| `owner_has_readied(owner, item)` | True if *item* is the weapon *owner* (player or Ally) has readied. |
| `gather_items(player, *, category=None, predicate=None, include_player=True, include_allies=False, ...)` | Return a numbered (by list position) list of ItemChoice. |
| `await resolve_or_prompt(ctx, choices, *, args, prompt_text, label_fn, match_fn=None, group_fn=None, ...)` | Resolve *choices* down to one, by name or by numbered prompt. |
| `choices_menu(choices, label_fn, *, header=None)` | A flat numbered menu block: optional header, blank, " NN. label" rows, trailing blank. Matches the shape ctx.send() expects (one list element per line). |

### `spellbook.py`

The Spell Book, and which spells a player knows.

| Name | What it does |
|---|---|
| `make_spellbook_item()` | A new, empty Spell Book. |
| `find_spellbook(player)` | Return the player's Spell Book entry, or None if they don't have one. |
| `ensure_spellbook(player)` | Return the player's Spell Book entry, granting one on the spot if they're an adept (Wizard/Druid) and don't already have one -- covers characters created before this feature existed. |
| `spell_entries(player)` | All of a player's known spells: their Spell Book's contents (if they have one) plus any Spell-category entries sitting loose in the main inventory -- backward compatibility for non-adepts (who never get a book) and any spells learned before this feature existed. |
| `remove_spell(player, item)` | Remove one known spell (by identity/id_number) from wherever spell_entries() found it -- the Spell Book's contents first, then the main inventory. commands/cast.py's one-shot consumption hook. |
| `cast_chance(player, item)` | The cast % this player gets with *item*: the spell's own base chance, or the player's remembered one for that spell number if practice has raised it higher. |
| `record_successful_cast(player, item)` | Raise this player's remembered cast % for *item*'s spell after a successful cast. Returns (old, new) -- equal once it's at the cap. |

### `spells/charm.py`

Charming a monster, and the chance that it joins you.

| Name | What it does |
|---|---|
| `await try_charm_potion(ctx)` | Attempt to charm the monster in the player's current room. |
| `charm_greeting_line(player, room_no, level)` | Return the "\<monster> is charmed: ..." greeting line if *player*'s pending charm is for this room, else None. |
| `await try_charm_join_offer(ctx, *, level, room_no)` | Offer the pending-charm monster a chance to join the party, if the player is leaving its room. |

### `quests/tuts_treasure.py`

Quest 16, King Tut's treasure.

| Name | What it does |
|---|---|
| `is_tuts_treasure(item_id)` | Is this one of King Tut's treasures? |
| `examine(player)` | EXAMINE TUT'S TREASURE (SPUR.MISC3.S exam3/treasure). |
| `class GetOutcome` | Fields: `lines`, `remove_from_room`, `gold_awarded`. |
| `get(player)` | GET TUT'S TREASURE (SPUR.MISC.S get.itm/local treasure). |

## Monsters and fighting

### `monsters.py`

Loads `monsters.json`. `monster_flag_labels` gives each flag a readable name, and `monster_sizes` does the same for sizes.

| Name | What it does |
|---|---|
| `load_monsters(path)` | Read `monsters.json`. |
| `get_monster(monsters, number)` | Look up a monster by its 'number' field. |
| `monster_is_alive(monster, player=None)` | True if *monster*'s hp is positive and, when *player* is given, the player hasn't already recorded it as killed. |
| `monster_display_name(monster, capitalize=False)` | Return a monster's name with its leading article, honoring no_article. |
| `save_monsters(monsters, path)` | Write `monsters.json`. |
| `load_quotes(path)` | Load monster_quotes.json into {number: quote} (SPUR.MISC4.S monster.quote file). |

### `combat/engine.py`

Fights with monsters. Each one is a `CombatSession`, which players can join and leave.

| Name | What it does |
|---|---|
| `first_statue_victim(monster_name)` | Return the first (oldest) name in *monster_name*'s memorial file, or None if it has none yet. |
| `load_all_statues()` | Load every per-monster memorial file in \<run_server_dir>/statues/ at once, returning {monster_name: [victim, victim, ...]} (file order, i.e. oldest victim first -- matches first_statue_victim()'s "first line"). |
| `monster_gone_for(player, monster_no, *, level, room_no)` | Is the room's monster *monster_no* already dealt with, for *player*? |
| `lost_sight_roll(player, monster, *, is_surprise=False)` | SPUR.MAIN.S advent: `i$=str$(pc):if not instr(i$,"68") then if mid$(zu$,2,1)="0" goto advent4` / `z=pc*10+5:if mid$(zu$,2,1)="1" z=50` / `if random(100)>z zs=999` -- a Thief (pc=6, ~34%), an Assassin (pc=8, ~14%), or anyone wearing the Ring of Invisibility (~49%, overriding the class odds) may slip out of the monster's sight before it swings ("m$ LOST SIGHT OF YOU!"). |
| `class CombatSession` | A live fight between one or more players and a single monster. |
| `await CombatSession.start(ctx)` | Initiate combat and run the full turn loop for the leader. |
| `await CombatSession.join(ctx, is_lurking=False)` | A bystander joins mid-fight (they typed 'attack \<monster>', or 'lurk \<monster>' -- see commands/lurk.py). |
| `await CombatSession.take_over(ctx)` | *ctx* becomes this fight's leader and runs its round loop, after the previous leader left (fled, died, disconnected, ...) while others were still fighting. |
| `await CombatSession.flee(ctx)` | Attempt to flee. Returns True if the player escaped. |
| `await CombatSession.lasso(ctx)` | Attempt to capture the monster as a mount ally (SPUR.USE.S "lasso"). |
| `await CombatSession._run_loop(ctx, *, resumed=False)` | Main per-leader combat loop. Runs until monster dies, player dies, or fled. |
| `CombatSession._swing(ctx, is_charge=False, is_lurking=False)` | Compute one player attack swing. |
| `await CombatSession._ally_swings(ctx)` | Each live ally in the player's party attacks the monster once. |
| `await CombatSession._monster_dies(ctx, *, player_killed=True)` | Handle monster death: rewards, records, cleanup. |
| `await CombatSession._player_dies(ctx)` | Handle player death during combat. |
| `await enter_combat(ctx, monster, *, monster_initiated=False, ambushed=False, opening=None)` | Start a CombatSession for *ctx* against *monster*. |
| `release_leader(ctx, session)` | Tidy up after *ctx*'s turn leading *session* ends (its round loop returned, however it ended). |
| `await join_or_lead(ctx, session, *, is_lurking=False)` | ATTACK/LURK on a fight already in progress: one bystander swing (join()), or -- if its leader has left -- take over as leader. |
| `await roll_tactical_ambush(ctx, monster, room_no)` | SPUR.MISC4.S rd.mons's `if zq=0 if zs=0 gosub tactical`: the ally warning shout / "caught off guard" roll, run once per encounter on room entry (encounters/monster.py) rather than when the fight starts. |
| `await join_combat(ctx)` | Try to join an active fight in the player's room. |

### `combat/resolution.py`

The sums behind a fight: who hits, and how hard. Nothing here talks to players, so it's easy to test.

| Name | What it does |
|---|---|
| `battle_exp_bonuses(vp, xp_level)` | Return (to_hit_bonus, damage_bonus) for a given vp and player level. |
| `tier_label(vp)` | Return a colour-coded tier badge for display, e.g. '\|yellow\|[[ VETERAN ]]\|reset\|'. |
| `shield_exp_bonus(shield_proficiency)` | Return an additive bonus to shield_thresh for a given proficiency. |
| `assemble_zu_zv(weapon, player_battle_exp, xp_level, class_to_hit=0, class_damage=0)` | Assemble zu (skill/to-hit) and zv (damage bonus) for one swing. |
| `hit_threshold(weapon_class_str, monster_size, zu, xp_level)` | Compute p2: the d10 roll must be ≤ p2 to hit. |
| `class SpecialWeaponResult` | Output of check_special_weapon(). |
| `class AttackResult` | Outcome of one player (or bystander) swing at a monster. |
| `class MonsterAttackResult` | Outcome of one monster swing at a player. |
| `class AllyAttackResult` | Outcome of one ally swing at a monster (SPUR p.a1 section). |
| `class FleeResult` | Fields: `escaped`, `blocked_by_monster`, `impassable_room`. |
| `check_special_weapon(weapon, monster, weapons_data)` | Determine which special-weapon branch applies for one player swing. |
| `player_attacks(player, weapon, monster, *, is_surprise=False, is_lurking=False, xp_level=1, ...)` | Resolve one player attack swing. |
| `monster_attacks(monster, player, *, stone_blocked=False, spells_used=None)` | Resolve one monster attack against the player. (SPUR.COMBAT.S m.attack / medusa section, lines 217-322) |
| `ally_attacks(ally_name, ally_strength, monster, has_light_armor=False, xp_level=1, weapon=None, ...)` | Resolve one ally attack. Simpler than player attacks — allies use a d10 roll against their own to_hit rating; damage is capped at 8 and scaled by player xp level. |
| `flee_attempt(player, monster, monster_is_following=True, room=None)` | Can the player escape? |

### `combat/rewards.py`

Loot and experience calculation after a monster kill.

| Name | What it does |
|---|---|
| `gold_from_monster(monster)` | Return gold pieces found on the monster's body, or 0 if none found. |
| `exp_per_swing()` | Experience gained per attack attempt (hit or miss). |

### `combat/monster_spells.py`

Spells that monsters cast.

| Name | What it does |
|---|---|
| `monster_casts_spell(monster, player, spells_used)` | Trigger + dispatch for a +/++ flagged monster's spellcasting (SPUR.COMBAT.S m.attack lines 226-228 for the trigger roll, SPUR.MISC4.S mon.cst lines 16-23 for which spell fires). |

### `combat/lurk.py`

The `lurk` command's part in a fight: hiding, and striking from hiding.

| Name | What it does |
|---|---|
| `has_living_ally(player)` | True if the player's party has at least one ally who can still fight (SPUR.COMBAT.S:82 "(a1+a2+a3)\<1" -- summed hit points of the three ally slots). |
| `await resolve_swing(ctx)` | Resolve the Honor cost and fire/skip branch for a LURK swing (SPUR.COMBAT.S:87-96, p.attack). Sends the "you lurk behind your allies"/"you fire over your ally's head" message and deducts Honor. |
| `await try_redirect_to_ally(session, ctx, result)` | SPUR.COMBAT.S lurk.a / m.a1 (COMBAT.S:247-262, 324-341): while lurking, the monster's counter-attack is forced off the player and onto a random living ally instead. |

### `combat/tie_up.py`

A Thief or an Assassin with a rope can tie up the monster they're fighting.

| Name | What it does |
|---|---|
| `class TiedUp` | Fields: `owner`, `turns_left`, `strike`, `carrier`. |
| `party_rope(player)` | The rope *player* could use, as an inventory_select.ItemChoice (its .owner is the ally carrying it, or None for their own pack). Their own comes first. None if nobody in the party has one. |
| `why_not(ctx, monster, session=None)` | Why *ctx* can't even try to tie *monster* up, or None if they can. |
| `await try_tie(ctx, session)` | One attempt, at the cost of the turn. False if it was refused, which costs nothing; True if it was tried, whether or not it worked. |
| `await sits_out_turn(ctx, session)` | The monster's turn: True if it spends it tied up. On the turn it gets free it attacks as usual, so that's False. |
| `strike(ctx, session, result)` | An Assassin's next blow on the monster they tied up lands double. |
| `await fight_over(session)` | The fight has ended, or its leader has left it: give the rope back if nobody's fighting any more. |

### `combat/duel.py`

Duels between two players, with the `duel` command.

| Name | What it does |
|---|---|
| `class DuelTactic` | Choices: `ATTACK`, `PARRY`, `BASH`, `FLEE`, `STAND`, `ROLL`. |
| `class DuelOutcome` | Fields: `winner_name`, `loser_name`, `fled`, `fled_name`. |
| `class DuelSession` | One in-progress live SPORT DUEL between two players. Stored on both players via player.active_duel (session-only, see player.py) so either side's next `duel <tactic>` command can find it. |
| `DuelSession.side_for(player)` | This player's side of the duel. |
| `DuelSession.other(player)` | The opponent's side of the duel. |
| `await DuelSession.submit(player, tactic)` | Record the tactic a player chose. The round runs once both have chosen. |
| `await DuelSession.forfeit(disconnected_player)` | A duelist disconnected mid-fight (SPUR.DUEL.S's "dropped" label: a lost carrier goes straight to hell2, the same automatic-loss consequences as being defeated in a fair fight -- DUEL2.S's sendmail also logs "=> \<name> BROKE THE CONNECTION <="). |

## Things that happen as you explore

`Server._move()` calls these after a player arrives in a room.

### `encounters/monster.py`

Meeting a monster when you walk into a room, and who strikes first.

| Name | What it does |
|---|---|
| `await try_monster_encounter(ctx, *, level, room_no)` | Run the SPUR rd.mons rolls for the monster (if any) just entered. |
| `await try_monster_engage(ctx)` | Start the fight queued by try_monster_encounter(), now that the room has been fully described -- called last thing by Server._move() and Server._teleport_to(), after every other room-entry event, so a fight that ends with the player fleeing elsewhere (or dying) doesn't leave this room's later entry hooks to run against the wrong room. |
| `await try_shadow_ally(ctx)` | SPUR.MISC.S:423 -> SPUR.MISC2.S "servant"/"ally" (lines 85-135). |

### `encounters/desert.py`

Desert/labyrinth/water navigation and heat mechanics.

| Name | What it does |
|---|---|
| `can_sense_direction(player, room)` | True if *player* standing in *room* should be shown its exit list. |
| `direction_loss_message(player)` | What the player reads when they can't tell which way they're going. |
| `await try_desert_sweat(ctx)` | SPUR.MAIN.S:300 -- movement-only chance of losing a drink point while passing through a DESERT-named room. |

### `encounters/dwarf.py`

The Dwarf: a level-1 NPC who steals silver (or an item) from players and can be hunted down and killed for his hoard.

| Name | What it does |
|---|---|
| `load_state()` | Which room the dwarf is in, and when he last moved. |
| `save_state(state)` | Write that back to disk. |
| `current_room()` | Return the Dwarf's current level-1 room number, or 0 if not placed / dead (mirrors SPUR's df==0 meaning "no dwarf"). |
| `is_placed()` | Whether the Dwarf currently exists anywhere in the world at all -- server-wide, distinct from a given player's own PlayerFlags.DWARF_ALIVE (whether *that player specifically* has already killed him; see try_steal()'s per-player immunity check and on_killed()). |
| `visible_to(player)` | Whether *player* can currently see/target the Dwarf as a monster, given monster['number'] == MONSTER_NUMBER was already found in their room. |
| `relocate(game_map)` | Move the Dwarf to a new random eligible level-1 room, clearing his old room's monster slot first. Returns the new room number (0 if no eligible room exists, e.g. level 1 not loaded). |
| `maybe_relocate(ctx)` | Call on every player move (mirrors wild_horse_events.py's try_wandering_horse_encounter() call site). |
| `await try_steal(ctx)` | SPUR.MAIN.S "dwarf" + SPUR.MISC5.S "dwarf": per-move 1% theft roll. |
| `await on_killed(ctx)` | SPUR.MISC.S:385-388 ("p.a4"): award the Dwarf's entire (shared, server-wide) hoard to the killer, reset it, clear his room, and relocate him. |

### `encounters/little_girl.py`

The "little girl" random encounter.

| Name | What it does |
|---|---|
| `load_hints()` | Her hints, from `little_girl_hints.json`. |
| `await try_encounter(ctx)` | Call on every player move (mirrors wild_horse_events.py's try_wandering_horse_encounter() call site). No-op if this player has already met her this session, the room already has a monster in it, or the roll fails. |

### `encounters/meteor.py`

The "meteor" / "flying banshee" random encounter.

| Name | What it does |
|---|---|
| `await try_encounter(ctx)` | Call on every player move (mirrors wild_horse_events.py's try_wandering_horse_encounter() call site). No-op if this player has already met it this session, the room already has a monster in it, or the roll fails. |

### `encounters/ringwraith.py`

The Ringwraith, and being followed by one.

| Name | What it does |
|---|---|
| `apply_flag_overrides(monster, player)` | SPUR wraith's hardcoded wy$="\|.*&~\<!51E", plus the ring bonus. Mutates *monster* in place -- safe on CombatSession.monster, which is already a per-fight copy (see CombatSession.__init__). |
| `await try_recognition_scene(ctx, monster)` | SPUR wraith's honor-gated friendly scene. Returns True (encounter over, no fight) if it fires. No-ops (returns False) unless *monster* is the Ringwraith (#70). |
| `await try_wraith_stalks(ctx)` | SPUR.MAIN.S:15-21 (the Ringwraith half of that block only -- see module docstring for the turf-guard-room-spawn half that isn't ported). Call once per move, same site as encounters/meteor.py's try_encounter(). |

### `encounters/galadriel.py`

The "Test of Galadriel" random encounter.

| Name | What it does |
|---|---|
| `await try_encounter(ctx)` | Call on every player move (mirrors little_girl.py/meteor.py's call sites). No-op if this player has already met her this session, already carries a vial, the room already has a monster in it, or the roll fails. |

### `encounters/djinn_sighting.py`

The Blue Djinn turning up about a debt.

| Name | What it does |
|---|---|
| `await try_encounter(ctx)` | Call on every player move (mirrors wild_horse_events.py's try_wandering_horse_encounter() call site). No-op if this player has already seen it this session, the room already has a monster in it, or the roll fails. |

### `encounters/gollum.py`

Gollum and his riddles (level 4, room 17).

| Name | What it does |
|---|---|
| `guards_ring(item_id, monster, player=None)` | True if *monster* is a living Gollum guarding item #67. |
| `should_show_riddle_hint(player)` | True if *player* hasn't seen the "You can ask Gollum riddles" hint yet today. |
| `mark_riddle_hint_shown(player)` | Remember that this player has seen the riddle tip. |
| `riddle_response(monster)` | A random Gollum riddle-banter line, or None if *monster* isn't a living Gollum (lets callers tell "wrong/dead monster" apart from "Gollum had nothing to say" -- currently the same thing, but keeps the two reasons distinguishable if that changes). |
| `current_gollum(ctx)` | Return the monster dict for a living Gollum in ctx's current room, or None -- shared by commands/say.py's freeform banter and commands/ask.py's riddle menu so the room/alive lookup lives in one place instead of two. |
| `await ask_riddle_menu(ctx)` | Show a numbered menu of _RIDDLES and, if the player picks one, has them ask it aloud to Gollum and relays his in-character answer. |

### `encounters/droid_salvage.py`

What you can salvage after beating a mechanical monster.

| Name | What it does |
|---|---|
| `await apply(ctx, monster)` | Run the salvage-parts/power-pak-recharge roll for a slain *monster*. |

### `encounters/turf_guards.py`

Guild guards: when one is a captain, and when they call for help.

| Name | What it does |
|---|---|
| `try_captain_spawn(monster, xp_level)` | SPUR.MISC4.S:69 (rd.mons "claw" label). No-ops unless *monster* is one of the three Guild turf guards. |
| `await try_call_reinforcements(ctx, monster)` | SPUR.COMBAT.S mad.gd. No-ops unless *monster* is one of the three Guild turf guards that hasn't already called for backup this fight. |

### `wild_horse_events.py`

Wild horses wandering in.

| Name | What it does |
|---|---|
| `await try_wandering_horse_encounter(ctx)` | SPUR.MAIN.S "horse": rolled on every move into a room. |
| `await try_sugar_cube_drop(ctx, room)` | SPUR.MISC.S "d.sugar": handle dropping a Sugar Cube. |

## Allies

### `party.py`

A player's allies and mounts.

| Name | What it does |
|---|---|
| `class Party` | Holds a player's party members and provides sync/async management methods. |
| `Party.add_member(owner, member)` | Validate and add *member* to this party. |
| `Party.is_member(member)` | Is this ally in the party? |
| `Party.remove(member)` | Take an ally out of the party. |
| `Party.to_json()` | Serialize party members to a JSON-safe list of dicts. |
| `Party.from_json(data, weapons_data=None)` | Reconstruct a Party from the JSON list produced by to_json(). |
| `await Party.add(ctx, owner, member)` | Add *member* to the party and send the result message via *ctx*. |
| `await Party.list_members(ctx, owner_name)` | Send the party roster to the player via *ctx*. |

### `bar/ally_data.py`

The allies: who there is, who owns them, and what state they're in.

| Name | What it does |
|---|---|
| `clamp_ally_stats(ally)` | Clamp *ally*'s strength / to_hit / hit_points into the canonical ranges above, in place. Returns True if anything actually changed. |
| `class AllyFlags` | Choices: `GOD`, `GODDESS`, `ELITE`, `MECHANICAL`, `TRACKING`, `FIND_THINGS`, `MOUNT`, `BODY_BUILD`, `ARMORED`, `COMBAT_TRAINED` and others. |
| `class AllyPosition` | Tactical position |
| `class AllyStatus` | Choices: `FREE`, `SERVANT`, `UNCONSCIOUS`, `DEAD`, `BOLTED`. |
| `class Ally` | :param name: name :param gender: gender :param strength: strength :param to_hit: to-hit probability (x10, so 4 x10 = 40) :param flags: AllyFlags class [optional] :param breed: horse breed, only meaningful when AllyFlags.MOUNT is set (base_classes.HorseBreed is the shared vocabulary source -- see that enum's docstring) :param color: horse coat colour, same MOUNT-only scope as breed (base_classes.HorseColor) :param description: flavor text shown by LOOK \<ally> (commands/look.py's describe_ally()), with substitute_tokens() %-tokens for pronouns (e.g. |
| `add_ally_item(ally, item, quantity=1)` | Add *item* to *ally*.items, stacking onto an existing entry with the same id_number instead of always appending a new one. Returns the entry that now holds it (the existing, incremented one, or a freshly appended one). |
| `find_duplicate_allies(ally_list)` | Checks for Allies with duplicate names in a list and prints a warning. |
| `load_ally_roster()` | Return the persisted ally ownership/stat overrides. Empty dict if missing. |
| `save_ally_roster(allies)` | Persist ownership and mutable stats for every non-baseline ally. |
| `base_ally_strength(name)` | Return *name*'s pristine strength straight from allies.json, ignoring any roster or session overrides. |
| `load_allies()` | Loads ally information from allies.json (name, gender, strength, to_hit, flags, and an optional description shown by LOOK \<ally> -- see commands/look.py's describe_ally()). |
| `assign_random_statuses(ally_data)` | Iterates through a list of allies and assigns a random status. |
| `print_allies(ally_data)` | Prints a formatted list of allies, including their status. |

### `bar/allies.py`

Shared ally query helpers.

| Name | What it does |
|---|---|
| `filter_allies(ally_list, filter_by_status=None)` | Return allies matching an optional status filter. |
| `owned_allies(player)` | Allies currently in this player's party. |
| `purchased_allies(player)` | Allies this player purchased (SERVANT status), excluding free spirits (FREE). |
| `find_mount(player)` | Return the player's active MOUNT-flagged ally, or None. |
| `await pick_ally(ctx, allies, prompt='Choose a servant', extra_fn=None)` | Display a numbered ally list and return the chosen Ally, or None on cancel. |

### `ally_events/__init__.py`

Allies finding silver, asking for food, and stepping in front of a killing blow.

| Name | What it does |
|---|---|
| `await try_ally_find_silver(ctx)` | Maybe have a SERVANT ally find a sack of silver for the player. |
| `await try_hungry_ally(ctx, item, kind)` | Intercept player eating/drinking on behalf of a hungry ally. |
| `await try_ally_death_save(ctx, incoming_damage)` | Give the player's allies a chance to intervene before a killing blow. |

### `ally_events/starvation.py`

An ally weakened by hunger dies, or leaves.

| Name | What it does |
|---|---|
| `await try_encounter(ctx)` | Called after every move: an ally weakened by hunger may leave the party, or die. |

### `ally_events/farewell.py`

What allies say when their player quits.

| Name | What it does |
|---|---|
| `farewell_lines(player)` | Return one farewell line per party member (in party order), or an empty list if the player has no allies. |

### `ally_events/capture_horse.py`

Turns a caught wild horse into a mount.

| Name | What it does |
|---|---|
| `await prompt_horse_name(ctx, gender='m')` | Prompt for a horse name (4-12 chars, no symbols). None on cancel. |
| `await mount_slot_available(ctx, *, verbose)` | True if ctx.player has room for a new mount ally. |
| `await capture_mount(ctx, monster)` | Prompt for a horse name and, if given, add it as a MOUNT ally. |

### `ally_events/horse_bolt.py`

A horse running off in a fight, and catching it again.

| Name | What it does |
|---|---|
| `await maybe_bolt_mount(ctx, *, chance_denominator=10)` | If the player is mounted, roll a 1-in-*chance_denominator* chance for their horse to bolt a few rooms away. Returns True (and sends flavor text, dismounts the player, and relocates the horse) if it did. |
| `await bolt_thrown_mount(ctx, mount, *, chance_denominator=2)` | After the player has already been thrown from *mount* (e.g. combat/engine.py's _charge_unseat_check, once PlayerFlags.MOUNTED is already cleared and fall damage applied), roll a chance for the same, already-spooked horse to bolt too instead of just standing there. |
| `await try_catch_bolted_mount(ctx)` | If the player owns a BOLTED mount sitting in this exact room, catch it (status -> SERVANT) and return it. None if there's nothing to catch here (whether or not a bolted mount exists elsewhere). |
| `has_bolted_mount(player)` | True if the player owns a MOUNT currently BOLTED (anywhere), used to give MOUNT a more informative refusal than a flat "no horse" message. |

## Shops and other indoor places

Most of these have one public function, `main(ctx)`, which runs the whole visit.

### `shoppe/main.py`

The Merchant Shoppe: the way in to the other shops.

| Name | What it does |
|---|---|
| `await main(ctx)` | Run the Merchant Shoppe interaction loop. |

### `shoppe/elevator.py`

Elevator to the seven levels of the Land.

| Name | What it does |
|---|---|
| `level_name(level)` | Return the display name for a dungeon level, or None if out of range. |
| `await get_combination(ctx, *, is_interactive=False, provided_ans=None)` | Ask the player for the elevator combination. |
| `await main(ctx)` | Run the elevator interaction loop. |

### `shoppe/armory.py`

Armor, shields, weapons and repairs.

| Name | What it does |
|---|---|
| `await protection(ctx, *, item_ids=None)` | Buy, or repair, armor and shields. (SPUR.SHOP.S protect section + origin/skip's separate SPUR.ARMORY.S repair feature, see _repair()) |
| `await main(ctx, *, item_ids=None)` | Armory entry point — routes to protection or weaponry. (SPUR.SHOP.S armory section) |

### `shoppe/bank.py`

The bank.

| Name | What it does |
|---|---|
| `await main(ctx)` | Deposit, withdraw, or transfer silver between players. (SPUR.SHOP.S bank section) |

### `shoppe/clan.py`

Joining and leaving a guild.

| Name | What it does |
|---|---|
| `await main(ctx)` | Clan/Guild registration. (SPUR.SHOP.S clan section) |

### `shoppe/haggle.py`

Haggling over a shop's price.

| Name | What it does |
|---|---|
| `lowest_price(list_price, charisma)` | The least he'll ever accept, which the player isn't told. |
| `accept_chance(offer, asking, charisma)` | Percent chance that he takes *offer* when he's asking *asking*. (haggle() has already ruled out offers below lowest_price().) |
| `patience(charisma)` | How many offers he refuses before he's had enough. |
| `await haggle(ctx, list_price, item_name)` | Ask the player to pay *list_price* or offer something else. Returns the price agreed on, which they can afford, or None for no sale. Taking the silver is left to the caller. |

### `shoppe/healer.py`

The Healer's Den.

| Name | What it does |
|---|---|
| `healthy_hp(player)` | Hit points at which the healer considers *player* unhurt. |
| `await main(ctx)` | Buy back lost hit points at 25 silver each. (SPUR.INNS.S healer) |

### `shoppe/inn.py`

The inn.

| Name | What it does |
|---|---|
| `rested_hp_limit(player)` | Hit points above which a night's rest does no more good. |
| `await main(ctx)` | Rest for the night, or buy food and drink. (SPUR.INNS.S inn) |

### `shoppe/inn_regulars.py`

The bard, the grumpy dwarf and the traveler, who chat in the inn.

| Name | What it does |
|---|---|
| `load_chatter()` | Every regular's lines in one list, or an empty one if the file is missing or has a mistake in it: the Inn still works, just quietly. |
| `await regulars(ctx, area)` | `async with regulars(ctx, 'Inn'):` -- used just inside visit_area(). The first player in starts the chatter, and the last one out stops it. |

### `shoppe/locker.py`

The private locker.

| Name | What it does |
|---|---|
| `await main(ctx)` | Run the Private Locker interaction loop. |

### `shoppe/ollys.py`

Olly's Ammo & Trap Shop.

| Name | What it does |
|---|---|
| `await main(ctx)` | Olly's Ammo & Trap Shop. (SPUR.MISC5.S ammo/booby sections) |

### `shoppe/pawn.py`

The pawn shop.

| Name | What it does |
|---|---|
| `add_to_stock(server, entry)` | Add *entry* to the pawn shop's buy-back stock (server.pawn_stock). |
| `await main(ctx)` | Ye Olde Pawn Shoppe — sell items for price*10 silver, or buy back whatever's currently in the back room. (SPUR.SHOP.S pawn.shp -- SPUR's original was sell-only; Buy is new in this port, Ryan's request.) |

### `shoppe/school.py`

Shield training.

| Name | What it does |
|---|---|
| `await main(ctx)` | Buy formal shield training: a permanent shield-combat bonus. (SPUR.MISC2.S school.3) |

### `shoppe/wizard.py`

The Wizard's cave, where spells are sold.

| Name | What it does |
|---|---|
| `await main(ctx)` | Learn spells. Wizards pay half, Druids two-thirds. Max 10 spells (6 for non-adepts). (SPUR.SHOP.S wizard section) |

### `shoppe/inventory_tools.py`

Looking through your pack and moving things to allies while shopping.

| Name | What it does |
|---|---|
| `has_transfer_targets(player)` | Gate for showing [T]ransfer at all -- a lone adventurer with no party and no horse has nobody to hand items off to. |
| `shop_menu_hint(player)` | ', [I]nventory' plus ', [T]ransfer' when eligible -- splice this into a shop's own prompt text so both tools are visible without backing out to the main Shoppe menu. |
| `await handle_shop_key(ctx, cmd)` | Shared [I]nventory / [T]ransfer dispatch for any individual shop's own prompt loop. *cmd* is the already-uppercased single character the shop's loop didn't otherwise recognize. |
| `await inventory_main(ctx)` | Look through your pack while shopping. |
| `await transfer_main(ctx)` | Move things between you and your allies while shopping. |

### `bar/main.py`

The Wall Bar & Grill: its menu, and who you can talk to there.

| Name | What it does |
|---|---|
| `class Bar` | Fields: `pos_x`, `pos_y`, `can_go_here`, `valid_move`, `go_routine`. |
| `food_menu(p, foodstuffs)` | The food and drink for sale, as a list of `Rations`, drinks first. |
| `await enter_bar(ctx, *, through_floor=False)` | Run the Wall Bar & Grill interaction loop for the given ctx. |

### `bar/bar_none.py`

Bar None: drinks and food at the Wall Bar & Grill.

| Name | What it does |
|---|---|
| `class Bartender` | The bartender and what they say. |
| `Bartender.random_greeting()` | One of their greetings, picked at random. |
| `await main(ctx, bar=None)` | Bar None interaction loop. Routes to Mae (day) or Guss (night). |

### `bar/blue_djinn.py`

The Blue Djinn: hire a thug to attack another player.

| Name | What it does |
|---|---|
| `add_contract(target_name, attacker_display, attacker_real, gold_paid)` | Record a hit contract against target_name. |
| `pending_contracts(target_name)` | Return unresolved hit contracts against target_name. |
| `resolve_contract(target_name, index)` | Mark a contract resolved (called when the hit is carried out). |
| `resolve_all_pending_contracts(target_name)` | Mark every unresolved contract against target_name resolved. |
| `set_thug_flag_on_target(ctx, target_name)` | Set PlayerFlags.THUG_ATTACK on target_name, online or not. |
| `await main(ctx, bar=None)` | The Blue Djinn interaction loop. |

### `bar/skip.py`

Skip's Eats: hash and coffee at the Wall Bar & Grill.

| Name | What it does |
|---|---|
| `await main(ctx, bar=None)` | Skip's Eats interaction loop. |

### `bar/fat_olaf.py`

Fat Olaf's Servant Trade.

| Name | What it does |
|---|---|
| `filter_allies(ally_list, filter_by_status=None)` | Return allies matching an optional status filter. |
| `await main(ctx, bar=None)` | Fat Olaf's Servant Trade interaction loop. |

### `bar/vinny.py`

Vinny the Loan Shark / banker.

| Name | What it does |
|---|---|
| `await main(ctx, bar=None)` | Vinny the Loan Shark interaction loop. |

### `bar/zelda.py`

Madame Zelda's: spy on stats / resurrect monsters / fortune.

| Name | What it does |
|---|---|
| `get_player_info(stats, id_pattern='*')` | Read *stats* from every player-\<id_pattern>.json on disk. |
| `await main(ctx, bar=None)` | Madame Zelda interaction loop. |

### `bar/charisma.py`

How a player's Charisma changes the way people in the bar treat them.

| Name | What it does |
|---|---|
| `get_charisma(player)` | The player's Charisma, or 0 if they have none (older characters). |
| `charisma_tier(player)` | Return 'low', 'mid', or 'high' based on the player's Charisma. |
| `charisma_check(player, dc)` | d20 + Charisma modifier vs dc -- for one-off NPC favor rolls. |

### `bar/thug_attack.py`

Resolve a pending Blue Djinn hit contract at login.

| Name | What it does |
|---|---|
| `await maybe_trigger_thug_attack(ctx)` | Ambush the player with a THUG if THUG_ATTACK is set and/or there's a pending hit contract against them -- see module docstring for why either one alone is enough to trigger. |

### `street/allies_guild.py`

The Allies' Guild: training allies.

| Name | What it does |
|---|---|
| `await main(ctx, bar=None)` | Visit the Allies' Guild. |

### `street/jakes.py`

Jake's Stable: mount supplies and horse training.

| Name | What it does |
|---|---|
| `await main(ctx, bar=None)` | Visit Jake's Stable. |

### `ship/main.py`

The Ship's Stores on level 6.

| Name | What it does |
|---|---|
| `await main(ctx)` | Run the Ship's Stores interaction loop (level 6, SPUR.SHIP.S). |

### `ship/armory.py`

The ship's armory.

| Name | What it does |
|---|---|
| `await main(ctx)` | Ship's armory entry point — routes to protection or weaponry. |
| `await protection(ctx)` | Ship's sci-fi armor/shield rack (#113-116). |

### `ship/ammo_locker.py`

The ship's ammunition.

| Name | What it does |
|---|---|
| `ammo_table(ammo_items, row_colors=None)` | Render the ammo listing, same style as shoppe/ollys.py's _ammo_table(). |
| `await main(ctx)` | Ship's ammo locker -- buy energy-weapon ammo for price*20 silver. |

### `ship/salvage_bay.py`

Selling salvage on the ship.

| Name | What it does |
|---|---|
| `await main(ctx)` | Ship's Salvage Bay -- sell salvage parts for price*40 gold. (SPUR.SHIP.S `salvage`) |

### `ship/transporter.py`

The ship's transporter.

| Name | What it does |
|---|---|
| `await main(ctx)` | Run the transporter room. Returns True if the player left the ship (successful beam-down or malfunction relocation), False if they backed out (should stay in the ship's menu loop). |

## Guilds

### `guild_follow.py`

FOLLOW ME / STAY: leading fellow guild members around.

| Name | What it does |
|---|---|
| `following_id(player)` | Session-only Player.guild_following: the id of the online leader this player is walking behind, or None. |
| `carried(player)` | Session-only Player.carried_followers: logged-off guildmates this leader is carrying, as [{'id', 'name'}] (SPUR's yt$). |
| `is_guild_member(player)` | SPUR's vv>=3: Sword/Claw/Fist. Civilian and Outlaw have no guild. |
| `online_ids(server)` | The ids of everybody who's connected. |
| `carried_ids(server)` | Ids of every offline character currently carried by *any* online leader -- SPUR pulled a carried follower out of the room string, so a second leader can't pick up the same body. |
| `live_followers(server, leader)` | GameContexts of online players currently following *leader*. |
| `follower_count(server, leader)` | How many players are following *leader*. |
| `offline_in_room(server, level, room, *, exclude_id=None)` | Saved characters parked in level/room who aren't connected or already carried -- SPUR's ta$..th$ status-string entries for this room. Each result is {'id', 'name', 'guild', 'follow_mode', 'unconscious'}. |
| `drop_off_blocked(leader, room)` | SPUR.MISC4.S's stay.a: "A strange force prevents you from dropping off followers" in another guild's turf, a '+' free-fire room, or a water/vacuum ("@@") room. |
| `drop_off_carried(ctx)` | Write every carried follower into the leader's current room and clear the list. |
| `await release_live_followers(ctx, message)` | Break every live follower's link to ctx's player, telling each one *message* (formatted with {leader}). |
| `leader_ctx_for(server, player)` | The GameContext of the online leader *player* is following, or None. |
| `await stop_following(ctx, message='You stop following {leader}.')` | Called when a live follower breaks away on their own (moves, or switches Guild Follow off). Returns True if they were following. |
| `class MovingGroup` | Who goes along when a leader takes an exit (gather_group()): `moving` -- live followers' contexts, still in the room the leader is leaving; `lost` -- live followers who aren't (or are busy in a shop, fight or duel), whose link gets dropped; `carried` -- the logged-off guildmates the leader carries along ({'id', 'name'} dicts). |
| `MovingGroup.clients` | The connections of everyone in the group. |
| `gather_group(ctx, *, from_level, from_room)` | Sort the leader's followers for a move out of from_level/from_room -- see MovingGroup. Changes nothing yet. |
| `await lose_track(ctx, group)` | Drop the link of every follower the leader is leaving behind. |
| `relocate_followers(ctx, group, *, from_room, to_level, to_room)` | Move the group's live followers to the leader's destination, without a word yet -- done before the leader moves, so the leader's own view of the new room lists them. show_followers() tells them afterwards. |
| `await show_followers(ctx, group, direction)` | "You follow Rulan north." and the new room, for each live follower -- after the leader has arrived, so the room they see includes them. |
| `await bring_followers(ctx, *, from_level, from_room, to_level, to_room, direction)` | Leader just took a normal map exit: walk every live follower still standing in the room the leader left along with them. |
| `await drop_off_on_logoff(ctx)` | SPUR.LOGON.S:384's LOGON.STAY: a leader logging off (cleanly or not) drops carried followers where they stand -- unless stay.a's strange force blocks it, in which case they simply stay wherever they were last saved -- and live followers are released. |

### `guild_standings.py`

Win/loss tally per guild, updated after PvP duels.

| Name | What it does |
|---|---|
| `load_standings()` | Return the standings dict (guild value -> {"wins": N, "losses": N}). |
| `save_standings(standings)` | Write the standings to disk. |
| `record_duel_result(winner_guild, loser_guild)` | Increment winner_guild's win count and loser_guild's loss count. |

### `guild_hq/main.py`

The guild headquarters.

| Name | What it does |
|---|---|
| `await main(ctx, guild_key)` | Guild HQ entry point. guild_key is 'CLAW', 'SWORD', or 'FIST'. (SPUR.GUILD.S main / menu.a) |

### `guild_hq/state.py`

What each guild owns: treasury, lockers, chalkboard and log.

| Name | What it does |
|---|---|
| `load(guild_key)` | Load guild state from disk; returns a fresh default dict if missing. |
| `save(guild_key, state)` | Write guild state to disk. |
| `add_log(state, player_name, action, detail)` | Append a transaction log entry (SPUR: add.lg subroutine). |

### `guild_hq/guildmaster.py`

Who holds each guild's Guildmaster job.

| Name | What it does |
|---|---|
| `saved_characters()` | Every saved character's data, straight from the save files. |
| `is_staff(player)` | Admins and Dungeon Masters may stand in as Guildmaster. |
| `dungeon_masters()` | Names of all saved characters with the Dungeon Master flag. |
| `has_declined(record, player_name)` | Has this staff member turned the job down? |
| `vacate(guild_key)` | Empty the job, and ask the Dungeon Masters to stand in. |
| `appoint_npc(guild_key)` | Give the guild a guildmaster with a made-up name. |
| `stand_in(guild_key, player_name)` | Give the job to a staff member. False if a stand-in already has it. |
| `turn_down(guild_key, player_name)` | Note that a staff member doesn't want an empty job. Returns the record, which is an NPC's if that was the last Dungeon Master's answer. |
| `step_down(guild_key, player_name)` | A stand-in gives up the job, and an NPC takes over. Staff have already had their chance, so they aren't asked again. |
| `days_left(record)` | Whole days until an NPC takes an empty job, rounded up. |
| `current(guild_key)` | This guild's record, brought up to date first: a job that has never been recorded starts out empty, and one that has been empty too long goes to an NPC. |
| `refresh_all()` | current() for all three guilds, keyed by guild. |
| `describe(record)` | One line for the HQ and the guildmaster menu. |

### `guild_hq/guildmaster_menu.py`

The HQ's [G]uildmaster menu.

| Name | What it does |
|---|---|
| `await main(ctx, player, state, info)` | Called from the HQ menu like its other rooms (see main._HANDLERS). |

## Logging in, news, mail and the board

`commands/connect.py` calls the `logon_events` modules one by one. To add one, add a call there.

### `logon_events/news.py`

Login-time news display.

| Name | What it does |
|---|---|
| `news_lines(ctx, player)` | Build the login-time news display for *player*, honoring their command_settings.news.show_all preference (full directory every login vs. just what's new since command_settings.news.last_read). |

### `logon_events/birthday.py`

Birthday greeting login event.

| Name | What it does |
|---|---|
| `is_birthday_today(player, today=None)` | Whether *today* (default: the real today) matches player.birthday's month/day -- year ignored, since a birthday recurs every year regardless of what year the character sheet says they were born. |
| `await main(ctx, player, today=None)` | Return birthday greeting lines if *today* (default: the real today) is player's birthday (see is_birthday_today()). Returns [] otherwise. |

### `logon_events/ally_greeting.py`

Party-waiting-for-you greeting shown when a player logs in with allies in their party.

| Name | What it does |
|---|---|
| `party_waiting_lines(party)` | Return the ally-greeting line(s) ("X is/are waiting for you!", plus optional divine flourish/exchange lines) for a player's *party*, as a list of separate lines to send -- or None if the party is empty. |

### `logon_events/unconscious_wake.py`

Wake a duel loser from Unconscious status at their next login.

| Name | What it does |
|---|---|
| `wake_lines(player)` | If *player* is Unconscious (a duel loss), clear the flag and defeated_by, and return the wake-up line(s) to show at login. None if they weren't unconscious -- nothing to clear, nothing to show. |

### `logon_events/guildmaster.py`

Login check on the guilds' Guildmasters.

| Name | What it does |
|---|---|
| `reminder_lines(player)` | What Dungeon Masters read at login if a guild needs a guildmaster. |

### `logon_events/helpstaff.py`

Login check-in for helpstaff members.

| Name | What it does |
|---|---|
| `await helpstaff_checkin(ctx, player)` | Ask helpstaff at login whether they want to go on duty. |

### `news.py`

News/bulletin board storage and visibility rules.

| Name | What it does |
|---|---|
| `load_news(path=None)` | Return the list of news records, oldest-posted first. [] if missing. |
| `save_news(items, path=None)` | Write the news to disk. |
| `next_id(items)` | The number the next post will get. |
| `is_visible(item, player_name, today=None, last_played=None)` | Whether *item* should be considered active/eligible for *player_name*. |
| `is_new_since(item, since)` | Whether *item* was posted after *since* (the player's previous login). |
| `mark_seen(item, player_name)` | Record that *player_name* has now seen a 'once' item. |
| `format_posted_date(posted_at, player)` | Render a stored ISO ``posted_at`` as a date string in *player*'s PREFS date format / timezone (commands/prefs.py's 'D'/'Z' rows), the same way the login banner's "You last connected on ..." line does. |
| `format_item(item, ctx)` | Render one news item as display lines (header + body), re-rendering the body's Justification/Border for *this* viewer's screen width and terminal type -- see the module docstring for why 'body' is stored structurally rather than as pre-rendered strings. |

### `mail.py`

Private player mail storage.

| Name | What it does |
|---|---|
| `load_mailbox(player_name)` | Return *player_name*'s mailbox, oldest first. [] if missing/empty. |
| `save_mailbox(player_name, inbox)` | Persist *player_name*'s mailbox (overwrites the whole file). |
| `add_message(player_name, from_name, body, reply_to=None)` | Append one message to *player_name*'s mailbox. Shared by commands/page.py's offline fallback and MAIL's 'reply', so both write the exact same record shape. |
| `add_system_message(player_name, body)` | Send *player_name* a game-generated notice (from SYSTEM_SENDER) rather than one from another player -- same record shape, just a fixed, non-player sender so it reads unambiguously as the game talking, not a fellow adventurer. |
| `unread_count(player_name)` | Unread, non-archived messages -- an archived message doesn't keep nagging the login notice or the mailbox listing (see mark_archived()). |
| `mark_read(player_name, index)` | Mark message *index* (0-based) read and persist it. Returns the message dict, or None if *index* is out of range. |
| `mark_archived(player_name, index)` | Mark message *index* (0-based) archived and persist it. |
| `delete_message(player_name, index)` | Remove message *index* (0-based). Returns False if out of range. |

### `tips.py`

"Tip of the day" storage and per-player cycling.

| Name | What it does |
|---|---|
| `load_tips(path=None)` | Return the list of tip strings, in file order. [] if missing. |
| `next_tip(player)` | Advance player.command_settings.tips.tip_number to the next tip (1-based, wrapping back to 1 past the last one) and return its text, or None if tips.json has no tips. |
| `format_tip_box(ctx, tip, tip_number, total, width=None)` | Wrap *tip* in a bordered box titled "Tip #x / y", matching the player's own border-style/terminal-codec preferences (same helpers commands/prefs.py uses for its own boxes). |

### `board/threads.py`

Thread storage for the message board.

| Name | What it does |
|---|---|
| `load_board(path=None)` | Return the list of threads (every board's, oldest-posted first). [] if missing. |
| `save_board(threads, path=None)` | Write the threads to disk. |
| `next_id(threads)` | The number the next post will get. |
| `is_new_since(thread, since)` | Whether *thread* has any activity (its own root post, or any reply) posted after *since* -- the player's own command_settings. board_last_date threshold (commands/board/board.py's 'ld' listing- prompt command), not tied to login time the way news.py's is_new_since() is. since=None (the threshold has never been set) counts everything as new, matching news.py's own None-since convention. |
| `new_status(thread, since)` | 'NEW' if *thread*'s own root post is new since *since*, 'NRB' ("new response to bulletin", ImageBBS's own term) if only a reply is, None if nothing about it is new. |

### `board/meta.py`

Each board's settings: its name, who may read it, and who runs it.

| Name | What it does |
|---|---|
| `load_meta(path=None)` | Return {'boards': {...}}. {'boards': {}} if missing. |
| `save_meta(meta, path=None)` | Write the boards' settings to disk. |
| `get_board(meta, board_id)` | One board's settings, filled in with DEFAULT_BOARD_META for anything missing/never-saved (including the board not existing in *meta* at all yet). |
| `set_board(meta, board_id, board)` | Put one board's settings back into *meta*. |
| `next_board_id(meta)` | Phase 2: the SIG/board editor (commands/board/edit.py) uses this to mint an id for a newly-created board -- same "max existing + 1" convention as threads.next_id(). |
| `load_config(path=None)` | Back-compat shim: the old board.py's load_config() returned just `{'anonymous_mode': ...}` for the one board that existed. Reads that same setting off the default board's meta now. |
| `save_config(config, path=None)` | Back-compat shim: the old board.py's save_config() -- writes `config['anonymous_mode']` onto the default board's meta. |

### `board/listing.py`

Shows threads and replies.

| Name | What it does |
|---|---|
| `display_author(entry, viewer_is_privileged)` | Resolve a thread or reply's real 'author'/'anonymous' fields into what a viewer should see: the real name normally, "Anonymous" for a non-privileged viewer of an anonymous post, or "Anonymous (name)" for an admin/Dungeon Master. |
| `class MessageHeader` | A post/reply's Number/From/Date/Title(/Replies) block -- one colorized line each (see _HEADER_COLORS_BY_POSITION/ _HEADER_FALLBACK_COLOR above), labels right-justified to a common ': ' column. |
| `MessageHeader.display()` | The header, as lines to send. |
| `MessageHeader.for_entry(entry, title, viewer_is_privileged, player=None, reply_count=0, thread_number=0, ...)` | Build from a thread/reply dict -- resolves author display (anonymous/privileged-reveal rule) and formats posted_at (weekday + date + time) for display. |
| `format_thread_summary(thread, viewer_is_privileged)` | One-line summary for the thread listing: id, title, author, reply count. |
| `format_thread_listing(threads, width, is_petscii=False, since=None)` | Render the thread listing as four columns -- '##', 'Stat' ('*NEW*'/'*NRB*'/'*FZN*', see _stat_code()), 'Resp' (reply count), and 'Title' (elided if it doesn't fit the column -- a real ellipsis character on ANSI/plain, or '...' on PETSCII, since real Commodore font ROMs don't have one) -- sized to *width*. |
| `render_message_lines(entry, ctx, width)` | Render just one post/reply's own body -- no title/header wrapper -- re-rendering its Justification/Border for *this* viewer's screen width/terminal type. |
| `format_thread(thread, ctx, viewer_is_privileged, total_threads=0)` | Render one thread in full -- title, root post, and every reply -- re-rendering each body's Justification/Border for *this* viewer's screen width/terminal type. |
| `build_quote_preamble(ctx, thread, viewer_is_privileged)` | A titled "Quoting \<author>" box (formatting.titled_box()) holding the thread root's rendered body -- shown via ctx.send() right before a reply's editor session opens, so the replier can see what they're responding to without it being baked into their own composed text. |

### `board/access.py`

Permission checks shared across the board package.

| Name | What it does |
|---|---|
| `is_board_admin(player, board_meta)` | Global ADMIN/DUNGEON_MASTER, or named in *board_meta*'s own 'admins' list (a board-local admin -- ImageBBS's "SIGop"/"SubOp"). |
| `player_can_access(player, board_meta)` | Can *player* see/read/post to a board with this metadata dict? |
| `accessible_board_ids(player, meta_data, board_ids)` | *board_ids* filtered down to the ones *player* can access, order preserved -- used to filter a SIG's board list before it's shown in a picker or stepped through via '>'/'<' navigation. |
| `visible_sigs(player, sig_list, meta_data)` | *sig_list* filtered down to SIGs holding at least one board *player* can access -- a SIG with nothing they're allowed into shouldn't appear as a choice at all (same anti-leak reasoning as player_can_access() itself: don't reveal that gated content exists behind a name they can't otherwise get to). |

### `board/intro.py`

Where each board's welcome screen is saved.

| Name | What it does |
|---|---|
| `sig_intro_path(sig_id)` | On-disk path for SIG *sig_id*'s intro screen (shown once on entering the SIG, before any board within it is picked). |
| `board_intro_path(board_id)` | On-disk path for board *board_id*'s intro screen (shown once on entering that board, after any SIG-level intro screen). |

### `board/sigs.py`

The list of SIGs (special interest groups), which boards belong to.

| Name | What it does |
|---|---|
| `load_sigs(path=None)` | Return {'sigs': [...]}. {'sigs': []} if missing. |
| `save_sigs(sigs, path=None)` | Write everyone's signatures to disk. |
| `next_sig_id(sigs)` | Phase 2: the SIG/board editor (commands/board/edit.py) uses this to mint an id for a newly-created SIG -- same "max existing + 1" convention as threads.next_id()/meta.next_board_id(). |

### `board/migration.py`

Converts the old single board's files to the current ones, once.

| Name | What it does |
|---|---|
| `migrate_if_needed(legacy_board_path=None, legacy_config_path=None, sigs_path=None, meta_path=None, ...)` | Returns True if migration actually ran (and wrote the three new files), False if it was a no-op. |

### `helpstaff/duty.py`

Helpstaff membership vs. being on duty.

| Name | What it does |
|---|---|
| `is_member(player)` | Has the saved HELPSTAFF membership flag. |
| `is_admin_or_dm(player)` | Is this player an Admin or a Dungeon Master? The usual check for a staff command. |
| `can_go_on_duty(player)` | Members, Admins and Dungeon Masters. |
| `can_edit_faq(player)` | Helpstaff members and Dungeon Masters add and edit FAQ answers (Admins too, as they can do everything a DM can). |
| `on_duty(client)` | Is this connection on helpstaff duty? |
| `set_on_duty(client, value)` | Start or end duty. |
| `on_duty_clients(server)` | Connected clients currently on helpstaff duty. |
| `tagged_name(player, client)` | *player*'s name with a '[Helpstaff]' tag while their connection *client* is on duty, for what *other* players see of them: teleport.py's "X appears in a flash of light." lines (simple_server.py's "X is here" list applies HELPSTAFF_TAG itself). |
| `sender_name(player)` | Mail sender for a helpstaff answer: '\<name>, Helpstaff member'. |

### `helpstaff/faq.py`

Pre-written answers to frequently asked questions.

| Name | What it does |
|---|---|
| `faq_path()` | Where the answers are saved. |
| `load()` | Every answer, from disk. |
| `save(entries)` | Write the answers to disk. |
| `get(number)` | 1-based lookup. |
| `add(title, body)` | Append an answer; returns its 1-based number. |
| `update(number, *, title=None, body=None)` | Change an answer. `False` if there's none with that number. |
| `delete(number)` | Remove an answer and return it, or `None`. |

### `helpstaff/queue.py`

Questions asked while nobody was on duty.

| Name | What it does |
|---|---|
| `queue_path()` | Where the questions are saved. |
| `load()` | Every waiting question, from disk. |
| `save(entries)` | Write the questions to disk. |
| `find(name)` | This player's waiting question, or `None`. |
| `add(name, question, location='')` | Queue *name*'s question, replacing any earlier one of theirs. |
| `remove(name)` | Drop *name*'s queued question. False if they had none. |
| `count()` | How many questions are waiting. |

### `helpstaff/review.py`

Answering queued questions by mail.

| Name | What it does |
|---|---|
| `faq_title_lines()` | The titles of the answers, numbered. |
| `await mail_answer(ctx, entry, answer_lines)` | Mail *answer_lines* to the player who asked *entry*, remove it from the queue, and tell the player now if they're online. |
| `await review_queue(ctx)` | Walk the queue; returns how many questions were answered or closed. |

## Editors for staff

### `monster_editor.py`

The `editmonsters` command: finding and changing monsters from menus.

| Name | What it does |
|---|---|
| `load_weapons(path)` | Read `weapons.json`. |
| `load_monster_locations(level_files)` | Which rooms each monster lives in. |
| `active_flags(monster)` | The flags that are on for this monster. |
| `format_monster(m, quotes, weapons, locations)` | Return a list of lines describing a monster (no I/O). |
| `await show_monster(ctx, m, quotes, weapons, locations)` | Show everything about one monster. |
| `build_quote_menu(m, quotes, on_select)` | Build a submenu listing all quotes. on_select(ctx, qnum) called on pick. |
| `build_flags_menu(m, dirty_ref)` | Build a flags toggle menu. dirty_ref is a one-element list so the action closure can signal that a change was made. |
| `build_edit_menu(m, quotes, weapons, dirty_ref, monsters)` | Build the per-field edit menu for a monster. Each item shows the current value via dot_leader_handler and prompts for a new value when selected. |
| `build_monster_list_menu(monsters, quotes, weapons, locations, dirty_ref)` | Build the monster list menu, each item going straight to the edit menu. |
| `build_monster_menu(mon, quotes, weapons, locations, dirty_ref)` | The menu for one monster. |
| `await search_by_name(ctx, monsters, quotes, weapons, locations, dirty_ref)` | Find monsters by part of the name. |
| `await search_by_flag(ctx, monsters)` | Find monsters with a flag. |
| `await show_special_weapons(ctx, monsters, weapons)` | List every monster that requires a specific weapon to be harmed. |
| `await search_by_attribute(ctx, monsters, weapons)` | Find monsters by something else about them, such as strength. |
| `await main(ctx=None)` | The `editmonsters` command. |

### `data_editing.py`

Shared parts of the in-game editors for JSON files.

| Name | What it does |
|---|---|
| `plain_json(data)` | *data* as the JSON text that gets saved. |
| `class Draft` | One JSON file, and the changes made to it so far. |
| `Draft.changed` | Is there anything to save? |
| `Draft.changed_by_others` | True if somebody else wrote the file since we read it. |
| `Draft.save()` | Write a new file and swap it in, so a crash can't leave half a file. |
| `await save_drafts(ctx, drafts)` | Save every draft that has changes. Returns True if all were saved. |
| `literal(text)` | *text* as it is in the file. ctx.send() would turn %n into a name. |
| `short(ctx, text, leave=24)` | *text*, cut to fit on a menu line that needs *leave* columns for other things. |
| `await menu_loop(ctx, build, *, top=False)` | Show build()'s menu until the player presses Enter on an empty line. |
| `guide_item(lines, text, help_text)` | The '?' line at the end of a menu, which shows *lines*. Typing 'h' on its own opens it too (see get_user_choice()). {key} is the Enter key. |
| `await pick(ctx, title, choices)` | Let the player choose one of (label, value). Returns the value, or None if they pressed Enter. |
| `await edit_text(ctx, label, now='', *, can_clear=True)` | Ask for new text and return it, or *now* if nothing was changed. |
| `await leave_editor(ctx, drafts, save)` | Call when a player quits an editor. Offers to *save* any changes, and returns False if they should go back to the editor instead. |

### `dialogue_editor.py`

Change what people in the game say, from menus.

| Name | What it does |
|---|---|
| `class Speaker` | Fields: `name`, `draft`, `lines`, `when`. |
| `open_drafts()` | The dialogue files, opened for editing. |
| `speakers(drafts)` | Everybody whose lines can be edited. |
| `await main(ctx)` | The `editdialogue` command. |

### `scenery/editor.py`

Change scenery from menus, without touching the JSON.

| Name | What it does |
|---|---|
| `class SceneryEdit` | The copies of the scenery files, and changes that touch several places in them at once. |
| `SceneryEdit.room(level, room_no)` | The room on the map. |
| `SceneryEdit.objects(level, room_no)` | The objects in a room. |
| `SceneryEdit.add_object(level, room_no, obj)` | Put an object in a room. |
| `SceneryEdit.remove_object(level, room_no, obj)` | Take an object out of a room. |
| `SceneryEdit.everywhere(level)` | Every (room number, object) on a level. |
| `SceneryEdit.owner(level, obj)` | The object whose states *obj* follows: itself, unless it has a "same_as". |
| `SceneryEdit.rename_object(level, room_no, obj, name)` | Rename it, and everything that mentions it. |
| `SceneryEdit.rename_state(level, obj, old, new)` | Rename one of its states, in every room the object is seen from. |
| `SceneryEdit.problems(level)` | What the server would complain about if it loaded this level. |
| `SceneryEdit.description(level, room_no)` | The room as players would see it, with every object in the state it's in right now. |
| `await main(ctx)` | The `editscenery` command. |

### `scenery/file_text.py`

Writes scenery back to its file in the same layout as it was written by hand.

| Name | What it does |
|---|---|
| `file_text(rooms)` | The text of a level_\<N>.json file holding *rooms*. |

## Programs and leftovers

These aren't part of the running server, so they have no table of their own.

### Programs you can run

| File | What it does |
|---|---|
| `simple_server.py` | Starts the server, with the settings from `config`. |
| `run_server.py` | Starts the server. `start_server_screen.sh` uses this to run it in the background. |
| `tada_client.py` | The client players use ([`BUILD-CLIENT.md`](BUILD-CLIENT.md)). |
| `simple_client.py` | A plain client for quick checks. |
| `bot_client.py` | Logs in, types a few commands and logs what came back. |
| `setup/server_setup.py` | Changes the server's settings while it isn't running. |
| `diagnose_server.py` | Checks that the server can start. |
| `tools/` | Scripted players, nightly jobs and other scripts ([`tools/BOT_README.md`](tools/BOT_README.md)). |

### Data converters

These made the `.json` files from the original game's text files. Don't run
them on the real files: they have been corrected by hand since, and the
corrections would be lost.

| File | What it does |
|---|---|
| `convert_item_data.py` | Items. It replaced `convert_object_data.py`. |
| `convert_object_data.py` | Items, the older version. |
| `convert_map_data.py` | Rooms. |
| `convert_monster_data_fixed.py` | Monsters. It replaced `convert_monster_data.py`. |
| `convert_monster_data.py` | Monsters, the older version. |
| `convert_ration_data.py` | Food and drink. |
| `convert_weapon_data_new.py` | Weapons. It replaced `convert_weapon_data.py`. |
| `convert_weapon_data.py` | Weapons, the older version. |
| `gbbs_io.py` | Reads the Apple II's files. The converters use it. |
| `ammo_cross_reference.py` | Checks which ammunition goes with which weapon. |
| `analyse-binary-level-data.py` | Examines the original level 1 file. |

### Leftovers

Nothing in the running game uses these. Don't copy from them, and don't add to
them.

| File | What it was |
|---|---|
| `commands/admin.py` | Restart, shutdown, boot and unban commands that never load. The working ones are `commands/ban.py` and `commands/shutdown.py`. |
| `commands/guest.py` | A guest command that never loads. `connect guest` does it now. |
| `commands/test_server.py` | An old experiment. |
| `net_server.py` | An earlier server. `player.py` would only use it if `simple_server.py` couldn't be imported. |
| `terminal_context.py` | An older copy of `network_context.py`. A few modules still import it, but only for type hints and `run_local()`, which runs an editor outside the game. |
| `client.py` | An old client. It needs modules that no longer exist. |
| `annex/main.py` | The Merchant's Annex. Only its tests use it. |
| `group_management.py` | Named groups of players. Only its tests use it. The `groups` command doesn't need it. |
| `message_handlers.py` | An idea for handling messages. Only its tests use it. |
| `map_file.py` | An earlier map reader. The server uses `Map` in `base_classes.py`. |
| `map_file_2.py` | Another one. |
| `test_menus.py` | The experiment that `menu_system.py` grew from. It isn't a test. |
| `threaded_messages.py` | The experiment that the board grew from. |
| `common.py` | Connection settings for an older design. |
| `globals.py` | The same kind of thing. |
| `player_flag.py` | An early version of `flags.py`. |
| `weapons.py` | A few notes and no code. |
| `future/`, `experiments/` | Ideas and practice files. |

### Removed

You may see these names in old notes.

| File | What replaced it |
|---|---|
| `players.py` | `player.py`, `flags.py` and `bar/ally_data.py` |
| `create_character.py`, `new_player_2.py` | `commands/new_player.py` |
| `user_settings.py` | `commands/prefs.py` |
| `new_server.py` | `simple_server.py` |
| `character_editor.py` | `commands/editplayer.py` |
| `convert_quotes.py`, `show_sfx.py` | They moved to `tools/`. |

## New modules

### `scenery/editor_help.py`

Everything the scenery editor says to explain itself: a guide for each menu ('?' or 'h'), a line about each menu choice ('h' and its number), and names to pick from for a new state.

| Name | What it does |
|---|---|
| `state_names(taken)` | The names nobody has used yet: as lines to show, and as a list that the numbers in those lines count through. |

## Older history

Changes from 2026-08-12 to 2026-09-03, kept for reference. For anything
newer, see `git log`.


Running changelog of structural/API changes across ≈195 commits (2026-08-12
→ 2026-09-03). Grouped by area. Commit hashes given where a single commit
is the anchor. The sections above describe the code as it is now, and
win where this list says something else.

#### New modules / packages
| Path                                   | What it is                                                                                          |
|----------------------------------------|----------------------------------------------------------------------------------------------------|
| `visited_rooms.py`                     | Per-player visited-room bitmap tracking. `grid_capacity(level)`, `mark_visited(player, level, room)`, `is_visited(...)`, `visited_room_numbers(player, level)` + private `_bit_position`. Backs `map #visited` / `map #overview` (`fd71a74`, `8801cec`). |
| `ally_events/horse_bolt.py`            | Extracted mount-bolt mechanic (`56a2e4c`). `maybe_bolt_mount(ctx, *, chance_denominator=10)`, `bolt_thrown_mount(ctx, mount, *, chance_denominator=2)`, `try_catch_bolted_mount(ctx)`, `has_bolted_mount(player)` + private `_walk_random_rooms`/`_bolt_mount_now`/`_bolt_denominator`. |
| `shoppe/school.py`                     | Formal Shield Training purchase at the Merchant Shoppe (`ecb95f1`). `main(ctx)`, `_training_cost(char_class, char_race)`. |
| `logon_events/news.py`                 | `news_lines(ctx, player)` — login-time news digest. |
| `logon_events/unconscious_wake.py`     | `wake_lines(player)` — login message when the player was left unconscious (`e22dda9` unconscious mechanic). |
| `commands/c64_display.py`              | Helper module (no `Command` class — called from `commands/prefs.py`): `pick_c64_display(ctx)` + `encode_apply(...)`, `encode_apply_for_player(player)`, `_encode_trigger(...)` — native C64 Video Settings popup wire bytes (`3eae240`, `847641e`). |
| `spells/` package                      | `spells/charm.py` — CHARM spell / spontaneous-charm: `try_charm_potion(ctx)`, `charm_greeting_line(player, room_no, level)`, `try_charm_join_offer(ctx, *, level, room_no)` + private `_current_room`. Pluralized for `multiple_monsters` (`005b432`, `9a1ec25`); logs race/honor state on each "aghast" trigger (`eedb368`). Not previously in this doc. |
| `combat/rewards.py`                    | Already documented above; note the split changed — monster **silver** is now divided evenly across all attackers (`6497102`, silver standard). Function is still named `gold_from_monster`. |
| `tools/`                               | New bot/util scripts: `bot_quiver_check.py`, `bot_horse_bolt_demo.py`, `bot_mount_redirect_death_demo.py`, `prompt_preamble_demo.py`, `build_level_correct.py`, `nightly_recruit_digest.py` (recruit-digest cron). |

#### commands/ (see also the count fix in that section)
- ~20 new `Command` subclasses since 8/11 (list in the `commands/` section above). Notably: `MapCommand` (`map #overview [<level>]` Debug-Mode birds-eye grid; `map #visited`), `LootCommand` (loot bodies; can mail an unconscious victim — `9d03503`), `ExamineCommand` (split out; no-target form lists room-mates' conscious/unconscious status — `4927c58`), `ListLocationsCommand` (`list`/`find`, `find` alias + name-substring filter — `2a4f40b`), `LogsCommand`, `MailCommand`, `PlayCommand` (SID tune playback), `CastCommand`, `PrayCommand`, `FollowCommand`, `OrderCommand`, `LurkCommand`, `HistoryCommand`, `TipsCommand`, `WearCommand`/`UnwearCommand`, `ConfigCommand`, `PromptModeCommand`, `BannerEditCommand`, `AskCommand`.
- `TestCommand`: `colors` sub-behavior moved to `test #colors`, freeing the bare `colors` name for the `help colors` topic (already noted above).
- `GetCommand`/`InvCommand`: guest fixes — guests were silently failing `inv`/`get`; item pickup now properly blocked/allowed per the `GuestPlayer(Player)` change (`cb51ac4`, `c54f5c8`).

#### Player / player-data
- `Player.adjust_honor(adjustment) -> tuple[int, str] | None` — **new** (`player.py:907`). All clamped Honor-adjustment sites migrated to it (`ba27074`, `95ae041`); fixes previously-inverted more/less-honorable messaging (`b8e31a2`); appends the signed delta to the honor-change message (`ba62737`). Tests: `tests/test_player_adjust_honor.py`.
- `Player.__init__` now **defers** random stat/silver/castle/id generation instead of doing it eagerly (`698c398`) — the `set_up_*` factory functions are called lazily.
- Ration price now survives save/load (`17ab74d`); rations stack with a previously-saved copy of the same item (`cbe5b5d`); EXAMINE no longer reports reloaded rations as the wrong item type (`0f212f4`).
- `fled_monsters` ("tracks") state added — wired into look / examine / get / re-encounter (`324b6ca`).
- Player-unconscious mechanic built (`e22dda9`, real SPUR mechanic never previously ported).

#### editplayer.py
- Statistics menu: added a Gender toggle (`8ac76ee`); Class shows via `class_display_name()` (`8491e85`).
- Fixed editplayer reverting an online player's live progress on save (`2532207`).
- Fixed editplayer clobbering the target's `client_settings` while borrowing the admin's for rendering (`30cb78f`).

#### Combat / duel
- **Shield mechanics overhaul:** monster-combat shield block reworked to match SPUR message #14 (`4245c25`, `e6ccef9`); SPUR shield-bash knockdown formula + defender-side mirror modifiers ported into duels (`190332f`, `ad05d74`).
- Mount / redirect combat: mount-redirect now deals real damage with a death message and takes the player out of the fight, not just off the horse (`b6149d6`, `19416d6`); lassoed mounts get seeded `hit_points` like purchased allies (`88cdf23`); Combat/Elite training lowers a mount's bolt chance (`9a90742`).
- Desert ambush mechanic now excludes mounts; added a horse-bolt fallback (`56a2e4c`).
- Loud-weapon scare check uses exact weapon numbers, not a sound heuristic (`64e2714`).
- Duel result mail now always notifies the loser (`2f55f49`).

#### Allies / party
- READY/UNREADY can now ready **and** unready an ally's weapon (`7121e39`).
- GIVE with no target offers a pick list of allies (`78d9ef3`).

#### LOOK / EXAMINE
- `LOOK <monster>` works outside combat and reports kill count; wired to in-combat monsters; SPUR's nostalgic-charm room line added (`9d75067`, `c3fec89`).
- `LOOK <player>` now mirrors EXAMINE; both report the player's gender (`91b9488`).
- Fixed duplicate item name in `look` output (`be02dbd`); added a missing article to the singular-monster room line (`1035779`).

#### PREFS / terminal / client
- New **"Commodore 64 (ASCII)"** client type; PETSCII option added for the Custom type (`847641e`, `3a986c0`). Real Commodore clients can switch to real ASCII translation (`291ee6b`).
- Line-ending choice (CR / LF / CRLF) wired through for PETSCII client output (`802afa4`); default is now CR, fixing real C64 clients receiving only LF (`601b7ca`).
- Handshake negotiates the real terminal width/height (`69f6633`); `tada_client.py` negotiates one column narrower than the real terminal (`6e59429`). Full terminal settings are carried through login and mentioned at the pre-login prompt (`6f7e0ec`).
- PREFS submenus use `ctx.player.return_key` instead of a hardcoded "Enter" (`4856d78`); Colors & Graphics submenu keys lowercased (`245ca26`); Tab Key demo expanded with a you-type/you-get token table, and simulated `|tab|` now advances to a real tab stop instead of a flat repeat (`67864a5`, `78b007e`).
- `formatting.py`: fixed `|reverse_on|` / `|reverse_off|` being aliased to bold (`8eb4010`); PETSCII underscore fix (Shift+Space `0xA0` in, byte `0xE4` out — `cd9109f`).
- Popup-window transparency + grey-out primitives added (`850b0b2`).

#### Help
- `Help()` auto-escaping of `[<level>]` → `[[<level>]]` extended to notes / admin_notes / both usage columns (`1d08399`); over-escaping of usage tuples/docstrings fixed (`b313600`).
- `help <spaced topic phrase>` (e.g. `help weapon affinity`) works (`e64f6a5`).
- Administrative help category hidden from non-admin players (`b1c9da4`).
- Remaining player-facing `.json` filenames moved into `admin_notes` (`a6c7ed0`, `11eed52`); general HELP listing notes that aliases appear in parentheses (`0b9fe16`).

#### menu_system.py
- Per-item `h<number>` help added and wired into the config editor (`bc63bda`).

#### Prompt-style normalization (PR #37, 2026-09-03)
- Long `ctx.prompt()` option text wraps into `preamble_lines` (`d82c181`).
- `ctx.player.return_key` replaces hardcoded "Enter" / "blank to cancel" across prompts (`fe77b69`, `87cbc86`).
- Action-key notation normalized to `[X]word` for bracket highlighting; `X`-for-random / mismatched-letter mnemonics consolidated to `[X] Word` (`b7cf022`, `325afac`).
- `PETSCIINetworkContext.prompt`: redundant post-Enter input echo disabled (`0e92daf`).

#### News / logon
- NEWS last-read cursor bug fixed at its root cause; nightly recruit-digest cron added (`tools/nightly_recruit_digest.py`).

#### survival.py
- Hunger/thirst redesigned to deplete on **move/attack**, not every command (`b921faa`).

#### Potions / items ported
- POTION OF SKILL (+4 to-hit until next READY) (`06aeae5`); Fountain of Youth, Galadriel's Vial, POOL OF WATER (`6ba7889`); Crystal Pendant now requires WEAR (not just carrying) to block turn-to-stone (`b9ff9cb`).

#### Monsters data
- Size fixes: PIXIE huge→small (`db0bbef`), LITTLE DOG / MUNCHKINS size flags (`39418c8`).
- `no_article` flag on proper names: MEDUSA (`6eb67c2`), C-3-P-0 (`d3daa98`).
- GUARDIAN shapeshift-mirror flavor line (`df4e12d`).

#### Server / infra
- Server bind host default is `0.0.0.0` (`0a39434`); fixed the host setting being ignored on startup (`9d3835b`).
- `wa` / `WhereatCommand` includes Guests; stuck pre-login connections now time out (`46d4214`).
- Admins can reset another account's password without the old one (`dad6ecd`); password input rejects characters a real C64 keyboard can't send identically (`ca989e2`).
- Room renumbering fix — `level_2.json`..`level_7.json` now use real SPUR room numbers (`03ee8e4`), plus a large sweep of room-description typo/grammar fixes.
- `tada_client.py` packaged as a standalone PyInstaller onedir bundle (`25038d9`); default host baked to `tada.servegame.com` (`9ee54e7`); added `--log` timestamped logging and `^N`/`^^` history recall (`4ff94d3`).

#### sid_engine / tune library
- `sid_engine/frames.py`: a tune is split into multiple sub-16-bit chunks past the 16-bit cap (`7ca0493`, `8252389`).
- FRAME_END misdetection and stale STREAM_CONFIRM bytes fixed (`53b18fb`, `7363d75`).
- Many tunes added to the library (Atlantis, Chordian, Apshai, Batman, Enterprise, Hollywood, Legacy, Ultima IV, …).

#### New docs (not code, for orientation)
- `LEVEL_AUDIT.md` (room-keyed gameplay-mechanic catalog), `ALPHA_TESTERS.md`, `PULL_REQUESTS.md` (running PR/branch catalog), an alpha-tester bug log.
