#!/usr/bin/env python3
"""tests/test_editplayer.py

Unit and integration tests for commands/editplayer.py.

Layers:
  1. TestFlagStatus       — _flag_status() pure function, no ctx required
  2. TestPromptInt        — _prompt_int() loop logic with scripted ctx
  3. TestMenuStructure    — menu builders return correct shape
  4. TestFlagToggleAction — toggle closures change player flag state
  5. TestAttributesAction — stat-edit closures read/write player.stats
  6. TestNamesAction      — name-edit closure and dot_leader value
  7. TestAlignmentAction  — alignment picker and dot_leader value
  8. TestStatisticsAction — age/class/guild/race edit closures
  9. TestIntegration      — full run_menu navigation with scripted responses

Run with:
    python -m pytest tests/test_editplayer.py -v
    python tests/test_editplayer.py
"""

from __future__ import annotations

import asyncio
import sys
import unittest
import unittest.mock
from dataclasses import dataclass
from pathlib import Path

# Allow running directly: python tests/test_editplayer.py
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from base_classes import Alignment, CombinationTypes, Guild, PlayerClass, PlayerRace, PlayerStat
from command_settings import CommandSettings
from flags import FlagDisplayTypes, PlayerFlags, new_player_default_flags
from commands.editplayer import (
    EditPlayerCommand,
    _alignment_menu,
    _attributes_menu,
    _build_main_menu,
    _command_settings_menu,
    _flag_status,
    _flags_menu,
    _names_menu,
    _prompt_int,
    _statistics_menu,
    _WORN_ITEM_NAMES,
)


# ---------------------------------------------------------------------------
# Test doubles
# ---------------------------------------------------------------------------

@dataclass
class _Settings:
    screen_columns: int = 80
    return_key: str = 'Enter'


class _MockPlayer:
    """Minimal Player-compatible stub — no net_common dependency."""

    def __init__(self, name: str = 'TestPlayer'):
        self.name              = name
        self.client_settings   = _Settings()
        self.command_settings  = CommandSettings()
        self._flags: set       = set()
        self.stats             = {s: 10 for s in PlayerStat}
        self.age               = 25
        self.char_class        = PlayerClass.FIGHTER
        self.guild             = Guild.CIVILIAN
        self.char_race         = list(PlayerRace)[0]
        self.natural_alignment = Alignment.NEUTRAL
        self.current_alignment = Alignment.NEUTRAL
        self.combinations: dict = {}
        self.food               = 20
        self.drink              = 20
        self._held_items: set   = set()
        self.party: list        = []
        self.unsaved_changes    = False

    @property
    def return_key(self) -> str:
        return self.client_settings.return_key

    def has_item(self, *, name=None, item_id=None, category=None) -> bool:
        return name is not None and name.upper() in self._held_items

    def query_flag(self, flag) -> bool:
        return flag in self._flags

    @property
    def return_key(self) -> str:
        return self.client_settings.return_key

    def set_flag(self, flag) -> None:
        self._flags.add(flag)

    def clear_flag(self, flag) -> None:
        self._flags.discard(flag)

    def toggle_flag(self, flag) -> None:
        if flag in self._flags:
            self._flags.discard(flag)
        else:
            self._flags.add(flag)


class _MockCtx:
    """Async context stub with a scripted prompt-response queue."""

    def __init__(self, responses: list | None = None, player=None):
        self._q: list        = list(responses or [])
        self.sent: list[str] = []
        self.player          = player or _MockPlayer()

    async def send(self, *args) -> None:
        for a in args:
            if isinstance(a, (list, tuple)):
                self.sent.extend(str(x) for x in a)
            else:
                self.sent.append(str(a))

    async def prompt(self, prompt_text: str = '',
                     preamble_lines: list | None = None) -> str:
        if preamble_lines:
            await self.send(preamble_lines)
        return self._q.pop(0) if self._q else ''


# ---------------------------------------------------------------------------
# 1. _flag_status
# ---------------------------------------------------------------------------

class TestFlagStatus(unittest.TestCase):

    def setUp(self):
        self.player = _MockPlayer()

    def test_unset_flag_returns_off(self):
        self.assertEqual(_flag_status(self.player, PlayerFlags.EXPERT_MODE), 'Off')

    def test_set_flag_returns_on(self):
        self.player.set_flag(PlayerFlags.EXPERT_MODE)
        self.assertEqual(_flag_status(self.player, PlayerFlags.EXPERT_MODE), 'On')

    def test_every_flag_returns_valid_string(self):
        valid = {'On', 'Off', 'Yes', 'No', 'Not held'}
        for flag in PlayerFlags:
            result = _flag_status(self.player, flag)
            self.assertIn(result, valid,
                          f'{flag.name} returned unexpected {result!r}')

    def test_yesno_flags_use_yes_no(self):
        yesno = [f for f, dt, _ in new_player_default_flags
                 if dt == FlagDisplayTypes.YESNO and f not in _WORN_ITEM_NAMES]
        for flag in yesno:
            self.assertEqual(_flag_status(self.player, flag), 'No')
            self.player.set_flag(flag)
            self.assertEqual(_flag_status(self.player, flag), 'Yes')
            self.player.clear_flag(flag)

    def test_onoff_flags_use_on_off(self):
        onoff = [f for f, dt, _ in new_player_default_flags
                 if dt == FlagDisplayTypes.ONOFF]
        self.assertTrue(onoff, 'No ONOFF flags found in new_player_default_flags')
        for flag in onoff:
            self.assertIn(_flag_status(self.player, flag), {'On', 'Off'})

    def test_worn_item_flags_report_not_held_without_the_item(self):
        for flag in _WORN_ITEM_NAMES:
            self.player.set_flag(flag)
            self.assertEqual(_flag_status(self.player, flag), 'Not held')
            self.player.clear_flag(flag)

    def test_worn_item_flags_report_on_off_when_held(self):
        for flag, item_name in _WORN_ITEM_NAMES.items():
            self.player._held_items.add(item_name)
            self.assertEqual(_flag_status(self.player, flag), 'Off')
            self.player.set_flag(flag)
            self.assertEqual(_flag_status(self.player, flag), 'On')
            self.player.clear_flag(flag)
            self.player._held_items.discard(item_name)


# ---------------------------------------------------------------------------
# 2. _prompt_int
# ---------------------------------------------------------------------------

class TestPromptInt(unittest.IsolatedAsyncioTestCase):

    async def test_valid_input_in_range(self):
        ctx = _MockCtx(responses=['30'])
        self.assertEqual(await _prompt_int(ctx, 'Age', 25, 15, 50), 30)

    async def test_empty_input_returns_none(self):
        ctx = _MockCtx(responses=[''])
        self.assertIsNone(await _prompt_int(ctx, 'Age', 25, 15, 50))

    async def test_boundary_low_accepted(self):
        ctx = _MockCtx(responses=['15'])
        self.assertEqual(await _prompt_int(ctx, 'Age', 25, 15, 50), 15)

    async def test_boundary_high_accepted(self):
        ctx = _MockCtx(responses=['50'])
        self.assertEqual(await _prompt_int(ctx, 'Age', 25, 15, 50), 50)

    async def test_below_range_loops_then_cancel(self):
        ctx = _MockCtx(responses=['5', ''])
        self.assertIsNone(await _prompt_int(ctx, 'Age', 25, 15, 50))

    async def test_above_range_loops_then_cancel(self):
        ctx = _MockCtx(responses=['99', ''])
        self.assertIsNone(await _prompt_int(ctx, 'Age', 25, 15, 50))

    async def test_non_numeric_loops_then_cancel(self):
        ctx = _MockCtx(responses=['banana', ''])
        self.assertIsNone(await _prompt_int(ctx, 'Age', 25, 15, 50))

    async def test_invalid_then_valid_returns_value(self):
        ctx = _MockCtx(responses=['0', '30'])
        self.assertEqual(await _prompt_int(ctx, 'Age', 25, 15, 50), 30)

    async def test_error_message_sent_on_bad_value(self):
        ctx = _MockCtx(responses=['abc', ''])
        await _prompt_int(ctx, 'Age', 25, 15, 50)
        self.assertIn('number', ' '.join(ctx.sent).lower())


# ---------------------------------------------------------------------------
# 3. Menu structure
# ---------------------------------------------------------------------------

class TestMenuStructure(unittest.TestCase):

    def setUp(self):
        self.ctx = _MockCtx()

    # -- main menu --

    def test_main_menu_has_thirteen_selectable_items(self):
        self.assertEqual(len(_build_main_menu(self.ctx).selectable), 13)

    def test_main_menu_contains_expected_labels(self):
        labels = {i.text for i in _build_main_menu(self.ctx).selectable}
        for name in ('Alignment', 'Attributes', 'Flags/Counters',
                     'Statistics', 'Character / NPC Stats', 'Combinations',
                     'Hit Points', 'Money', 'Weapons'):
            self.assertIn(name, labels, f'{name!r} missing from main menu')

    def test_all_main_menu_items_have_action_or_submenu(self):
        for item in _build_main_menu(self.ctx).selectable:
            self.assertTrue(item.action is not None or item.submenu is not None,
                            f'{item.text!r} has neither action nor submenu')

    def test_main_menu_shortcuts_unique(self):
        seen: list = []
        for item in _build_main_menu(self.ctx).selectable:
            for sc in item.shortcuts:
                self.assertNotIn(sc, seen, f'Duplicate shortcut {sc!r} in main menu')
                seen.append(sc)

    # -- attributes menu --

    def test_attributes_menu_covers_every_stat(self):
        labels = {i.text for i in _attributes_menu(self.ctx).selectable}
        for stat in PlayerStat:
            self.assertIn(stat.value, labels,
                          f'PlayerStat.{stat.name} ({stat.value!r}) missing')

    def test_attributes_menu_every_item_has_dot_leader(self):
        for item in _attributes_menu(self.ctx).selectable:
            self.assertIsNotNone(item.dot_leader_handler,
                                 f'{item.text!r} missing dot_leader_handler')

    # -- flags menu --

    def test_flags_menu_section_headers_present(self):
        headers = {i.text for i in _flags_menu(self.ctx).menu_items if i.is_header}
        self.assertIn('— Option Toggles —',  headers)
        self.assertIn('— Player Status —',   headers)
        self.assertIn('— Game Objectives —', headers)

    def test_flags_menu_contains_key_flags(self):
        labels = {i.text for i in _flags_menu(self.ctx).selectable}
        for flag in (PlayerFlags.EXPERT_MODE, PlayerFlags.HOURGLASS,
                     PlayerFlags.MORE_PROMPT, PlayerFlags.ADMIN,
                     PlayerFlags.HAS_HORSE, PlayerFlags.WRAITH_KING_ALIVE,
                     PlayerFlags.SPUR_ALIVE):
            self.assertIn(flag.value, labels, f'{flag.name} missing from flags menu')

    def test_flags_menu_shortcuts_unique(self):
        seen: list = []
        for item in _flags_menu(self.ctx).selectable:
            for sc in item.shortcuts:
                self.assertNotIn(sc, seen,
                                 f'Duplicate shortcut {sc!r} in flags menu')
                seen.append(sc)

    def test_flags_menu_every_item_has_dot_leader(self):
        for item in _flags_menu(self.ctx).selectable:
            self.assertIsNotNone(item.dot_leader_handler,
                                 f'{item.text!r} missing dot_leader_handler')

    # -- flags menu: survival counters --

    def test_flags_menu_has_survival_counters_header(self):
        headers = {i.text for i in _flags_menu(self.ctx).menu_items if i.is_header}
        self.assertIn('— Survival Counters —', headers)

    def test_flags_menu_contains_food_and_drink(self):
        labels = {i.text for i in _flags_menu(self.ctx).selectable}
        self.assertIn('Food (Hunger)', labels)
        self.assertIn('Drink (Thirst)', labels)

    def test_food_drink_dot_leaders_show_current_value(self):
        self.ctx.player.food = 7
        self.ctx.player.drink = 3
        sel = {i.text: i for i in _flags_menu(self.ctx).selectable}
        self.assertEqual(sel['Food (Hunger)'].dot_leader_handler(self.ctx), '7')
        self.assertEqual(sel['Drink (Thirst)'].dot_leader_handler(self.ctx), '3')

    # -- names menu --

    def test_names_menu_has_expected_items(self):
        labels = {i.text for i in _names_menu(self.ctx).selectable}
        for name in ('Player Name', 'Ally 1', 'Ally 2', 'Ally 3', 'Horse'):
            self.assertIn(name, labels)

    # -- statistics menu --

    def test_statistics_editable_fields_have_dot_leaders(self):
        sel = {i.text: i for i in _statistics_menu(self.ctx).selectable}
        for field_name in ('Age', 'Class', 'Guild', 'Race'):
            self.assertIn(field_name, sel)
            self.assertIsNotNone(sel[field_name].dot_leader_handler,
                                 f'{field_name!r} missing dot_leader_handler')


# ---------------------------------------------------------------------------
# 4. Flag toggle action
# ---------------------------------------------------------------------------

class TestFlagToggleAction(unittest.IsolatedAsyncioTestCase):

    def setUp(self):
        self.ctx = _MockCtx()

    async def _toggle(self, flag: PlayerFlags) -> None:
        menu = _flags_menu(self.ctx)
        item = next(i for i in menu.selectable if i.text == flag.value)
        result = item.action(self.ctx)
        if asyncio.iscoroutine(result):
            await result

    async def test_toggle_off_to_on(self):
        self.assertFalse(self.ctx.player.query_flag(PlayerFlags.EXPERT_MODE))
        await self._toggle(PlayerFlags.EXPERT_MODE)
        self.assertTrue(self.ctx.player.query_flag(PlayerFlags.EXPERT_MODE))

    async def test_toggle_on_to_off(self):
        self.ctx.player.set_flag(PlayerFlags.EXPERT_MODE)
        await self._toggle(PlayerFlags.EXPERT_MODE)
        self.assertFalse(self.ctx.player.query_flag(PlayerFlags.EXPERT_MODE))

    async def test_toggle_sends_flag_name_and_status(self):
        await self._toggle(PlayerFlags.EXPERT_MODE)
        combined = ' '.join(self.ctx.sent)
        self.assertIn('Expert Mode', combined)
        self.assertIn('On', combined)

    async def test_double_toggle_restores_state(self):
        before = self.ctx.player.query_flag(PlayerFlags.HOURGLASS)
        await self._toggle(PlayerFlags.HOURGLASS)
        await self._toggle(PlayerFlags.HOURGLASS)
        self.assertEqual(self.ctx.player.query_flag(PlayerFlags.HOURGLASS), before)

    async def test_every_flag_item_toggles_without_error(self):
        for item in _flags_menu(self.ctx).selectable:
            result = item.action(self.ctx)
            if asyncio.iscoroutine(result):
                await result


# ---------------------------------------------------------------------------
# 4a2. Command Settings menu — whereat_hidden toggle
# ---------------------------------------------------------------------------

class TestCommandSettingsMenu(unittest.IsolatedAsyncioTestCase):

    def setUp(self):
        self.ctx = _MockCtx()

    def _item(self):
        menu = _command_settings_menu(self.ctx)
        return next(i for i in menu.selectable if i.text == 'Whereat Hidden')

    async def test_dot_leader_reflects_current_value(self):
        item = self._item()
        self.assertEqual(item.dot_leader_handler(self.ctx), 'No')
        self.ctx.player.command_settings.whereat_hidden = True
        self.assertEqual(item.dot_leader_handler(self.ctx), 'Yes')

    async def test_toggle_off_to_on(self):
        item = self._item()
        self.assertFalse(self.ctx.player.command_settings.whereat_hidden)
        await item.action(self.ctx)
        self.assertTrue(self.ctx.player.command_settings.whereat_hidden)
        self.assertTrue(self.ctx.player.unsaved_changes)

    async def test_toggle_on_to_off(self):
        self.ctx.player.command_settings.whereat_hidden = True
        item = self._item()
        await item.action(self.ctx)
        self.assertFalse(self.ctx.player.command_settings.whereat_hidden)

    async def test_toggle_sends_status_message(self):
        item = self._item()
        await item.action(self.ctx)
        combined = ' '.join(self.ctx.sent)
        self.assertIn('Whereat Hidden', combined)
        self.assertIn('Yes', combined)


class TestCommandSettingsNewsMenu(unittest.IsolatedAsyncioTestCase):

    def _item(self, ctx, text):
        menu = _command_settings_menu(ctx)
        return next(i for i in menu.selectable if i.text == text)

    async def test_show_all_dot_leader_reflects_current_value(self):
        ctx = _MockCtx()
        item = self._item(ctx, 'News Show All')
        self.assertEqual(item.dot_leader_handler(ctx), 'No')
        ctx.player.command_settings.news.show_all = True
        self.assertEqual(item.dot_leader_handler(ctx), 'Yes')

    async def test_show_all_toggles_and_marks_unsaved(self):
        ctx = _MockCtx()
        item = self._item(ctx, 'News Show All')
        await item.action(ctx)
        self.assertTrue(ctx.player.command_settings.news.show_all)
        self.assertTrue(ctx.player.unsaved_changes)
        await item.action(ctx)
        self.assertFalse(ctx.player.command_settings.news.show_all)

    async def test_last_read_dot_leader_shows_never_when_unset(self):
        ctx = _MockCtx()
        item = self._item(ctx, 'News Last Read')
        self.assertEqual(item.dot_leader_handler(ctx), '(never)')

    async def test_last_read_dot_leader_shows_date_when_set(self):
        ctx = _MockCtx()
        ctx.player.command_settings.news.last_read = '2026-08-19T12:00:00'
        item = self._item(ctx, 'News Last Read')
        self.assertEqual(item.dot_leader_handler(ctx), '2026-08-19')

    async def test_edit_last_read_blank_leaves_unchanged(self):
        ctx = _MockCtx(responses=[''])
        ctx.player.command_settings.news.last_read = '2026-08-19T00:00:00'
        item = self._item(ctx, 'News Last Read')
        await item.action(ctx)
        self.assertEqual(ctx.player.command_settings.news.last_read, '2026-08-19T00:00:00')
        self.assertIn('Unchanged.', ctx.sent)

    async def test_edit_last_read_absolute_date_sets_cursor(self):
        ctx = _MockCtx(responses=['8/25/26'])
        item = self._item(ctx, 'News Last Read')
        await item.action(ctx)
        self.assertEqual(ctx.player.command_settings.news.last_read, '2026-08-25T00:00:00')
        self.assertTrue(ctx.player.unsaved_changes)

    async def test_edit_last_read_offset_from_current(self):
        ctx = _MockCtx(responses=['+3'])
        ctx.player.command_settings.news.last_read = '2026-08-19T00:00:00'
        item = self._item(ctx, 'News Last Read')
        await item.action(ctx)
        self.assertEqual(ctx.player.command_settings.news.last_read, '2026-08-22T00:00:00')

    async def test_edit_last_read_offset_from_today_when_unset(self):
        import datetime
        ctx = _MockCtx(responses=['-1'])
        item = self._item(ctx, 'News Last Read')
        await item.action(ctx)
        expected = (datetime.date.today() - datetime.timedelta(days=1)).isoformat() + 'T00:00:00'
        self.assertEqual(ctx.player.command_settings.news.last_read, expected)

    async def test_edit_last_read_clear_resets_cursor(self):
        ctx = _MockCtx(responses=['clear'])
        ctx.player.command_settings.news.last_read = '2026-08-19T00:00:00'
        item = self._item(ctx, 'News Last Read')
        await item.action(ctx)
        self.assertIsNone(ctx.player.command_settings.news.last_read)
        self.assertTrue(ctx.player.unsaved_changes)

    async def test_edit_last_read_invalid_input_leaves_unchanged(self):
        ctx = _MockCtx(responses=['not a date at all!!'])
        ctx.player.command_settings.news.last_read = '2026-08-19T00:00:00'
        item = self._item(ctx, 'News Last Read')
        await item.action(ctx)
        self.assertEqual(ctx.player.command_settings.news.last_read, '2026-08-19T00:00:00')
        self.assertIn("Didn't understand that date.", ctx.sent)


class TestCommandSettingsReplyTargetMenu(unittest.IsolatedAsyncioTestCase):
    """'Last Paged' / 'Last Whispered' entries -- the '#reply'/'#r' target
    for commands/page.py and commands/whisper.py, editable by an admin."""

    def _item(self, ctx, text):
        menu = _command_settings_menu(ctx)
        return next(i for i in menu.selectable if i.text == text)

    def _ctx(self, responses=None):
        import types
        ctx = _MockCtx(responses=responses)
        ctx.server = types.SimpleNamespace(clients={})
        return ctx

    async def test_dot_leader_shows_none_when_unset(self):
        ctx = self._ctx()
        self.assertEqual(self._item(ctx, 'Last Paged').dot_leader_handler(ctx), '(none)')
        self.assertEqual(self._item(ctx, 'Last Whispered').dot_leader_handler(ctx), '(none)')

    async def test_dot_leader_shows_name_when_set(self):
        ctx = self._ctx()
        ctx.player.command_settings.page.last_paged = 'Alice'
        self.assertEqual(self._item(ctx, 'Last Paged').dot_leader_handler(ctx), 'Alice')

    async def test_blank_leaves_unchanged(self):
        ctx = self._ctx(responses=[''])
        ctx.player.command_settings.page.last_paged = 'Alice'
        await self._item(ctx, 'Last Paged').action(ctx)
        self.assertEqual(ctx.player.command_settings.page.last_paged, 'Alice')
        self.assertFalse(ctx.player.unsaved_changes)

    async def test_dash_clears(self):
        ctx = self._ctx(responses=['-'])
        ctx.player.command_settings.whisper.last_whispered = 'Bob'
        await self._item(ctx, 'Last Whispered').action(ctx)
        self.assertIsNone(ctx.player.command_settings.whisper.last_whispered)
        self.assertTrue(ctx.player.unsaved_changes)

    async def test_sets_to_existing_player_canonical_casing(self):
        ctx = self._ctx(responses=['alice'])
        with unittest.mock.patch('tada_utilities.player_exists', return_value=True), \
             unittest.mock.patch('tada_utilities.find_players', return_value=['Alice']):
            await self._item(ctx, 'Last Paged').action(ctx)
        self.assertEqual(ctx.player.command_settings.page.last_paged, 'Alice')
        self.assertTrue(ctx.player.unsaved_changes)

    async def test_unknown_player_rejected(self):
        ctx = self._ctx(responses=['Nobody'])
        with unittest.mock.patch('tada_utilities.player_exists', return_value=False):
            await self._item(ctx, 'Last Paged').action(ctx)
        self.assertIsNone(ctx.player.command_settings.page.last_paged)
        self.assertFalse(ctx.player.unsaved_changes)
        self.assertIn('No such player "Nobody".', ctx.sent)


class TestCommandSettingsLastHistoryMenu(unittest.IsolatedAsyncioTestCase):
    """'Page/Whisper #last Limit' and 'Page/Whisper History' entries."""

    def _item(self, ctx, text):
        menu = _command_settings_menu(ctx)
        return next(i for i in menu.selectable if i.text == text)

    async def test_limit_dot_leader_reflects_value(self):
        ctx = _MockCtx()
        item = self._item(ctx, 'Page #last Limit')
        self.assertEqual(item.dot_leader_handler(ctx), '5')
        ctx.player.command_settings.page.last_limit = 8
        self.assertEqual(item.dot_leader_handler(ctx), '8')

    async def test_limit_edit_sets_and_marks_unsaved(self):
        ctx = _MockCtx(responses=['3'])
        await self._item(ctx, 'Page #last Limit').action(ctx)
        self.assertEqual(ctx.player.command_settings.page.last_limit, 3)
        self.assertTrue(ctx.player.unsaved_changes)

    async def test_limit_edit_out_of_range_keeps_prompting_then_cancels(self):
        # 99 rejected, then blank cancels -> unchanged
        ctx = _MockCtx(responses=['99', ''])
        await self._item(ctx, 'Whisper #last Limit').action(ctx)
        self.assertEqual(ctx.player.command_settings.whisper.last_limit, 5)

    async def test_history_dot_leader_shows_count(self):
        ctx = _MockCtx()
        ctx.player.command_settings.page.history = [
            {'name': 'Alice', 'at': 'x'}, {'name': 'Bob', 'at': 'x'}]
        self.assertEqual(
            self._item(ctx, 'Page History').dot_leader_handler(ctx), '2 entries')

    async def test_history_empty_reports_and_no_prompt(self):
        ctx = _MockCtx()
        await self._item(ctx, 'Page History').action(ctx)
        self.assertIn('Page History: (empty)', ctx.sent)

    async def test_history_clear_on_yes(self):
        ctx = _MockCtx(responses=['y'])
        ctx.player.command_settings.whisper.history = [{'name': 'Alice', 'at': 'x'}]
        await self._item(ctx, 'Whisper History').action(ctx)
        self.assertEqual(ctx.player.command_settings.whisper.history, [])
        self.assertTrue(ctx.player.unsaved_changes)

    async def test_history_kept_on_blank(self):
        ctx = _MockCtx(responses=[''])
        ctx.player.command_settings.page.history = [{'name': 'Alice', 'at': 'x'}]
        await self._item(ctx, 'Page History').action(ctx)
        self.assertEqual(len(ctx.player.command_settings.page.history), 1)


# ---------------------------------------------------------------------------
# 4b. Survival counter (Food/Drink) action
# ---------------------------------------------------------------------------

class TestSurvivalCounterAction(unittest.IsolatedAsyncioTestCase):

    async def _invoke(self, ctx, label: str) -> None:
        menu = _flags_menu(ctx)
        item = next(i for i in menu.selectable if i.text == label)
        await item.action(ctx)

    async def test_food_set_to_valid_value(self):
        ctx = _MockCtx(responses=['12'])
        await self._invoke(ctx, 'Food (Hunger)')
        self.assertEqual(ctx.player.food, 12)
        self.assertTrue(ctx.player.unsaved_changes)

    async def test_drink_set_to_valid_value(self):
        ctx = _MockCtx(responses=['4'])
        await self._invoke(ctx, 'Drink (Thirst)')
        self.assertEqual(ctx.player.drink, 4)

    async def test_food_can_be_set_to_zero(self):
        ctx = _MockCtx(responses=['0'])
        await self._invoke(ctx, 'Food (Hunger)')
        self.assertEqual(ctx.player.food, 0)

    async def test_food_can_be_set_to_max(self):
        from config import config
        ctx = _MockCtx(responses=[str(config.survival_max)])
        await self._invoke(ctx, 'Food (Hunger)')
        self.assertEqual(ctx.player.food, config.survival_max)

    async def test_out_of_range_value_rejected_and_unchanged(self):
        from config import config
        ctx = _MockCtx(responses=[str(config.survival_max + 1), ''])
        ctx.player.food = 15
        await self._invoke(ctx, 'Food (Hunger)')
        self.assertEqual(ctx.player.food, 15)

    async def test_blank_cancels_without_changing_value(self):
        ctx = _MockCtx(responses=[''])
        ctx.player.drink = 9
        await self._invoke(ctx, 'Drink (Thirst)')
        self.assertEqual(ctx.player.drink, 9)


# ---------------------------------------------------------------------------
# 5. Attributes action
# ---------------------------------------------------------------------------

class TestAttributesAction(unittest.IsolatedAsyncioTestCase):

    async def _invoke(self, ctx, stat: PlayerStat):
        menu = _attributes_menu(ctx)
        item = next(i for i in menu.selectable if i.text == stat.value)
        result = item.action(ctx)
        if asyncio.iscoroutine(result):
            await result

    async def test_valid_input_updates_stat(self):
        stat = list(PlayerStat)[0]
        ctx = _MockCtx(responses=['15'])
        await self._invoke(ctx, stat)
        self.assertEqual(ctx.player.stats[stat], 15)

    async def test_blank_input_leaves_stat_unchanged(self):
        stat = list(PlayerStat)[0]
        ctx = _MockCtx(responses=[''])
        original = ctx.player.stats[stat]
        await self._invoke(ctx, stat)
        self.assertEqual(ctx.player.stats[stat], original)

    async def test_energy_accepts_25(self):
        ctx = _MockCtx(responses=['25'])
        await self._invoke(ctx, PlayerStat.EGY)
        self.assertEqual(ctx.player.stats[PlayerStat.EGY], 25)

    async def test_energy_rejects_above_25(self):
        ctx = _MockCtx(responses=['26', ''])
        original = ctx.player.stats[PlayerStat.EGY]
        await self._invoke(ctx, PlayerStat.EGY)
        self.assertEqual(ctx.player.stats[PlayerStat.EGY], original)

    async def test_dot_leader_shows_current_value(self):
        ctx = _MockCtx()
        ctx.player.stats[PlayerStat.CON] = 14
        menu = _attributes_menu(ctx)
        item = next(i for i in menu.selectable if i.text == PlayerStat.CON.value)
        self.assertEqual(item.dot_leader_handler(ctx), '14')


# ---------------------------------------------------------------------------
# 6. Names action
# ---------------------------------------------------------------------------

class TestNamesAction(unittest.IsolatedAsyncioTestCase):

    async def _invoke_name(self, ctx):
        menu = _names_menu(ctx)
        item = next(i for i in menu.selectable if i.text == 'Player Name')
        result = item.action(ctx)
        if asyncio.iscoroutine(result):
            await result

    async def test_new_name_applied(self):
        ctx = _MockCtx(responses=['Railbender'])
        await self._invoke_name(ctx)
        self.assertEqual(ctx.player.name, 'Railbender')

    async def test_blank_input_preserves_name(self):
        ctx = _MockCtx(responses=[''])
        ctx.player.name = 'OldName'
        await self._invoke_name(ctx)
        self.assertEqual(ctx.player.name, 'OldName')

    async def test_dot_leader_shows_current_name(self):
        ctx = _MockCtx()
        ctx.player.name = 'Pinacolada'
        menu = _names_menu(ctx)
        item = next(i for i in menu.selectable if i.text == 'Player Name')
        self.assertEqual(item.dot_leader_handler(ctx), 'Pinacolada')


# ---------------------------------------------------------------------------
# 7. Alignment action
# ---------------------------------------------------------------------------

class TestAlignmentAction(unittest.IsolatedAsyncioTestCase):

    async def _invoke(self, ctx, label: str):
        menu = _alignment_menu(ctx)
        item = next(i for i in menu.selectable if i.text == label)
        result = item.action(ctx)
        if asyncio.iscoroutine(result):
            await result

    async def test_pick_natural_alignment(self):
        ctx = _MockCtx(responses=['1'])
        await self._invoke(ctx, 'Natural Alignment')
        self.assertEqual(ctx.player.natural_alignment, list(Alignment)[0])

    async def test_pick_current_alignment_second_option(self):
        options = list(Alignment)
        ctx = _MockCtx(responses=['2'])
        await self._invoke(ctx, 'Current Alignment')
        self.assertEqual(ctx.player.current_alignment, options[1])

    async def test_blank_input_leaves_unchanged(self):
        ctx = _MockCtx(responses=[''])
        ctx.player.natural_alignment = Alignment.NEUTRAL
        await self._invoke(ctx, 'Natural Alignment')
        self.assertEqual(ctx.player.natural_alignment, Alignment.NEUTRAL)

    async def test_dot_leader_reflects_current(self):
        ctx = _MockCtx()
        ctx.player.current_alignment = Alignment.EVIL
        menu = _alignment_menu(ctx)
        item = next(i for i in menu.selectable if i.text == 'Current Alignment')
        self.assertIn('Evil', item.dot_leader_handler(ctx))


# ---------------------------------------------------------------------------
# 8. Statistics action
# ---------------------------------------------------------------------------

class TestStatisticsAction(unittest.IsolatedAsyncioTestCase):

    async def _invoke(self, ctx, label: str):
        menu = _statistics_menu(ctx)
        item = next(i for i in menu.selectable if i.text == label)
        result = item.action(ctx)
        if asyncio.iscoroutine(result):
            await result

    async def test_edit_age_valid(self):
        ctx = _MockCtx(responses=['30'])
        await self._invoke(ctx, 'Age')
        self.assertEqual(ctx.player.age, 30)

    async def test_edit_age_cancel_unchanged(self):
        ctx = _MockCtx(responses=[''])
        ctx.player.age = 25
        await self._invoke(ctx, 'Age')
        self.assertEqual(ctx.player.age, 25)

    async def test_edit_class(self):
        ctx = _MockCtx(responses=['1'])
        await self._invoke(ctx, 'Class')
        self.assertEqual(ctx.player.char_class, list(PlayerClass)[0])

    async def test_edit_class_non_numeric_unchanged(self):
        ctx = _MockCtx(responses=['abc'])
        original = ctx.player.char_class
        await self._invoke(ctx, 'Class')
        self.assertEqual(ctx.player.char_class, original)

    async def test_edit_guild(self):
        ctx = _MockCtx(responses=['1'])
        await self._invoke(ctx, 'Guild')
        self.assertEqual(ctx.player.guild, list(Guild)[0])

    async def test_edit_race(self):
        ctx = _MockCtx(responses=['1'])
        await self._invoke(ctx, 'Race')
        self.assertEqual(ctx.player.char_race, list(PlayerRace)[0])

    async def test_age_dot_leader(self):
        ctx = _MockCtx()
        ctx.player.age = 33
        menu = _statistics_menu(ctx)
        item = next(i for i in menu.selectable if i.text == 'Age')
        self.assertEqual(item.dot_leader_handler(ctx), '33')

    async def test_edit_birthday_numeric_month(self):
        ctx = _MockCtx(responses=['09-16'])
        await self._invoke(ctx, 'Birthday')
        self.assertEqual((ctx.player.birthday.month, ctx.player.birthday.day), (9, 16))

    async def test_edit_birthday_month_name_prefix(self):
        """Ryan: EditPlayer's birthday editor should accept the same
        month-name-prefix input as character creation's."""
        ctx = _MockCtx(responses=['Sep-16'])
        await self._invoke(ctx, 'Birthday')
        self.assertEqual((ctx.player.birthday.month, ctx.player.birthday.day), (9, 16))

    async def test_edit_birthday_full_month_name(self):
        ctx = _MockCtx(responses=['September-16'])
        await self._invoke(ctx, 'Birthday')
        self.assertEqual((ctx.player.birthday.month, ctx.player.birthday.day), (9, 16))

    async def test_edit_birthday_invalid_month_name_rejected(self):
        ctx = _MockCtx(responses=['xyz-16'])
        original = getattr(ctx.player, 'birthday', None)
        await self._invoke(ctx, 'Birthday')
        self.assertEqual(getattr(ctx.player, 'birthday', None), original)
        self.assertIn('Invalid date', ' '.join(ctx.sent))

    async def test_edit_birthday_blank_cancels(self):
        ctx = _MockCtx(responses=[''])
        original = getattr(ctx.player, 'birthday', None)
        await self._invoke(ctx, 'Birthday')
        self.assertEqual(getattr(ctx.player, 'birthday', None), original)


# ---------------------------------------------------------------------------
# 9. Integration — full run_menu navigation
# ---------------------------------------------------------------------------

def _admin_ctx(responses=None, player=None):
    ctx = _MockCtx(responses=responses, player=player)
    ctx.player.set_flag(PlayerFlags.ADMIN)
    return ctx


class TestIntegration(unittest.IsolatedAsyncioTestCase):
    """
    Drive EditPlayerCommand.execute() end-to-end with a scripted ctx.

    Each call to ctx.prompt() pops one item from the response queue.
    navigate_menu calls ctx.prompt('Choice', ...) after every menu display.
    Inline action prompts (_prompt_int, list pickers) also consume items.

    Flags/Counters is item 7 in the main menu.
    Expert Mode is item 1 in the flags menu.

    Scripted navigation to toggle Expert Mode and return:
        Main displayed   → '7'  → push Flags submenu
        Flags displayed  → '1'  → run toggle action
        Flags displayed  → ''   → pop Flags submenu
        Main displayed   → ''   → pop main menu, done
    """

    async def test_only_staff_get_in(self):
        for args in ((), ('gadget',)):
            with self.subTest(args=args):
                ctx = _MockCtx(responses=['7', '1', '', ''])
                result = await EditPlayerCommand().execute(ctx, *args)
                self.assertFalse(result.success)
                self.assertEqual(ctx.sent, ['You lack the authority to do that.'])
                self.assertFalse(ctx.player.query_flag(PlayerFlags.EXPERT_MODE))

    async def test_dungeon_master_can_edit_but_not_make_admins(self):
        labels = [i.text for i in _flags_menu(_MockCtx()).selectable]
        admin_item = str(labels.index(PlayerFlags.ADMIN.value) + 1)
        ctx = _MockCtx(responses=['7', '1', admin_item, '', ''])
        ctx.player.set_flag(PlayerFlags.DUNGEON_MASTER)
        await EditPlayerCommand().execute(ctx)
        self.assertTrue(ctx.player.query_flag(PlayerFlags.EXPERT_MODE))
        self.assertFalse(ctx.player.query_flag(PlayerFlags.ADMIN))
        self.assertIn('Only an Administrator can change that.', ctx.sent)

        ctx = _admin_ctx(responses=['7', admin_item, '', ''])
        await EditPlayerCommand().execute(ctx)
        self.assertFalse(ctx.player.query_flag(PlayerFlags.ADMIN))     # switched off

    async def test_immediate_exit_returns_success(self):
        result = await EditPlayerCommand().execute(_admin_ctx(responses=['']))
        self.assertTrue(result.success)

    async def test_command_produces_output(self):
        ctx = _admin_ctx(responses=[''])
        await EditPlayerCommand().execute(ctx)
        self.assertGreater(len(ctx.sent), 0)

    async def test_toggle_expert_mode_via_navigation(self):
        # Main → Flags/Counters (7) → Expert Mode (1) → up → up
        ctx = _admin_ctx(responses=['7', '1', '', ''])
        self.assertFalse(ctx.player.query_flag(PlayerFlags.EXPERT_MODE))
        await EditPlayerCommand().execute(ctx)
        self.assertTrue(ctx.player.query_flag(PlayerFlags.EXPERT_MODE))

    async def test_enter_submenu_then_exit(self):
        # Enter Attributes (item 3), exit immediately, exit main
        ctx = _admin_ctx(responses=['3', '', ''])
        result = await EditPlayerCommand().execute(ctx)
        self.assertTrue(result.success)

    async def test_edit_age_via_navigation(self):
        # Main → Statistics (12) → Age (1) → 30 → up → up
        ctx = _admin_ctx(responses=['12', '1', '30', '', ''])
        await EditPlayerCommand().execute(ctx)
        self.assertEqual(ctx.player.age, 30)

    async def test_toggle_twice_restores_flag(self):
        player = _MockPlayer()
        for _ in range(2):
            ctx = _admin_ctx(responses=['7', '1', '', ''], player=player)
            await EditPlayerCommand().execute(ctx)
        self.assertFalse(player.query_flag(PlayerFlags.EXPERT_MODE))

    async def test_unknown_choice_does_not_crash(self):
        # 'zzz' is not a valid shortcut; menu re-prompts, then '' exits
        ctx = _admin_ctx(responses=['zzz', ''])
        result = await EditPlayerCommand().execute(ctx)
        self.assertTrue(result.success)

    async def test_edit_attribute_via_navigation(self):
        # Main → Attributes (3) → first stat (1) → 15 → up → up
        # (attributes 1-7 cap at 18 per the BASIC -- see _attributes_menu())
        ctx  = _admin_ctx(responses=['3', '1', '15', '', ''])
        stat = list(PlayerStat)[0]
        await EditPlayerCommand().execute(ctx)
        self.assertEqual(ctx.player.stats[stat], 15)

    async def test_set_combination_via_navigation(self):
        # Main → Combinations (5) → first combination type (1) → value → up → up
        ctx        = _admin_ctx(responses=['5', '1', '04-05-09', '', ''])
        combo_type = list(CombinationTypes)[0]
        await EditPlayerCommand().execute(ctx)
        obj = (ctx.player.combinations.get(combo_type)
               or ctx.player.combinations.get(combo_type.value)
               or ctx.player.combinations.get(combo_type.name))
        self.assertIsNotNone(obj)
        self.assertEqual(obj.combination, (4, 5, 9))


# ---------------------------------------------------------------------------
# 10. Character / NPC Stats — _edit_ally_stats (strength / to-hit / HP,
#     clamped to bar/ally_data.py's canonical SPUR ceilings)
# ---------------------------------------------------------------------------

class TestEditAllyStats(unittest.IsolatedAsyncioTestCase):

    def _ally(self, name='ROBIN', strength=9, to_hit=4, hp=18):
        from bar.ally_data import Ally, AllyStatus
        a = Ally(name, 'm', strength, to_hit, [])
        a.status = AllyStatus.SERVANT
        a.hit_points = hp
        return a

    async def test_edit_strength_sets_value_and_marks_unsaved(self):
        from commands.editplayer import _edit_ally_stats
        ally = self._ally(strength=25)
        ctx  = _MockCtx(responses=['s', '12', ''])
        await _edit_ally_stats(ctx, ally)
        self.assertEqual(ally.strength, 12)
        self.assertTrue(ctx.player.unsaved_changes)

    async def test_edit_to_hit_and_hp_in_one_visit(self):
        from commands.editplayer import _edit_ally_stats
        ally = self._ally(to_hit=4, hp=18)
        ctx  = _MockCtx(responses=['t', '7', 'h', '30', ''])
        await _edit_ally_stats(ctx, ally)
        self.assertEqual(ally.to_hit, 7)
        self.assertEqual(ally.hit_points, 30)

    async def test_strength_above_cap_is_rejected(self):
        from bar.ally_data import ALLY_STRENGTH_MAX
        from commands.editplayer import _edit_ally_stats
        ally = self._ally(strength=10)
        # 99 is over ALLY_STRENGTH_MAX (25) -> _prompt_int loops, then blank
        # cancels the sub-prompt, then blank finishes the stat menu.
        ctx  = _MockCtx(responses=['s', str(ALLY_STRENGTH_MAX + 74), '', ''])
        await _edit_ally_stats(ctx, ally)
        self.assertEqual(ally.strength, 10)

    async def test_hp_above_cap_is_rejected(self):
        from bar.ally_data import ALLY_HP_MAX
        from commands.editplayer import _edit_ally_stats
        ally = self._ally(hp=20)
        ctx  = _MockCtx(responses=['h', str(ALLY_HP_MAX + 1), '', ''])
        await _edit_ally_stats(ctx, ally)
        self.assertEqual(ally.hit_points, 20)

    async def test_blank_first_input_is_a_no_op(self):
        from commands.editplayer import _edit_ally_stats
        ally = self._ally(strength=9)
        ctx  = _MockCtx(responses=[''])
        await _edit_ally_stats(ctx, ally)
        self.assertEqual(ally.strength, 9)
        self.assertFalse(ctx.player.unsaved_changes)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    import logging
    logging.basicConfig(level=logging.WARNING,
                        format='%(levelname)s %(name)s: %(message)s')
    unittest.main()
