"""tests/combat/test_monster_damage.py

What a monster's blow costs: the damage and Strength formula (SPUR.COMBAT.S:
306), a Strength of 0 counting as 0, and the one turn's grace that keeps an
unhurt level 1 player alive (combat/engine.py's _spare_rookie()).
"""
from __future__ import annotations

import random
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from combat.engine import CombatSession
from combat.resolution import MonsterAttackResult, monster_attacks
from player import Player

_MONSTER = {'name': 'TROLL', 'strength': 20, 'to_hit': 3, 'flags': {}}


def _player(**attrs) -> Player:
    player = Player(name='Rulan')
    player.stats.update({'Strength': 15, 'Dexterity': 12})
    player.shield = player.armor = 0
    for name, value in attrs.items():
        setattr(player, name, value)
    return player


def _ctx(player):
    ctx = MagicMock()
    ctx.player = player
    ctx.send, ctx.send_room = AsyncMock(), AsyncMock()
    ctx.client.room = 1
    return ctx


def _sent(ctx) -> str:
    lines = []
    for call in ctx.send.await_args_list:
        for arg in call.args:
            lines.extend(arg if isinstance(arg, list) else [arg])
    return '\n'.join(lines)


class TestDamageFormula(unittest.TestCase):

    def _hit(self, damage_roll, strength=15):
        """d10s: 1 to hit, then 3+3+3 (averaging 3), +5 for size = 8 potential."""
        player = _player(stats={'Strength': strength})
        rolls  = iter([1, 3, 3, 3, damage_roll])
        with patch('combat.resolution.random.randint', side_effect=lambda *a: next(rolls)), \
             patch('logon_events.birthday.is_birthday_today', return_value=False):
            return monster_attacks(_MONSTER, player)

    def test_full_damage_costs_no_strength(self):
        result = self._hit(8)
        self.assertEqual((result.damage, result.strength_lost), (8, 0))

    def test_half_of_what_was_avoided_comes_off_strength(self):
        result = self._hit(2)
        self.assertEqual((result.damage, result.strength_lost), (2, 3))

    def test_never_takes_the_last_of_your_strength(self):
        self.assertEqual(self._hit(2, strength=4).strength_lost, 3)
        self.assertEqual(self._hit(2, strength=3).strength_lost, 0)
        self.assertEqual(self._hit(2, strength=0).strength_lost, 0)

    def test_averages_near_spur(self):
        """About 4.6 hit points and 1.5 Strength a blow, against a man-sized
        monster with no protection. It used to be 8.2 and 3.8."""
        random.seed(1)
        self.addCleanup(random.seed)
        monster = dict(_MONSTER, to_hit=5)
        with patch('logon_events.birthday.is_birthday_today', return_value=False):
            hits = [r for r in (monster_attacks(monster, _player()) for _ in range(4000)) if r.hit]
        damage   = sum(r.damage for r in hits) / len(hits)
        strength = sum(r.strength_lost for r in hits) / len(hits)
        self.assertTrue(4.0 < damage < 5.2, damage)
        self.assertTrue(1.1 < strength < 2.0, strength)


class TestZeroStrength(unittest.IsolatedAsyncioTestCase):

    def test_losing_strength_at_zero_does_not_raise_it(self):
        player = _player(stats={'Strength': 0})
        session = CombatSession(_MONSTER, room_no=1)
        session._apply_monster_damage(
            SimpleNamespace(player=player), MonsterAttackResult(hit=True, damage=1, strength_lost=2))
        self.assertEqual(player.stats['Strength'], 0)

    async def test_zero_is_too_weak_to_wield(self):
        player = _player(stats={'Strength': 0}, readied_weapon=SimpleNamespace(name='SABRE'))
        ctx = _ctx(player)
        ctx.prompt = AsyncMock(return_value=None)
        session = CombatSession(_MONSTER, room_no=1)
        session._try_class_tame = AsyncMock(return_value=False)
        with patch('combat.engine.monster_attacks',
                   return_value=MonsterAttackResult(hit=False, damage=0)):
            await session._run_loop(ctx)
        self.assertIsNone(player.readied_weapon)
        self.assertIn('too weak to wield', _sent(ctx))


class TestRookieGrace(unittest.IsolatedAsyncioTestCase):

    async def _turn(self, player, *results, flags=None, ambush=False):
        session = CombatSession(dict(_MONSTER, flags=flags or {}), room_no=1)
        session._ambush_first_strike = ambush
        ctx = _ctx(player)
        with patch('combat.engine.monster_attacks', side_effect=list(results)), \
             patch('combat.engine.lost_sight_roll', return_value=False), \
             patch('combat.engine.random.randint', return_value=1):
            over = await session._monster_turn(ctx)
        return over, _sent(ctx)

    async def test_unhurt_level_1_player_survives_a_killing_blow(self):
        player = _player(hit_points=10, xp_level=1)
        over, sent = await self._turn(player, MonsterAttackResult(hit=True, damage=16))
        self.assertFalse(over)
        self.assertEqual(player.hit_points, 1)
        self.assertIn('hits you for 9 damage!', sent)
        self.assertIn('barely alive', sent)

    async def test_fire_counts_too(self):
        player = _player(hit_points=12, xp_level=1)
        await self._turn(player, MonsterAttackResult(hit=True, damage=8, fire_damage=9))
        self.assertEqual(player.hit_points, 1)

    async def test_second_swing_of_the_same_turn_cannot_finish_them(self):
        for kwargs in ({'ambush': True}, {'flags': {'double_attacks': True}}):
            with self.subTest(**kwargs):
                player = _player(hit_points=10, xp_level=1)
                over, sent = await self._turn(
                    player, MonsterAttackResult(hit=True, damage=16),
                    MonsterAttackResult(hit=True, damage=5), **kwargs)
                self.assertFalse(over)
                self.assertEqual(player.hit_points, 1)
                self.assertIn('misses you', sent)

    async def test_spell_says_the_damage_really_done(self):
        player = _player(hit_points=10, xp_level=1)
        _, sent = await self._turn(player, MonsterAttackResult(
            hit=True, damage=11, spell_cast='destroy',
            cast_narration=['The TROLL casts a destroyer spell on you!', 'Zap! You take 11 hits!']))
        self.assertEqual(player.hit_points, 1)
        self.assertIn('Zap! You take 9 hits!', sent)
        self.assertNotIn('11', sent)

    async def test_ordinary_blow_is_untouched(self):
        player = _player(hit_points=15, xp_level=1)
        _, sent = await self._turn(player, MonsterAttackResult(hit=True, damage=6))
        self.assertEqual(player.hit_points, 9)
        self.assertNotIn('barely alive', sent)

    async def test_no_grace_once_hurt_or_past_level_1(self):
        for attrs in ({'hit_points': 9, 'xp_level': 1}, {'hit_points': 10, 'xp_level': 2}):
            with self.subTest(**attrs):
                player = _player(**attrs)
                over, _ = await self._turn(player, MonsterAttackResult(hit=True, damage=16))
                self.assertTrue(over)
                self.assertEqual(player.hit_points, 0)

    async def test_the_hit_is_shown_in_red(self):
        _, sent = await self._turn(_player(hit_points=30), MonsterAttackResult(hit=True, damage=6))
        self.assertIn('|red|The TROLL hits you for 6 damage!|reset|', sent)


if __name__ == '__main__':
    unittest.main()
