"""tests/new-player/test_ready_to_play.py

Newcomers arrive able to fight: new characters have their starter weapon in
hand, guests are a ready-made Fighter who's told what to do, and nothing
typed at the login prompt after the first word is logged.
"""
from __future__ import annotations

import json
import logging
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from base_classes import PlayerClass, PlayerRace, PlayerStat
from commands.base_command import Mode
from commands.command_processor import CommandProcessor
from commands.connect import ConnectCommand
from commands.new_player import _assign_equipment
from network_context import GuestPlayer
from player import Player

_SERVER_DIR = Path(__file__).resolve().parents[2]


def _load(name):
    data = json.loads((_SERVER_DIR / name).read_text())
    return data if isinstance(data, list) else next(iter(data.values()))


def _server():
    return SimpleNamespace(items=_load('objects.json'), weapons=_load('weapons.json'),
                           messages={int(number): text for number, text in json.loads(
                               (_SERVER_DIR / 'messages.json').read_text()).items()},
                           clients={})


def _sent(ctx) -> str:
    lines = []
    for call in ctx.send.await_args_list:
        for arg in call.args:
            lines.extend(arg if isinstance(arg, list) else [arg])
    return '\n'.join(lines)


class TestStarterWeaponReadied(unittest.IsolatedAsyncioTestCase):

    async def _equip(self, char_class, strength=12):
        player = Player(name='Rulan', char_class=char_class, char_race=PlayerRace.HUMAN)
        player.stats[PlayerStat.STR] = strength
        ctx = SimpleNamespace(player=player, server=_server(), send=AsyncMock())
        await _assign_equipment(ctx)
        return player, _sent(ctx)

    async def test_every_hand_weapon_is_readied(self):
        for char_class in PlayerClass:
            if char_class in (PlayerClass.ARCHER, PlayerClass.RANGER):
                continue
            with self.subTest(char_class=char_class):
                player, sent = await self._equip(char_class)
                self.assertIsNotNone(player.readied_weapon)
                self.assertIn("in your hand", sent)

    async def test_bow_and_sling_wait_for_ammunition(self):
        """Empty, they'd miss every time: worse than bare hands."""
        for char_class in (PlayerClass.ARCHER, PlayerClass.RANGER):
            with self.subTest(char_class=char_class):
                player, sent = await self._equip(char_class)
                self.assertIsNone(player.readied_weapon)
                self.assertIn('needs ammunition', sent)

    async def test_too_weak_to_hold_it(self):
        player, sent = await self._equip(PlayerClass.FIGHTER, strength=3)
        self.assertIsNone(player.readied_weapon)
        self.assertIn('too weak', sent)


class TestGuest(unittest.IsolatedAsyncioTestCase):

    async def _connect(self):
        ctx = MagicMock()
        ctx.player, ctx.server = GuestPlayer(), _server()
        ctx.send = AsyncMock()
        await ConnectCommand().execute(ctx, 'guest')
        return ctx.player, _sent(ctx)

    async def test_guest_is_a_fighter_who_can_fight(self):
        player, _ = await self._connect()
        self.assertEqual(player.char_class, PlayerClass.FIGHTER)
        self.assertEqual(player.char_race, PlayerRace.HUMAN)
        self.assertEqual(player.hit_points, 20)
        self.assertGreaterEqual(player.stats[PlayerStat.STR], 15)
        self.assertEqual(player.readied_weapon.name.upper(), 'LONG SWORD')
        self.assertEqual((player.shield, player.armor), (60, 60))
        self.assertEqual(len(list(player.inventory.entries())), 3)

    async def test_guest_gets_the_story_and_first_steps(self):
        _, sent = await self._connect()
        self.assertIn('Welcome to the Land of SPUR!', sent)
        for word in ('LOOK', 'READY', 'ATTACK', 'FLEE', 'HELP'):
            self.assertIn(f'|command|{word}|reset|', sent)
        for line in sent.partition('Your first steps')[2].split('\n\n')[0].splitlines():
            self.assertLessEqual(len(line.replace('|command|', '').replace('|reset|', '')), 40)
        self.assertLess(sent.index('Land of SPUR'), sent.index('Your first steps'))


class TestPasswordsAreNotLogged(unittest.IsolatedAsyncioTestCase):

    async def test_connect(self):
        ctx = MagicMock()
        ctx.player, ctx.server, ctx.send = GuestPlayer(), _server(), AsyncMock()
        processor = CommandProcessor()
        processor.register_command(ConnectCommand())
        processor.current_mode = Mode.LOGIN
        with self.assertLogs(level=logging.DEBUG) as logs:
            await processor.process_input('connect no-such-player open-sesame', ctx=ctx)
        self.assertTrue(any('dispatch' in line for line in logs.output))
        self.assertFalse(any('open-sesame' in line for line in logs.output))


if __name__ == '__main__':
    unittest.main()
