"""commands/connect.py

The 'connect' command — handles login and guest access.

Available only in LOGIN mode (you can't connect again once you're already
in-game).  Auto-discovered by CommandProcessor.discover().
"""

from __future__ import annotations

import datetime
import json
import logging

from base_classes import Guild, PlayerRace
from flags import PlayerFlags
from net_common import user_dir, verify_password
from messages import send_message
from network_context import GameContext
from screen_size import ask_screen_size
from starting_equipment import outfit_guest
from commands.base_command import Command, CommandResult, Mode
from commands.help import Help, HelpCategory

log = logging.getLogger(__name__)

_GUEST_FIRST_STEPS = [
    "",
    "|yellow|You are a Human Fighter, with a sword in your hand, a shield and armor.|reset|",
    "",
    # Each line fits a Commodore 64's 40 columns.
    "Your first steps:",
    "  |command|LOOK|reset|     see where you are",
    "  |command|N S E W|reset|  walk that way",
    "  |command|U|reset| or |command|D|reset|   go up or down",
    "  |command|GET GUIDE|reset|, then |command|READ GUIDE|reset|",
    "  |command|READY|reset|    hold another weapon",
    "  |command|ATTACK|reset|   fight the monster here",
    "  |command|FLEE|reset|     run away! It's no shame",
    "  |command|HELP|reset|     list every command",
    "",
    "There's a monster just south of where you start. Have a look around first.",
    "",
]

# Path pattern for per-user credential files.
# Expected layout: <run_server_dir>/net/login-<username>.json
# Each file must contain at least {"password": "<bcrypt hash>"} -- see
# net_common.hash_password()/verify_password(). Older accounts created
# before hashing was added store plaintext there; verify_password()
# handles both and signals an upgrade hash on a successful legacy match.

# Carrying capacity by race, matching original SPUR values.
# TODO: enforce this cap in inventory add/pickup logic.
# Stored as tuples because PlayerRace (StrEnum) is not hashable.
_CARRY_CAPACITY = [
    (PlayerRace.ELF,    9),
    (PlayerRace.DWARF,  9),
    (PlayerRace.ORC,    9),
    (PlayerRace.HOBBIT, 8),
    (PlayerRace.GNOME,  8),
    (PlayerRace.PIXIE,  7),
]
_DEFAULT_CARRY_CAPACITY = 10

def _carry_capacity(race) -> int:
    for key, cap in _CARRY_CAPACITY:
        if race == key:
            return cap
    return _DEFAULT_CARRY_CAPACITY

# Guild welcome messages matching original SPUR symbols. Stored as a
# (lead-in, sign-off) pair since SPUR itself prints them as two `print`
# statements, but they're one continuous sentence -- see guild_welcome_line().
_GUILD_WELCOME = {
    Guild.CLAW:  ("The Guild of the Claw bids",   r"you, 'Welcome!' \|/"),
    Guild.SWORD: ("The Guild of the Sword bids",   "you, 'Welcome!' -}----"),
    Guild.FIST:  ("The Guild of the Iron Fist bids", "you, 'Welcome!' ==[]"),
}


def guild_welcome_line(guild) -> str | None:
    """Return the one-line SPUR guild welcome message for *guild*, or None
    if *guild* has no welcome message (Civilian, Outlaw).

    The two halves must render as a single sentence on one line -- sending
    them as two separate ctx.send() lines breaks it mid-sentence.
    """
    parts = _GUILD_WELCOME.get(guild)
    return f"{parts[0]} {parts[1]}" if parts else None


def _login_mail_lines(player) -> list[str]:
    """Build the login-time "you have N unread message(s)" notice for
    *player* -- see mail.py for storage/schema and commands/mail.py for
    the standalone `mail` command that reads them. Doesn't mark anything
    read (unlike news's 'once' items) -- mail stays unread until the
    player actually opens it with `mail <n>`."""
    import mail as mail_store

    count = mail_store.unread_count(player.name)
    if not count:
        return []
    plural = 's' if count != 1 else ''
    return ['', f"|yellow|You have {count} unread mail message{plural}.|reset| "
                "(type |command|mail|reset| to read)"]


def _login_recovery_lines(player) -> list[str]:
    """Build the login-time "you were doing X -- resume?" notice for a
    recovery file left behind by Server.graceful_shutdown() catching
    *player* mid-edit (see text_editor.save_recovery_file()). Just a
    heads-up here, not an interactive prompt -- 'edit' (commands/edit.py)
    is what actually offers to resume it."""
    from text_editor import find_recovery_file, load_recovery_file

    path = find_recovery_file(player.name)
    if path is None:
        return []
    label = load_recovery_file(path).get('activity_label') or 'writing something'
    return ['', f"|yellow|Before the server disconnected, you were {label}.|reset| "
                "(type |command|edit|reset| to resume)"]


def _item_name(ctx, item_id) -> str | None:
    """Look up an objects.json item name by number, e.g. for
    player.active_shield_id/active_armor_id -- same collection
    commands/get.py resolves room items from."""
    for raw in getattr(ctx.server, 'items', None) or []:
        number = raw.get('number') if isinstance(raw, dict) else getattr(raw, 'number', None)
        if number != item_id:
            continue
        return raw.get('name') if isinstance(raw, dict) else getattr(raw, 'name', None)
    return None


def _login_equipment_lines(ctx, player) -> list[str]:
    """Build the login-time "<name> is readied" notice for currently-
    equipped shield/armor (SPUR.LOGON.S's misc.data armor/shield reload
    loop -- present in origin/skip's fuller LOGON.S revision, absent from
    this repo's own SPUR-code copy). Looked up by player.active_shield_id/
    active_armor_id against ctx.server.items (objects.json). Armor half
    added 2026-08-08 once commands/wear.py started setting active_armor_id."""
    lines = []
    for item_id in (getattr(player, 'active_shield_id', None), getattr(player, 'active_armor_id', None)):
        if not item_id:
            continue
        name = _item_name(ctx, item_id)
        if name:
            # objects.json names are lowercase ("small shield") -- capitalize
            # just the leading letter so the sentence reads properly without
            # title-casing the rest of a multi-word name.
            lines.append(f"{name[0].upper()}{name[1:]} is readied.")
    return lines


def _login_tip_lines(ctx) -> list[str]:
    """Build the login-time tip display, honoring the player's
    command_settings.tips.enabled preference ('tips #on'/'tips #off').

    Reuses tips.py's next_tip()/format_tip_box() directly (same
    convention as logon_events/news.py's news_lines() -- this advances the same
    command_settings.tips.tip_number cursor commands/tips.py's bare
    'tips' command does, so the login tip and a manually-typed 'tips'
    right after don't repeat. Takes ctx (not just player) since the box
    border style/codec are terminal-aware (client_settings).
    """
    import tips as tips_store

    player = ctx.player
    if not getattr(player.command_settings, 'tips', None) or not player.command_settings.tips.enabled:
        return []

    all_tips = tips_store.load_tips()
    tip = tips_store.next_tip(player)
    if tip is None:
        return []
    box = tips_store.format_tip_box(ctx, tip, player.command_settings.tips.tip_number, len(all_tips))
    # No leading blank here -- the caller (commands/connect.py's
    # _authenticate()) already supplies exactly one separator blank line
    # before the tip box, whether that's the "You last connected..." blank
    # or (when news is shown) news's own trailing blank line.
    return box


def _maybe_reset_once_per_day(player) -> None:
    """Clear player.once_per_day if the calendar date has rolled over
    since their last connection (TODO.md's "7/15/26" plan). Compares
    calendar dates only, not a full 24h elapsed check -- matches
    player.last_connection's own comment ("we just care about the day
    rolling over, not that 24 hours have passed").

    Must run before player.last_connection gets overwritten with this
    login's own timestamp, or the comparison is always against "now".

    SPUR's ys$ flags this port's once_per_day models are actually
    session-scoped in the original (reset every BBS-door-program launch,
    not calendar-day) -- see TODO.md's caveat on this. This port's
    always-on multiplayer design persists across reconnects and resets
    on date rollover instead, a deliberate adaptation, not a literal
    port of ys$'s reset timing.
    """
    last = getattr(player, 'last_connection', None)
    if last is None:
        return
    if datetime.datetime.now().date() > last.date():
        if player.once_per_day:
            logging.info("%s: once_per_day reset on date rollover (was %r)",
                         player.name, player.once_per_day)
            player.once_per_day = []
            player.unsaved_changes = True


def _load_credentials(username: str) -> dict | None:
    """Return the credential dict for *username*, or None if not found."""
    path = user_dir() / f"login-{username}.json"
    if not path.exists():
        return None
    try:
        with path.open() as f:
            return json.load(f)
    except Exception:
        log.exception("Failed to read credential file for %r", username)
        return None


class ConnectCommand(Command):
    """Authenticate a player and transition them into the game world.

    Handles three cases:
      connect guest               — anonymous guest session
      connect <user> <password>   — full login
      connect <user>              — prompts for password interactively
    """

    name    = "connect"
    aliases = ["con", "login"]
    modes   = {Mode.LOGIN}

    help = Help(
        summary     = "Connect to the server and log in.",
        description = (
            "Authenticates you and drops you into the game world.  "
            "Guest sessions are temporary and do not persist between connections.  "
            "The guest name increments automatically ('Guest 1', 'Guest 2', …) "
            "based on how many guests are already online.  "
            "Guests play a Human Fighter, with a sword, a shield and armor."
        ),
        category = HelpCategory.AUTHENTICATION,
        usage    = [
            ("connect <username> <password>", "Log in with your credentials."),
            ("connect <username>",            "Log in — you will be prompted for your password."),
            ("connect guest",                 "Enter as a temporary guest."),
        ],
        examples = [
            ("connect alexa s3cr3t",  "Log in as 'alexa'."),
            ("connect guest",         "If two guests are online you become 'Guest 3'."),
        ],
        notes = [
            "Passwords are not case-sensitive.",
            "Type |command|new|reset| to create a new account.",
        ],
    )

    async def execute(self, ctx: GameContext, *args) -> CommandResult:
        positional, _ = self.parse_args(*args)

        if not positional:
            await ctx.send(
                "Usage:  connect <username> [[<password>]]",
                "        connect guest",
                "Type |command|new|reset| to create a new character.",
            )
            return CommandResult.fail(
                "Please supply a username and password.",
                error="missing_args",
            )

        username = positional[0].lower()
        password = positional[1] if len(positional) > 1 else None

        if username == "guest":
            return await self._handle_guest(ctx)

        if password is None:
            password = await ctx.prompt("Password")
            if not password:
                return CommandResult.fail(
                    "Password is required.",
                    error="missing_password",
                )

        return await self._authenticate(ctx, username, password)

    async def _handle_guest(self, ctx: GameContext) -> CommandResult:
        """Set up a guest session."""
        # Count guests already online to pick the next available number.
        # ctx.server.clients is a dict of addr -> Client.
        guest_count = 0
        try:
            for client in ctx.server.clients.values():
                name = getattr(client, "username", "") or ""
                if name.lower().startswith("guest"):
                    guest_count += 1
        except AttributeError:
            pass  # server or clients not available (e.g. in tests)

        # Always numbered, including the first ("Guest 1", not bare
        # "Guest") -- Ryan's call, so every guest's name is consistently
        # sequential rather than the first one being a special case.
        guest_name = f"Guest {guest_count + 1}"

        ctx.client.username = guest_name
        ctx.player.name = guest_name

        # A guest skips character creation, so without this they'd arrive
        # with no class, no gear and random (often hopeless) stats.
        outfit_guest(ctx.player, getattr(ctx, "server", None))

        # Switch the shared processor to GAME mode — no new processor needed.
        processor = getattr(ctx.client, "command_processor", None)
        if processor:
            processor.current_mode = Mode.GAME
            processor.context.update({"username": guest_name, "is_authenticated": False})

        await ctx.send(
            f"Welcome, {guest_name}!",
            "You are connected as a guest.  Your session will not be saved.",
        )
        # Before anything long is shown, so it's laid out to fit.
        if not getattr(ctx.client, "screen_size_known", True):
            await ask_screen_size(ctx)
        # SPUR's own introduction, the same one a new character gets
        # (commands/new_player.py's _prologue()), then what to do about it.
        # First steps go last, so they're still on screen when play starts.
        await send_message(ctx, 9)
        await ctx.send(*_GUEST_FIRST_STEPS)
        log.info("Guest connected as %r from %s", guest_name,
                 getattr(ctx.client, "addr", "unknown"))
        return CommandResult(
            success=True,
            message=f"Connected as {guest_name}.",
            data={"authenticated": True, "username": guest_name},
        )

    async def _authenticate(self, ctx: GameContext,
                            username: str, password: str) -> CommandResult:
        """Verify credentials, load player state, and transition to GAME mode."""
        creds = _load_credentials(username)

        if creds is None:
            await ctx.send("Invalid username or password.")
            log.warning("Login attempt for unknown user %r", username)
            return CommandResult.fail(
                "Invalid username or password.",
                error="authentication_failed",
            )

        matched, rehashed = verify_password(password, creds.get("password", ""))
        if not matched:
            await ctx.send("Invalid username or password.")
            log.warning("Bad password for user %r", username)
            return CommandResult.fail(
                "Invalid username or password.",
                error="authentication_failed",
            )

        # Transparently upgrade a legacy plaintext account to a bcrypt hash
        # now that we know the password is correct.
        if rehashed:
            try:
                creds["password"] = rehashed
                (user_dir() / f"login-{username}.json").write_text(
                    json.dumps(creds, indent=2)
                )
                log.info("Upgraded legacy plaintext password to bcrypt for %r", username)
            except Exception:
                log.exception("Failed to upgrade password hash for %r", username)

        # Ban check — after password so we don't reveal which accounts exist,
        # but before loading player data.
        from commands.ban import is_banned
        banned, ban_msg = is_banned(username)
        if banned:
            await ctx.send(ban_msg)
            log.warning("Blocked banned user %r from logging in", username)
            return CommandResult.fail("Account suspended.", error="banned")

        # Flavor text while loading — original SPUR displayed this while
        # reading the player record from disk. Leading blank line separates
        # it from the "connect <name> <password>" the player just typed.
        await ctx.send(
            "",
            "There is a large... well... illusion here, obviously from the great SPUR "
            "himself.  Somehow you are told to wait until your... death (?!) papers are "
            "completely in order.  A tingling runs up your spine as you wonder if your "
            "spine will be there, in one piece tomorrow."
        )

        # --- success ---
        # Replace the GuestPlayer stub with a real Player, preserving the
        # terminal settings that were negotiated before login.
        from player import Player
        char_name = creds.get('char_name') or username
        player = Player(name=char_name, id=username,  # __init__ calls _load() internally
                        weapons_data=getattr(ctx.server, 'weapons', None))

        # Carry over terminal settings negotiated before login. Everything
        # PREFS can set pre-login (Terminal Settings and its sub-menus) is
        # session/hardware-specific, not account-specific, so it should win
        # over whatever the returning player's saved client_settings has --
        # a player connecting from a different terminal this session
        # shouldn't have their live picks silently discarded in favor of
        # last session's saved values.
        guest_cs = getattr(ctx.player, 'client_settings', None)
        if guest_cs is not None:
            cs = player.client_settings
            for attr in (
                'screen_columns', 'screen_rows', 'translation',
                'border_style', 'return_key', 'colors', 'has_color',
                'tab_settings', 'has_tab', 'tab_char', 'line_ending',
                'menu_colors', 'table_colors', 'cursor_blink_speed',
            ):
                if hasattr(guest_cs, attr):
                    setattr(cs, attr, getattr(guest_cs, attr))
        ctx.player = player
        ctx.client.username = username

        # Resumable character creation: a paused, unfinished character
        # (commands/new_player.py's main_flow()'s _handle_abandon_or_pause())
        # has creation_done=False and a saved creation_step. Route back into
        # main_flow() at that step instead of the normal game loop -- still
        # Mode.LOGIN at this point, so the processor mode switch and normal
        # welcome text below never run for these players.
        if getattr(player, 'creation_done', True) is False:
            from commands.new_player import main_flow
            return await main_flow(
                ctx, player=player,
                resume_step=getattr(player, 'creation_step', 0) or 0,
            )

        # Set carrying capacity by race.
        # TODO: enforce cap in inventory add/pickup; currently just stored on player.
        race = getattr(player, 'race', None)
        player.max_inventory_size = _carry_capacity(race)

        # Switch the shared processor to GAME mode — no new processor needed.
        processor = getattr(ctx.client, "command_processor", None)
        if processor:
            processor.current_mode = Mode.GAME
            processor.context.update({"username": username, "is_authenticated": True})

        # Real Commodore connections only: silently apply this player's
        # saved border/background color and cursor blink speed (raw bytes,
        # ahead of any of the ordinary login text below) -- see
        # commands/c64_display.py's encode_apply_for_player(). Without
        # this, a returning player's Video Settings choices only ever
        # took effect while the popup itself was open/being saved.
        from network_context import PETSCIINetworkContext
        if isinstance(ctx, PETSCIINetworkContext):
            from commands.c64_display import encode_apply_for_player
            await ctx.send_raw(encode_apply_for_player(player))

        # --- Aggregate all login text into one send so the C64 terminal
        #     doesn't scroll past the welcome block before the player can read it.
        login_lines: list[str] = []

        # Welcome message.
        # TODO: append ", Wraith Master of Spur!" if player has WRAITH_MASTER flag.
        wraith = player.query_flag(PlayerFlags.WRAITH_MASTER)
        title  = ", Wraith Master of Spur!" if wraith else "!"
        login_lines.append(f"Welcome, {player.name}{title}")
        login_lines.append("")

        # TODO: track and display "The last Adventurer was {name}" (requires a
        #  global last-player record written on quit, e.g. run/server/last_player.txt).

        # Guild welcome.
        guild = getattr(player, 'guild', Guild.CIVILIAN)
        welcome = guild_welcome_line(guild)
        if welcome:
            login_lines.append(welcome)

        # New in TADA: was the raw str(datetime) repr ("2026-07-11
        # 14:32:01.123456"); now uses the player's own PREFS timezone/
        # date-format choice (commands/prefs.py 'Z'/'D'), defaulting to
        # the server's own local time and '%A, %B %d, %Y' -- matches this
        # codebase's other player-facing date formatting (editplayer.py
        # birthday, ban.py suspension date) until those get the same
        # per-player treatment (see TODO.md).
        from formatting import format_player_datetime
        login_lines.append(f"You last connected on {format_player_datetime(player.last_connection, player)}.")
        login_lines.append("")

        # Must run before player.last_connection is overwritten below.
        _maybe_reset_once_per_day(player)

        # News since last login -- see news.py for storage/visibility rules,
        # logon_events/news.py for this login-time display, and
        # commands/news.py for the standalone 'news' command that reuses
        # the same news.py helpers.
        from logon_events.news import news_lines as _news_lines
        news_lines = _news_lines(ctx, player)
        if news_lines:
            login_lines += news_lines

        # Unread mail -- see mail.py and commands/mail.py.
        mail_lines = _login_mail_lines(player)
        if mail_lines:
            login_lines += mail_lines

        # Birthday greeting -- see logon_events/birthday.py, TODO.md's
        # "Modular logon event" entry's first concrete module. Sysop-
        # gated (config.birthday_greeting_enabled, CONFIG command) rather
        # than always-on.
        from config import config as server_config
        if server_config.birthday_greeting_enabled:
            # Vinny's cameo (see that module) broadcasts to the room via
            # ctx.send_room(), which reads ctx.client.room -- normally not
            # set until simple_server.py's _game_loop() runs, well after
            # this point, so set it early (same one-liner _game_loop()
            # itself uses; harmless/idempotent since it checks first).
            if not getattr(ctx.client, 'room', None):
                ctx.client.room = int(getattr(player, 'map_room', 1) or 1)
            from logon_events.birthday import main as birthday_check
            birthday_lines = await birthday_check(ctx, player)
            if birthday_lines:
                login_lines += birthday_lines

        # Waking from a duel-loss Unconscious state -- see
        # logon_events/unconscious_wake.py and combat/duel.py's
        # DuelSession._end().
        from logon_events.unconscious_wake import wake_lines
        unconscious_lines = wake_lines(player)
        if unconscious_lines:
            login_lines += unconscious_lines
            login_lines.append("")

        # Recovered editor session (SHUTDOWN caught them mid-edit last
        # time) -- see text_editor.save_recovery_file()/commands/edit.py.
        recovery_lines = _login_recovery_lines(player)
        if recovery_lines:
            login_lines += recovery_lines

        # Tip of the day -- see commands/tips.py and tips.py.
        tip_lines = _login_tip_lines(ctx)
        if tip_lines:
            login_lines += tip_lines
            login_lines.append("")

        player.last_connection = datetime.datetime.now()
        player.unsaved_changes = True

        # Currently-equipped shield/armor -- see _login_equipment_lines() docstring.
        equipment_lines = _login_equipment_lines(ctx, player)
        if equipment_lines:
            login_lines += equipment_lines

        # --- Status summary ---
        login_lines += ["Current status:", ""]

        room_desc = player.query_flag(PlayerFlags.ROOM_DESCRIPTIONS)
        login_lines.append(f"Room descriptions: {'On' if room_desc else 'Off'}")

        poisoned = player.query_flag(PlayerFlags.POISON)
        login_lines.append(f"You {'ARE' if poisoned else 'are NOT'} poisoned.")

        diseased = player.query_flag(PlayerFlags.DISEASE)
        login_lines.append(f"You {'ARE' if diseased else 'are NOT'} diseased.")

        autoduel = player.query_flag(PlayerFlags.GUILD_AUTODUEL)
        login_lines.append(f"Auto duel: {'ON' if autoduel else 'OFF'}")

        # SPUR.LOGON.S:223-224 -- real guild members only (vv>=3: Civilian
        # AND Outlaw are both below that cutoff, per commands/stats.py's own
        # Guild Follow line, Ryan's request).
        if guild not in (Guild.CIVILIAN, Guild.OUTLAW):
            will = 'WILL' if player.query_flag(PlayerFlags.GUILD_FOLLOW_MODE) else 'WILL NOT'
            login_lines.append(f"Your character {will} follow other guild members.")

        # SPUR.LOGON.S:234 -- a FOLLOW ME leader dropped this character off
        # somewhere new while they were logged off (guild_follow.py's STAY /
        # logoff drop-off). Shown once: SPUR's clr.misc resets misc.data
        # record 250 to "*" on the way out; clearing it here is the same.
        followed = getattr(player, 'followed_leader_name', None)
        if followed:
            login_lines += ["", f"You followed {followed} to your current location."]
            player.followed_leader_name = None
            player.unsaved_changes = True

        # TODO: warn if Amulet of Life has expired (AMULET_OF_LIFE_ENERGIZED flag
        #       cleared between sessions based on time elapsed).

        # Wizard's Glow lasts one play session (SPUR.LOGON.S:238-240:
        # "Your Wizard's Glow spell has dissipated"), however many of its
        # rounds (commands/cast.py) were left when the player logged off.
        from commands.cast import dissipate_wizard_glow
        if dissipate_wizard_glow(player):
            login_lines += ["", "Your Wizard's Glow spell has dissipated."]

        # Party members waiting (SPUR.LOGON.S ally greeting -- master only;
        # see logon_events/ally_greeting.py).
        from logon_events.ally_greeting import party_waiting_lines
        waiting_lines = party_waiting_lines(getattr(player, 'party', None))
        if waiting_lines:
            login_lines.append("")
            login_lines.extend(waiting_lines)

        # Empty Guildmaster jobs: bring them up to date, remind Dungeon
        # Masters (see logon_events/guildmaster.py).
        from logon_events.guildmaster import reminder_lines
        login_lines.extend(reminder_lines(player))

        await ctx.send(login_lines)

        # Helpstaff members: go on duty? review saved questions? (on duty
        # is per-connection, so every login starts off -- see
        # logon_events/helpstaff.py and helpstaff/duty.py).
        from logon_events.helpstaff import helpstaff_checkin
        await helpstaff_checkin(ctx, player)

        # TODO: daily time limit check — if today's play time >= limit, show
        #       "Alas...the sun has set on yet another adventurer..." and disconnect.
        #       Requires tracking eu (elapsed time today) in player data.

        # Broadcast to room so other players see the arrival.
        await ctx.send_room(f'{player.name} has awakened.', exclude_self=True)

        log.info("User %r authenticated from %s", username,
                 getattr(ctx.client, "addr", "unknown"))
        return CommandResult(
            success=True,
            message=f"Authenticated as {username}.",
            data={"authenticated": True, "username": username},
        )

    # ------------------------------------------------------------------
    # TODO: _show_login_status
    # Keep as a stub — will be used when multi-character support lands.
    # At that point, load characters from the user's login-x.json file
    # and let the player choose which one to enter the world with.
    # ------------------------------------------------------------------

    async def _show_login_status(self, ctx: GameContext) -> CommandResult:
        """Show available characters for an already-authenticated user.

        Not yet wired into execute() — placeholder for multi-character support.
        """
        username = getattr(ctx.client, "username", None)
        if not username:
            await ctx.send(
                "You are not currently logged in.",
                "Use: connect <username> <password>",
                "     connect guest",
                "     new  (to create a character)",
            )
            return CommandResult.ok()

        # TODO: load character list from login-<username>.json
        characters: list = []

        if characters:
            char_list = "\n  ".join(characters)
            await ctx.send(
                f"Welcome back, {username}!",
                "Your characters:",
                f"  {char_list}",
                "To play a character, type: play <character>",
            )
        else:
            await ctx.send(
                f"Welcome, {username}!",
                "You don't have any characters yet.",
                "To create a new character, type: new",
            )
        return CommandResult.ok()
