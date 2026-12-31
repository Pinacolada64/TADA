"""tests/combat/test_tie_up.py — TIE <monster> (combat/tie_up.py)."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from base_classes import PlayerClass
from combat import tie_up
from combat.engine import CombatSession
from combat.resolution import AttackResult, MonsterAttackResult
from commands.tie import TieCommand
from inventory import Inventory
from items import Item, ItemCategory
from party import Party
from scenery.rope import ROPE_ID, carried_rope

TROLL = {'name': 'TROLL', 'number': 3, 'strength': 6, 'to_hit': 3}


def _ctx(name='Slick', char_class=PlayerClass.THIEF, *, rope=True, active=None):
    pack = Inventory(capacity=5)
    if rope:
        pack.add(Item(id_number=ROPE_ID, name='rope', category=ItemCategory.ITEM))
    player = SimpleNamespace(name=name, char_class=char_class, hit_points=50, inventory=pack,
                             stats={'Dexterity': 12}, readied_weapon=None, party=[], map_level=1,
                             unsaved_changes=False, ammo_rounds=0, return_key='Enter', xp_level=1,
                             is_expert=True, once_per_day=[], query_flag=lambda flag: False)
    ctx = MagicMock()
    ctx.player = player
    ctx.server = SimpleNamespace(active_combats=active if active is not None else {})
    ctx.client = SimpleNamespace(room=1)
    ctx.send = AsyncMock()
    ctx.send_room = AsyncMock()
    return ctx


def _session(ctx, monster=None):
    session = CombatSession(monster or TROLL, room_no=1)
    session.leader = ctx
    session.attackers = [ctx]
    ctx.server.active_combats[1] = session
    return session


def _sent(ctx) -> str:
    return '\n'.join(str(call.args[0]) for call in ctx.send.await_args_list)


def _roll(value):
    return patch('combat.tie_up.random.randint', return_value=value)


class TieCase(unittest.IsolatedAsyncioTestCase):

    async def tie(self, ctx, *words, roll=1):
        with _roll(roll), patch('combat.engine._give_silver') as self.give:
            return await TieCommand().execute(ctx, *words)

    async def tied(self, char_class=PlayerClass.THIEF):
        ctx = _ctx(char_class=char_class)
        session = _session(ctx)
        await self.tie(ctx, 'troll')
        ctx.send.reset_mock()
        return ctx, session


class TestTying(TieCase):

    async def test_a_thief_ties_it_up_and_picks_its_pockets(self):
        ctx = _ctx()
        session = _session(ctx)
        self.assertTrue((await self.tie(ctx, 'troll')).success)
        self.assertIsNotNone(session.tied)
        self.assertIsNone(carried_rope(ctx.player))
        self.assertIn('You tie up the TROLL! It is helpless', _sent(ctx))
        self.assertIn('find 6 silver', _sent(ctx))
        self.give.assert_called_once()

    async def test_a_failed_try_costs_the_turn_but_not_the_rope(self):
        ctx = _ctx()
        session = _session(ctx)
        result = await self.tie(ctx, 'troll', roll=100)
        self.assertTrue(result.success)
        self.assertIsNone(session.tied)
        self.assertIsNotNone(carried_rope(ctx.player))

    async def test_refusals_are_free(self):
        for ctx, monster, words in (
                (_ctx(char_class=PlayerClass.WIZARD), TROLL, 'Only a Thief or an Assassin'),
                (_ctx(rope=False), TROLL, "don't have a rope"),
                (_ctx(), {**TROLL, 'name': 'COBRA', 'number': 16}, 'slip out of any knot'),
                (_ctx(), {**TROLL, 'name': 'DRAGON!', 'number': 7, 'strength': 18}, 'too strong')):
            session = _session(ctx, monster)
            result = await self.tie(ctx)
            self.assertIn(words, _sent(ctx))
            self.assertTrue(result.data['free_turn'])
            self.assertIsNone(session.tied)

    async def test_a_strong_one_takes_two(self):
        ctx, friend = _ctx(), _ctx('Friend')
        session = _session(ctx, {**TROLL, 'strength': 18})
        session.attackers.append(friend)
        await self.tie(ctx, 'troll')
        self.assertEqual(session.tied.turns_left, 2)

    async def test_helpers_get_one_try_per_monster_turn(self):
        leader = _ctx('Leader')
        session = _session(leader)
        helper = _ctx('Helper', active=leader.server.active_combats)
        await self.tie(helper, 'troll', roll=100)
        self.assertIn(helper, session.attackers)
        await self.tie(helper, 'troll')
        self.assertIn('Wait for the right moment', _sent(helper))
        session._monster_attack_count += 1
        await self.tie(helper, 'troll')
        self.assertIs(session.tied.owner, helper)

    async def test_tie_opens_a_fight(self):
        ctx = _ctx()
        with patch('commands.tie._monster_here', return_value=TROLL), \
             patch('combat.enter_combat', new=AsyncMock()) as enter:
            await TieCommand().execute(ctx, 'up', 'the', 'troll')
        enter.assert_awaited_once_with(ctx, TROLL, opening='tie')

    async def test_tie_rope_still_means_the_scenery(self):
        ctx = _ctx()
        with patch('commands.tie._monster_here', return_value=TROLL), \
             patch('scenery.rope.tie_rope', new=AsyncMock(return_value=True)) as scenery:
            await TieCommand().execute(ctx, 'rope')
        scenery.assert_awaited_once()

    async def test_somebody_who_isnt_there(self):
        ctx = _ctx()
        with patch('commands.tie._monster_here', return_value=TROLL):
            await TieCommand().execute(ctx, 'goblin')
        self.assertIn('no "goblin" here', _sent(ctx))


class TestUseRope(TieCase):

    async def use(self, ctx, *words):
        from commands.use import UseCommand
        ctx.server.game_map = None
        with _roll(1), patch('combat.engine._give_silver'), \
             patch('formatting.titled_box', side_effect=lambda ctx, title, body: [title, body]):
            return await UseCommand().execute(ctx, *(words or ('rope',)))

    def ally(self, ctx):
        from bar.ally_data import Ally, AllyStatus
        from inventory import InventoryEntry
        ally = Ally('ALAN', 'm', 9, 4)
        ally.status, ally.hit_points = AllyStatus.SERVANT, 9
        ally.items = [InventoryEntry(item=Item(id_number=ROPE_ID, name='rope',
                                               category=ItemCategory.ITEM), quantity=1)]
        party = Party()
        party.members = [ally]
        ctx.player.party = party
        return ally

    async def test_it_ties_the_monster_up(self):
        for words in (('rope',), ('rope', 'on', 'troll')):
            ctx = _ctx()
            session = _session(ctx)
            await self.use(ctx, *words)
            self.assertIsNotNone(session.tied)
            self.assertNotIn('Tip', _sent(ctx))     # an expert

    async def test_the_tip_is_for_new_players_once_a_day(self):
        ctx = _ctx()
        ctx.player.is_expert = False
        session = _session(ctx)
        await self.use(ctx)
        self.assertIn('|command|TIE TROLL|reset|', _sent(ctx))
        ctx.send.reset_mock()
        session.tied = None
        ctx.player.inventory.add(Item(id_number=ROPE_ID, name='rope', category=ItemCategory.ITEM))
        await self.use(ctx)
        self.assertNotIn('Tip', _sent(ctx))

    async def test_an_allys_rope_goes_back_to_the_ally(self):
        ctx = _ctx(rope=False)
        ally = self.ally(ctx)
        session = _session(ctx)
        await self.use(ctx)
        self.assertIs(session.tied.carrier, ally)
        self.assertEqual(ally.items, [])
        self.assertIn('ALAN hands you a rope.', _sent(ctx))
        session._done.set()
        await tie_up.fight_over(session)
        self.assertEqual(ally.items[0].item.id_number, ROPE_ID)
        self.assertIsNone(carried_rope(ctx.player))

    async def test_a_refusal_is_free_and_has_no_tip(self):
        ctx = _ctx(char_class=PlayerClass.WIZARD)
        ctx.player.is_expert = False
        _session(ctx)
        result = await self.use(ctx)
        self.assertTrue(result.data['free_turn'])
        self.assertNotIn('Tip', _sent(ctx))

    async def test_no_monster_leaves_use_as_it_was(self):
        ctx = _ctx()
        with patch('commands.tie._monster_here', return_value=None), \
             patch('commands.tie.TieCommand._tie_monster', new=AsyncMock()) as tie:
            await self.use(ctx)
        tie.assert_not_awaited()


class TestHelpless(TieCase):

    async def test_no_attacks_until_it_breaks_free(self):
        ctx, session = await self.tied()
        with patch('combat.engine.monster_attacks', return_value=MonsterAttackResult(hit=False, damage=0)) as attack, \
             _roll(2):
            for _ in range(3):
                self.assertFalse(await session._monster_turn(ctx))
            attack.assert_not_called()
            self.assertIn('working loose', _sent(ctx))
            session._resolve_monster_hit = AsyncMock(return_value=False)
            await session._monster_turn(ctx)
            attack.assert_called()
        self.assertIn('The TROLL breaks free!', _sent(ctx))
        self.assertIsNotNone(carried_rope(ctx.player))

    async def test_the_rope_can_snap(self):
        ctx, session = await self.tied()
        session.tied.turns_left = 0
        with _roll(1):
            self.assertFalse(await tie_up.sits_out_turn(ctx, session))
        self.assertIn('Your rope snaps.', _sent(ctx))
        self.assertIsNone(carried_rope(ctx.player))

    async def test_it_cant_block_the_way_out(self):
        ctx, session = await self.tied()
        ctx.server.game_map = None
        ctx.server._move = AsyncMock()
        with patch('combat.engine.flee_attempt') as flee, \
             patch.object(session, '_random_exit', return_value=None):
            flee.return_value = SimpleNamespace(impassable_room=False, blocked_by_monster=False)
            await session.flee(ctx)
        self.assertFalse(flee.call_args.kwargs['monster_is_following'])

    async def test_an_assassins_next_hit_is_doubled_once(self):
        ctx, session = await self.tied(PlayerClass.ASSASSIN)
        with patch('combat.engine.player_attacks', side_effect=[
                AttackResult(hit=False, damage=0), AttackResult(hit=True, damage=4), AttackResult(hit=True, damage=4)]):
            self.assertEqual([session._swing(ctx).damage for _ in range(3)], [0, 8, 4])


class TestGettingTheRopeBack(TieCase):

    async def test_when_the_fight_is_won(self):
        ctx, session = await self.tied()
        await tie_up.fight_over(session)
        self.assertIsNotNone(session.tied)     # not over yet
        session._done.set()
        await tie_up.fight_over(session)
        self.assertIn('You take back your rope.', _sent(ctx))
        self.assertIsNotNone(carried_rope(ctx.player))

    async def test_not_after_running_away(self):
        ctx, session = await self.tied()
        ctx.client.room = 2
        session._done.set()
        await tie_up.fight_over(session)
        self.assertIn('You left your rope behind.', _sent(ctx))
        self.assertIsNone(carried_rope(ctx.player))


if __name__ == '__main__':
    unittest.main()
