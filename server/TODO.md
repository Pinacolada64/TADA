9/3/26:
- **`%k` substitute_tokens() token for the player's Return/Enter key
  label.** `tada_utilities.substitute_tokens()` already runs every
  outgoing line through %-token substitution (%n name, %s/%o/%p/%P/%r
  pronouns, %c class, %e race -- see its docstring), and `ctx.send()`
  applies it automatically to every line sent (`network_context.py`).
  A `%k` token resolving to `subject.return_key` (falling back to
  `'Enter'` if the subject doesn't expose it, same fallback the
  property itself uses -- see `player.py`'s `Player.return_key`) would
  let *static* text -- anything that can't reach a live `ctx.player` at
  construction time -- reference the player's negotiated key label the
  same way dynamic f-string prompts already do via
  `{ctx.player.return_key}`. Concrete motivating case:
  `commands/more_prompt.py`'s `Help(description=...)` hardcodes "Enter"
  in its help text (`"...pauses with a '-- More --' prompt between
  pages (Enter for next, B/- for back, Q to stop)..."`) -- `Help` is a
  dataclass built once at class-definition time with no `ctx` in scope,
  so it can't currently be written as an f-string the way ~100+ other
  prompt call sites were converted to do (see the "Wrap long
  ctx.prompt() option text into preamble_lines" branch/commit, which
  also swept most hardcoded "Enter" strings elsewhere in the codebase
  to `{ctx.player.return_key}` but explicitly left this one as a TODO
  rather than bolt on new templating machinery unprompted). Once `%k`
  exists, `more_prompt.py`'s description (and any other static
  Help()/flavor text baking in "Enter") can switch to it. Not yet
  scoped/implemented -- just the idea captured here.

8/26/26:
- **Starter SIG/board structure for the multi-SIG bulletin board.**
  Once the sig-editor branch (`board/`, `commands/board/edit.py`) is
  merged and the board has real content, populate it via `board #edit`
  with a small starter set rather than leaving just the single migrated
  default board. The useful axis for a MUD is out-of-character (players
  talking to each other and to admins) vs in-character (posts that read
  as part of the world). Proposed lean opening set -- 3 SIGs, ~7 boards,
  deliberately small so it doesn't feel dead in alpha:
  - **Town Square** (general OOC hub): General (the default board -- keep
    it as the single-board-shortcut target so installs that never touch
    `board #edit` are unaffected), New Arrivals (intros + newcomer
    "how do I..."), Off Topic.
  - **Adventurers' Guild** (gameplay talk): Tactics & Builds (class/race/
    weapon/Honor strategy), Bugs & Oddities (player bug reports -- feeds
    admin triage), Suggestions (feature requests, balance gripes).
  - **The Chronicle** (IC / lore-flavored): Tavern Tales (RP, war
    stories, duel brags), Notices & Bounties (IC wanted posts,
    party-finding, trades).
  - Put a SigOp on each non-admin SIG (a trusted alpha tester per SIG) --
    reads better than "This SIG currently has no administrator." in the
    entry greeting added 8/26/26, and gives the greeting something to
    say.
  Grow-into-it additions, not for day one (a dozen empty boards feels
  dead):
  - **Fist** and **Sword** SIGs (or boards under Adventurers' Guild),
    one per guild, gated by guild membership via the board access system
    -- recruitment, AutoDuel challenges, internal guild politics.
  - **Dueling Pit** board -- challenges, results, trash talk, W/L
    bragging (ties into `combat/duel.py`).
  - **Stables** board -- horse trading, journey reports (ties into the
    horse-journey / bolt mechanics).
  - **The Keep** (admin SIG): Announcements (players read-only, admins
    post), Changelog, Known Issues.
  - **Cartographers** -- player-drawn maps, exploration notes,
    "what's past level 8".
  Guidance: don't create all of this at once; add a SIG only when a real
  conversation is overflowing General. Just the plan captured here --
  no data created yet.

8/15/26:
- **Server config option: spoils-splitting mode.** Monster kill silver
  currently always splits evenly across every credited attacker
  (`combat/engine.py`'s `_monster_dies()`, see the "Silver loot" block --
  shipped 8/15/26 alongside the SPUR gold-standard -> silver-standard
  rename, see CLAUDE.md's "Monetary standard" section). Ryan wants this
  configurable server-wide via `config.py`/`server_config.json`
  (`commands/config.py` is the in-game admin surface for settings like
  this) -- a toggle between "split evenly among all attackers" (current
  behavior) and "killing blow takes all" (SPUR's original solo-payout
  behavior, which this port moved away from without a way back). Not
  yet scoped/implemented -- just the option idea captured here.
- **Web-based client for TADA.** Ryan's been mulling this over (idea
  floated after seeing the interactive "Spoils Ledger" artifact used to
  test the spoils-splitting config option above) -- a browser client as
  an alternative to the existing C64/SwiftLink client and whatever
  terminal/bot clients exist today. No protocol, framework, or scope
  decided yet; the server's JSON
  wire protocol (see `tools/bot_client.py` and the "Bot scripts" section
  of this file's CLAUDE.md) is presumably the natural integration point
  for a browser client to talk to, same as the existing bots. Just the
  idea captured here -- not scoped into tasks.
- **C64 client scrollback via a second virtual screen + pointer swap.**
  Gadget's proposal: keep two 25-line screens in VIC-visible memory (a
  "virtual" 50-line buffer split across them) and bind a key combo that
  toggles which half is currently displayed -- in her words, "just
  toggling the address of the display :)". That's the classic C64
  screen-flip trick (changing the screen base nybble in $D018 to point
  at the other 1K screen, rather than actually redrawing anything) --
  cheap, instant, and doesn't need a general text-scrollback buffer
  system. Would give players a lightweight "what did I just miss"
  scrollback for the TADA C64 client without needing the memory budget
  for real arbitrary-depth scrollback. Not yet scoped -- would need to
  check what screen memory is already spoken for (multiple screens cost
  1K each) before picking where the second screen lives.
- **Integrate the 3-key-rollover keyboard driver into the C64 client.**
  Source already exists elsewhere in the repo (not `server/`):
  `assembly-language/3-key-rollover-source.asm`/`.lbl`/`.prg` -- an
  install/uninstall-able IRQ-driven keyboard driver that reads the
  keyboard matrix directly (`CIAPRA`/`CIAPRB`) rather than going through
  the KERNAL's own scan/decode routine, so it can report more than one
  simultaneously-held key instead of silently dropping the extra one on
  accidental multi-key presses -- would let players type faster/more
  reliably in the C64 client (`assembly-language/client/tada-client.asm`).
  It hooks `CINV`/`$0314` (the same IRQ vector the client's own
  `init_irq`/`irq_handler` in `assembly-language/client/tada-client.asm`
  already chains into for SID playback), so integrating it means adding
  it as another
  entry in that dispatch table rather than installing a second competing
  IRQ hook. Not yet scoped -- would need to check for zero-page/memory
  overlap the same way the SID work did (KERNAL/BASIC ROM disassembly
  check, not just "nothing in this file uses it") before wiring it in,
  given this driver pokes `$c0`/`$c5`/`$cb`/`$cc`-`$cf`/`$d1`/`$d3`/`$f3`/
  `$f5` directly per its own source comments.
- **C64 client settings menu, opened with Ctrl+Left-Arrow (the back
  arrow key).** Docks to the bottom of the screen, just above the input
  area, as a cursor-key-driven highlight menu (up/down to move the
  highlight, presumably Return/Enter to pick, Ctrl+Left-Arrow or RUN/STOP
  to close). First two settings to include: screen colors, and cursor
  blink speed with 0 meaning non-blinking -- a solid reverse-video block
  cursor instead. The blink-speed option is specifically for Gadget, who
  Ryan recalled has a problem with blinking cursors; defeating blink
  entirely (0) needs to be a real, easy-to-reach option, not just a
  faster blink rate. Framed as an extensible settings menu -- "whatever
  other config options we come up with later" -- not just a two-item
  dialog, so the menu's own data structure should be built for N options
  from the start. Not yet scoped -- BLNSW (per the 3-key-rollover driver
  entry above, and the stock KERNAL's own cursor-blink flag at the same
  address) is the natural hook for the blink-speed/off option once this
  is implemented.

8/13/26:
- Room 732 in level_6.json ("Garden Of Eden") has a sign reading
  "Help Dura! Post post!" -- "Dura" is Dura Europos, the BBS this game
  ran on; the sign is telling players to post messages there. Ryan
  wants it rewritten later to read more clearly, e.g. "Help the scribes
  of the land, post a message!"

8/10/26:
- **"Dusk Approaches" session-time-limit warning is not implemented.**
  Discovered while writing help topics (TODO_HELP.md): `config.py`'s
  `session_time_limit_minutes` setting exists and is documented as
  sharing "the same budget the Dusk warning counts down", and
  `MECHANICS.md:204` lists "Dusk warning — message when session time <
  120 ticks remain" as done, but nothing in the codebase actually
  enforces a session time limit or sends any warning --
  `survival.py`'s `survival_tick()` has no ticks/Dusk logic at all, and
  a repo-wide grep for `ticks`/`Dusk` turns up nothing wired to real
  gameplay. If this is wanted, port `SPUR.COMBAT.S:11`'s warning
  (message when under 120 ticks remain) and tips.txt's actual in-
  fiction advice about it (your weakened stats save as-is if time runs
  out; the monster resets but your combat hits on it don't -- verify
  that half is still true here before relying on it). MECHANICS.md:204
  itself has no ✅ checkmark (correctly not-yet-done) -- it was
  TODO_HELP.md's 7/14/26 pass that mistakenly logged this as
  implemented; that file has been corrected.

3/21/26:
- Murder Motel level in dungeon
  - [Fleshed out 7/30/26, Ryan] Renamed "Hostile Hostel": a standalone
    assassination mini-game/level, patterned after a BBS game called
    "Murder Motel." Each player gets assigned another player as a
    target to kill inside a creepy hotel; other players can likewise be
    assigned to kill *you*. To make a kill, you first have to find two
    parts of a weapon -- e.g. gas + flame thrower, which already exist
    as a real ammo/weapon pair in the live game (`objects.json`'s "gas"
    item, `flags.used_with: "flame thrower"`; the weapon itself is
    `weapons.json`'s "FLAME THROWER" entry, damage-typed as SIZZLE! in
    `item_system.py:78`) -- before you're able to strike your assigned
    target.
    - Every weapon has a defense/counter that, if the target is
      carrying/wearing it, gives them a high (not 100%, needs checking
      against whatever resolution formula ends up used) chance to
      resist/survive the attack -- i.e. assassination isn't a guaranteed
      kill just because you found the right weapon, the target can gear
      up against it too.
    - NPCs roam the hotel independent of the player-vs-player
      assassination angle -- a thief, and a *werewolf* (not "ravenous
      wolf" -- Ryan wants an actual werewolf so the encounter can quote
      Young Frankenstein: "Werewolf?" "There wolf." "There castle."
      dialogue beat).
    - The hotel itself is 5 levels deep in its own right, so this
      can't just be dropped into the existing dungeon level files --
      it needs its own map-data home. `quests/` currently holds flat
      per-quest modules (e.g. `quests/tuts_treasure.py`), not
      subdirectories, so `quests/hostile-hostel/` (map data + logic
      together) would be a new structural pattern for that directory,
      not an existing one to copy.
    - Framed by Ryan as "something to do" / a mini-game, not core
      progression -- lower priority than mainline level content, still
      just an idea at this point, not scoped into tasks.
    - [Added 7/30/26, Ryan] Entry point idea: the level 8 castle (see
      the church entry under 7/30/26, below -- same unmerged level 8
      map) has a throne-room lever mechanic. Pulling the lever could be
      what drops you into the Hostile Hostel mini-game.
      - Getting into the castle at all already requires the CASTLE
        combination (`CombinationTypes.CASTLE`, `base_classes.py:66`),
        which `commands/editplayer.py`'s Combinations menu can show/set
        and which every player is currently just handed at character
        creation (`player.py:85`'s `set_up_combinations()` only
        excludes ELEVATOR and LOCKER from the auto-granted set, i.e.
        CASTLE is *not* excluded -- unlike ELEVATOR, which is only
        generated when the SCRAP OF PAPER item is read, and LOCKER,
        which the locker attendant hands over on first visit). Ryan
        wants this to change so getting the combination is actually
        earned somehow -- how, is not yet decided.
      - If the lever-puller has a party member with them when the
        lever is pulled, that's the trigger for the "Werewolf?"
        "There wolf." "There castle." dialogue beat mentioned above.

7/7/26:
- [DONE 7/11/26] editplayer's Weapons > Battle Experience editor
  (commands/editplayer.py) now lists every weapon in a numbered submenu
  (_battle_experience_menu()), dot-leader showing current experience per
  weapon, instead of requiring a typed name/substring search. Picking one
  accepts either an absolute value or a +N/-N adjustment relative to the
  current value (_prompt_battle_exp_value()).

7/8/26:
- [DONE] SPUR's QUOTE command (SPUR.MISC2.S:488-503, in-game View/Write/
  Quit) and the "gosub quote" character-creation step (SPUR.LOGON.S:410,
  618-624, wired into new_player.py's main_flow()/_final_review()) are
  both implemented, including the "$" reading-player-handle substitution
  and a preview/confirm loop before saving a "$"-containing quote.
  - Longer-term idea (Ryan): generalize this into the existing pronoun
    substitution machinery (tada_utilities.get_pronoun(),
    messages.py's send_message() str.format() templating) so quotes and
    messages can reference player/ally names or other safe variables via
    placeholders -- like shell expansion, but restricted to a fixed set
    of known-safe substitutions rather than arbitrary code/lookup, so
    nothing player-authored can execute or read anything it shouldn't.
- [DONE 7/24/26] commands/password.py's "New password" prompt: bare Enter
  (blank input) currently falls into the "must be at least 4 characters"
  error and reprompts. Should instead recognize blank as "keep the
  current password", print "Password unchanged.", and return/exit
  cleanly instead of looping.
- [DONE 7/13/26] new_player.py's _choose_race() menu used the enum's
  .name ("HALF_ELF") for the displayed menu text instead of .value
  ("Half-Elf"). Selection/storage already correctly used the real enum
  member (races[sel-1]); this was just the display string.
- True hot restart: replace the running server process without dropping
  any active connection, unlike commands/reload.py (which re-executes
  module code in place -- good enough for picking up most code changes,
  but can't help with things reload can't touch: a crashed/wedged event
  loop, changes to simple_server.py's own top-level code that spawned
  the loop, or picking up a fresh Python interpreter/dependency version).
  Broadcast a message to all connected players before/during the handoff
  (e.g. "Server restarting for an update -- you may see a brief pause.").

  Sketch, roughly how nginx/gunicorn/unicorn do graceful reloads:
  1. Mark the listening socket FDs (self.server / self.petscii_server's
     underlying sockets in simple_server.py) inheritable
     (socket.set_inheritable(True)) and pass their FD numbers to a
     freshly os.execve()'d copy of the same process (e.g. via an env
     var) so the new process can wrap them with
     socket.socket(fileno=...) instead of binding fresh -- this is the
     easy part and is exactly how systemd socket activation/gunicorn
     --preload do it. New *incoming* connections are covered by this
     alone.
  2. The hard part is already-connected clients: each one's socket is a
     live FD in *this* process's asyncio event loop, wrapped in a
     StreamReader/StreamWriter tied to this loop. To hand those to the
     new process without dropping them, the FDs need to cross the
     exec() boundary too (inheritable, like the listening sockets) and
     the new process needs to reconstruct StreamReader/StreamWriter
     wrappers around each inherited FD, bound to *its own* event loop --
     plus somehow re-associate each with the right Client/GameContext/
     Player state (map room, party, active combat, etc.) rather than
     starting that connection's session from scratch. Passing the raw
     FD is not enough; the in-memory session state needs to travel too
     (e.g. serialize each Client/ctx's resumable state to a small
     handoff file/pipe the new process reads on startup, keyed by FD
     number).
  3. Sequencing: old process stops accepting new connections (or hands
     the listening socket to the new process first), new process starts
     up, old process transfers each live client FD + its session state,
     new process adopts them, old process exits. Needs to be robust to
     the new process failing to start (don't tear down the old one
     until the new one confirms it's ready).

  Given the complexity/risk here (this is genuinely one of the more
  finicky things to get right in a network server), worth prototyping
  against a throwaway echo server before touching the real one.
- editplayer's Flags/Counters menu (commands/editplayer.py's
  _flags_menu()) lets an admin toggle any flag with no prerequisite
  check, even ones that only make sense if the player actually
  possesses the relevant item/entity. E.g. PlayerFlags.
  AMULET_OF_LIFE_ENERGIZED can be flipped on for a player who was never
  given the Amulet of Life (objects.json #76, see commands/ready.py's
  _AMULET_OF_LIFE_ID and commands/stats.py:178's matching TODO to check
  it there too). Same class of issue likely applies to RING_WORN /
  GAUNTLETS_WORN (need the ring/gauntlets in inventory) and HAS_HORSE /
  MOUNTED (need an actual horse Ally). Should check the prerequisite
  before toggling on, and show something like "Not held" in place of
  On/Off in the menu when the player doesn't have the item, instead of
  silently allowing an inconsistent state.

7/9/26:
- Implement DIG/BURY (SPUR.MISC7.S `dig.a` onward — see `shoppe/ollys.py`'s
  `_help_section()` docstring and MECHANICS.md's "DIG command" entry for the
  full data-model writeup). Booby trap items already exist and are
  purchasable at Olly's (objects.json #152-160, `shoppe/ollys.py`); only the
  bury/dig side is missing. Planned deliberate deviations from SPUR, to
  build in from the start rather than bolt on later:
  - Record which player buried each thing (SPUR doesn't).
  - Paid Olly "recall" service: lists a player's own buried caches
    (level/room/position/disarm code) in case they forget.
  - Possibly let Thieves disarm someone else's booby trap outright on
    dig-up, playing to the class's stealth/lock-picking flavor — not
    confirmed anywhere in the SPUR source reviewed so far, so treat as a
    new TADA class perk to design, not a restoration.
- objects.json has two separate "Scroll of Endurance" entries (#89, price
  6; #92, price 5) — confirmed a genuine duplicate already present in the
  original SPUR objects.txt (not a conversion bug): source line 92 and
  line 95 both literally read "B,Scroll of Endurance ,6"/"...,5". SPUR's
  `scroll` subroutine (SPUR.MISC2.S:321-325) dispatches purely by a
  substring match on the item's *name*, never its number, so both entries
  are mechanically identical regardless — reading either sets HP the same
  way. Left as-is in objects.json, faithfully; `commands/read.py` handles
  both under the same "ENDURANCE" match.
- `commands/read.py`'s scroll handling doesn't cover "Scroll of Doorways"
  yet (SPUR.MISC2.S `scroll.a`): it unconditionally sets that room's
  n/s/e/w exit-availability flags to 1 for a chosen direction — the same
  variables SPUR.MAIN.S's own room-exit-computation code reads to compute
  the destination room via row-width grid arithmetic — letting the player
  walk through a wall with no real exit there. This port's `Room.exits` is
  a static per-room dict with no "temporarily passable, computed live"
  concept, so porting this needs a wider movement-system change (some way
  to grant a session/room-scoped exit override, plus grid-adjacency math
  our level data doesn't obviously expose yet). Currently just prints a
  "fizzles, not available yet" message and still consumes the scroll
  (matching SPUR's always-consumed behavior for anything named "SCROLL").
- Also noticed while in `read.py`: SPUR.MISC2.S's `drp.itm3` (reached
  after *any* consumed book, not just scrolls) checks the book's name for
  "MUMMY'S SCROLL" / "WRAITH'S SCROLL" / "THE HOUSE" / "RETURN" and
  teleports the player to a specific level+room instead of the normal
  room redisplay. objects.json has "Mummy's Scroll" (#91) but no "Wraith's
  Scroll" counterpart. DONE 12/30/26 for "THE HOUSE" (#161, level 7 room
  1) and "RETURN" (#162, level 1 room 35); the lasso and saddle that used
  those numbers are now #168/#169. "Mummy's Scroll" is still not
  implemented (SPUR: level 2, room 7).
- Spiff up `SPUR-data/level-1/map_explorer.py` (the standalone offline CLI
  map-JSON viewer -- move/look/minimap over a loaded level, used for
  verifying converted map data, not part of the live game server).
  Also: SPUR itself used `#` as the in-game command for the Ranger class's
  map ability (`SPUR.MISC5.S:13: if i$="#" goto ranger` -> `ranger`
  subroutine, gated on `xp>2`/level 3+, shows a `map.<level>` file via
  `show.file`, plus a same-key "Room #<n>" position readout and an
  approximate Dwarf-location hint on level 1). This port has since
  claimed `#` for the admin `TeleportCommand` (`commands/teleport.py`),
  so the original Ranger binding is gone. Worth redesigning as a real
  in-game `MAP` command (Ranger-gated, mirroring the level-3 requirement)
  rather than trying to reclaim the bare `#` key from teleport --
  map_explorer.py's `render_minimap()` (viewport-centered ASCII minimap,
  already handles wrap-around exits/visited-room tracking) is a natural
  starting point to adapt for in-game rendering instead of building a
  renderer from scratch.
- Add a screenreader-friendly terminal mode. `terminal.Translation`
  currently has three members (PETSCII, ASCII, ANSI) -- ASCII already
  gets a player plain, uncolored text (`PlainCodec` in formatting.py), so
  it's a starting point, but likely not sufficient on its own: a real
  screenreader mode probably also needs to avoid box-drawing/decorative
  characters and ASCII art (the room-border styles, `table.py`'s
  rendering, the new login banner) that read poorly or not at all aloud,
  possibly simplified/more verbose prompts, and other adjustments not
  yet identified. Ryan knows a visually-impaired player and wants to ask
  him directly what he'd actually need before designing this -- treat
  the above as a starting guess, not a spec, until that conversation
  happens.

7/9/26:
- NEWS command (news.py, commands/news.py) implemented per MECHANICS.md's
  "News & Mail" > "News / Bulletin Board" design: news.json storage,
  once/permanent/range lifetime modes, per-item seen_by list, a
  command_settings.news_show_all preference (wired into PREFS as key 'N')
  controlling whether login shows a full directory every time or just
  what's posted since player.last_connection. commands/connect.py calls
  into news.py directly to build the login-time display.
  - DONE (7/18/26): Admin post/edit authoring now uses text_editor.py's
    run_editor() (a real ed/Image-BBS-style dot-command line editor, ported
    from Ryan's own from-scratch gist design, not the never-merged
    `text_editor` branch -- that branch turned out to be missing this work
    entirely). 'body' is stored as formatting.serialize_lines()'s output
    (structured Line dicts -- Justification/Border as metadata) rather than
    pre-rendered strings, so news.py's format_item() re-renders each item
    per-viewer at their own screen width/terminal type via
    formatting.render_lines()/deserialize_lines() instead of a
    centered/bordered post being frozen at the author's screen width
    forever. Old-format plain-string bodies still load fine (migrated to
    unformatted Lines on read).
  - Fixed a real bug found while building this: Player._load() never
    restored last_connection from the save file (only __init__'s
    kwargs.get(..., datetime.now()) default applied), so it always read
    as "just now" on every login regardless of the previous session --
    silently defeating any future "since last login" comparison. Now
    parsed back via datetime.fromisoformat() in _load().
  - threaded_messages.py (the per-room/per-board threaded message
    skeleton referenced in MECHANICS.md's "Threaded Message Boards"
    section) is a separate, not-yet-ported prototype -- NEWS does not use
    it and remains a distinct, simpler single-stream bulletin board.
- Implement SPUR's "getting lost" / hidden-exits mechanic (SPUR.MAIN.S
  `rd.room2`-`rd.room4`, lines ~297-339) -- currently unported;
  `simple_server.py:717` always unconditionally prints "Ye may travel
  <exits>." regardless of stats, room, or items. Real rule, in order:
  1. If (Wisdom + Intelligence) >= 10 *and* the room name doesn't contain
     "DESERT" or "LABYR" (Labyrinth) and isn't a special "@@"-flagged
     room (open water / outer space) -- exits are always shown normally.
  2. Otherwise (low WIS+INT, or in a Desert/Labyrinth/@@ room), the
     player only sees exits if one of these overrides fires (each prints
     its own flavor line first):
     - Compass active (`USE`d on -- already tracked as
       `player.compass_active` in `commands/use.py`, but nothing reads it
       yet) -- "[Reading COMPASS...]"
     - Wearing/carrying the Palintar item (SPUR item #96, `pal`
       subroutine at SPUR.MAIN.S:516 -- (WIS+INT)*xp_level plus small
       race/class bonuses, gated at a 240 threshold; NOT YET PORTED to
       objects.json at all) -- "[Your PALINTAR glows...]"
     - Ranger class (`pc=5`) -- "[Using Ranger Tracking...]" (this is
       likely the "ranger tracking ability" Ryan was thinking of)
  3. If none of those apply: print "You lost your sense of direction."
     (Astronaut class 6 gets its own "Star-filled blackness engulfs
     you." line) and show NO exits at all that turn.
  Needs: reading `player.stats[PlayerStat.WIS] + player.stats[PlayerStat.INT]`
  and checking the current room's name/flags in the exits-display path
  (`simple_server.py`'s room-description code, near line 717); wiring in
  `compass_active`; porting the Palintar item + its glow-check formula;
  and gating the Ranger override on `PlayerClass.RANGER`.

7/10/26:
- Two dead rc/rt "Up" connections on level 3, found while fixing the
  rc/rt movement bug (see MECHANICS.md's "Flee / Travel" section):
  room 39 ("Labyrinth", `rt: 100`) and room 86 ("Rolling Hills",
  `rt: 141`) both point to room numbers absent from `level_3.json`.
  Traced both back to SPUR's own original `SPUR-data/ROOM.LEVEL3.TXT`
  database (via `SPUR-data/level-2/tada_level_builder.py`'s
  `parse_message()`/`extract_messages()`) -- confirmed genuine in the
  source, not a conversion artifact:
    - Room 39's raw CSV line is literally
      `LABYRINTH,47,0,0,0,1,1,1,1,1,100` -- `rt=100` is correct as far
      as SPUR's own data goes. `D.LEVEL3.TXT`'s header (`LevelHeader.
      read()`) declares `total_rooms=100` and its room-number bitfield
      *does* flag room 100 as existing. But only 90 of those ~100
      flagged rooms' messages were ever recoverable from
      `ROOM.LEVEL3.TXT` (`extract_messages()` returns exactly 90) --
      room 100's actual name/description/exits are gone, almost
      certainly lost from the original GBBS message database decades
      ago (a real archival gap, not a bug in the extraction code, which
      correctly found every message that's still there). Not fixable
      without the lost content; could stub in a placeholder room 100
      but its real contents are unknown.
    - Room 86's raw CSV line is `ROLLING HILLS,0,71,39,0,1,1,1,1,1,141`
      -- `rt=141` is *also* exactly what SPUR's own data says, but 141
      is out of level 3's own numbering range entirely (header's own
      `total_rooms=100`). Unlike room 39's case, this isn't a
      known-but-missing room -- it looks like a genuine bug/typo already
      present in SPUR's original level 3 design (maybe a leftover
      reference from an earlier draft of the level with more rooms).
      No confident fix without more information than the source data
      itself provides.
  Until/unless addressed, going Up from either room leaves the player
  stuck on a "You are nowhere (map not loaded)." room with no exits --
  `Server._describe_room()` degrades gracefully rather than crashing,
  but there's no way back out except a teleport.

  Unproven theory (Ryan): both `rt` values might be a dropped/extra
  trailing-digit transcription error -- `rt: 100` meant `rt: 10`, and
  `rt: 141` meant `rt: 14`. Both candidates are in-range and otherwise
  unreferenced, and hold up thematically:
    - Room 39 "Labyrinth" -> room 10 "Worn Path" ("As the path leads
      southward you notice a small rise that appears to go down into a
      ravine." -- a worn path as the way out of a maze fits).
    - Room 86 "Rolling Hills" -> room 14 "Quiet Woods" (room 86's own
      description already mentions "a dark mountain" to the northwest;
      rolling hills leading up into deep woods fits too).
  No SPUR source confirms either link -- purely circumstantial (thematic
  fit + a plausible corruption pattern common to both). Not applied to
  level_3.json; revisit if better evidence turns up.

7/10/2026
- [DONE 7/24/26] editplayer: show room/level name in MI menu, allow
  listing with '?'. Room Number's dot leader and edit prompt now show
  the room's real name (e.g. "2 (Rolling Hills)") when map data for the
  player's current dungeon level is loaded, falling back to the bare
  number otherwise; typing '?' at the prompt lists every room on that
  level and reprompts. No level-name data exists anywhere in the
  codebase (dungeon levels are just numbered 1-7), so Dungeon Level
  itself is unchanged.
- [DONE 7/24/26] editplayer: generate random combination with 'R' in CO
  menu. Reuses Combination.__init__()'s own random 1-99-per-digit roll
  (already how a *new* combination is seeded) rather than duplicating
  the randomization logic.

7/13/26:
- new_player.py's _prologue() (Verus's opening dialogue) should reassure
  new players that character-creation answers aren't locked in: "Do not
  worry about answering a question wrong, you will be given an
  opportunity to change your answers at the end." -- _final_review()
  already lets you edit any step before accepting, but the prologue
  never says so up front, so a first-time player has no way to know
  that until they reach the end.
- Give the Annex a real, walk-to map location instead of leaving it an
  unreachable stub (annex/main.py has no enter_area() call anywhere
  today -- it's dead code as far as players can tell). Idea (Ryan):
  make it a proper building like the Auditorium (location TBD), and
  unlike The Land of Spur, have the Gates of Spur be the thing that lets
  you interface with the Annex. Not yet designed -- needs a decision on
  physical placement before any code changes. See the room-number "hole"
  inventory below for open map slots this could use.
  - Map hole inventory (room numbers with no room data, within each
    level's own min-max range -- computed from level_N.json; a "hole"
    is fair game for a new location like this without renumbering
    anything else). CREATION_ROOM (commands/new_player.py) already
    claims level 1 room 5, one of these:
      - Level 1 (range 1-142, 123 real rooms): 5*, 9, 11, 12, 19, 25,
        26, 28, 29, 31, 34, 36, 38, 44, 48, 56, 112, 118, 137
        (* already used by CREATION_ROOM)
      - Level 2 (range 1-208, 208 real rooms): none -- fully contiguous
      - Level 3 (range 1-90, 90 real rooms): none -- fully contiguous
        (rooms 39/86's broken rt-exit targets of 100/141 are
        out-of-range *destinations*, not holes in this level's own
        room list -- see the rc/rt entry above)
      - Level 4 (range 1-44, 44 real rooms): none -- fully contiguous
      - Level 5 (range 1-373, 373 real rooms): none -- fully contiguous
      - Level 6 (range 1-292, 292 real rooms): none -- fully contiguous
      - Level 7 (range 1-28, 28 real rooms): none -- fully contiguous
    Level 1 is the only level with any holes at all -- everywhere else,
    a new location would need either a genuinely new room number
    appended past the existing max, or repurposing/rewriting an
    existing room.
- Resumable character creation (Ryan): if a player disconnects partway
  through 'new', let them pick back up where they left off on
  reconnect instead of starting over -- Verus says "Welcome back,
  {player.name}!" and resumes at whichever step they were on.
  _prologue() should also set expectations up front: "If you have to
  leave early, simply type 'quit' at any prompt and we can resume when
  you rejoin the inhabitants of the Land later."
  - Not just a matter of a sentinel flag -- the real blocker is that
    main_flow() (commands/new_player.py) doesn't persist *anything* to
    disk until _confirm_creation() runs at the very end (only place
    player.save() or the login-<username>.json credential file get
    written). Username/password aren't even chosen until near the last
    step, so today there is no identity to reconnect *to* -- a player
    who quits mid-creation has no record anywhere and can only start
    over from scratch with a brand new 'new'.
  - player.creation_done (set True in _confirm_creation(), never read
    anywhere else -- currently a write-only flag) is already the right
    signal for "is creation finished," not player.unsaved_changes
    (that one's meaning is much broader -- "there is something to
    save" -- and gets set/cleared constantly by ordinary gameplay, so
    it can't distinguish an abandoned character creation from a
    finished character with pending changes).
  - Sketch (Ryan: save after every step): choose username (or some
    other stable identity) earlier in the flow rather than near the
    end -- player.save() requires player.id to already be set (see
    player.py's save(), errors out without it) -- then call
    player.save(force=True) after each step in main_flow()'s steps
    list, with creation_done=False the whole time; track which step
    index the player stopped on so a reconnect resumes there instead
    of from step 0; have connect.py check for an existing
    creation_done=False record on that username and route into
    main_flow() at the saved step instead of the normal game loop.
    None of this exists yet -- needs real design work, not a quick
    patch.

7/14/26:
- Split tests/ into subdirectories by module tested (e.g. new_player/,
  bar/, editplayer/, prefs/) instead of one flat directory (131 files
  and growing). Ryan: "quick aside... just put it in a TODO for now" --
  not scoped/designed yet. Would need import paths, any hardcoded
  'tests/' string references (fixtures, tmp dir isolation patterns),
  and pytest discovery config (pyproject.toml) checked before moving
  anything.
- Add real Tab *output* tests -- exercising ClientSettings' various tab-
  related settings together (tab_settings.has_tab_key, tab_settings.
  tab_width/tab_output, has_tab, tab_char, line_ending) against actual
  rendered output, not just that PREFS/Client Type correctly stores the
  values (already covered by tests/test_prefs_client_type.py). Blocked
  on the same gap noted in terminal.py/commands/prefs.py's own comments:
  none of these are threaded through formatting.py's real send path yet
  (format_lines()/ansi_encode_lines() etc.), so there's no actual tab-
  expansion or line-ending behavior to test end-to-end today -- this
  TODO covers both "wire it in" and "test it" once that happens.
- prefs.py's main table row for 'T' Client Type (currently just
  f'{cs.screen_columns}x{cs.screen_rows}', around line 228) should show
  screen dimensions and translation together instead of only the size --
  e.g. "80x25, ANSI" -- and note "(Custom)" when the current settings
  don't match one of the four presets exactly (_pick_client_type()'s
  presets list). Ryan: the table cell can be two rows tall if that's
  needed to fit it all legibly.
- Partial name matching/disambiguation for PAGE (Ryan): 'page rail=blah'
  should expand to 'page railbender=blah' if 'rail' is an unambiguous
  prefix of exactly one online player's name. If expert mode is off,
  confirm the expansion with the player before sending ("Did you mean
  railbender? (Y/N)"); expert mode skips the confirmation and just sends.
  Currently `commands/messaging.py`'s `find_online()` only does exact
  case-insensitive matching against online player names (a `name.lower()`
  dict lookup) -- no substring/prefix matching at all, so 'rail' would
  just land in `not_found`. Needs: a prefix (or substring?) search step
  before the exact-match lookup, disambiguation handling when a prefix
  matches more than one online player (list the candidates, ask which
  one), and the expert-mode-gated confirmation prompt. Likely belongs in
  or near `find_online()` itself since PAGE isn't the only caller
  (`parse_targets()`/`expand_groups()` sit upstream of it too) -- worth
  checking whether other name-lookup commands want this same treatment.
- Add 'page #who' / 'page #last' options: track the last 5-10 players
  or groups a player has PAGEd, so they can quickly re-target without
  retyping a name/group. Store the history in command_settings.py
  (mirrors the existing `ignored_pagers`/`groups`/`haven` fields there --
  same file, same per-player persisted-with-save-file pattern) alongside
  the other PAGE prefs.
  - Longer-term restructuring idea (Ryan): CommandSettings is currently
    one flat dataclass shared by every command (`whereat_hidden`, PAGE's
    `haven`/`ignored_pagers`/`groups`, `news_show_all`, ...). Eventually
    break it up so each command owns its own settings object --
    `command_settings.page`, `command_settings.whisper`,
    `command_settings.whereat`, etc. -- instead of every command's prefs
    living as top-level fields on one shared class. Not scoped yet:
    would need a decision on nested-dataclass persistence (`to_dict()`/
    `from_dict()` currently just filters top-level keys against
    `__dataclass_fields__`, doesn't recurse) and a migration path for
    existing save files that already have `whereat_hidden`/`haven`/etc.
    at the top level.

7/15/26:
- [DONE 7/22/26] Daily reset of `player.once_per_day` (Ryan): on login, if today's date
  is greater than `player.last_connection`'s date, clear
  `player.once_per_day` (the list of "already did this today" markers --
  PRAY, Druids' second PRAY, birthday-present-already-given, etc. --
  see `player.py`'s docstring above `self.once_per_day` for the known
  list) and log the reset to the server log. `last_connection` and
  `last_play_date` are already tracked on `Player` (`player.py`) but
  nothing currently compares them against the current date or clears
  `once_per_day` at all -- it just accumulates forever once set. Compare
  by calendar date only (not a full 24h elapsed check -- `player.py`'s
  own comment on `last_connection` already notes this: "we just care
  about the day rolling over, not that 24 hours have passed"). Likely
  belongs in `commands/connect.py`'s login flow, near where
  `_login_news_lines()`/`_login_tip_lines()` already run and
  `player.last_connection` gets updated.
  - **Important caveat found while scouring `SPUR-code/*.S` for the real
    flag list (`ys$`, not persisted to a player file at all -- initialized
    fresh at BBS-door-program boot, `SPUR.LOGON.S:19`: `ys$=""`)**: in the
    original, these are **session**-scoped, not calendar-date-scoped --
    they reset every time the door program launches, which in a
    single-caller-at-a-time BBS was naturally "once per real-world play
    session," not literally "once per day." This port's design (persist
    across reconnects, clear on date rollover) is a deliberate adaptation
    for an always-on multiplayer server, not a literal port of `ys$`'s
    reset timing -- worth deciding, when this is implemented, whether
    *every* token below should really wait for the next calendar day, or
    whether some belong on session-end/reconnect instead (matching SPUR's
    actual behavior more closely).
  - Full `ys$` token inventory (grepped every `SPUR-code/*.S`, `instr(TOKEN,
    ys$)` gates + `ys$=ys$+TOKEN` sets), for whoever designs the real
    `once_per_day` flag enum (`player.py`'s existing "TODO: make these
    Enums, finish this list" comment):
    - `*pr1` / `*pr2` — PRAYed once / twice (Druids and Paladins may PRAY
      twice, `SPUR.MISC2.S:212-227`); `*prd` is a related but distinct
      escalation flag set only once `*pr1`/`*pr2` are already exhausted
      and the player prays *again* ("I have already helped thee today!
      Buggest me oncest more and thou art toast!") -- itself gates an even
      harsher failure path (`pray.3`), not a limit counter.
    - `*BO` — the "boots" spell (adds 10 minutes to the session clock
      `ev`), once per session (`SPUR.MISC3.S:190-193`).
    - `loot` — LOOT command used (already documented/ported in this repo);
      `outlaw` — Outlaw-guild players get a second LOOT allowance
      (`SPUR.MISC3.S:474-475`, "Outlaws may steal twice!").
    - `LAZ.SH` — Laser Shield defensive item active/used this session
      (blocks an energy-weapon monster attack on level 6+,
      `SPUR.MISC4.S:178`, `SPUR.COMBAT.S:244`).
    - `gd1` / `gd2` — Guardian monster (#103) repeat-encounter escalation
      (already noted as a loose end in `quests/README.md`; `gd1`= lost to
      it once, `gd2`= lost twice, guardian now "waiting for you" and
      hits harder, `SPUR.MISC4.S:199-205`).
    - `*gi` — the "girl" random encounter (spacesuit/boat hitchhiker NPC),
      shown at most once per session (`SPUR.MISC6.S:158-163`).
    - `*enf` — a forced duel encounter with "THE ENFORCER" (a named NPC,
      "I am THE ENFORCER! How dare you invade my turf?!", wielding the
      "SUN-SWORD"; a shadowy figure/dark craft in the room-entry flavor
      text); gated to once per session *and* a minimum elapsed-session
      -time threshold (`SPUR.MISC6.S:229-233`).
    - `*ME` — the "meteor" random encounter (FLYING BANSHEE, or literally
      METEOR on level 6), once per session (`SPUR.MISC6.S:473-478`).
    - [DONE 7/22/26] `*GAL` — Test of Galadriel (quest #8 in
      `quests/README.md`); this token is what actually gates it to once
      per session (`SPUR.MAIN.S:63`, `SPUR.MISC6.S:505,532-534`). Built
      as `encounters/galadriel.py`, wired into the same random
      world-event call sites as `little_girl.py`/`meteor.py` in
      `simple_server.py`. Note: awards item #143 (the full vial), but
      actually *using* it for the fountain-of-youth restore effect is
      the separate, still-unbuilt quest #9.
    - [DONE, found already implemented 7/22/26] `*AYF` — an ally "finds
      a gold sack" bonus event, once per session (`SPUR.MISC6.S:544-553`).
      This TODO entry was stale -- `ally_events/try_ally_find_gold()`
      already has the full mechanic (water-room guard, once-per-day
      gate, the `(roll*2)+50` gold formula, matching flavor text) and is
      wired into both `simple_server.py` movement call sites. No
      dedicated test file for it yet, though.
    - `pwr.ar` — Power Armor energized bonus (armor rating -> 150% "for
      this play session"), once per session (`SPUR.SUB.S:47-50`) --
      likely ties into quest #13 (Power Armor / Shield Recharge).
    - `AD*` — autoduel: marks the current duel challenge already
      processed, avoiding re-triggering the same autoduel resolution
      (`SPUR.MISC5.S:38-79`).
    - [DONE 8/5/26] `TR+` — the level-6 ship transporter has been used at
      least once this session; each *subsequent* attempt's malfunction
      odds get *worse*, not better, once this flag is set (`xz=xz-20`
      before the `xz<10` malfunction check, `SPUR.SHIP.S:386-390` --
      this entry previously said "20 points better," which the
      arithmetic contradicts; ported literally per
      `ship/transporter.py`'s own docstring rather than that stale
      paraphrase). Built as `ship/transporter.py`'s `_ONCE_TOKEN`.
    - [DONE 8/5/26] `*SS` — the Ship's Salvage Bay visited once per
      session ("the salvage computer does not respond" on a repeat
      visit, `SPUR.SHIP.S:461-463`). Built as `ship/salvage_bay.py`.
      Buys back only objects.json #146 "salvage parts" at price*40 gold.

  The Ship's Stores (SPUR.SHIP.S, level 6's own copy of the shop program)
  is now its own `ship/` package, reached from level 6 room 1's rc==2
  down-exit (`commands/movement.py`'s `_enter_ship_stores`, replacing an
  earlier miswiring where that exit fell into the regular Merchant
  Shoppe): `ship/main.py` (menu, reusing shoppe/bank.py and shoppe/
  main.py's Player List directly -- neither is ship-specific in this
  port), `ship/armory.py` (thin wrapper around shoppe/armory.py's new
  `item_ids` filter, restricted to energy weapons #58-60 and sci-fi
  armor #113-116 -- SPUR.SHIP.S's own narrower rack, vs. SPUR.SHOP.S's
  full catalog that the regular armory already generalized to), a
  General Store restocked to rations.json #70-75 (sci-fi rations like
  FORMULAE H2O, via shoppe/main.py's new `numbers` filter, instead of
  the regular shop's #1-10), `ship/salvage_bay.py`, `ship/ammo_locker.py`
  (energy-weapon ammo, objects.json #118-121, price*20), and
  `ship/transporter.py` (beams the player to another level's Merchant
  Shoppe, reusing the dungeon elevator's own combination as the access
  code). Wizard/Pawn Shop/Clan are disabled on the ship with SPUR's own
  in-theme refusal text rather than omitted from the menu.
- Difficulty toggle for `encounters/meteor.py`'s dodge math (Ryan): a
  server-config option to pick between master's numbers (currently used
  -- success on roll `<90`, Energy/Strength penalties -5% each) and the
  skip branch's harsher numbers (success on roll `<70`, Energy/Strength
  penalties -7% each). Not a stub-vs-complete situation -- both branches
  have a complete, working version of this mechanic, just two different
  balance passes -- so "pick one" isn't really resolvable by reading the
  source alone; a sysop-facing setting is the right call instead of
  guessing. Would follow config.py's existing SETTINGS_METADATA pattern
  (e.g. `meteor_difficulty: 'master' | 'skip'`, or expose the raw
  threshold/penalty numbers directly for finer control) and
  `encounters/meteor.py`'s constants (`_DODGE_SUCCESS_MAX`,
  `_ENERGY_PENALTY`, `_STR_PENALTY`) would read from it instead of being
  hardcoded. If this pattern recurs for other master/skip balance
  divergences, worth generalizing rather than one-off config keys per
  mechanic.

7/16/26:
- Guild HQ "view <guild> battle log" command (Ryan): there's currently
  no in-game way to read `run/server/battle.log` at all -- the Annex
  (where SPUR originally surfaced it) isn't built yet. Idea: a Guild HQ
  command that tails battle.log and filters to entries mentioning that
  guild's members (or possibly just entries tagged with a guild at
  write time, if that's cleaner than string-matching names after the
  fact). Would give players some in-game visibility into
  ally-training/death/duel history without needing shell access to the
  raw file.
- In-game mail system (Ryan): SPUR's LOOT (SPUR.MISC3.S:484-487) mails
  the victim when someone steals from them; this codebase has nothing
  resembling mail yet, so commands/loot.py skips that step and relies
  on battle.log as the only record. Worth building eventually --
  presumably a per-player mailbox (file or player-record field) with
  read/compose commands, and other mechanics (LOOT, maybe guild
  officer notices) could hook into it once it exists.
- [DONE 7/16/26] PETSCII `|` substitute character for the `|token|`/
  `||token||` mini-language (Ryan): `!` now works identically to `|` on
  PETSCII connections only -- `!red!`, `!tab:5!`, and the doubled-
  delimiter escape `!!red!!` all match their `|`-delimited equivalents
  one for one (`_PETSCII_TOKEN_RE`/`_TAB_TOKEN_RE_PETSCII` in
  formatting.py; `petscii_encode()`/`_expand_tab_tokens()` use them when
  the codec is `PETSCIICodec`). Deliberately not extended to ANSI/plain
  clients, since `!` is common in ordinary game text there ("Welcome,
  Alice!") in a way it isn't on a Commodore keyboard trying to avoid
  Shift+-. The 'help colors' topic (commands/help.py) now mentions `!`
  too, gated to PETSCII viewers only via the new `Help.petscii_notes`/
  `is_petscii` mechanism (mirrors the existing admin_notes/is_privileged
  gating).
  [UPDATED 10/7/26] `!` now works on **every** terminal (Ryan), so a
  Commodore player's `!red!` mail/posts/say render for ANSI and plain
  readers too -- but only around a real token name (markup_tokens.py's
  TOKEN_NAMES), which keeps ordinary text like "Wow!great!" untouched.
  One shared pattern (markup_tokens.TOKEN_RE) now serves formatting.py,
  table.py and menu_system.py; 'help colors' and '.h colors' explain `!`
  to everyone. Live check: tools/bot_bang_markup.py.
- Level 6 "Stardate" date format (Ryan): level 6's sci-fi theming (see
  books.json's "Stardate: 2163.5" flavor text) suggests its own date
  display should read as a Star Trek-style stardate (`yyyy.mm.dd`)
  rather than the normal PREFS date format. Natural hook point is the
  same system built for player-chosen date formats (`commands/prefs.py`'s
  `_DATE_FORMAT_PRESETS`, `formatting.format_player_datetime()`) --
  either a level-specific override when a player is on map_level 6, or
  a new selectable "Stardate" preset alongside the existing named ones.
  Not settled which; no code written yet.
- [DONE 7/16/26] GET should add some item value to silver in hand
  (Ryan): SPUR.MISC.S get.itm4 -- a treasure item (objects.json "type":
  "treasure") never occupies an inventory slot; getting one converts
  straight to `player.silver[IN_HAND]` instead, amount = the item's own
  price times a random multiplier that depends on which of COIN/
  DIAMOND/GOLD/SILVER/JEWEL its name contains (SPUR's own instr()
  chain). Gated on the curated "type" field rather than SPUR's raw
  substring match (Ryan's call), so lookalikes like "gold shield"
  (type: shield) or "gold coffin" (type: cursed) don't falsely convert.
  `commands/get.py`'s `_is_treasure()`/`_treasure_gold_multiplier()`/
  `_treasure_conversion()`; the item is marked picked_up via the same
  `remove_fn()`/`picked_up_items` mechanism every other static room
  item uses, so it can't be re-gotten for unlimited silver farming.
  Along the way, also ported the separate but related SPUR "cursed"
  item/weapon/food GET penalty (INT+HP damage, potentially fatal,
  unconditional regardless of prior EXAMINE) that was previously
  entirely unhandled -- `_is_cursed()`/`_cursed_penalty()` in the same
  file.
- GET UX pass (Ryan): three related changes to `commands/get.py`'s
  `GetCommand`, none implemented yet --
  1. `get all` should explicitly mean "pick up every item in the
     room" (currently unhandled -- `all` would just fail to match any
     item by that name and fall through to `_try_get_living`).
  2. `g` (bare, no args) should be its own shortcut for `get all`,
     distinct from bare `get` -- which should keep today's behavior
     of showing the numbered "You see: ..." menu and prompting for a
     choice rather than grabbing everything.
  3. When there's genuinely nothing to pick up, replace the current
     "There is nothing here to pick up." with "There is nothing here
     to GET here - you feel foolish." and subtract 1 Wisdom point --
     a real stat cost for trying to GET an empty room, not just flavor
     text. (No SPUR.MISC.S precedent found for this specific message/
     penalty -- treat as a new, Ryan-specified mechanic, not a port.)
- GET-a-monster/GET-a-player gaps (Ryan): comparing SPUR.MISC.S's
  get.b/get.plyr/ply.loc* against commands/get.py's _try_get_living()
  turned up three unported pieces --
  1. SPUR's md=2 "monster tracks" state (a monster that fled, leaving
     only trackable evidence -- "YOU HEAR LAUGHTER AS YOU TRY TO GET
     THE {name}") has no equivalent anywhere in TADA's monster model
     (checked combat/engine.py -- it only tracks a *player* fleeing
     combat, not a monster fleeing). Not just a GET gap: the
     underlying "monster fled and left tracks" room state doesn't
     exist yet, so this needs that groundwork first.
  2. SPUR's fd$ "MEAT" slot guard ("if not instr(\"MEAT\",fd$) then
     if md=1 print \"THE {monster} IS TOO MESSED UP TO GET!\"") sits
     right before the unconditional md=1 hack-to-steaks branch, and
     the two read as contradictory without more context on where
     fd$/md actually get set elsewhere in combat code -- needs tracing
     through the source before porting, not a guess.
  3. [DONE 7/16/26] STATUE handling: "GET STATUE" -> "THE STATUE IS
     MUCH TOO HEAVY!" (never added to inventory, never removed --
     permanent). First pass wrongly assumed a petrified player's statue
     needed its own persisted per-room registry (built one -- statues.py
     -- since combat/engine.py's _record_statue() only ever wrote a
     per-monster memorial *file*, not queryable room state). Checking
     the real SPUR source (SPUR.MAIN.S:386,532-536) showed that's not
     how it actually works: `#` in a monster's status string means it
     *can perform* petrification (renamed the flag from
     cast_turn_to_stone to `petrify` globally to make that clear), not
     that it has been turned to stone -- and the `statue` subroutine is
     triggered wherever a petrify-flagged monster is present (alive or
     dead, not charmed away), reading just the *first* line of that
     monster's own memorial file. Not a separate corpse/room-object
     system at all -- the same monster showing up elsewhere on the map
     shows the same statue there too. Deleted statues.py, added
     combat.engine.first_statue_victim() instead, wired into
     commands/get.py's _room_available_items()/_pick_up() (lists it,
     blocks pickup), simple_server.py's _describe_room() ("There is a
     statue of {victim} here!"), and commands/look.py's _examine_item()/
     commands/read.py's ReadCommand (both show "You inspect the statue
     of {victim}. At the base is a small brass plaque which reads,
     "Artist: {monster}."" for 'look statue'/'examine statue'/
     'read statue' -- Ryan's exact wording, not a SPUR port; SPUR's own
     exam.a line was just "It is made of stone, and is kind of ugly.").

7/17/26:
- Charm spell (Ryan): `spells/charm.py`'s CHARM POTION mechanic is only
  ever triggered by the potion right now -- SPUR's original `gs$="CHARM"`
  check also fires from a Charm spell, but this codebase has no general
  spell-casting system yet (no `cast` command, no targeting pipeline;
  `items.py`'s `Spell` dataclass is a data container only, nothing calls
  it). Once a real spell system exists, it should be able to trigger
  `spells/charm.py`'s same `try_charm_potion()`-equivalent effect against
  a targeted monster, rather than duplicating the charm logic.
- [DONE 7/22/26] `commands/teleport.py` should check for a monster in the room being
  left and react (Ryan): SPUR.MISC3.S's `cst.shop` label (the
  cast-a-teleport-spell flow, both branches -- skip's version is
  identical apart from dropping one colon):
  ```
  if mw then if instr(".",wy$) then if not instr(":",wy$) print\m$" CASTS 'FREEZE ADVENTURER' SPELL!":goto spl.fail
  i$=m$+" LOOKS PUZZLED AS YOU FADE FROM VIEW."
  if instr(":",wy$) i$="SENSORS ON:  "+m$+" GO NUTS AS YOU DEMATERIALIZE!"
  if mw print \i$:mw=0:mf=0:m$="":wy$=""
  ```
  If a normal monster is present when a teleport-type spell is cast, it
  "looks puzzled as you fade from view"; if mechanical (`:` in `wy$`),
  "SENSORS ON: X GO NUTS AS YOU DEMATERIALIZE!" instead. An immune-type
  monster (`.` in `wy$`, and not mechanical) can outright block the
  teleport by casting "FREEZE ADVENTURER" on the caster. This port's
  `commands/teleport.py` is currently the admin debug `#`/`teleport`
  command (not a player spell -- no spell-casting system exists yet,
  see this file's "Charm spell" entry above), but the same room-monster
  reaction would fit there once ported: check `game_map.get_room(...)
  .monster` for the room being left, and vary the flash message by the
  monster's `mechanical` flag. The "other players in the room see you
  vanish" half of this is already covered -- `_teleport()` already
  sends "X disappears in a flash of light" via `ctx.send_room()`.
- [DONE] Timezone/date-format preferences (Ryan): PREFS 'Z' (Timezone)
  and 'D' (Date Format) let each player choose how dates render
  (`commands/prefs.py`'s `_pick_timezone()`/`_pick_date_format()`,
  `formatting.format_player_datetime()`), stored on `ClientSettings`
  alongside the existing screen/border/return-key prefs. A new CONFIG/
  `setup/server_setup.py` setting (`server_timezone`) lets a sysop
  declare what zone the server's own naive timestamps represent, so
  PREFS' "Server Local" default means something concrete. Wired into
  `commands/connect.py`'s "You last connected on {date}" line so far;
  the other player-facing date displays (birthdays in editplayer.py/
  new_player.py, ban.py's suspension date) still use their own hardcoded
  formatting and are a follow-up to switch over to the same helper.

7/18/26:
- [DONE 7/22/26] text_editor.py: un-border command (Ryan): `.B` tags a
  line range with Border and inserts synthetic TOP/BOTTOM rule lines,
  but there's no inverse -- once boxed, always boxed (short of
  `.D`eleting the rule lines by hand, which leaves the content lines'
  `.border` still set). Should clear `.border` on the range's content
  lines and remove the matching TOP/BOTTOM markers. Built as `.U`
  (`_cmd_unborder`, right after `_cmd_border`) -- a marker is only
  removed once nothing on *either* side of the cleared range still
  needs it (un-boxing just the first or last line of a multi-line box
  leaves the rest of its outline in place, not just a middle-line
  partial clear). 7 new tests in `TestUnborder`
  (`tests/test_text_editor.py`).
- text_editor.py: justification of bordered lines (Ryan asked to look
  into this). Checked directly -- the box-then-justify order is already
  correct: `_render_buffer_lines()` applies each content Line's own
  `_justify_text()` at the box's *inner* width before handing the result
  to `formatting.make_box()`, so `.J c <range>` on a boxed line does
  center correctly (verified: `.j c 2` on a boxed "hi" renders
  `'│        hi        │'`). What actually reproduces "justification
  doesn't seem to take effect" is a separate, real gap: `.J <mode>` with
  *no* range doesn't touch the line(s) on screen at all -- per
  `_cmd_justify()`'s own design, no range means "set the default
  justification for lines typed from here on," not "apply to whatever
  I'm looking at." Typing `.j c` right after `.b`, expecting it to
  center the box just made, silently does nothing visible. Worth
  reconsidering that default -- e.g. falling back to `DefaultLineRange.
  LAST_LINE` (matching `.D`/`.E`'s own no-range behavior) instead of the
  future-lines-only interpretation -- but that's a real behavior change,
  not just a bugfix, so flagging here rather than changing unasked.

7/19/26:
- board.py: SIGs (Special Interest Groups) -- multiple named/gated boards
  instead of today's single global one (Ryan's idea; design below is my
  attempt to fill in the pieces he didn't get to before signing off for
  the night -- none of this is decided, just scoped for a future pass).
  - **Data model**: a SIG is `{id, name, description, gate}`, stored
    alongside threads (`run/server/board.json` gains a top-level `sigs`
    list; each thread gains a `sig_id` field). Today's single board
    becomes a default `sig_id=1 "General"` SIG on first load, so existing
    threads aren't orphaned -- a one-time migration in `load_board()`,
    same spirit as `news.py`'s old-format-body migration
    (`deserialize_lines()` accepting plain strings).
  - **Gate model**: `gate` is a small structured value, not just one
    flag -- something like `{"type": "open"}` / `{"type": "flag",
    "flag": "ADMIN"}` / `{"type": "flag", "flag": "DUNGEON_MASTER"}` /
    `{"type": "guild", "guild": "FIST"}` (checked against
    `player.guild`, `base_classes.Guild` -- FIST/SWORD/CLAW/OUTLAW/
    CIVILIAN, see `player.py:245`). A list of gates (any-match, i.e. OR)
    covers "Admins and Dungeon Masters both get in" without a combinator
    language. `_is_privileged()` in `commands/board.py` already exists
    for the Admin/DM check and generalizes easily; guild-gating is new.
  - **Who can create/edit a SIG**: Admin-only to start (creating a new
    SIG changes what every player sees in the top-level listing, so it's
    not a per-thread-author decision like `board post`'s anonymous
    toggle is) -- a `board sig new` / `board sig edit <id>` pair,
    prompting for name, description, and gate (probably a small menu:
    "[O]pen to everyone, [A]dmin only, [D]M only, [G]uild-specific" then
    a guild picker off `base_classes.Guild` for the last one). Whether a
    SIG's own *creator* (not necessarily an Admin, if this ever opens up
    to guild leaders) should be allowed to edit their own SIG is an open
    question -- starting Admin-only sidesteps it for now.
  - **Command surface changes**: bare `board` becomes a SIG picker (list
    of SIGs the player's gate check passes, like `whereat`'s privileged-
    viewer check pattern) rather than a straight thread listing; `board
    <sig>` lists threads within one SIG (SIGs the player's gate check
    fails are simply left off the picker, not shown-but-blocked).
    Existing verbs (`post`/`reply <id>`/`#delete <id>`) and listing-prompt
    commands (`rn`/`ld`) all need a SIG argument or a "current SIG"
    concept threaded through the session somehow -- unresolved which is
    better.
  - **`rn`/`ld` scope** (typed at the listing prompt): today's `command_settings.board.
    last_date` is a single global threshold. Per-SIG activity probably
    wants a per-SIG threshold instead (`last_date_by_sig: dict[str,
    str]` on `BoardSettings`) so reading all of "General" doesn't also
    silently mark a Dungeon-Master-only SIG's threads as read. Simpler
    alternative: keep one global threshold and accept that it's coarse --
    revisit once real usage shows whether that's actually annoying.
  - **Anonymous posting per-SIG**: should a strictly-gated SIG (Admin/DM
    only) even offer the anonymous option `board post` already asks
    every poster? Arguably not -- a small trusted-membership SIG is
    exactly where "who said this" matters most. Worth a per-SIG
    `allow_anonymous: bool` on the SIG record rather than a global
    on/off.
  - Not attempted at all yet: nothing has been coded for this, this is
    purely a scoped design note for whenever it's picked up.
- board.py: per-player default for the anonymous-posting prompt (Ryan,
  live testing) -- `board post`/`board reply <id>` currently always ask
  "Post anonymously? (y/N)" every single time (commands/board.py's
  `_ask_anonymous()`, commands/board_reply.py's own inline version).
  Add a persisted preference (a new field on `BoardSettings`, alongside
  `last_date`, e.g. `anonymous_mode: str = 'ask'`) with three settings:
  **[A]sk** (today's behavior, stays the default), **[Y]es** (always
  post anonymously, skip the prompt), **[N]o** (never anonymous, skip
  the prompt). Change it via `board #edit` (Ryan's call) -- a settings
  menu in the same `#`-prefixed control-word style as `page #haven`/
  `page #ignore`/`whereat #hide`, distinct from the main post/reply/
  read verbs -- natural home for `anonymous_mode` and, potentially,
  `ld`'s threshold too, though that's not decided. Not
  implemented yet.

7/22/26:
- Modular logon/logoff event system (Ryan): break the ad hoc pile of
  "things the server does at login" -- news display (`commands/connect.
  py`'s `_login_news_lines()`), tip of the day (`_login_tip_lines()`),
  the once_per_day daily reset (`_maybe_reset_once_per_day()`, just
  added), and an as-yet-unwritten birthday notification -- out of
  `commands/connect.py`'s login flow and into their own modules under
  `server/logon_events/` (mirroring `ally_events/`'s package-of-small-
  focused-modules pattern), with a matching `server/logoff_events/` for
  the quit/disconnect side (nothing lives there today; `commands/quit.py`
  and `Server._player_quit()` currently do everything inline). A sysop-
  facing toggle (`config.py`'s `SETTINGS_METADATA` pattern, matching the
  `meteor_difficulty` idea sketched under "7/15/26") would let each
  module be enabled/disabled independently, and potentially scheduled --
  Ryan mentioned running some only on certain weekdays or fixed days of
  the week (e.g. a weekly announcement, a Friday-only event) as one
  motivating use case beyond simple on/off. Not scoped in detail yet --
  open questions include the exact module interface (a `main(ctx,
  player)` entry point per module, auto-discovered the way
  `commands/`'s `discover()` finds command modules?), where the
  enable/disable + schedule config actually lives (per-module file?
  one central table?), and whether logon and logoff modules share a
  common base/interface or are independent package conventions that
  happen to mirror each other's directory layout.
- text_editor.py: `.T` Tagline, figlet-rendered, ANSI-only (Ryan): the
  module docstring already notes `.T` was "only a loose module-level
  function in the gist, never wired into either dispatch table" -- one
  possible direction for actually building it: type a short phrase, run
  it through `pyfiglet` (pure Python, no system dependency) to render
  it as ASCII-art, insert the result as new buffer lines. Gate this to
  ANSI/plain clients only (`ctx.player.client_settings.translation`,
  same check other ANSI-only features use) -- FIGlet's standard fonts
  render wide (60-100+ columns per line is easy for even a short
  phrase, across several lines), which doesn't fit this project's
  40-column PETSCII support at all; even restricted to ANSI, a narrow
  font (FIGlet ships `small`/`mini`/`term`) plus this codebase's
  existing line-width-awareness would still be needed for long phrases.
  Also worth deciding first: the old gist's "Tagline" sounds like a
  traditional one-line BBS catchphrase, not a multi-line ASCII banner --
  a figlet signature is a bigger scope change (more like a `.sig`-block
  generator) than whatever was originally sketched, so confirm that's
  actually the direction wanted before building. Not scoped/implemented
  at all yet.

7/23/26:
- Online PETSCII editor (Ryan): a real visual editor for `graphics/
  banner-petscii.txt`-style art files -- pick a PETSCII character/color
  from a palette, place it on a 40x25 (or other) grid, see it rendered
  as it would actually look on a Commodore screen, save back out to the
  `{glyph}`/`|token|` text format these files already use. Came up
  while hand-authoring a sword+"TADA" banner blind (no way to preview
  actual PETSCII glyph shapes from a text description alone) -- this
  session added the `{$xx}`/`{ddd}`/`{NAME}`/`{glyph:N}` raw-byte
  literal syntax (formatting.py's `_GLYPH_TOKEN_RE`/`petscii_encode()`,
  see `tests/client/test_petscii_glyph_tokens.py`) specifically to make
  hand-authoring these files in a plain text editor more practical, but
  a real visual/WYSIWYG tool (even a small local HTML page rendering
  the PETSCII character set faithfully) would remove the guesswork
  entirely. Not scoped or started -- open questions include whether
  it's a standalone local tool, a web page, or an in-game admin command
  that renders back over a real terminal connection.
- [DONE 7/23/26] While building the above: found that `terminal.py`'s
  `CommodoreGraphicsChars` had a real value collision -- `TOP_TEE` and
  `LEFT_TEE` were both `chr(178)`, which (per Python Enum semantics)
  made `LEFT_TEE` a silent *alias* of `TOP_TEE` rather than its own
  distinct byte value. Ryan corrected the real values: `TOP_TEE =
  chr(113)`, `LEFT_TEE = chr(115)`. `formatting._build_named_petscii_
  glyphs()` still keys off `CommodoreGraphicsChars.__members__` rather
  than plain iteration -- harmless now that the two are distinct, but
  worth keeping in case another collision creeps in later.

7/24/26:
- [DONE 7/24/26] `RoomFlag`'s `block_north`/`block_east`/`block_south`/
  `block_west` were mis-named (Ryan noticed: level 5 room 38 "The
  Desert" has `block_east` yet its east exit works fine, and nothing in
  the server ever actually checked these flags anyway). Traced the real
  mechanic in `SPUR.MAIN.S`'s `block.s`/`block.s1` (~lines 160-174):
  first pass wrongly concluded `dc$` (compared against the flagged
  letter) was never assigned anywhere -- a bash quoting bug in my own
  grep (`"dc\$"` in double quotes silently dropped the backslash, so
  grep searched for literal end-of-line `dc$` instead of the string
  `dc$`) produced a false negative. Corrected: `dc$` is SPUR's "last
  command" (repeated on bare `<Return>`, `SPUR.MAIN.S:66-78`), assigned
  constantly. With that fixed, the real semantics: `]N`/`]E`/`]S`/`]W`
  is an ALLOW override -- if the just-typed direction matches a
  `]`-flagged one, movement is treated as succeeding (skips the room's
  normal exit-existence check and the "Can't go there!" failure)
  instead of the reverse. It does NOT relocate the player, though: `cr`
  (current room) is only ever reassigned in `block.s1`'s own four
  direction lines, never on this bypass path -- it jumps straight to
  `travel1` with `cr` untouched, so the same room just gets
  redisplayed. `travel1` separately checks for a `+@N` boat/vehicle-
  launch marker (`RoomFlag.EXIT_DIRECTION_1-4`, already parsed but also
  unused in movement code) and prints "You get out of the BOAT/SPACE
  SUIT..." if that direction matches -- so in practice this reads as
  "you may attempt to leave a vehicle/water room this way without an
  error, even though there's nothing beyond it," not a real secret
  exit. Confirmed via `remotes/origin/skip`'s own copy of the same
  routine (`git show remotes/origin/skip:SPUR-code/SPUR.MAIN.S`): skip
  adds `a=0:if ep>1 a=1` / `...ep=ep-a:goto travel1` on the bypass path
  -- docking 1 point of `ep` when it fires. Correction (checked
  `programming-notes/spur-variables.md`): `ep` is experience points
  (resets each level-up), not energy -- confirms this is a deliberate
  "you tried, it cost you a hair of progress, but nothing happened"
  mechanic, not dead/vestigial code as first suspected.
  - Renamed `RoomFlag.BLOCK_MOVE_NORTH/EAST/SOUTH/WEST` ->
    `NO_ERROR_EXIT_NORTH/EAST/SOUTH/WEST` in
    `SPUR-data/level-2/tada_level_builder.py` (enum, `DIRECTION_FLAGS`,
    docstring example), renamed the matching string values in
    `level_5.json`/`level_6.json` (the only two levels that use them,
    93 and 100 occurrences respectively -- verified via `git diff` that
    only the flag strings changed, nothing else), and corrected
    `base_classes.py`'s `Room.flags` comment.
  - Not implemented: actual movement code still doesn't read these
    flags at all (matches today's behavior either way, since the real
    effect is "no error, no relocation" -- functionally invisible
    without also building the boat/vehicle-launch flavor-text system).
- [DONE 7/25/26] SPUR boat/vehicle-launch exit flavor text (scoped by
  the entry above): `SPUR.MAIN.S`'s `travel`/`block.s` area has an entire
  unported vehicle mechanic --  a `+@N` room marker (`RoomFlag.
  EXIT_DIRECTION_1-4`) pairs with a specific direction (`N=1`/`S=2`/
  `E=3`/`W=4`, guessing from `di`'s own numbering) and an item check
  (`xi$` -- instr("074,", xi$) for a boat, or on level 6 instr("122",
  xi$) for a spacesuit) to print "You shove the dinghy into the
  water.." / "You first put on the spacesuit" when the player attempts
  that exit, plus (level 6 only) a further check for a "Space Tracker"
  item (`instr("138",xi$)`) unlocking "The SPACE TRACKER powers up!
  (Giving galactic space coordinates)" flavor. `NO_ERROR_EXIT_*` (see
  above) is what lets the attempt succeed without an error in the first
  place. `xi$` confirmed via `programming-notes/spur-variables.md`
  (Ryan's recollection): it's the **player's own** inventory items
  ("xxx,yyy,zzz..." object numbers), distinct from `ai$` (ally
  inventory, same file) -- so the item check is "does the *player*
  personally have a boat/spacesuit item," not an ally's pack. None of
  this exists in TADA: no boat/vehicle inventory item concept tied to
  movement, no `xi$`-equivalent lookup (this port's own inventory is
  `Inventory`/`InventoryEntry` in `inventory.py`, not a raw object-
  number string, so "instr in xi$" becomes a real item-id membership
  check against `ctx.player`'s inventory, not a string search), no
  wiring between `RoomFlag.EXIT_DIRECTION_*` and the movement path at
  all today. Needs: deciding whether "the player owns a boat/spacesuit
  item" is the right gate or something else (a flag/ally/vehicle
  system), and actually wiring `NO_ERROR_EXIT_*` + `EXIT_DIRECTION_*`
  into the movement/travel code path (`simple_server.py`'s move
  handling).
  skip's branch additionally docks 1 experience point (`ep` ->
  `player.experience`) whenever the `NO_ERROR_EXIT_*` bypass fires --
  Ryan's call: left out (skip-branch-only, reads oddly out of context
  for "bumped into open space"), easy to add later if wanted.

  Built: `RoomFlag.EXIT_DIRECTION_*` renamed to `VEHICLE_EXIT_*`
  (item-gated, can abort the move) with a second sibling,
  `VEHICLE_DEPARTURE_*` (flavor-only, matches the *separate* `@@+N`
  token travel1 actually searches for -- not the same substring as
  `+@N`, confirmed both are real via the raw Msg text, not a parser
  bug). Only one live instance in the converted game: level 6's Air
  Lock (room 277, `VEHICLE_EXIT_WEST`) <-> Outer Space (room 276,
  `VEHICLE_DEPARTURE_EAST`) -- both rooms' raw `exit_e`/`exit_w` are `0`
  in the source, so this pair never actually worked as a connected
  passage even in the original game; added real east/west exits to
  finish it as a deliberate TADA completion, per Ryan's call. Item gate
  (`ctx.player.inventory.find(item_id=...)`, dinghy #74 pre-level-6 /
  spacesuit #122 on level 6+) plus a mount-dismount gate
  (`PlayerFlags.MOUNTED`, skip's `*MNT` check) live in
  `commands/movement.py`, matching the existing Ally Guild/Jake's
  Stable hardcoded-interception pattern already there; the flavor-only
  half and the `NO_ERROR_EXIT_*` bypass stayed in `simple_server.py`'s
  `_move()` since they need its own dest-resolution (hidden exits,
  rc/rt fallback) that isn't duplicated in movement.py. Along the way,
  found and fixed a much bigger version of the "GET treasure-converts
  everything" bug from the 7/16/26 entry: 22 unique/quest items
  (guild_hq's own `_LOCKER_FORBIDDEN` list -- ring, dinghy, spacesuit,
  key, tool kit, etc.), not just the 3 first noticed, were mistakenly
  `"type": "treasure"` in `objects.json`, silently converting every one
  of them to a few silver coins on GET instead of ever letting a player
  carry them. Retyped to `"misc"`.

  Also built the tool-kit repair chain this unlocked (`SPUR.USE.S`'s
  `tool` label, ~lines 58-70, traced from source): USE-ing the tool kit
  (#133, never consumed) repairs a broken spacesuit (#134) + spacesuit
  parts (#135) into a spacesuit (#122), and/or a broken communicator
  (#141) into a communicator (#66), independently in the same use.
  Found two more treasure-typed items this depended on (#66/#141, not
  on `_LOCKER_FORBIDDEN` -- confirmed genuinely absent from the real
  `SPUR.GUILD.S drp.a` check too, so no change needed there) and fixed
  those the same way. `commands/use.py`'s `_use_tool_kit()`/
  `_craft_item()`/`_consume_one()`.

  27 + 10 new tests across `tests/movement/`, `tests/commands/
  test_use_tool_kit.py`, and `tests/test_objects_json_key_items.py`,
  including a full end-to-end walk through the real airlock via
  `MoveCommand`.

  [DONE 7/25/26] The actual communicator USE mechanic (`SPUR.USE.S`'s
  `comm`/`malfunction` labels, ~lines 128-140 and 221-232 -- Ryan asked
  for this specifically once the repair chain above existed): USE-ing a
  working communicator (#66) "beams" you to level 6 room 1, gated by a
  1-10 roll with an escalating malfunction risk -- a flat ~10% (roll==3)
  the first time, ~40% (roll<5 or ==3) every attempt after, once the
  once_per_day `CM*` token is set (set unconditionally as soon as the
  player reaches the confirm prompt, even if they then cancel -- matches
  SPUR's own `ys$=ys$+"CM*"` placement, *before* the `input` line). A
  malfunction swaps the communicator back to a broken communicator
  (#141, fixable again via the tool kit) and teleports to a random
  level/room instead of level 6 room 1. Also found and ported a third,
  previously-undocumented room flag while tracing this: `RoomFlag.
  NO_COMM_SIGNAL` (raw `FR` token, not in `programming-notes/
  file-formats.txt` at all -- makes the communicator say "only static")
  turned out to be exclusively a level 6 "Land of Oz" sub-zone marker
  (Dark Woods/Witches Coven/Emerald City/Yellow Brick Road/Chamber Of
  Oz -- 99 rooms, confirmed via the raw Msg text absent from every other
  level) -- the same sub-zone Ryan's own hot-air-balloon `can_fly` TODO
  (`base_classes.py`, see the entry right below) is about. Parsed in
  `convert_from_gbbs_tool.py`,
  surgically patched into `level_6.json`'s 99 affected rooms (verified
  via diff that only flag values changed). SPUR's own ASCII "[]
  MALFUNCTION []" typewriter/erase terminal animation isn't ported --
  this codebase has no raw-keystroke-timing transport to reproduce it
  with, and it carries no gameplay meaning to preserve; a single plain
  flavor line stands in for it. `commands/use.py`'s
  `_use_communicator()`/`_communicator_malfunction()`. 12 new tests in
  `tests/commands/test_use_communicator.py`, including two against the
  real level 6 data confirming the Dark Woods flag.
- `can_fly` should bypass the dinghy/spacesuit requirement entirely
  (Ryan, clarifying `base_classes.py`'s `can_fly` docstring): the whole
  point of `can_fly` -- whether from being a Pixie, riding a Pegasus, or
  (once built) wearing a *fixed* spacesuit -- is that a solo flying
  character can cross water/vacuum without needing a dinghy/spacesuit
  item at all. But it's party-wide, not just the player: if *any* other
  party member (a horse, a non-flying ally) can't also fly, the whole
  group still needs the real boat/spacesuit, since they're crossing
  together. Also the Land of Oz hot-air-balloon (same docstring,
  forward-looking note, not built) would grant `can_fly` the same way.
  FLY (`commands/fly.py`, 12/31/26) covers Pixies walking around and
  scenery: each party member goes their own way there (`flight.py`). The
  dinghy/spacesuit side isn't wired up yet:
  - `commands/movement.py`'s `_check_vehicle_exit_gate()` (this
    session's `VEHICLE_EXIT_*` work, level 6's Air Lock) would be the
    natural hook -- if the player (and party) can fly, skip the item
    check and departure flavor entirely rather than requiring a
    dinghy/spacesuit.
  - `can_fly` only exists on `BaseCharacterRace` today (race-level,
    Pixie only) -- there's no player-level resolution accounting for
    "currently mounted on a Pegasus" or "currently wearing a fixed
    spacesuit," and no equivalent concept on `bar/ally_data.py`'s
    `Ally` class at all (would need a new `AllyFlags` value, or a
    similar per-ally boolean, to know whether a given party member can
    keep up in the air).
  - The hot-air-balloon item/room feature itself doesn't exist anywhere
    -- the level 6 Oz sub-zone (99 rooms, see the `RoomFlag.
    NO_COMM_SIGNAL` entry above for how it was mapped) would be the
    natural place to add it.
- `commands/use.py`'s ring-of-invisibility toggle (~lines 437-451) reads
  and writes a plain `player.ring_worn` boolean attribute instead of
  `PlayerFlags.RING_WORN` (Ryan noticed while reading it). `PlayerFlags.
  RING_WORN` already exists (`flags.py:50`, registered in the flag
  display table at `flags.py:93`) and `commands/editplayer.py:889`
  already uses it for the admin flag-toggle menu -- so today there are
  two separate sources of truth for the same conceptual state: an admin
  toggling "Ring worn" via editplayer's flags menu doesn't affect what
  USE reads, and vice versa. Fix: switch `commands/use.py` to
  `ctx.player.query_flag(PlayerFlags.RING_WORN)`/`set_flag`/`clear_flag`
  instead of the bespoke attribute; check whether `player.ring_worn`
  (`player.py:308`) can then be removed entirely or whether anything
  else (save-file back-compat?) still depends on it existing.

7/25/26:
- board.py: add a "[F]reeze" toggle option at the end-of-bulletin prompt
  (`commands/board_reply.py`'s `read_thread_interactive()` menu, Ryan).
  Freezing a thread prevents/allows further replies from being posted to
  it. Gate who can toggle it the same way `commands/board.py`'s existing
  `_is_privileged()` check already gates anonymous-author reveal: the
  thread's original author, or a privileged (Admin/DM) player. Not
  scoped further yet -- open questions include where the frozen flag
  lives on the thread dict (a new `frozen: bool` field alongside
  `replies`/`anonymous`?), what `_reply()`/`_reply_with_quote()`/the
  recovery path in `commands/edit.py` should do when someone tries to
  reply to a frozen thread (reject up front before any prompting, most
  likely), and how frozen state should read in the thread listing/header
  (a `MessageHeader` line, e.g. "Frozen: Yes", or just an indicator next
  to the title in `board`'s listing). Not implemented -- noted here per
  Ryan's request, not built yet.

7/27/26:
- Online PETSCII editor (continues the 7/23/26 entry above, its "in-game
  admin command" option): Phase 1 (single-editor, no live multi-viewer
  sync -- explicitly deferred) implemented. Server side has full unit
  test coverage (3227/3227 suite green). Client side: split into a
  resident program plus loadable overlay modules for the first time
  (Ryan's call, so tada-client.asm doesn't grow indefinitely) -- see
  `assembly-language/client/CLIENT_MECHANICS.md`'s "Loadable overlay
  modules" section for the `OVERLAY_BUF`/jump-table mechanism, and
  `petscii_editor.asm` for the actual editor (GETIN-driven cursor
  movement, C64 color-key codes select cell color, F1 saves/uploads,
  RUN/STOP cancels with no upload at all -- the server command just
  times out after 15 minutes, since there's no clean cancel signal yet).
  Server: `server/petscii_editor/` (`canvas.py`'s Canvas model + wire
  format + `{$xx}`/`|token|` `render_lines()`, `store.py`'s
  `[tokenized]`/`[raw_petscii]` header-tagged file storage),
  `commands/banner_edit.py` (`banner edit <name>` / `banner list`,
  admin-only), `banner.py` now delegates its loading to
  `petscii_editor.store.load()`.

  **Verified live this session** (VICE remote monitor, scripted against
  the real assembled `.prg`s and a real c1541-built disk -- not just
  "assembles clean"): the actual `load_petscii_editor` KERNAL LOAD
  sequence successfully finds and loads the real `petscii_editor.prg`
  to `OVERLAY_BUF` ($2000) from a real disk image, confirmed by reading
  the loaded bytes back out of C64 memory and matching them against the
  module's own known code. This caught and fixed a real bug along the
  way: `petscii_editor_filename` originally used `ascii "PETSCII.ED"`
  (plain ASCII bytes, $41-$5A range for the letters), which LOAD
  rejected with KERNAL error $04 (FILE NOT FOUND) even though it
  displays identically to a human -- a real C64 disk directory stores
  uppercase letters in the $C1-$DA ("shifted key") range, not $41-$5A.
  Fixed with c64list's `{alpha:alt}` directive around the `ascii` line
  (confirmed via the real c64list manual's "Mixed character case
  support" section, which documents this exact $41-lowercase/$C1-
  uppercase split for the alternate charset) -- tightly scoped and reset
  with `{alpha:normal}` right after, since it would otherwise also
  re-encode `hex_digits`/`status_msg` further down in the same file,
  which must stay plain ASCII (see that label's own comment in `tada-
  client.asm`). `Makefile`'s `make d64` target uses `c1541` (native,
  part of VICE -- no wine/wine32
  dependency, switched from an initial attempt using c64list's own
  `-d64` flag, which was blocked by a missing wine32 install in this
  session's sandbox) with the same case convention now confirmed
  correct (uppercase-typed `-write` destination name -> $C1-$DA bytes).

  **UPDATE, same day, interactive editing now also verified live**:
  Ryan ran a real (non-`-console`) VICE session on a real X display and
  drove the editor by hand, catching a real bug immediately -- F1
  printed "d" instead of saving. Root cause: `edit_loop`'s key-
  recognition chain was a `cmp #code / beq handler` per key, and several
  handlers (`edit_save`, `edit_cancel`, `key_delete`) had drifted more
  than the 6502's +/-127-byte branch range away as the file grew.
  c64list assembled this with 0 errors/warnings regardless -- it does
  NOT validate branch range, silently producing a wrong offset instead
  of erroring. Fixed with a table-driven dispatch (`editor_keys` +
  `dispatch_editor_key`), the same self-modified-`jmp` idiom `tada-
  client.asm`'s `irq_dispatch_next` already uses (a `jmp` has no range
  limit); `EDITOR_KEYS_END = * - editor_keys` (Ryan's suggestion) keeps
  the table length from ever desyncing from a hand-maintained count.
  Also fixed: `load_petscii_editor` now actually checks `KERNAL_LOAD`'s
  carry/error return (Ryan caught this too) instead of unconditionally
  jumping to `OVERLAY_BUF` on any outcome. Re-verified with a full clean
  round trip: login -> `banner edit test2` -> typed "TEST SAVE FIX" ->
  F1 -> `Banner "test2" saved.` -> byte-verified saved content matches
  exactly. Also caught in the same pass: `petscii_editor/store.py`'s
  `CANVASES_DIR` was wrongly placed under the source tree
  (`server/petscii_editor/canvases/`) instead of `run/server/
  petscii_canvases/` (this codebase's actual convention for runtime
  data, gitignored) -- fixed before committing.

  What made live scripted testing hard, for whoever does more of it:
  VICE's remote monitor pauses CPU execution for the entire duration a
  client socket stays connected -- confirmed via the STOPWATCH cycle
  counter not advancing at all across repeated checks in one connection,
  and it stays paused across disconnects too, until an explicit `x`
  (resume) is sent -- `quit` instead fully terminates the emulator.
  `-fs8 "."` (host-filesystem passthrough) also turned out to only
  expose the `-autostart` target file, not the rest of the directory --
  switched to a real `-8 tada-client.d64` disk image instead, which
  doesn't have this problem. The monitor's own `keybuf "..."` command
  (not the `-keybuf` startup flag) literally injects the surrounding
  quote characters as real keystrokes -- this client's `"` is a
  say-shortcut, so a naive `keybuf "banner edit test\r"` actually typed
  `"banner edit test` and got interpreted as chat. Landed on: poke
  characters directly into the KERNAL keyboard buffer ($0277-$0280,
  count at $c6, 10 bytes max per chunk) from a short-lived connection
  that ends with `x`, then let real wall-clock time pass with no
  connection open before checking/continuing -- reliable once chunks are
  kept small and each connection resumes before closing.

  Known rough edges/open questions before calling this fully done: (1)
  the PETSCII->screen-code conversion table (`petscii_to_screen`) is a
  standard piecewise mapping typed from memory, not verified against a
  real character ROM -- confirmed only that typed characters round-trip
  correctly to the server, not that every glyph *looks* right while
  editing; (2) the cursor is drawn/undrawn by re-deriving the screen
  code from `CHAR_BUF` and re-poking it with/without the `$80` reverse
  bit, redrawn only on move -- Ryan's suggestion for later: just `EOR
  $80` whatever's already in screen RAM in place, which would also make
  a real timed blink (matching `tada-client.asm`'s own existing
  `cursor_show`/`cursor_hide` pattern) straightforward to add. Ryan also
  floated pairing this with a status line at the bottom of the editor
  screen (cursor x/y, current color, etc) -- the same "loop over N
  bytes, `eor #$80`" idiom generalizes directly to inverting a whole
  status row for a heading/highlight effect (c64list's own manual has a
  minimal worked example: `ldx #39 / @Loop: lda $0400,x / eor #$80 / sta
  $0400,x / dex / bpl <@Loop / rts` inverts the top screen row). Neither
  the blink nor the status line is built yet -- noted here, not started;
  (3)
  RUN/STOP-cancel leaving the server command hanging for up to 15
  minutes is a known limitation, not a bug -- a real cancel byte from
  the client would be the proper fix; (4) no live multi-viewer
  collaboration yet (phase 2, deferred by design) and no room-picture
  canvases yet (also phase 2/3); (5) `banner.py`'s two on-disk banner
  files (`graphics/banner.ans`, `graphics/banner-petscii.txt`) still use
  the old untagged/legacy `[tokenized]`-equivalent format -- nobody has
  actually re-saved either through the new editor yet.

- CTRL-H help overlay (Ryan's request, same session): `petscii_editor.
  asm` gained a help screen -- backs up the real `SCREEN_RAM`/
  `COLOR_RAM` (not `CHAR_BUF`/`COLOR_BUF`, so the canvas being edited is
  untouched), paints a static 6-line help screen, waits for back-arrow,
  restores exactly what was there before. Added as a new `editor_keys`
  table entry (`key_help`), so it got the out-of-range-branch fix above
  for free rather than risking a repeat. Also added two genuinely
  reusable general-purpose routines (unlike the file's other bulk-copy
  helpers, which each do a byte-by-byte *transform* and so are written
  out individually): `copy_1000` (plain 1000-byte copy, any source/dest)
  and `fill_1000` (fill 1000 bytes with one value), plus `poke_line` (a
  fixed 40-byte line copy, no page-crossing trick needed) and
  `draw_help_screen` for painting the actual text. Help line text uses
  `{alpha:poke}` (from the c64list manual excerpt Ryan shared) to get
  real screen POKE codes directly from plain-case `ascii` strings,
  reset to `{alpha:normal}` right after (same scoping discipline as
  `petscii_editor_filename`'s `{alpha:alt}` in `tada-client.asm`).

  **Verified live, both guessed key codes correct on the first try**:
  `HELP_KEY = $08` (CTRL-H) and `HELP_EXIT_KEY = $5f` (back-arrow) both
  worked exactly as guessed -- unlike F1 earlier this session, which
  needed a real fix, not just a lucky guess. Confirmed via VICE monitor
  keyboard-buffer injection: help screen displays correctly (all 6
  lines), back-arrow restores the exact prior screen content and cursor
  position, and normal editing (typing) continues to work correctly
  afterward. Not yet tested: pressing CTRL-H *while* the color-select or
  save/cancel flow is mid-flight, and real physical-keyboard CTRL-H
  (this was tested via direct byte injection, not an actual key
  combination through VICE's keymap -- see [[reference_vice_monitor_testing]]
  for why that's the more reliable test method, but it does mean a real
  keyboard's CTRL-H hasn't been confirmed to send $08 in this specific
  keymap, only that $08 itself does the right thing once received).

7/29/26:
- Mount combat (Ryan, deferred): `combat/resolution.py`'s `ally_attacks()`
  now actually rolls against the ally's own `to_hit` (see this session's
  work making `Ally.to_hit` more than a cosmetic `stat` display value),
  which as a side effect means a MOUNT ally (`combat/engine.py:571`
  creates horses with `to_hit=0`) now essentially never lands a hit,
  since it's never explicitly excluded from `combat/engine.py`'s
  `_ally_swings()` attack loop. Left as-is rather than special-cased,
  because Ryan wants to build real mount-combat mechanics rather than
  just skip mounts from attacking:
  - Jake's Stable training (`street/jakes.py`'s `_train_horse()` already
    exists as a purchasable service) could raise a mount's `to_hit`/
    combat stats, giving `to_hit=0` an actual reason to exist (an
    untrained horse) instead of being a dead value.
  - Barding/horse armor: a defense bonus item slot for mounts, separate
    from the rider's own armor -- would need its own flag/field on
    `Ally` (nothing like this exists yet) and a shop to sell it from
    (Jake's Stable, `street/jakes.py`, is the natural fit, alongside
    training).
  - Height differential: a mounted player sits higher up, so against
    small/short/swift-sized monsters (see `combat/resolution.py`'s
    module docstring, `ma`'s "1=huge ... 7=swift" scale) they should
    have an extra miss chance from "swinging over the monster's head" --
    Ryan's idea, not a ported SPUR mechanic (SPUR's `p.a1`/mount code
    doesn't do this; Jake's Stable, `street/jakes.py`, is the natural
    home for the mount-purchase/training side of this, not because the
    miss-chance calculation belongs there too -- that's a combat-time
    check). Melee-only: firing a bow or an energy weapon from horseback
    doesn't have a "swing over the target's head" failure mode the way
    a hack/slash or poke/jab weapon does, so this modifier should key
    off the weapon's `WeaponClass` (see `player_attacks()`'s `wa`
    class-integer handling) and skip projectile/energy weapons
    entirely. Would need `is_mounted` plumbed into `player_attacks()`
    (it already takes `is_mounted` for the charge-bonus check) cross-
    referenced against the monster's size rating to add a miss modifier
    for melee weapon classes only.

7/30/26:
- Stat-dict migration (Ryan, deferred): the ring-of-invisibility work
  (`commands/wear.py`, `survival.py`'s per-move drain,
  `encounters/ringwraith.py`'s stat floors) reads/writes
  `player.stats` directly (`stats.get('Constitution', 10)`,
  `stats['Constitution'] -= 2`) instead of going through
  `player.get_stat(PlayerStat.CON)` / `player.set_stat(ctx, PlayerStat.CON,
  adj, verbose=...)` (`player.py:537`/`884`) -- those already exist and
  `set_stat()` already has the "You feel weaker/stronger." messaging
  (`STAT_DATA[stat]['phrases']`), just gated oddly (`if not self.is_expert
  or not verbose`, probably should be `and`) and requires a `ctx` to send
  through. Worth migrating the direct-dict call sites (these new ones,
  plus whatever older code still does it) over to `get_stat()`/`set_stat()`
  once `set_stat()` is straightened out -- fix the is_expert/verbose gate
  logic, make sure it actually `await`s `ctx.send(...)` (currently
  unawaited), and confirm `get_stat()` is safe to call with a stat key
  that isn't in `self.stats` yet (currently logs a warning and returns
  `None` rather than a sane default) before anything depends on it.

7/30/26:
- Abandoned church on level 8 (Ryan's own map design, not yet merged/
  built): every in-game Sunday, a service happens there with ghostly
  parishoners and a priest. GOOD natural-alignment players who show up
  get some stat bonus; EVIL natural-alignment players get a penalty --
  "The priest fixes his eyes on you and clutches a holy cross, intoning
  holy words... you feel a shock to your system and..." (exact
  mechanical result TBD -- likely a timed buff/debuff if
  `combat/engine.py` already has a buff/debuff-timer system to hang it
  off of; NEUTRAL alignment presumably just gets flavor text and no
  mechanical effect). Keys off natural alignment specifically (fixed at
  creation), not current/mutable alignment, so it can't be gamed.

  This needs an actual in-game calendar to hang "every Sunday" off of,
  which doesn't exist in the live server yet -- but `future/main.py`
  already has a working prototype (`GameClock`, `future/main.py:44`)
  built on the real `astral` PyPI package (`from astral import
  LocationInfo, sun, moon`, `future/main.py:6`) that was never ported
  into `simple_server.py`/`survival.py`. It already has:
  - Seasons (`get_current_season()`, `future/main.py:146`) and a
    fixed-time/wall-clock toggle for testing.
  - Sun-position-aware room flavor text (`get_detailed_solar_description()`,
    `future/main.py:188`) plumbed into `Room.get_full_description()`
    (`future/main.py:469`) via a `has_window` attribute (`Room.__init__`,
    `future/main.py:423`) -- rooms with `has_window=True` show what's
    visible through the window, outdoor rooms show the sky directly.
  - Real moon-phase names via `astral.moon.phase()`
    (`get_moon_phase_description()`, `future/main.py:217`) -- worth
    swapping to Farmer's-Almanac-style phase names (Waxing Crescent,
    Full/Harvest Moon, etc.) per Ryan's request instead of/alongside
    the current plain phase descriptions.

  Porting this forward, plus extending it, would give the church scene
  a real trigger and open the door to other calendar-driven content:
  - Festivals/seasonal events -- something for players to do besides
    fight, tied to season or specific calendar dates.
  - Day/night scenery beyond the window-sun link already prototyped:
    sconces with flickering torches lit at night, moonlight (phase-
    aware) through the cathedral's window at night, sunlight through it
    by day.
  - `astral.sun`/`astral.moon` need a real latitude/longitude to
    compute actual sunrise/sunset/moon-phase timing (not just a time
    zone) -- would need a server-setup option to configure the server's
    "in-world" lat/long so day length and moon phases track a real
    location instead of a fixed/generic cycle.

- Nightly maintenance routine to rotate logs (Ryan, ops/no SPUR
  precedent -- this is a modern-ops concern, not a port). `battle.log`
  (`net_common.append_battle_log()`, `net_common.py:31`, appended to by
  `combat/engine.py`, `combat/duel.py`'s new grovel path, `victory.py`,
  etc.) and whatever `_append_capture_log()` writes
  (`net_common.py:37`'s docstring mentions it but the actual function
  wasn't found in this pass -- worth locating) both just grow forever
  under `run/server/` with no rotation/truncation today. No scheduler
  exists anywhere in the server (`simple_server.py` has no
  cron/periodic-task runner -- confirmed no `nightly`/`maintenance`/
  `periodic` hits outside the unrelated Dwarf relocation-timer comment)
  to hang a nightly job off of, so this needs both the job itself and
  someplace to run it from -- e.g. size- or date-based rotation
  (`battle.log` -> `battle.log.1`, gzip older ones, or just truncate
  past N days) plus a minimal always-on scheduler task if the server
  doesn't already have a good hook for "run this once every 24h".

7/31/26:
- Guild HQ standings menu (Ryan): standing in a guild's HQ room
  (`RoomAlignment.HQ`, `base_classes.py:403`) should surface a menu
  option to view that guild's standings -- both (1) player win/loss
  ratios against other guilds (per-player, not currently tracked
  anywhere -- `guild_standings.py` only tallies guild-vs-guild
  aggregate wins/losses, not individual player records) and (2) guild
  squares in their favor (turf capture counts -- `room_alignment.py`,
  added 7/31/26, persists captures per-level in
  `run/server/room_alignment_level_<N>.json`, but nothing currently
  aggregates "how many rooms does each guild currently hold" from
  those files or the live `Room.alignment` values across the loaded
  map). Needs: a per-player win/loss stat (new field or derived from
  `kill_log`-style per-duel record), a "count rooms by current
  alignment across all levels" query (walk `game_map.levels`, tally by
  `RoomAlignment`), and a menu command gated on the player's current
  room being their own guild's HQ (`player.guild` matching whichever
  guild owns that HQ -- HQ rooms don't currently record *which* guild
  they belong to as distinct data, just the single `RoomAlignment.HQ`
  value, so may need a way to know a given HQ room's owning guild,
  e.g. from the room name/level data or a small static mapping).

- [DONE 9/24/26, branch feature/follow-me] FOLLOW ME + STAY ported as a
  hybrid (Ryan's call): online guildmates follow live via
  `guild_follow.bring_followers()` from `_move()`; logged-off guildmates
  parked in the room are carried (session-only `carried_followers`) and
  dropped off by STAY or automatically on logoff (SPUR's LOGON.STAY),
  with the one-shot "You followed <name>" login notice. Correction to
  the scoping below: SPUR's `come` recruited *logged-off* characters
  (single-user BBS), not online ones. Still open:
  - come.e unconscious-carry case (helper follower/ally with >10 HP,
    one body max) -- unconscious candidates are just refused for now.
  - Guild-leader verification gate (`flag(3)+flag(6)+flag(13)=0`, "You
    must be verified by your guild leader first..") -- no such
    verification step exists in the port yet.
  - stay.a's `#!` / `<<` `lo$` room markers (meaning unidentified);
    other-guild turf, '+' free-fire and `@@` water/vacuum are ported.
  - Followers only come along on normal map exits (`_move()`); special
    exits (bar, shoppe, guild HQ, Allys Guild) and teleports leave live
    followers behind (they "lose track" on the leader's next move).
  - EditPlayer entry for the new persisted `followed_leader_name` field
    (one-shot "You followed <name>" login notice, cleared once shown) --
    Ryan, 9/24/26: add later, not needed yet. Decide which
    `commands/editplayer.py` menu it belongs in.
  Original scoping notes, kept for history:
- FOLLOW ME command (scoping only, not started -- see `commands/
  follow.py`'s `FOLLOW`/`FL`, already built, which is only half of this:
  the personal opt-in flag, `PlayerFlags.GUILD_FOLLOW_MODE`). SPUR's
  actual recruiting command is a *separate* token, `"FOLLOW ME"`
  (`SPUR.MISC5.S`'s `come` label -- current `SPUR-code/SPUR.MISC5.S` in
  this repo is truncated; the fuller copy is on the `skip` git branch,
  same filename, `git cat-file -p <blob>` to read it since `git grep`/
  `ls-tree` don't resolve paths against that ref directly from a
  subdirectory checkout -- use the blob hash from `git cat-file -p
  <tree>` instead). `come` lets a guild leader recruit *other online
  players* standing in the same room as traveling companions, gated on:
  guild membership (`vv<3` check), the leader being verified by their
  guild leader (`flag(3)+flag(6)+flag(13)=0` check), same-guild
  membership on the recruit's side, and the target's own `FL`/Guild
  Follow flag being on (`mid$(xx$,10,1)="1"`) -- unconsenting targets
  get "`<name>` doesn't want to follow.." instead. Unconscious targets
  route through a separate carry sub-case weighing allies' Strength.
  Recruits get folded into the same ally-storage slots (`ta$`/`tb$`/
  `tc$`/`td$`/`te$`/`th$`) SPUR uses for NPC companions.

  Ryan also recalls (2026-07-31) a login-time message -- "You followed
  `<name>` here." -- shown if Guild Follow is on and the player's room
  changed since their last logout; this matches `commands/connect.py`'s
  existing TODO comment (~line 516) already flagging this exact string
  as unimplemented, pending "storing the guild-follow leader name in
  player/misc data." Needs a persisted "who last led me here" field
  (leader name + maybe the room/time of the follow) checked against
  current room at login.

  TADA infrastructure already in place to build on:
  - `PlayerFlags.GUILD_FOLLOW_MODE` (`flags.py`) -- the consent flag,
    already toggleable via `commands/follow.py` and EditPlayer.
  - `server/party.py`'s `Party` container (`player.party`) already
    tolerates non-`Ally` members structurally -- `to_json()`/
    `from_json()` special-case a `'player'` member type, though on
    reload it currently *drops* Player members ("they rejoin when they
    log back in") rather than persisting them, and `bar/allies.py`'s
    `owned_allies()`/`purchased_allies()` filter down to
    `isinstance(m, Ally)` so ally-specific code already ignores
    Player-type members rather than choking on them.

  What's actually missing (real new work, not just wiring):
  - No live leader->follower(s) link between connected `ctx`s exists
    anywhere -- would need something like `combat/engine.py`'s
    `_room_ctxs` (enumerates all `GameContext`s in a room) to resolve
    follower `ctx`s from a leader's recruit list.
  - `commands/movement.py`'s `MoveCommand`/`simple_server.py`'s
    `_move()` only mutate the *single* moving `ctx.client.room`/
    `player.map_level` -- no hook exists to relocate other ctxs and
    re-run their room display when the leader moves. This is the
    biggest chunk of new plumbing.
  - The room-scan-for-eligible-recruits + Y/N recruit prompt (`come`'s
    core loop) has no existing analog to reuse; would be new code in
    the shape of `commands/follow.py` or a new `commands/come.py`.
  - The unconscious-carry sub-case (weighing allies' Strength to see if
    they can help carry a downed body) has no existing equivalent
    either -- lower priority, could ship without it first.

- [DONE 8/8/26] Login-time "<armor> is readied." line, the armor-side
  counterpart to the shield "<name> is readied." line. Unblocked by
  adding `player.active_armor_id` (mirrors `active_shield_id`), set by
  every `commands/wear.py` armor-equip path; `_login_equipment_lines()`
  now emits a line for both shield and armor.
  - Still open: the `{, and gauntlets}` clause implies a *second* armor
    slot (a body armor + a hands/gauntlets slot), which doesn't exist in
    the data model -- `active_armor_id` is a single id, same one-slot
    shape as `active_shield_id`. A real second slot still needs the
    fuller per-item armor model tracked in `project_armor_shield_redesign`
    memory (5 worn slots, armor_class, Size gating).

- Thought (7/31/26, Ryan): add a "helmet" armor item type for additional
  protection -- a third worn-armor slot alongside body armor and
  gauntlets (see the login-line TODO just above). Not scoped past the
  idea stage; would ride on the same per-item armor model rework.

- [DONE 8/8/26] Per-item armor/shield durability: `player.armor`/
  `player.shield` are no longer a free-standing flat rating -- they're a
  derived mirror of the actually-equipped item's own `.condition`
  (`player.py`'s `equipped_entry()`/`refresh_equipped_rating()`).
  WEAR/USE now equip non-consumingly (swap on re-equip, take it back off
  with the new `commands/unwear.py`); combat degradation
  (`combat/engine.py`, `combat/duel.py`) writes to the equipped item and
  removes it from inventory when destroyed; the armory
  (`shoppe/armory.py`) and starting equipment
  (`commands/new_player.py`/`starting_equipment.py`'s new
  `STARTER_ARMOR_ITEM_NUMBER`) both hand over a real, fresh item instead
  of a bare number; `editplayer`'s Armor/Shield submenu edits the
  equipped item's condition instead of a flat field; ENCHANT ARMOR/SHIELD
  (`commands/cast.py`) targets the item too. `INV` tags the worn entry
  with `[N% left]`.
  - Still open, deliberately out of scope for this pass (per Ryan,
    2026-08-08): the tep.lbl-style **5-worn-slot** system (body armor,
    shield, gauntlets, helmet, +1), `armor_class`, weight, and
    `base_classes.Size` gating (a `Size.TINY` Pixie can't wield a
    `Size.HUGE` shield). This pass only did the *durability* half --
    one armor slot and one shield slot still, same shape as before.
    See `project_armor_shield_redesign` memory for the fuller model
    when that gets picked up.

- Idea (8/8/26, Ryan, raised while scoping the durability redesign
  above): **two-handed weapon conflict**. A weapon tagged two-handed
  (crossbow, two-handed sword) should require dropping/unwielding any
  currently-readied one-handed weapon first, and vice versa -- you
  shouldn't be able to READY a two-hander while already wielding a
  one-hander, or READY a one-hander while a two-hander is out. Not
  scoped past the idea stage; explicitly deferred rather than folded
  into the durability pass. Likely implementation site:
  `commands/ready.py` (where `player.readied_weapon` gets set) checking
  `base_classes.WeaponClass`/weapons.json for a two-handed flag that
  doesn't exist in the data model yet -- no such flag was found on a
  quick look, so this would need one added first.

- Forgotten mechanic (8/1/26, Ryan): `LOOK <horse name>` should show a
  breed and a colour, e.g. "a golden palomino Arabian" / "a black roan"
  (spellings per Ryan -- "roan" is a real horse-colour term; "Arabian" is
  a real breed; "palomino" is also a colour, not a breed as first
  guessed here -- per Wikipedia, palomino is a genetic coat colour, gold
  with a white mane/tail, degree of whiteness ranging bright-white to
  yellow, derived from Spanish-horse breeding in the US -- so it belongs
  in the colour list alongside roan/black/white, not as a breed example).
  Purely display-time flavor, no mechanical effect implied.
  - [DONE 8/1/26] Data model + assignment: `base_classes.py`'s new
    `HorseBreed`/`HorseColor` StrEnums are the shared vocabulary source
    (Arabian, Quarter Horse, Thoroughbred, Clydesdale, Mustang;
    Palomino, Roan, Black, White, Bay, Chestnut -- seeded lists, open to
    extending). `bar/ally_data.py`'s `Ally` dataclass gained matching
    `breed`/`color` optional fields (no separate `Horse` class -- a horse
    stays an ordinary `Ally` flagged `AllyFlags.MOUNT`, per Ryan's own
    steer during this same session). Rolled randomly and persisted
    (`party.py`'s `to_json()`/`from_json()`) whenever a wild horse is
    actually captured -- `ally_events/capture_horse.py`'s
    `capture_mount()` (itself extracted out of `combat/engine.py`'s
    `CombatSession` this session, for separation of concerns -- Ryan's
    request). The capture-announcement line already speaks them: "Your
    horse seems to be a {gender} {colour} {breed}!"
  - **Still open**: `LOOK <horse name>` itself isn't wired yet --
    `commands/look.py` has no ally-lookup branch at all (checked again
    8/1/26, still true), so the breed/colour now exist on the Ally but
    nothing surfaces them to a LOOK. See the existing
    `project_npc_descriptions_todo` memory note for the wider gap this
    sits inside (no NPC/ally has any LOOK/EXAMINE flavor text today, not
    just horses).
  - Superseded the three previously-orphaned `Horse` stub classes as
    part of this -- `characters.py`, `character_editor.py`, `players.py`
    all had one, none wired into the live game, all deleted 8/1/26 (Ryan
    confirmed).

- TODO (8/1/26, Ryan): Wall Bar & Grill (`bar/bar_none.py`/`bar/main.py`'s
  `enter_bar()`) should notice a mounted player entering and dismount them
  automatically, with flavor text: "You tie {horse_name} up at the
  hitching post outside before going in." Not implemented yet -- would
  check `player.query_flag(PlayerFlags.MOUNTED)` (same flag
  `commands/dismount.py` clears) before/at the top of `enter_bar()`,
  clear it, and print the line using the player's MOUNT ally's name
  (`bar/allies.py`'s `owned_allies()`, filtered to `AllyFlags.MOUNT` --
  same lookup `street/jakes.py`'s `_find_mount()` already does). Ryan's
  own framing: "there's nothing to do with a horse other than perhaps
  tying it up at a tie rail outside" -- purely flavor, ties into no
  mechanical effect beyond the existing DISMOUNT behavior. Not SPUR-
  derived.

- Preserved from the deleted `Horse` stubs (8/1/26): before removing
  `characters.py`/`players.py`'s dead `Horse` classes above, both had
  design notes worth keeping even though the classes themselves were
  never wired up --
  - **Feeding a mount specific foods** (`characters.py`'s stub: "allowed
    foods: mash, hay, oats, apples, sugar_cubes"; `players.py`'s stub had
    the same list). Checked what's actually live today: Jake's Stable
    (`street/jakes.py`) already sells Oats (`rations.json` #25 "WILD
    OATS") and Sugar Cube (#16 "CUBE OF SUGAR") -- SPUR-faithful, per
    `SPUR.MISC8.S` -- and Sugar Cube already has one real mechanical
    effect (`wild_horse_events.py`'s `try_sugar_cube_drop()`, dropping it
    in a grassy room to draw a wild horse). But there's no "mash"/"hay"/
    "apples" ration at all, and GIVEing an owned mount ally its Oats/
    Sugar Cube today has no special feeding effect (`commands/give.py`
    has no ration/mount-specific branch -- checked, falls through to
    generic ally-give handling). So the actual gap is: new mash/hay/apple
    rations (not SPUR-derived, these three are original to the stub
    author's notes), plus a real GIVE-food-to-mount effect (bonus to
    strength/hit_points? training progress? not decided) -- not the
    saddlebags side, see next bullet.
  - **Saddlebags as extra carrying capacity** (`characters.py`'s stub:
    "if Horse.has_saddlebags is True, Horse can carry additional things
    (via GIVE?)") -- **this part is already fully live**, not actually
    missing: `bar/ally_data.py`'s `AllyFlags.SADDLEBAGS` flag + `commands/
    give.py`'s `_MOUNT_CAPACITY_WITH_SADDLEBAGS = 5` already gate a
    mount's carrying capacity exactly as the stub envisioned (a mount
    with no saddlebags can't carry anything at all). Noted here only so
    this doesn't get re-flagged as a gap later.
  - Not scoped/prioritized -- Ryan asked to preserve the comments'
    content when the dead code was deleted, not necessarily to build the
    feeding mechanic now.

- **Honor-based death mechanics audit (8/2/26):** swept every `vk` (Honor)
  read/write across both `master` and Skip's branch SPUR source against
  TADA's Python code. Most Honor mechanics are already ported (combat
  losses, guild gains/losses, charm penalties, shop/armory penalties,
  alignment display in `commands/stats.py`, Excalibur's honor gate in
  `commands/ready.py`). Two gaps found, not yet built:
  - **Saintly Knight auto-revival.** `SPUR.MISC6.S` (`dead2a`/`win`, both
    branches): `if pc=9 if vk>1600 ... "BUT THE SAINTLY KNIGHT WAS REVIVED
    BY THE GODS!!"` / `if pc=9 if vk>1600 if z<>2 i$="SAINT":goto revive`.
    A Knight (`pc=9`) with Honor over 1600 gets an automatic divine
    revival on death -- same gate as the Amulet of Life item flag --
    except it doesn't cover suicide (`z=2`). TADA's death handlers
    (`combat/engine.py`'s `_player_dies`/`_player_petrified`, ~line
    1886-1936) just zero `hit_points` and end the fight; no Knight+honor
    check anywhere. This is the more concrete of the two gaps -- straight
    port of an existing SPUR mechanic.
  - **"Guardian Angel" -- NOT SPUR-derived, a new idea.** Originated from
    a mid-investigation misreading of SPUR's `flag(7)`: that flag is
    actually **"Immortal" status**, earned by winning the game outright
    (`SPUR.MISC7.S`'s `flag(7)=1` after the "ULTIMATE VICTORY! CONQUERED
    LAND OF SPUR!" sequence), which then grants free revival on future
    deaths (`SPUR.MISC6.S`: `if flag(7) print \"BUT RETURNED TO LIFE!\"`),
    except suicide -- which also strips the status back off
    (`SPUR.MAIN.S`'s `DIE` command: `if flag(7) print \"(WILL LOSE
    IMMORTAL STATUS) "`). Ryan liked the "Guardian Angel" misnomer enough
    as a *separate* concept to keep as its own future mechanic -- not a
    rename of the Immortal-status port below, a distinct thing worth
    designing later (open question: what grants it, what it protects
    against, whether it's consumable or persistent).
  - **TADA's actual Immortal-status gap (confirmed missing 8/2/26):**
    checked `victory.py`'s `declare_victory()` (called after
    `evaluate_victory()`'s three win gates pass) -- it records the win
    (`winners.py`), logs it, and posts news, but sets no persistent
    flag and wires no auto-revive-on-death path for winners going
    forward. `flags.py`'s `PlayerFlags` has no Immortal-equivalent
    entry. This is the real, SPUR-faithful gap: winning the game today
    has no lasting mechanical effect after the congratulation message.
  - None of the three implemented yet -- flagged here per Ryan's request
    to just TODO them rather than build immediately.

- **Write a manual for TADA server implementors.** Ryan's own framing,
  prompted by repeatedly rediscovering mechanics buried in the SPUR
  source that never made it into this port (most recently: the Honor
  audit above). Scope not decided -- candidates: a mechanics reference
  cross-indexed by SPUR variable/subroutine (`programming-notes/
  spur-variables.md` is the seed of this for scratch variables alone),
  a "ported vs. not yet ported" tracker, or an onboarding doc for
  whoever picks up server work next. Not started.

8/3/26:
- **AUTODUEL (Skip's branch only, not in mainline `SPUR-code/`, not
  ported).** `origin/skip`'s `SPUR.MISC5.S` `AUTODUEL` command lets a
  player duel an *offline* character's saved-stat "shell" standing in
  their room, instead of requiring both sides live/connected. `auto.a`
  loads the target's stats straight from `spur.users`; `auto.c`/
  `SPUR.DUEL2.S` auto-resolves the fight non-interactively (no per-round
  tactic prompts). Each character can only be auto-dueled once -- `ys$`
  gets an `"AD*"` flag appended after the first auto-duel, and later
  attempts just get a flavor line ("peers at you curiously") instead of
  a fight. Winning nets a flat 250-gold bonus on top of normal loot, and
  the result is mailed to the loser via GBBS mail (tagged `"* RESULT
  FROM YOUR AUTODUEL IN SPUR *"`), with a distinct `": AUTODUEL"`
  battle-log tag vs. normal `"SPORT DUEL"`/`"REVENGE DUEL"`. Doesn't
  work in `+` (peace/safe) rooms. TADA's `combat/duel.py` only supports
  both sides being live connected `ctx`s (`_resolve_challenge`) -- this
  whole offline-duel mode is unbuilt. Would need: a stored/offline
  character stat snapshot to duel against, an `AD*`-equivalent
  per-character "already auto-dueled" flag, and hooking mail delivery
  for the async result. Not scoped/prioritized.

- **Live SPORT DUEL mechanics gaps (found comparing `combat/duel.py`
  against `SPUR.DUEL.S`/`SPUR.DUEL2.S` line by line).** Not scoped/
  prioritized -- flagged here per Ryan's request. `combat/duel.py`'s own
  module comment already tracks re-readying a different weapon mid-duel,
  the turf accuracy/damage bonus for fighting in your own guild's room
  (distinct from turf *capture*, which is ported), and the Wizard-glow
  shield bonus as deferred. Additional gaps found in this pass:
  - [DONE 8/3/26] **Initiative** (SPUR `vu`/`zr`, `DUEL.S:83-86`) --
    computed once at duel start from level*2 + weapon accuracy/damage
    bonus + STR+DEX+INT (`_initiative_score()`); the side leading by
    more than 10 points gets a flat +10 hit-chance edge for the whole
    duel and the other side -10 (`_compute_initiative()`, stored as
    `_DuelSide.initiative`, applied in `_swing()` alongside guild
    support). Both duelists are told at the start of the fight who has
    it. Turf's own contribution to SPUR's formula (`zz*5`) intentionally
    left out, same deferred turf-bonus gap noted above. Tests:
    `tests/combat/test_duel_initiative.py`.
  - [DONE 8/3/26] **Wizard spell-casting mid-duel** (`wiz.a`/`wiz.b`,
    `DUEL.S:206-208, 257-259`) -- a Wizard has a 30% chance per swing to
    fire a guaranteed-hit energy bolt instead of a normal weapon swing
    (`(roll/20)+3` damage, +3 with a Staff readied), bypassing the hit
    roll and shield/armor absorption entirely, same as SPUR's "goto
    wiz.a" jump. One shot per duel (`_DuelSide.cast_used`, SPUR's wx$
    tag is set once and never cleared).
  - [DONE 8/3/26] **Druid self-heal on taking damage** (`druid.a`/
    `druid.b`) -- a Druid defender under a comfortable HP ceiling (SPUR:
    `hp+incoming<26`) has a 10% chance to channel any incoming hit --
    weapon swing or spell bolt alike -- into a heal instead of taking
    it. Landed as `DuelSession._apply_final_damage()`, the shared tail
    both damage paths (weapon swings and Wizard bolts) now funnel
    through, mirroring SPUR's shared wiz.a/druid.a label. Tests:
    `tests/combat/test_duel_wizard_druid.py`.
  - **Class/race dodge and crit quirks** -- Thief/Ranger "lost sight of
    you" dodge checks (`pc=5`/`pc=6`), Assassin critical hits (`pc=8`),
    a size-based blind-swing chance. `_INTERACTION`'s rock-paper-scissors
    grid has zero class-specific modifiers.
  - [DONE 8/4/26] **Ammo-dependent weapon penalty** (`DUEL.S:115`) --
    missile/energy weapon classes with no ammo readied get every stat
    halved (wd/ws/zt/zs) for the whole duel, rather than the fight being
    refused. `combat/duel.py`'s `_ammo_penalty()`/`_duel_needs_ammo()`
    apply the multiplier at each of the several call sites that read
    those values fresh (`_offense_rating`, `_initiative_score`,
    `_weapon_damage`, `_swing`'s stability read), since this port never
    caches them once at weapon-ready time like SPUR does. Announced once
    per side at duel start ("No ammo readied! All weapon attributes
    reduced by half."), same spot as guild support/initiative. Tests:
    `tests/combat/test_duel_ammo_penalty.py`.
  - [DONE 8/3/26] **Personal (per-player) duel win/loss record**
    (`personal`/`read.a1$`/`writ.a1$`, SPUR's `spur.a1$` file).
    `guild_standings.py`'s `record_duel_result` covers the *guild* tally
    only -- added `player.duel_wins`/`duel_losses` (persisted, incremented
    in `DuelSession._end()`), shown via `duel #standings`'s new "Your
    record: N win(s), N loss(es)" line. Also editable via `editplayer`'s
    Statistics menu ("Duel wins"/"Duel losses", `commands/editplayer.py`'s
    `_statistics_menu`) per CLAUDE.md's "new stat field -> chat about an
    editplayer entry" convention.
  - **In-game mail notification on duel result** (`sendmail` label,
    `DUEL2.S:257-290`) -- SPUR always mails the loser/absent party a
    summary so someone who wasn't present still finds out. `_end()`/
    `_resolve_challenge()` only push live `ctx.send()` to the two
    connected duelists.
  - [DONE 8/3/26] **Battle log entries for win/loss/flee outcomes.**
    `net_common.py`'s `append_battle_log()` was only wired up for GROVEL
    (`_resolve_grovel`); `_end()` (decisive win/loss) and the flee path
    now call it too, mirroring SPUR's `news` label (`DUEL2.S:292-314`).
  - Explicitly NOT missing, verified this pass: GROVEL (50% see-through
    chance, 50% drop-silver-fleeing roll), guild support headcount
    bonus, turf capture on decisive win, down-state Stand/Roll menu,
    verbose commentary toggle, streak-based predictability penalty.
  - [DONE 8/3/26] **Disconnect during a duel wasn't handled at all** --
    found separately from the audit above, not originally on this list.
    SPUR.DUEL.S's "dropped" label treats a lost carrier as an automatic
    loss (same hell2 consequences as a fair defeat), logged via
    DUEL2.S's sendmail as "=> <name> BROKE THE CONNECTION <=". TADA had
    no equivalent: `simple_server.py`'s connection-cleanup `finally`
    block never checked `active_duel`, so a disconnecting duelist just
    vanished mid-fight with the opponent stuck waiting on a tactic that
    would never come. Added `DuelSession.forfeit()` (same win/loss
    consequences as `_end()`, wired through a new `disconnected: bool`
    flag for forfeit-specific wording) and a call to it from
    `handle_connection`'s cleanup. Tests:
    `tests/combat/test_duel_disconnect_forfeit.py` (unit) and
    `tests/e2e/test_duel_disconnect_forfeit_e2e.py` (live end-to-end:
    real Server, two real socket connections, abrupt `transport.abort()`
    on one side mid-duel, verifying the other gets the forfeit win).

8/4/26:
- [DONE 8/4/26] **Horse-specific food items for `rations.json`, offered
  at Jake's Stable.** `street/jakes.py` already sells two SPUR-authentic mount
  feeds as ordinary rations -- Oats (`_OATS_RATION_NUM = 25`, "WILD
  OATS") and Sugar Cube (`_SUGAR_CUBE_RATION_NUM = 16`, "CUBE OF
  SUGAR") -- via `_buy_ration()`, the same general-store-style purchase
  flow as `shoppe/main.py`. Ryan wants a few more horse-themed entries
  added to `rations.json` (kind `"food"`/`"drink"`, next free `number`
  after 78) and Jake's `_food_menu`-equivalent (wherever the numbered
  buy options at the bottom of jakes.py list Oats/Sugar Cube today,
  around line 224) extended to offer them too, so there's more variety
  than just the two SPUR originals when feeding a mount. Ties into the
  ally-item-eating fix from this session (`commands/give.py`'s
  `_try_body_build()`/`_consume_ally_entry()`) -- a MOUNT-flagged ally
  is an `Ally` like any other, so GIVEing it one of these new items
  already boosts strength and gets consumed correctly once it exists;
  this entry is just about adding the items themselves and Jake's
  offering them. Not scoped/prioritized yet -- no item names decided.

- PETSCII editor status line (Ryan): added `draw_status_line`
  (`assembly-language/client/petscii_editor.asm`) showing current
  color/cursor row+col on row 24, which the canvas now excludes (40x24,
  not 40x25 -- see `CELLS`' own comment and `petscii_editor/canvas.py`'s
  `HEIGHT`). `store_char_at_cursor` now also paints `current_color` into
  color memory on type/erase, so drawing actually uses the selected
  color instead of leaving it untouched. Also added a one-time startup
  banner (`draw_startup_status_line`) showing a shortened version/help
  string built from `{usedef:__BuildDate}` (52+ chars requested,
  doesn't fit 40 columns -- shortened to "PETSCII v<date> CTRL-H FOR
  HELP"), overwritten by the first real status update once the player
  does anything. c64list assembled clean (0 errors/warnings), disk
  image rebuilt.
  - [DONE 8/4/26] **Verified live in VICE**: startup banner, live
    row/col updates, color-select recoloring both cursor and the status
    digit itself (swatch-via-digit-color), typed/erased cells painting
    in `current_color`, CTRL-H help overlay preserving the status row
    exactly, RUN/STOP cancel-confirm, the row-23 clamp sitting flush
    above the status line, and a full F1 save + reload round trip --
    all confirmed correct. Along the way found the running server
    process predates this session's `canvas.py` edit (still enforcing
    the old 40x25/2000-byte size) and needed a restart (`nohup
    .venv/bin/python3 run_server.py &`, confirmed with Ryan first since
    it was attached to his own terminal) before the save would accept
    the new 40x24/1920-byte upload -- future wire-format changes need
    the same restart, not just a client disk rebuild.
  - Brainstormed idea, deliberately not scoped/started: fine-scroll the
    startup banner (or any future longer message) using 38-column mode
    (`$D016`) plus a real raster interrupt timed to row 24's scanline,
    so message length isn't bounded by 40 columns. Real cost: the only
    IRQ hook that exists today (`init_irq`/`irq_handler` in
    `tada-client.asm`) is the ordinary CIA-driven `$0314` jiffy vector,
    which `sid_play` already shares and depends on for tempo-critical
    playback -- a genuine raster split (`$D011`/`$D012`/`$D019`/`$D01A`)
    is new territory, not an extension of that existing hook. Only
    worth doing for a genuinely long marquee/credits-style message, not
    the current short banner.

8/6/26:
- **`commands/editplayer.py` gaining a `CommandSettings` editing menu.**
  Not needed today for `whereat`'s `#hide`/`#show` toggle specifically --
  it's self-service (players set their own `whereat_hidden` via `wa
  #hide`/`wa #show`, see `commands/whereat.py`), so no admin editor entry
  needed for it alone. But if `CommandSettings` grows more fields worth
  an admin being able to inspect/override on someone else's account,
  that's the point to add a menu section for it in `editplayer.py`.
  Not scoped/prioritized -- no other `CommandSettings` fields identified
  yet that would need it.

8/8/26:
- **Merchant Shoppe (`shoppe/main.py` -- the "merchant's annex" room) should
  offer `[I]nventory` and `[T]ransfer <item> to <ally/horse>` right from its
  top-level menu**, alongside `A`/`P`/`G`/`O`/`B`/`W`/`C`/`E`/`V`/`L` and
  `LOCKER` (see `_MENU`/`_show_menu()`). Alpha tester JoyfulColor flagged
  it as cumbersome to have to leave the Shoppe, walk back to the party,
  GIVE an item, then walk back in to keep shopping -- Ryan agrees, hadn't
  considered the UX cost of that round trip before. `[T]ransfer` should
  only appear when the player actually has allies or a mount (`bar/
  allies.py`'s `owned_allies()`), same gating `commands/give.py`'s own
  target-picker already does.
  - Ryan's follow-up: do this in addition to (not instead of) the
    top-level menu -- each individual sub-shop loop (Armory, Olly's,
    General Store, etc.) should offer the same `[I]nventory`/
    `[T]ransfer` shortcuts too, so a player doesn't have to back out to
    the top-level Shoppe menu mid-browse just to check what they're
    carrying or hand something off. There's already a precedent for
    this exact pattern: `shoppe/ollys.py`'s ammo section has an `[I]`
    shortcut (search `if choice == 'I':`) that runs the real `inventory`
    command in place via `try_global_command(ctx, 'inventory')` without
    leaving the shop -- Ryan's own past request, per that code's
    comment. `[T]ransfer` would be the natural sibling addition there
    and in every other sub-shop's own choice loop, once the underlying
    transfer logic (see below) exists to call.
  - Open question Ryan raised: where should the actual transfer logic
    live? Two real options, not yet decided:
    1. Reuse `commands/give.py`'s existing GIVE command logic directly
       (it already handles ammo-loading, weapon auto-ready-on-GIVE, and
       `_mount_capacity()` mount-capacity checks -- this is the
       player-facing path, the one that actually matters for gameplay).
    2. Pull the item-delivery plumbing out into a shared
       `transfer_inventory()`-style helper in `inventory.py`, and have
       both `commands/give.py` and the new Shoppe menu option call it.
  - **Not** `commands/editplayer.py`'s `_deliver_item()`/`_transfer_item()`
    -- despite the superficial similarity (it also moves an item to an
    ally/mount/other player, see `_pick_recipient()`), that's the
    *admin* editor's own separate, ADMIN-gated duplicate of this logic
    (added for admin item-granting, not normal play) and already
    partially duplicates `give.py`'s target-picking/delivery rules
    itself. Importing from there would just be borrowing from a second
    copy instead of the canonical one -- if anything, this Shoppe
    feature is a good excuse to look at collapsing `editplayer.py`'s
    copy into whatever `give.py`/`inventory.py` end up sharing, rather
    than adding a third copy.
  - Not scoped/started -- needs a decision on the reuse approach above
    before implementation.
