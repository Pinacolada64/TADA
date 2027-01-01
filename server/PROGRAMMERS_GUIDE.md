# TADA programmer's reference guide

How the TADA server works, and how to add to it. It assumes you know some
Python (functions, classes, dictionaries) but not that you have seen a
network server or `async` code before.

If you only want to add a command, read chapters 1 and 2, then go to
[chapter 4](#4-how-to-write-a-command).

Last checked against the code: 2027-01-01.

**Contents**

1. [Getting set up](#1-getting-set-up)
2. [What happens when a player types something](#2-what-happens-when-a-player-types-something)
3. [Where things are](#3-where-things-are)
4. [How to write a command](#4-how-to-write-a-command)
5. [Talking to players](#5-talking-to-players)
6. [The player, and what gets saved](#6-the-player-and-what-gets-saved)
7. [Rooms, items and monsters](#7-rooms-items-and-monsters)
8. [Indoor places](#8-indoor-places)
9. [Testing](#9-testing)
10. [Putting a change on the live server](#10-putting-a-change-on-the-live-server)
11. [Traps](#11-traps)
12. [Where to look next](#12-where-to-look-next)

---

## 1. Getting set up

Everything here happens in the `server/` folder. Make a virtual environment
(a private copy of Python for this project) once:

```
cd server
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt pytest pytest-asyncio prompt_toolkit
```

After that, always run Python as `.venv/bin/python`. The computer's own
Python doesn't have the packages TADA needs, and hundreds of tests fail
without them.

### Use a throwaway server

Never try out unfinished code on the live server. This starts a separate
one, with its own ports and its own empty save folder:

```
.venv/bin/python tools/run_throwaway_server.py --port 34190 --petscii-port 34191 --dir /tmp/tada-test
```

Connect to it from a second terminal, as a guest:

```
.venv/bin/python tada_client.py 127.0.0.1 34190 --guest
```

Guests get a sword, armor and some silver, which is enough to try most
commands. Guests are never saved, so to test saving, create a character
instead (leave off `--guest`).

Press Ctrl-C to stop the server. It only reads your code when it starts, so
stop it and start it again after each change.

---

## 2. What happens when a player types something

Say a player types `toss heads 50`.

1. **The client sends it.** The Python client talks to the server in JSON on
   port 34083. A Commodore talks PETSCII on port 34064. The server hides the
   difference, so you rarely need to care which one a player has.
2. **The game loop reads it.** `Server._game_loop()` in `simple_server.py`
   shows the `main>` prompt and waits for a line. Every player has their own
   copy of this loop running.
3. **The command processor finds the command.** `commands/command_processor.py`
   splits the line into words, and looks up the first one (`toss`) among the
   command names, then among the aliases.
4. **Your command runs.** The processor calls `execute(ctx, 'heads', '50')`.
5. **Your command says what happened** with `await ctx.send(...)`.
6. **The loop tidies up.** It sends the output a screenful at a time, and if
   the command counts as a move, the player gets a little hungrier and
   thirstier. Then it shows `main>` again.

### `async` and `await` in one minute

One Python program serves every player at once. It can do that because most
of the time each player's code is *waiting*: for a line to be typed, or for
text to be sent. `await` marks those places. While your code waits, the
server gets on with somebody else's.

Three rules cover nearly everything:

- A function that uses `await` must start with `async def`.
- Anything that talks to a player needs `await`: `ctx.send()`, `ctx.prompt()`,
  `ctx.send_room()`, and any function that calls them.
- Forgetting `await` doesn't stop the program. The line just does nothing, and
  the log says `coroutine ... was never awaited`.

Also, never use `input()`, `print()` or `time.sleep()` in game code. `input()`
and `time.sleep()` freeze the game for everybody, and `print()` writes to the
server's own screen. Use `ctx.prompt()`, `ctx.send()` and
`await asyncio.sleep()`.

---

## 3. Where things are

The short version. [`FUNCTIONS.md`](FUNCTIONS.md) lists every module and its
functions.

| You want to change... | Look in |
|---|---|
| A command | `commands/`, usually one file per command |
| Connecting, moving, showing a room, dying, quitting | `simple_server.py` |
| `ctx.send()`, `ctx.prompt()` | `network_context.py` |
| Colors, boxes, word wrap | `formatting.py`, `markup_tokens.py` |
| What a player has and is | `player.py`, `flags.py`, `base_classes.py` |
| Items, weapons, food | `items.py`, `item_system.py`, `inventory.py` |
| Fighting | `combat/` |
| Things that happen as you walk about | `encounters/`, `ally_events/` |
| Rooms with moving parts | `scenery/` |
| The shops | `shoppe/`, `bar/`, `street/`, `annex/`, `ship/` |
| Guild headquarters | `guild_hq/` |
| What a player sees at login | `logon_events/`, called from `commands/connect.py` |
| Settings for the whole server | `config.py`, `server_config.json` |
| Room, item and monster data | the `.json` files ([`DATA_FILES.md`](DATA_FILES.md)) |
| Tests | `tests/`, in folders that match the code |

---

## 4. How to write a command

We'll build `toss`, which tosses a coin. The player can call it, and bet
silver on it:

```
main> toss heads 50
The coin lands on heads.
You win 50 silver.
```

`toss` isn't part of the game. It's only an example, but every version below
works if you paste it in and try it.

### Step 1: The smallest command that works

Create `commands/toss.py`:

```python
import random

from commands.base_command import Command, CommandResult, Mode
from commands.help import Help, HelpCategory


class TossCommand(Command):
    name    = 'toss'
    aliases = ['coin']
    modes   = {Mode.GAME}

    help = Help(
        summary  = 'Toss a coin.',
        category = HelpCategory.MISCELLANEOUS,
        usage    = [('toss', 'Toss a coin.')],
    )

    async def execute(self, ctx, *args) -> CommandResult:
        landed = random.choice(['heads', 'tails'])
        await ctx.send(f'The coin lands on {landed}.')
        return CommandResult.ok()
```

That's all. There is no list to add it to. Each time somebody connects, the
server looks through `commands/` and picks up every class that is based on
`Command` and has a `name`. Start a throwaway server, connect, and type
`toss`. It's in `help` already, too.

What each part is for:

| Part | What it does |
|---|---|
| `name` | The word the player types, in lower case. |
| `aliases` | Other words for the same command. Leave it out if there are none. |
| `modes` | When it works. `Mode.GAME` (the usual one) is in the game, `Mode.LOGIN` is before logging in, and `Mode.ANY` is both. |
| `help` | What `help toss` shows. See [step 5](#step-5-write-the-help). |
| `execute` | The code. It must be `async def`, and it must have exactly that name. |

Before you choose a name, check that nobody has it: type it in the game, or
look in the command list in [`FUNCTIONS.md`](FUNCTIONS.md#commands). If two
commands have the same name, only the first one loads, and the only sign is a
line in the debug log.

### Step 2: Read what the player typed

The words after the command arrive in `args`. They are always strings, even
when they look like numbers, and there may not be any.

```python
    async def execute(self, ctx, *args) -> CommandResult:
        words, switches = self.parse_args(*args)
```

`parse_args()` sorts them into two lists. Words that start with `#` are
switches, such as `#list`, and everything else is an ordinary word. Switches
come back in lower case, but words stay as typed, so use `.lower()` when you
compare one. For a whole sentence, as in `say`, skip `parse_args()` and use
`' '.join(args)`.

Check what you were given before you use it. Players will type `toss edge`,
`toss heads lots` and `toss heads -50`.

### Step 3: Ask for what's missing

`ctx.prompt()` asks a question and waits for the answer:

```python
            answer = await ctx.prompt('Call it', preamble_lines=['Heads or tails?'])
            if answer is None:            # the player disconnected
                return CommandResult.fail(error='disconnected')
            if not answer:                # just pressed Return: changed their mind
                await ctx.send('You put the coin away.')
                return CommandResult.ok()
```

The answer can be three things: text, `''` if they just pressed Return, or
`None` if they have gone. **Always check for `None` first.** Otherwise the
next line that uses the answer crashes. In a `while True:` loop that only
repeats the question, it's worse: the loop never ends.

Keep the prompt itself short, well under 40 characters, because a Commodore
64's screen is only 40 wide. The server adds the `> `. Put the explanation in
`preamble_lines`.

### Step 4: Change something, and say so

To pay the bet:

```python
            player.set_silver_absolute(PlayerMoneyTypes.IN_HAND, in_hand + change)
            player.unsaved_changes = True
```

**Set `player.unsaved_changes = True` whenever you change the player.** That's
how the server knows there is something to save.

Then tell people. The player sees `ctx.send()`, and `notify()` tells everyone
else in the room:

```python
        await ctx.send(lines)
        await notify(ctx, f'{who(player)} tosses a coin. It lands on {landed}.')
```

Write "silver", not "gold", and use ordinary sentence case for anything a
player reads.

### Step 5: Write the help

`help toss` is made from the `Help` object:

| Field | What it's for |
|---|---|
| `summary` | One line, at the top. |
| `description` | A paragraph. |
| `category` | Which group it's in when you type `help`. The choices are in `HelpCategory` in `commands/help.py`. |
| `usage` | The ways to type it: `('toss [side] [bet]', 'What it does.')`. Square brackets mean "you can leave this out", and `<angle brackets>` mean "fill this in". |
| `examples` | Real examples, in the same form. |
| `notes` | Other things worth knowing, as a list of strings. |
| `admin_notes`, `admin_examples` | The same, shown only to staff. |
| `see_also` | Names of related commands. |

The comma matters in a list with one entry: `[('toss', 'Toss a coin.')]`.

### Step 6: The finished command

```python
"""commands/toss.py -- TOSS: call heads or tails on a coin, and bet on it."""
from __future__ import annotations

import random

from base_classes import PlayerMoneyTypes
from commands.base_command import Command, CommandResult, Mode
from commands.help import Help, HelpCategory
from network_context import GameContext
from room_notices import notify, who

_SIDES = ('heads', 'tails')


def find_side(text: str) -> str | None:
    """'h', 'head' or 'HEADS' -> 'heads'. None if it isn't a side."""
    text = text.strip().lower()
    for side in _SIDES:
        if text and side.startswith(text):
            return side
    return None


class TossCommand(Command):
    name    = 'toss'
    aliases = ['coin']
    modes   = {Mode.GAME}

    help = Help(
        summary     = 'Toss a coin and bet on how it lands.',
        description = (
            'Call heads or tails. If you are right, you win as much silver '
            'as you bet. If you are wrong, you lose it.'
        ),
        category = HelpCategory.MISCELLANEOUS,
        usage    = [('toss [side] [bet]', 'Toss a coin. The bet is optional.')],
        examples = [
            ('toss',          'Asks you to call it, with no bet.'),
            ('toss heads 50', 'Bet 50 silver on heads.'),
        ],
        see_also = ['stats'],
    )

    async def execute(self, ctx: GameContext, *args) -> CommandResult:
        player = ctx.player
        words, _switches = self.parse_args(*args)

        # 1. Work out the side, asking if the player didn't say.
        if words:
            answer = words[0]
        else:
            answer = await ctx.prompt('Call it', preamble_lines=['Heads or tails?'])
            if answer is None:            # the player disconnected
                return CommandResult.fail(error='disconnected')
            if not answer:                # just pressed Return: changed their mind
                await ctx.send('You put the coin away.')
                return CommandResult.ok()
        side = find_side(answer)
        if side is None:
            await ctx.send('Call |command|heads|reset| or |command|tails|reset|.')
            return CommandResult.fail(error='bad_side')

        # 2. Work out the bet.
        bet = 0
        if len(words) > 1:
            if not words[1].isdecimal():
                await ctx.send('Your bet has to be a whole number of silver.')
                return CommandResult.fail(error='bad_bet')
            bet = int(words[1])
        if bet > player.get_silver(PlayerMoneyTypes.IN_HAND):
            await ctx.send("You don't have that much silver in hand.")
            return CommandResult.fail(error='not_enough_silver')

        # 3. Toss it, and pay up.
        landed = random.choice(_SIDES)
        won = landed == side
        lines = [f'The coin lands on {landed}.']
        if bet:
            in_hand = player.get_silver(PlayerMoneyTypes.IN_HAND)
            change = bet if won else -bet
            player.set_silver_absolute(PlayerMoneyTypes.IN_HAND, in_hand + change)
            player.unsaved_changes = True
            lines.append(f'You {"win" if won else "lose"} {bet:,} silver.')
        else:
            lines.append('You called it!' if won else 'Not this time.')

        # 4. Tell the player, then everyone else in the room.
        await ctx.send(lines)
        await notify(ctx, f'{who(player)} tosses a coin. It lands on {landed}.')
        return CommandResult.ok()
```

### Step 7: Say how it went

`execute()` returns a `CommandResult`:

- `CommandResult.ok()` if it worked.
- `CommandResult.fail(error='not_enough_silver')` if it didn't. `error` is a
  short code for the log and for your tests.

**The player never sees a `CommandResult`.** If you write
`return CommandResult.fail('You are broke.')` and nothing else, the player
gets a blank response. Always `ctx.send()` the reason first.

If your command crashes, the player sees a short apology, the server writes
the whole error to its log, and the game goes on.

### Step 8: Test it

Create `tests/commands/test_toss.py`. The player is real, but the connection
is a stand-in (a *mock*) that remembers what was sent and gives prepared
answers at each prompt:

```python
"""tests/commands/test_toss.py -- the TOSS command."""
from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from base_classes import PlayerMoneyTypes
from commands.command_processor import create_command_processor
from commands.toss import TossCommand, find_side
from player import Player

IN_HAND = PlayerMoneyTypes.IN_HAND


def _ctx(*answers, silver=100):
    """A pretend connection with a real Player. *answers* are typed, in
    order, at each prompt."""
    ctx = MagicMock()
    ctx.player = Player(name='Rulan')
    ctx.player.set_silver_absolute(IN_HAND, silver)
    ctx.player.unsaved_changes = False
    ctx.send, ctx.send_room = AsyncMock(), AsyncMock()
    ctx.prompt = AsyncMock(side_effect=list(answers))
    return ctx


def _sent(ctx) -> str:
    """Everything the player was sent, as one string."""
    lines = []
    for call in ctx.send.await_args_list:
        for arg in call.args:
            lines.extend(arg if isinstance(arg, list) else [arg])
    return '\n'.join(lines)


class TestToss(unittest.IsolatedAsyncioTestCase):

    async def _toss(self, ctx, *args, lands='heads'):
        with patch('commands.toss.random.choice', return_value=lands):
            return await TossCommand().execute(ctx, *args)

    async def test_winning_pays_the_bet(self):
        ctx = _ctx()
        result = await self._toss(ctx, 'heads', '50')
        self.assertTrue(result.success)
        self.assertEqual(ctx.player.get_silver(IN_HAND), 150)
        self.assertTrue(ctx.player.unsaved_changes)
        self.assertIn('You win 50 silver.', _sent(ctx))

    async def test_losing_takes_the_bet(self):
        ctx = _ctx()
        await self._toss(ctx, 'tails', '50')
        self.assertEqual(ctx.player.get_silver(IN_HAND), 50)

    async def test_asks_for_a_side(self):
        ctx = _ctx('h')
        await self._toss(ctx)
        self.assertIn('You called it!', _sent(ctx))

    async def test_disconnecting_at_the_prompt(self):
        result = await self._toss(_ctx(None))
        self.assertEqual(result.error, 'disconnected')

    async def test_cannot_bet_more_than_you_have(self):
        ctx = _ctx(silver=10)
        result = await self._toss(ctx, 'heads', '50')
        self.assertFalse(result.success)
        self.assertEqual(ctx.player.get_silver(IN_HAND), 10)

    async def test_a_bet_must_be_a_number(self):
        for bad in ('-50', 'lots', '1.5'):
            result = await self._toss(_ctx(), 'heads', bad)
            self.assertEqual(result.error, 'bad_bet')

    async def test_the_room_sees_it(self):
        ctx = _ctx()
        await self._toss(ctx, 'heads')
        ctx.send_room.assert_awaited_once_with(
            'Rulan tosses a coin. It lands on heads.', exclude_self=True)

    def test_find_side(self):
        self.assertEqual(find_side('T'), 'tails')
        self.assertIsNone(find_side('edge'))

    def test_the_game_finds_it(self):
        command, _is_alias = create_command_processor().find_command('coin')
        self.assertIsInstance(command, TossCommand)
```

Run it:

```
.venv/bin/python -m pytest -q tests/commands/test_toss.py
```

`patch(...)` makes the coin land the way the test needs, because a test that
depends on luck passes one day and fails the next. Notice that most of these
tests are about things going wrong. That's where most mistakes are.

Then play it on a throwaway server. Tests can't tell you that a line is too
long or a message reads oddly.

### More you can do

**A command that takes time.** Add `counts_as_move = True` to the class, next
to `name`. The player then gets hungrier and thirstier, and a burning torch
burns down, as if they had walked somewhere. `rest` and `attack` do this.

**A command for staff only.** Check inside `execute()`, because `modes` won't
do it for you:

```python
from helpstaff.duty import is_admin_or_dm

        if not is_admin_or_dm(ctx.player):
            await ctx.send("You don't have permission to do that.")
            return CommandResult.fail(error='permission_denied')
```

For Admins but not Dungeon Masters, use
`ctx.player.query_flag(PlayerFlags.ADMIN)`, with `PlayerFlags` from `flags`.
Use `HelpCategory.ADMINISTRATIVE` in the help.

**Not during a fight.** `from commands.messaging import is_in_combat`, then
`if is_in_combat(ctx):`.

**Once a day.** `player.once_per_day` is a list that empties at the first
login of a new day. Put a word of your own in it, and look for that word next
time. `bar/skip.py` does this.

**Another player.** `await find_online(ctx, ['ryan'])` in
`commands/messaging.py` gives you two lists: the players it found, and the
names it didn't. Each player found is *their* `ctx`, so `await their_ctx.send(...)`
reaches them. Add `same_room_only=True` for only the people here.

**Which word the player used.** `ctx._invoked_as` is the command word as typed.
That's how `n` and `s` can both be aliases of `go` and still go different ways.

### Good commands to copy from

| Command | Good example of |
|---|---|
| `commands/rest.py` | A short, complete command: refusals, stats, telling the room |
| `commands/whereat.py` | Showing a table, and a command with limits on who can use it |
| `commands/quote.py` | Asking several questions in a row |
| `commands/whisper.py` | Talking to another player |
| `commands/prefs.py` | A big settings menu |

Don't copy `commands/admin.py`, `commands/guest.py` or `commands/login.py`.
They are left over from an older design, and nothing in them runs.

### Checklist

- [ ] The name and aliases aren't taken.
- [ ] Every `ctx.` call has `await`.
- [ ] Every `ctx.prompt()` checks for `None`.
- [ ] Every refusal tells the player why.
- [ ] `player.unsaved_changes = True` after every change to the player.
- [ ] The help has a summary, a category and usage.
- [ ] There are tests, including for wrong input.
- [ ] You have played it.
- [ ] You have run `.venv/bin/python tools/update_functions_md.py`, which adds it to
  `FUNCTIONS.md`.

---

## 5. Talking to players

`ctx` (short for *context*) is the player's connection. These are the parts
you'll use:

| | |
|---|---|
| `await ctx.send('One.', 'Two.')` | Send lines to this player. A list works too. |
| `await ctx.prompt('Which one')` | Ask, and wait for an answer. |
| `await ctx.send_room('Boom!')` | Send to everyone in the room, this player too. |
| `await notify(ctx, 'Ryan sneezes.')` | Send to everyone in the room *except* this player (from `room_notices`). |
| `ctx.player` | The player ([chapter 6](#6-the-player-and-what-gets-saved)). |
| `ctx.server` | The server, with all the game's data ([chapter 7](#7-rooms-items-and-monsters)). |
| `ctx.client.room` | The number of the room they're in. |

`ctx.send()` wraps long lines to the player's own screen width and stops at
each screenful. Don't wrap text yourself.

### Color

Put a color's name between bars, and `|reset|` to stop:

```python
await ctx.send('The |red|dragon|reset| wakes.')
await ctx.send('Type |command|help toss|reset| to learn more.')
await ctx.send('You see a [rusty key].')
```

- `|command|...|reset|` is for anything the player could type. Always use it
  for that, so commands look the same everywhere.
- `[square brackets]` highlight a word, and the brackets disappear. To show
  real brackets, double them: `toss [[side]]`. The exception is the `usage`
  and `examples` fields in `Help`, which do this for you.
- These work on a Commodore as well as on a PC. Never write raw ANSI codes.

### Percent signs

`ctx.send()` replaces a few codes with facts about the player. `%n` becomes
their name, `%s` is he, she or they, `%o` is him, her or them, and `%p` is
his, her or their. Most percent signs are fine (`50% off`), but to be sure
of a real one, write `%%`. `substitute_tokens()` in `tada_utilities.py` has
the whole list.

### Ready-made questions, menus and tables

Yes or no (`None` if they disconnect):

```python
from tada_utilities import input_yes_no

answer = await input_yes_no(ctx, 'Open the chest', default=False)
```

A table:

```python
from table import Table
from formatting import border_style_for_ctx

table = Table(headers=['Name', 'Price'], border_style=border_style_for_ctx(ctx))
table.add_row(['Rope', '10'])
width = ctx.player.client_settings.screen_columns
await ctx.send(table.render(width))
```

A menu, where each choice runs a function that takes `ctx`:

```python
from menu_system import Menu, MenuItem, run_menu

menu = Menu(title='Workshop')
menu.add_item(MenuItem('Fix armor', shortcuts='F', action=fix_armor))
await run_menu(ctx, menu)
```

`formatting.titled_box(ctx, 'Tip', 'Look before you leap.')` returns lines
with a box drawn round them, and `text_editor.run_editor(ctx)` lets a player
write something long, such as mail.

---

## 6. The player, and what gets saved

`ctx.player` is a `Player` (`player.py`).

| You want | Write |
|---|---|
| Name | `player.name` |
| Hit points, level | `player.hit_points`, `player.xp_level` |
| Strength | `player.stats[PlayerStat.STR]` |
| Silver in hand | `player.get_silver(PlayerMoneyTypes.IN_HAND)` |
| To charge 50 silver | `player.subtract_silver(PlayerMoneyTypes.IN_HAND, 50)`, which is `False` if they can't pay |
| Whether a flag is set | `player.query_flag(PlayerFlags.MOUNTED)` |
| To set or clear one | `player.set_flag(...)`, `player.clear_flag(...)` |
| What they carry | `player.inventory.entries()`; each entry has `.item` and `.quantity` |
| To give or take an item | `player.inventory.add(item)`, `player.inventory.remove(item)` |
| Race and class | `player.char_race`, `player.char_class` |
| Level and room | `player.map_level`, `player.map_room` |
| Allies | `player.party` |
| The name of their Return key | `player.return_key` (say this, not "Enter") |

`PlayerStat` and `PlayerMoneyTypes` come from `base_classes`, and `PlayerFlags`
from `flags`.

`inventory.add()` is `False` if their pack is full, so check it *before* you
take their money.

### Saving

Each character is a file, `run/server/player-<name>.json`. Changing
`ctx.player` changes the character in memory. `player.unsaved_changes = True`
says the file is out of date. Quitting always saves, but when something goes
wrong, such as an error or a broken connection, the server only saves a
player who has it set. That's why a missing one can go unnoticed for weeks.

### Remembering something new about a player

Suppose you want to count coins tossed, and still know tomorrow. This takes
three changes in `player.py`, and **if you miss the second, the number is
saved but quietly goes back to zero at the next login**:

1. In `__init__()`, give it a starting value: `self.coins_tossed = 0`.
2. In `_load()`, read it back. For a whole number, add `'coins_tossed'` to
   `simple_keys`. Look at how `poisoned` is loaded for True or False.
3. Decide whether staff should be able to change it in `editplayer`. Ask Ryan
   before adding it there.

Then test it: save a player, load them again, and check the number.

If it should be forgotten when they log out, do step 1, and add the name to
`_SESSION_ONLY` in `save()`.

---

## 7. Rooms, items and monsters

The game's data is in `.json` files, which the server reads when it starts.
[`DATA_FILES.md`](DATA_FILES.md) describes each file. In code, everything
hangs off `ctx.server`:

| | |
|---|---|
| `ctx.server.game_map.get_room(level, number)` | A `Room`, or `None` |
| `ctx.server.items`, `.weapons`, `.rations` | Everything that can be carried |
| `ctx.server.monsters` | Every monster |
| `ctx.server.messages`, `.books`, `.scenery` | Longer text, books, and things in rooms that change |
| `ctx.server.room_items` | What's lying on the floor |
| `ctx.server.clients` | Everybody who's connected |

Two things to know:

- **Room numbers repeat.** There's a room 13 on level 1 and another on level
  2. Always use the level and the number together. To check whether two
  players are in the same place, compare `room_notices.location_of(client)`
  for each.
- **Item numbers repeat too.** Object 82 is a pendant, and ration 82 is a
  bucket of water. Compare the category as well as the number.

For something that happens as players walk around, look at a file in
`encounters/`, such as `encounters/meteor.py`. Each one has a function that
`Server._move()` calls after every step, and the function decides whether
today is the day. For an object in a room that can change (a broken plank, a
lever), you may not need code at all: see
[`scenery/README.md`](scenery/README.md).

---

## 8. Indoor places

The Shoppe, the inn, the bar and the guild headquarters aren't rooms on the
map. Each is a function with its own loop, so it has to say who's inside and
let ordinary commands work. `presence.py` does both:

```python
from presence import prompt_in_area, visit_area


async def main(ctx):
    async with visit_area(ctx, 'Inn'):
        while True:
            raw = await prompt_in_area(ctx, 'Inn', answers={'r', 'b', 'l'},
                                       preamble_lines=['[R]est, [B]uy or [L]eave?'])
            if raw is None or raw.lower() in ('', 'l'):
                return
            ...
```

- `visit_area()` tells the others when you arrive and leave, however you
  leave. That includes losing your connection.
- `prompt_in_area()` keeps the place's own choices (`answers`) for you, and
  passes anything else, such as `say hello` or `who`, to the normal
  commands.

`shoppe/inn.py` is the shortest complete example.

---

## 9. Testing

```
.venv/bin/python -m pytest -q tests/commands/test_toss.py    # one file
.venv/bin/python -m pytest -q -k toss                        # anything with "toss" in its name
.venv/bin/python -m pytest -q                                # everything except the slow ones
.venv/bin/python -m pytest -q -m ""                          # everything, as GitHub runs it
```

Run one file while you work, and everything once before you commit.

- Put the test where the code is: `combat/lurk.py` is tested in
  `tests/combat/`. File names start with `test_`.
- Use a real `Player` and a pretend connection, as in
  [step 8](#step-8-test-it).
- Tests that are `async def` go in a class based on
  `unittest.IsolatedAsyncioTestCase`. In an ordinary `TestCase` they don't run
  properly.
- When you fix a bug, first write the test that fails because of it.
- `tests/conftest.py` points mail, news and saves at a temporary folder, so
  tests don't touch the game's real files.

For several players at once, over real connections, there are scripted
players in `tools/` (`tools/BOT_README.md`). They start throwaway servers of
their own.

---

## 10. Putting a change on the live server

1. Work on your own branch, not on `master`.
2. Run all the tests.
3. Push, open a pull request, and wait for GitHub's tests to pass.
4. Merge it.
5. On the live server's computer, `git pull` in the main folder.
6. Check `who`. When nobody is playing, restart the server.

Don't switch branches in the folder the live server runs from. Anything it
reads after that comes from the wrong branch.

**Without a restart.** An Admin can type `reload toss` to read one command
file again. It works for a new file too. It reads *only* the files you name,
so if you also changed `player.py`, restart instead. Changes to
`simple_server.py` always need a restart.

---

## 11. Traps

Each of these has caught somebody.

| What you see | Why |
|---|---|
| The command isn't there | There's a mistake in the file, so it was skipped. Run `.venv/bin/python -c "import commands.toss"` to see it. Or `name` is missing, or already taken, or `execute` has the wrong name. |
| A message never appears | `await` is missing. |
| The player gets a blank response | You returned `CommandResult.fail('...')` without `ctx.send()`. |
| A change is gone at the next login | `unsaved_changes` wasn't set, or `_load()` doesn't read the field ([chapter 6](#6-the-player-and-what-gets-saved)). |
| A change is gone, and you were a guest | Guests are never saved. |
| `[side]` shows up as `side` | Double the brackets: `[[side]]`. |
| `'None' has no attribute 'strip'` | A prompt returned `None` because the player disconnected. |
| A stat doesn't change | See below. |

**`player.set_stat()` only half works, as of 2027-01-01.** It changes the
number, but its message never appears (it's missing an `await`), and it
doesn't set `unsaved_changes`.

Use `player.set_stat_absolute()` instead. It sets a stat to exactly the number
you give it and marks the player as changed, but it doesn't check limits, so
do that yourself:

```python
strength = player.stats[PlayerStat.STR]
player.set_stat_absolute(PlayerStat.STR, min(18, strength + 1))
```

And `tada_utilities.input_number_range()` crashes if the player disconnects
while it's waiting, so ask with `ctx.prompt()` and check for `None`.

---

## 12. Where to look next

| File | What's in it |
|---|---|
| [`FUNCTIONS.md`](FUNCTIONS.md) | Every module and its functions |
| [`MECHANICS.md`](MECHANICS.md) | The game's rules and formulas |
| [`DATA_FILES.md`](DATA_FILES.md) | Every data and save file |
| [`CLAUDE.md`](CLAUDE.md) | The project's conventions |
| [`scenery/README.md`](scenery/README.md) | Objects in rooms that change |
| [`encounters/README.md`](encounters/README.md) | Random events |
| [`quests/README.md`](quests/README.md) | SPUR's quests, and plans for them |
| [`../programming-notes/spur-variables.md`](../programming-notes/spur-variables.md) | What the original game's variables mean |
| [`TODO.md`](TODO.md) | What's left to do |

When you bring something over from the original game, read the real source in
`SPUR-code/` and check both `master` and Skip's version (`origin/skip`), which
sometimes does it differently. Say which file and line it came from in the
comment at the top of your code.
