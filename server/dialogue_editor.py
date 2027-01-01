"""dialogue_editor.py — change what people in the game say, from menus.

The `editdialogue` command opens this. Each speaker has a list of lines,
and the game picks from them at random. To make another file editable, add
its speakers in speakers(), as long as it holds plain lists of lines.
"""
from __future__ import annotations

from dataclasses import dataclass

from data_editing import (Draft, edit_text, guide_item, leave_editor, literal, menu_loop,
                          save_drafts, short)
from dialogue_help import GUIDES, HELP
from menu_system import Menu, MenuItem
from tada_utilities import input_yes_no


@dataclass
class Speaker:
    name: str
    draft: Draft          # the file the lines are in
    lines: list[str]      # the list inside the draft, so changing it changes the draft
    when: str             # when players will hear a change


def open_drafts() -> list[Draft]:
    from encounters import little_girl
    from shoppe import inn_regulars
    return [Draft(inn_regulars.CHATTER_FILE), Draft(little_girl._HINTS_FILE)]


def speakers(drafts: list[Draft]) -> list[Speaker]:
    from shoppe.inn_regulars import REGULARS
    inn, girl = drafts
    found = [Speaker(f'Inn: the {who}', inn, inn.data.setdefault(who, []),
                     'Players hear changes the next time somebody walks into an empty Inn.')
             for who in REGULARS]
    found.append(Speaker("The little girl's hints", girl, girl.data,
                         'Players hear changes the next time they meet her.'))
    return found


def _lines_menu(ctx, speaker: Speaker) -> Menu:
    menu = Menu(title=speaker.name)

    async def add(ctx):
        line = await edit_text(ctx, 'New line')
        if line:
            speaker.lines.append(line)

    def change(index: int):
        async def _change(ctx):
            # "-" removes the line, and so does a swap that leaves nothing
            line = await edit_text(ctx, 'This line', speaker.lines[index])
            if line:
                speaker.lines[index] = line
            elif await input_yes_no(ctx, 'Remove this line?', default=False):
                del speaker.lines[index]
        return _change

    for index, line in enumerate(speaker.lines):
        menu.add_item(MenuItem(text=short(ctx, line, leave=8), action=change(index),
                               help_text=HELP['line']))
    menu.add_item(MenuItem(text='Add a line', shortcuts=['A'], action=add, help_text=HELP['add']))

    async def read_all(ctx):
        await ctx.send([f'{n}. {literal(line)}' for n, line in enumerate(speaker.lines, 1)]
                       or ['There are no lines yet.'])

    menu.add_item(MenuItem(text='Read all the lines in full', shortcuts=['R'],
                           action=read_all, help_text=HELP['read_all']))
    menu.add_item(guide_item(GUIDES['lines'], 'Help with this menu', HELP['guide']))
    return menu


async def main(ctx) -> None:
    try:
        drafts = open_drafts()
    except (OSError, ValueError) as error:
        await ctx.send(f"The dialogue files can't be read: {error}")
        return
    people = speakers(drafts)

    async def save(ctx) -> bool:
        heard = {who.when for who in people if who.draft.changed}
        if not any(draft.changed for draft in drafts):
            await ctx.send('Nothing has changed.')
            return True
        saved = await save_drafts(ctx, drafts)
        if saved:
            await ctx.send(sorted(heard))
        return saved

    def build() -> Menu:
        changed = any(draft.changed for draft in drafts)
        menu = Menu(title=f'Dialogue Editor{" (unsaved changes)" if changed else ""}')
        for who in people:
            async def open_speaker(ctx, who=who):
                await menu_loop(ctx, lambda: _lines_menu(ctx, who))
            menu.add_item(MenuItem(text=who.name, action=open_speaker, help_text=HELP['speaker'],
                                   dot_leader_handler=lambda ctx, who=who: len(who.lines)))
        menu.add_item(MenuItem(text='Save', shortcuts=['S'], action=save, help_text=HELP['save']))
        menu.add_item(guide_item(GUIDES['main'], 'New here? Start with this', HELP['guide']))
        return menu

    while True:
        await menu_loop(ctx, build, top=True)
        if await leave_editor(ctx, drafts, save):
            return
