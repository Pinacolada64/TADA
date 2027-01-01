"""data_editing.py — shared parts of the in-game editors for JSON files.

Used by scenery/editor.py and dialogue_editor.py:

  - Draft         a copy of one JSON file to change freely. Nothing is
                  written until save().
  - menu_loop()   a menu that is built again after every choice, so lines
                  that were added or removed show up straight away.
  - edit_text()   change a line of text without typing all of it again.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Callable

from menu_system import INVALID_CHOICE, Menu, MenuItem, get_user_choice, print_menu
from tada_utilities import input_yes_no

log = logging.getLogger(__name__)


def plain_json(data) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + '\n'


class Draft:
    """One JSON file, and the changes made to it so far."""

    def __init__(self, path: Path, to_text: Callable = plain_json):
        self.path = path
        self.to_text = to_text          # turns the data into the file's text
        self._on_disk = self._read()
        self.data = json.loads(self._on_disk) if self._on_disk else {}
        self._unchanged = to_text(self.data)

    def _read(self) -> str:
        return self.path.read_text(encoding='utf-8') if self.path.exists() else ''

    @property
    def changed(self) -> bool:
        return self.to_text(self.data) != self._unchanged

    @property
    def changed_by_others(self) -> bool:
        """True if somebody else wrote the file since we read it."""
        return self._read() != self._on_disk

    def save(self) -> None:
        """Write a new file and swap it in, so a crash can't leave half a file."""
        text = self.to_text(self.data)
        new = self.path.with_suffix('.tmp')
        new.write_text(text, encoding='utf-8')
        os.replace(new, self.path)
        self._on_disk = self._unchanged = text


async def save_drafts(ctx, drafts: list[Draft]) -> bool:
    """Save every draft that has changes. Returns True if all were saved."""
    saved_all = True
    for draft in drafts:
        if not draft.changed:
            continue
        if draft.changed_by_others and not await input_yes_no(
                ctx, f'{draft.path.name} has been changed by somebody else since you '
                     'opened it. Replace their changes with yours?', default=False):
            saved_all = False
            continue
        try:
            draft.save()
        except OSError as error:
            log.exception('Could not save %s', draft.path)
            await ctx.send(f"Couldn't save {draft.path.name}: {error}")
            saved_all = False
        else:
            log.info('%s saved %s', ctx.player.name, draft.path)
            await ctx.send(f'Saved {draft.path.name}.')
    return saved_all


# ---------------------------------------------------------------------------
# Text on the screen
# ---------------------------------------------------------------------------

def literal(text: str) -> str:
    """*text* as it is in the file. ctx.send() would turn %n into a name."""
    return text.replace('%', '%%')


def short(ctx, text, leave: int = 24) -> str:
    """*text*, cut to fit on a menu line that needs *leave* columns for
    other things."""
    settings = getattr(ctx.player, 'client_settings', None)
    columns = getattr(settings, 'screen_columns', None) or 80
    room = max(10, columns - leave)
    text = ' '.join(str(text).split())
    if len(text) > room:
        text = text[:room - 2].rstrip() + '..'
    return literal(text)


# ---------------------------------------------------------------------------
# Menus and prompts
# ---------------------------------------------------------------------------

async def menu_loop(ctx, build: Callable[[], Menu | None], *, top: bool = False) -> None:
    """Show build()'s menu until the player presses Enter on an empty line.

    run_menu() shows the same Menu object again after each choice. Here
    build() makes a new one, and can return None when there's nothing left
    to show (the thing being edited was removed).
    """
    while (menu := build()) is not None:
        await print_menu(ctx, menu)
        choice = await get_user_choice(ctx, menu, stack_depth=1 if top else 2)
        if choice is None:
            return
        if choice is INVALID_CHOICE:
            await ctx.send('Invalid choice.')
            continue
        try:
            await choice.action(ctx)
        except Exception:
            log.exception("Editor: '%s' failed", choice.text)
            await ctx.send('Something went wrong there. The log has the details.')


def guide_item(lines: list[str], text: str, help_text: str) -> MenuItem:
    """The '?' line at the end of a menu, which shows *lines*. Typing 'h' on
    its own opens it too (see get_user_choice()). {key} is the Enter key."""
    async def show(ctx):
        key = ctx.player.return_key
        await ctx.send([line.replace('{key}', key) for line in lines])
        await ctx.prompt(f'Press {key} to go back')
    return MenuItem(text=text, shortcuts=['?'], action=show, help_text=help_text)


async def pick(ctx, title: str, choices: list[tuple[str, object]]):
    """Let the player choose one of (label, value). Returns the value, or
    None if they pressed Enter."""
    menu = Menu(title=title)
    for label, _ in choices:
        menu.add_item(MenuItem(text=label, action=pick,    # never run, only chosen
                               help_text='Type this number to choose it.'))
    while True:
        await print_menu(ctx, menu)
        choice = await get_user_choice(ctx, menu, stack_depth=2)
        if choice is None:
            return None
        if choice is not INVALID_CHOICE:
            # "is", not ==: two lines can have the same label
            return next(value for item, (_, value) in zip(menu.menu_items, choices)
                        if item is choice)
        await ctx.send('Invalid choice.')


async def edit_text(ctx, label: str, now: str = '', *, can_clear: bool = True) -> str:
    """Ask for new text and return it, or *now* if nothing was changed.

    "/old/new/" swaps one piece of the text, for fixing a typo in a long
    sentence. "-" clears it, and '' is returned.
    """
    key = ctx.player.return_key
    help_lines = [f'{label} now: {literal(now)}' if now else f'{label}: nothing yet.']
    if now:
        help_lines.append(f'Type the new text, or /old/new/ to change part of it. '
                          f'{"- removes it. " if can_clear else ""}'
                          f'{key} keeps it as it is.')
    else:
        help_lines.append(f'Type the text, or {key} to leave it out.')
    while True:
        raw = await ctx.prompt('Text', preamble_lines=help_lines)
        raw = (raw or '').strip()
        if not raw:
            return now
        if raw == '-' and can_clear:
            return ''
        if now and raw.startswith('/'):
            parts = raw.strip('/').split('/')
            # "/old//" takes "old" out, and leaves only one part
            old, new = parts[0], parts[1] if len(parts) > 1 else ''
            if len(parts) > 2:
                await ctx.send('That has too many slashes. Use /old/new/')
                continue
            if old not in now:
                await ctx.send(f'"{literal(old)}" isn\'t in the text.')
                continue
            raw = now.replace(old, new, 1).strip()
        await ctx.send(f'{label} is now: {literal(raw)}')
        return raw


async def leave_editor(ctx, drafts: list[Draft], save: Callable) -> bool:
    """Call when a player quits an editor. Offers to *save* any changes, and
    returns False if they should go back to the editor instead."""
    if not any(draft.changed for draft in drafts):
        return True
    answer = await input_yes_no(ctx, 'You have unsaved changes. Save them?')
    if answer is None:
        return True         # the connection dropped
    if answer:
        return bool(await save(ctx))
    await ctx.send('Your changes were thrown away.')
    return True
