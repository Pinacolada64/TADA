"""commands/news.py — The NEWS command: bulletin-board style announcements.

Design per MECHANICS.md's "News & Mail" > "News / Bulletin Board" section.
Storage/visibility rules live in news.py (top-level); this module is just
the in-game command surface:

  news                 — list currently-active items (title + id + date)
  news <id>            — read one item in full, marks 'once' items seen
  news #post           — (admin) write a new item
  news #edit <id>      — (admin) change an existing item's body/lifetime
  news #delete <id>    — (admin) remove an item

Login-time display ("what's new since you last logged in") is handled by
commands/connect.py, which calls the same news.py helpers this command uses
so the two stay in sync.

Post/edit authoring uses text_editor.run_editor() -- the ctx-aware
ed-style line editor ported from the `text_editor` branch (see that
module's own docstring for what was kept vs. rebuilt). Only NEWS uses it
so far; threaded_messages.py is a separate, not-yet-ported prototype.
"""
from __future__ import annotations

import datetime
import logging

from commands.base_command import Command, CommandResult, Mode
from commands.help import Help, HelpCategory, HelpSection
from flags import PlayerFlags
import news as news_store
from formatting import deserialize_lines, hrule_char, make_rule
from text_editor import run_editor

log = logging.getLogger(__name__)

# Width of the "Date" column in the news listing (ISO-8601 "YYYY-MM-DD" is
# 10 chars; the extra 3 columns of padding is what pushes "Title" over).
_DATE_COL_WIDTH = 13


class NewsCommand(Command):
    name    = 'news'
    aliases = []
    modes   = {Mode.GAME}

    help = Help(
        summary     = 'Read the news / bulletin board.',
        description = (
            'Lists currently-active news items. Pick one by number to read '
            'it in full.'
        ),
        category = HelpCategory.COMMUNICATION,
        usage    = [
            ('news',            'List currently-active news items.'),
            ('news <id>',       'Read one item in full.'),
        ],
        notes = [
            "Whether NEWS shows just what's new since your last login or "
            "a full directory every time is controlled by PREFS (key N).",
            "Bare |command|news|reset| stays in the listing -- press Enter "
            "with no number to leave it.",
        ],
        sections = [HelpSection(
            title = 'Admin only',
            flags = (PlayerFlags.ADMIN,),
            usage = [
                ('news #post',        'Write a new news item.'),
                ('news #edit <id>',   'Edit an existing item.'),
                ('news #delete <id>', 'Remove an item.'),
            ],
        )],
    )

    async def execute(self, ctx, *args) -> CommandResult:
        positional, switches = self.parse_args(*args)
        sub = switches[0].lstrip('#').lower() if switches else ''

        if sub == 'post':
            return await self._post(ctx)
        if sub == 'edit' and positional:
            return await self._edit(ctx, positional[0])
        if sub == 'delete' and positional:
            return await self._delete(ctx, positional[0])
        if positional and positional[0].isdigit():
            return await self._read_one(ctx, int(positional[0]))

        # 'post'/'edit'/'delete' are '#'-only switches now, not bare
        # positional words -- a bare 'news edit 5' (no leading '#') would
        # otherwise match none of the sub== checks above and silently
        # fall through to the plain listing below, the exact board.py-
        # style bug this switch-consistency audit started with. Catch
        # the bare word explicitly and point at the right syntax instead.
        if positional and positional[0].lower() in ('post', 'edit', 'delete'):
            bare = positional[0].lower()
            hint = f'news #{bare}' + (' <id>' if bare != 'post' else '')
            await ctx.send(f"'{bare}' needs a '#' -- try |command|{hint}|reset|.")
            return CommandResult.fail('Missing #.', error='missing_hash')

        return await self._list(ctx)

    # ------------------------------------------------------------------
    # Player-facing
    # ------------------------------------------------------------------

    async def _list(self, ctx) -> CommandResult:
        """Show the news listing and stay in it -- reading an item just
        redisplays the listing -- until the player presses Enter to leave.
        While active, the player's virtual location (commands/whereat.py)
        reads 'Reading news'.
        """
        items = news_store.load_news()
        today = datetime.date.today()
        visible = [it for it in items if news_store.is_visible(it, ctx.player.name, today)]

        if not visible:
            await ctx.send('No news right now.')
            return CommandResult.ok('No news.')

        previous_location = getattr(ctx.client, 'virtual_location', None)
        ctx.client.virtual_location = 'Reading news'
        try:
            while True:
                items = news_store.load_news()
                visible = [it for it in items if news_store.is_visible(it, ctx.player.name, today)]
                if not visible:
                    await ctx.send('No more news to read.')
                    return CommandResult.ok('No news.')

                rule_width = getattr(getattr(ctx.player, 'client_settings', None), 'screen_columns', 80)
                # Dates are rendered in the viewer's PREFS date format (which
                # can be wider than ISO's fixed 10 chars), so size the Date
                # column to the widest one actually shown, with _DATE_COL_WIDTH
                # as the floor.
                rows = [
                    (f"{it['id']:>3}",
                     news_store.format_posted_date(it.get('posted_at', ''), ctx.player),
                     it.get('title', '(untitled)'))
                    for it in visible
                ]
                date_col = max([_DATE_COL_WIDTH] + [len(posted) + 3 for _, posted, _ in rows])
                lines = [
                    '', '|yellow|News|reset|', '',
                    f"  Num  {'Date':<{date_col}}Title",
                    make_rule(rule_width, hrule_char(ctx)),
                ]
                for num, posted, title in rows:
                    lines.append(f"  {num}. {posted:<{date_col}}{title}")
                lines.append('')

                raw = await ctx.prompt(
                    '#',
                    preamble_lines=lines + [f'Read which (# or {ctx.player.return_key} to exit)'],
                )
                if raw is None or not raw.strip():
                    return CommandResult.ok('Exited news.')

                choice = raw.strip()
                if choice.isdigit():
                    await self._read_one(ctx, int(choice))
                else:
                    await ctx.send(f"'{choice}' is not a valid news id.")
        finally:
            ctx.client.virtual_location = previous_location

    async def _read_one(self, ctx, item_id: int) -> CommandResult:
        items = news_store.load_news()
        item = next((it for it in items if it.get('id') == item_id), None)
        if item is None:
            await ctx.send('No such news item.')
            return CommandResult.fail('Unknown news item.', error='not_found')

        await ctx.send([''] + news_store.format_item(item, ctx) + [''])

        if item.get('lifetime') == 'once':
            news_store.mark_seen(item, ctx.player.name)
            news_store.save_news(items)

        return CommandResult.ok('Displayed news item.')

    # ------------------------------------------------------------------
    # Admin-only
    # ------------------------------------------------------------------

    def _require_admin(self, ctx) -> bool:
        return bool(ctx.player.query_flag(PlayerFlags.ADMIN))

    async def _post(self, ctx) -> CommandResult:
        if not self._require_admin(ctx):
            await ctx.send('You lack the authority to do that.')
            return CommandResult.fail('Permission denied.', error='permission_denied')

        title = await ctx.prompt('Title')
        if not title or not title.strip():
            await ctx.send('Cancelled — no title given.')
            return CommandResult.fail('No title.', error='missing_title')
        title = title.strip()

        items = news_store.load_news()
        resolved = await self._resolve_duplicate_title(ctx, items, title)
        if resolved is None:
            await ctx.send('Cancelled.')
            return CommandResult.fail('Cancelled.', error='cancelled')
        if isinstance(resolved, int):
            # Admin chose to edit the existing item with this title instead
            # of posting a new, duplicate one.
            return await self._edit(ctx, str(resolved))
        title = resolved

        lifetime = await self._pick_lifetime(ctx)
        if lifetime is None:
            await ctx.send('Cancelled.')
            return CommandResult.fail('Cancelled.', error='cancelled')

        await ctx.send('Enter the news body.')
        body = await run_editor(ctx, activity_id=f'news_post:{title}',
                                 activity_label=f'posting news "{title}"')
        if body is None:
            await ctx.send('Cancelled.')
            return CommandResult.fail('Cancelled.', error='cancelled')

        items = news_store.load_news()
        item = {
            'id':         news_store.next_id(items),
            'title':      title,
            'body':       body,
            'author':     ctx.player.name,
            'posted_at':  datetime.datetime.now().isoformat(),
            'lifetime':   lifetime['lifetime'],
            'seen_by':    [],
        }
        if lifetime['lifetime'] == 'range':
            item['start_date'] = lifetime['start_date']
            item['end_date']   = lifetime['end_date']

        items.append(item)
        news_store.save_news(items)
        await ctx.send(f"News item #{item['id']} posted.")
        log.info('ADMIN NEWS POST: %s posted news #%s %r', ctx.player.name, item['id'], title)
        return CommandResult.ok('Posted news item.')

    async def _edit(self, ctx, id_str: str) -> CommandResult:
        if not self._require_admin(ctx):
            await ctx.send('You lack the authority to do that.')
            return CommandResult.fail('Permission denied.', error='permission_denied')

        if not id_str.isdigit():
            await ctx.send('Usage: |command|news #edit <id>|reset|')
            return CommandResult.fail('Bad id.', error='bad_args')

        items = news_store.load_news()
        item = next((it for it in items if it.get('id') == int(id_str)), None)
        if item is None:
            await ctx.send('No such news item.')
            return CommandResult.fail('Unknown news item.', error='not_found')

        await ctx.send(f"Editing #{item['id']}: {item.get('title', '')}")
        title = await ctx.prompt(f"Title [{item.get('title', '')}]")
        if title and title.strip():
            item['title'] = title.strip()

        lifetime = await self._pick_lifetime(ctx, allow_skip=True)
        if lifetime is not None:
            item['lifetime'] = lifetime['lifetime']
            if lifetime['lifetime'] == 'range':
                item['start_date'] = lifetime['start_date']
                item['end_date']   = lifetime['end_date']
            else:
                item.pop('start_date', None)
                item.pop('end_date', None)

        await ctx.send("Enter the new body, or |command|.a|reset| to abort and keep the current text.")
        body = await run_editor(ctx, initial_lines=deserialize_lines(item.get('body', [])),
                                 activity_id=f"news_edit:{item['id']}",
                                 activity_label=f"editing news #{item['id']}")
        if body is not None:
            item['body'] = body

        news_store.save_news(items)
        await ctx.send(f"News item #{item['id']} updated.")
        log.info('ADMIN NEWS EDIT: %s edited news #%s', ctx.player.name, item['id'])
        return CommandResult.ok('Updated news item.')

    async def _delete(self, ctx, id_str: str) -> CommandResult:
        if not self._require_admin(ctx):
            await ctx.send('You lack the authority to do that.')
            return CommandResult.fail('Permission denied.', error='permission_denied')

        if not id_str.isdigit():
            await ctx.send('Usage: |command|news #delete <id>|reset|')
            return CommandResult.fail('Bad id.', error='bad_args')

        items = news_store.load_news()
        item = next((it for it in items if it.get('id') == int(id_str)), None)
        if item is None:
            await ctx.send('No such news item.')
            return CommandResult.fail('Unknown news item.', error='not_found')

        items.remove(item)
        news_store.save_news(items)
        await ctx.send(f"News item #{item['id']} deleted.")
        log.info('ADMIN NEWS DELETE: %s deleted news #%s', ctx.player.name, item['id'])
        return CommandResult.ok('Deleted news item.')

    # ------------------------------------------------------------------
    # Authoring helpers
    # ------------------------------------------------------------------

    async def _resolve_duplicate_title(self, ctx, items: list[dict], title: str) -> int | str | None:
        """Check *title* against existing items (case-insensitive) before
        posting a new one. Returns:
          - a str: the title to actually post with (unchanged, or a new
            one the admin picked after being warned)
          - an int: the id of an existing item the admin chose to edit
            instead of creating a duplicate
          - None: the admin cancelled

        Loops so picking a *new* title that's *also* a duplicate re-prompts
        instead of silently sneaking a second collision through.
        """
        while True:
            existing = next(
                (it for it in items if it.get('title', '').strip().lower() == title.lower()),
                None,
            )
            if existing is None:
                return title

            raw = await ctx.prompt(
                'Choice',
                preamble_lines=[
                    f"A news item titled '{existing.get('title', '')}' already exists "
                    f"(#{existing['id']}). [E]dit it, [C]hange this title, or "
                    f"{ctx.player.return_key} to abort",
                ],
            )
            choice = (raw or '').strip().lower()[:1]
            if choice == 'e':
                return existing['id']
            if choice == 'c':
                new_title = await ctx.prompt('New title')
                if not new_title or not new_title.strip():
                    return None
                title = new_title.strip()
                continue
            return None

    async def _pick_lifetime(self, ctx, allow_skip: bool = False) -> dict | None:
        from parse_date import parse_date_range

        prompt_extra = f' (or {ctx.player.return_key} to keep current)' if allow_skip else ''
        raw = await ctx.prompt(
            'Lifetime',
            preamble_lines=[
                '',
                'How long should this item be shown?',
                "  once       - shown once per player, then suppressed",
                "  permanent  - always shown until deleted",
                "  <daterange> - active only in a date window, e.g. 'Jul 1 to Jul 31'",
                '',
            ],
        )
        if raw is None:
            return None
        ans = raw.strip()
        if not ans:
            return None if allow_skip else {'lifetime': 'permanent'}

        low = ans.lower()
        if low == 'once':
            return {'lifetime': 'once'}
        if low == 'permanent':
            return {'lifetime': 'permanent'}

        date_range = parse_date_range(ans)
        if date_range is not None:
            start, end = date_range
            return {'lifetime': 'range', 'start_date': start.isoformat(), 'end_date': end.isoformat()}

        await ctx.send("Didn't understand that — defaulting to 'permanent'.")
        return {'lifetime': 'permanent'}
