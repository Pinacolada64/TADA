"""screen_size.py — ask a guest how big their screen is, with rulers.

A guest starts with ClientSettings' 40 x 25, not the last guest's size:
nothing about a guest is saved. tada_client.py reports its window size when
it connects (simple_server.py's _handshake()), and a real Commodore is
asked for 40 or 80 columns, so ask_screen_size() is only for clients that
do neither.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from network_context import GameContext

# What a screen size may be, here, in PREFS' "Custom" size, and for a size
# a client reports.
MIN_COLS, MAX_COLS = 20, 132
MIN_ROWS, MAX_ROWS = 10, 60


def clamp(value, low: int, high: int) -> int | None:
    """*value* moved into range, or None if it isn't a usable size at all."""
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        return None
    return max(low, min(high, value))


def ruler_across(width: int = MAX_COLS) -> str:
    """'....5...10...15': each number ends in the column it names."""
    return ''.join(f'{n}'.rjust(5, '.') for n in range(5, width + 1, 5)).ljust(width, '.')


def ruler_down(below: int) -> list[str]:
    """Numbers counting down to the bottom of the screen. *below* is how
    many rows are printed under them, so the number left at the top of the
    screen is its height."""
    return [str(n) for n in range(MAX_ROWS, below, -1)]


async def _ask(ctx: 'GameContext', label: str, lines: list[str],
               low: int, high: int) -> int | None:
    """Show a ruler, and return the number typed. None means skip it."""
    settings = ctx.player.client_settings
    while True:
        # The ruler has to reach the client whole: not wrapped at the size
        # we're only guessing at, and not paused halfway by More Prompt.
        guess = settings.screen_columns, settings.screen_rows
        settings.screen_columns, settings.screen_rows = MAX_COLS, MAX_ROWS * 2
        try:
            raw = await ctx.prompt(label, preamble_lines=lines)
        finally:
            settings.screen_columns, settings.screen_rows = guess
        if raw is None or not raw.strip():
            return None
        if raw.strip().isdecimal() and low <= int(raw) <= high:
            return int(raw)
        await ctx.send(f'Please type a number from {low} to {high}.')


async def ask_screen_size(ctx: 'GameContext') -> None:
    """Measure the screen and set the player's columns and rows. Pressing
    Return at either question keeps what they have."""
    settings = ctx.player.client_settings
    key = ctx.player.return_key

    columns = await _ask(ctx, 'Columns', [
        "Let's see how big your screen is.",
        f'(Or press {key} to skip.)',
        '',
        ruler_across(),
        '',
        "Look at the ruler's first row. It",
        'counts by fives. Take the last number',
        'that fits, and add 1 for each',
        'character after it.',
    ], MIN_COLS, MAX_COLS)
    if columns:
        settings.screen_columns = columns

    # Two rows go under the ruler: this question, and the prompt.
    rows = await _ask(ctx, 'Rows', [
        *ruler_down(below=2),
        'Which number is at the top?',
    ], MIN_ROWS, MAX_ROWS)
    if rows:
        settings.screen_rows = rows

    await ctx.send(f'Screen size: {settings.screen_columns} columns by '
                   f'{settings.screen_rows} rows. |command|PREFS|reset| changes it.')
