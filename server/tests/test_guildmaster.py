"""tests/test_guildmaster.py — who holds each guild's Guildmaster job
(guild_hq/guildmaster.py), the HQ's [G] menu (guild_hq/guildmaster_menu.py)
and the login reminder (logon_events/guildmaster.py).
"""
from __future__ import annotations

import asyncio
import datetime
import json
from types import SimpleNamespace

import pytest

import mail
from base_classes import Guild
from flags import PlayerFlags
from guild_hq import guildmaster, guildmaster_menu, state
from guild_hq.main import main as hq_main
from logon_events.guildmaster import reminder_lines

_DM = (PlayerFlags.DUNGEON_MASTER,)


@pytest.fixture(autouse=True)
def run_dir(tmp_path, monkeypatch):
    monkeypatch.setattr('net_common.run_server_dir', str(tmp_path))
    monkeypatch.setattr(mail, 'MAIL_DIR', tmp_path / 'mail')
    return tmp_path


def _save_character(run_dir, name, *flags, guild='Civilian', **extra):
    data = {'name': name, 'guild': guild,
            'flags': {f.value: {'name': f.value, 'status': True} for f in flags},
            **extra}
    (run_dir / f'player-{name.lower()}.json').write_text(json.dumps(data))


class _Player:
    def __init__(self, name, *flags, guild=Guild.CLAW):
        self.name, self.guild, self._flags = name, guild, set(flags)
        self.is_expert = True
        self.drink = 20
        self.return_key = 'Enter'
        self.unsaved_changes = False

    def query_flag(self, flag):
        return flag in self._flags


class _Ctx:
    def __init__(self, player, *answers):
        self.player, self._answers = player, list(answers)
        self.server = SimpleNamespace(clients={})
        self.client = SimpleNamespace(virtual_location=None)
        self.out: list[str] = []

    async def send(self, *lines):
        for line in lines:
            self.out.extend(line if isinstance(line, list) else [line])

    async def prompt(self, _text, preamble_lines=()):
        self.out.extend(preamble_lines)
        return self._answers.pop(0) if self._answers else None

    @property
    def text(self):
        return '\n'.join(self.out)


def _menu(player, *answers, key='CLAW'):
    ctx, hq = _Ctx(player, *answers), state.load(key)
    asyncio.run(guildmaster_menu.main(ctx, player, hq, {'key': key}))
    return ctx, hq


def _age(run_dir, key, days):
    """Pretend this guild's record began *days* ago."""
    path = run_dir / 'guildmasters.json'
    records = json.loads(path.read_text())
    since = datetime.datetime.now() - datetime.timedelta(days=days)
    records[key]['since'] = since.isoformat()
    path.write_text(json.dumps(records))


# --- the guild log bug -----------------------------------------------------

def test_guilds_without_a_save_file_do_not_share_lists():
    state.add_log(state.load('CLAW'), 'Rulan', 'GAVE', '1 silver')
    assert state.load('SWORD')['log'] == []


# --- filling an empty job --------------------------------------------------

def test_job_starts_empty_and_only_dungeon_masters_get_mail(run_dir):
    _save_character(run_dir, 'Boss', *_DM)
    _save_character(run_dir, 'Bot', PlayerFlags.ADMIN)
    assert guildmaster.current('CLAW')['kind'] == guildmaster.EMPTY
    guildmaster.current('CLAW')     # looking again doesn't mail again
    assert len(mail.load_mailbox('Boss')) == 1
    assert 'Mark of the Claw' in mail.load_mailbox('Boss')[0]['body']
    assert mail.load_mailbox('Bot') == []


def test_npc_takes_over_after_seven_days_and_keeps_the_job(run_dir):
    guildmaster.refresh_all()
    _age(run_dir, 'CLAW', 6.9)
    assert guildmaster.current('CLAW')['kind'] == guildmaster.EMPTY
    _age(run_dir, 'CLAW', 7)
    npc = guildmaster.current('CLAW')
    assert npc['kind'] == guildmaster.NPC and npc['name']
    assert guildmaster.current('CLAW') == npc
    assert guildmaster.current('SWORD')['kind'] == guildmaster.EMPTY


def test_npc_takes_over_once_every_dungeon_master_declines(run_dir):
    _save_character(run_dir, 'Boss', *_DM)
    _save_character(run_dir, 'Chief', *_DM)
    # An Admin's answer doesn't end the wait
    assert guildmaster.turn_down('CLAW', 'Admin')['kind'] == guildmaster.EMPTY
    assert guildmaster.turn_down('CLAW', 'Boss')['kind'] == guildmaster.EMPTY
    assert guildmaster.turn_down('CLAW', 'chief')['kind'] == guildmaster.NPC


def test_npc_name_is_not_already_taken(run_dir, monkeypatch):
    _save_character(run_dir, 'Aldric')
    names = iter(['Aldric', 'BATMAN', 'Edith Stone'])
    monkeypatch.setattr('commands.new_player._generate_random_name',
                        lambda _player: next(names))
    monkeypatch.setattr('commands.new_player._ally_name_taken',
                        lambda name: name == 'BATMAN')
    assert guildmaster.appoint_npc('CLAW')['name'] == 'Edith Stone'


def test_first_to_stand_in_gets_the_job_and_an_npc_follows(run_dir):
    assert guildmaster.stand_in('CLAW', 'Boss')
    assert not guildmaster.stand_in('CLAW', 'Chief')
    _age(run_dir, 'CLAW', 100)      # stand-ins have no time limit
    assert guildmaster.current('CLAW')['name'] == 'Boss'
    guildmaster.step_down('CLAW', 'Chief')      # not theirs to give up
    assert guildmaster.current('CLAW')['name'] == 'Boss'
    assert guildmaster.step_down('CLAW', 'Boss')['kind'] == guildmaster.NPC


def test_staff_can_take_over_from_an_npc():
    guildmaster.appoint_npc('FIST')
    assert guildmaster.stand_in('FIST', 'Boss')
    assert guildmaster.current('FIST')['kind'] == guildmaster.STANDIN


# --- the menu --------------------------------------------------------------

def test_member_sees_who_holds_the_job_but_has_no_choices():
    guildmaster.stand_in('CLAW', 'Boss')
    ctx, _ = _menu(_Player('Rulan'))
    assert 'Boss is standing in as Guildmaster.' in ctx.text
    assert '[L]' not in ctx.text and '[S]' not in ctx.text


def test_staff_stand_in_then_resign():
    boss = _Player('Boss', *_DM)
    ctx, hq = _menu(boss, 's', 'r', 'n', 'r', 'y', 'q')
    assert 'We are honored, Boss.' in ctx.text
    assert guildmaster.current('CLAW')['kind'] == guildmaster.NPC
    assert sum('standing in' in ln for ln in hq['log']) == 1
    assert sum('Boss RESIGNED' in ln for ln in hq['log']) == 1


def test_turning_down_is_offered_once(run_dir):
    _save_character(run_dir, 'Other', *_DM)     # so the job stays empty
    ctx, _ = _menu(_Player('Boss', *_DM), 't', 't', 'q')
    assert ctx.out.count('  [T] Turn the job down') == 1
    assert 'Please choose from the list.' in ctx.text
    assert guildmaster.current('CLAW')['declined'] == ['Boss']


def test_member_list_and_status(run_dir):
    _save_character(run_dir, 'Rulan', guild='Mark of the Claw', xp_level=4,
                    char_class='Druid', honor=900,
                    silver={'IN_HAND': 1234, 'IN_BANK': 5})
    _save_character(run_dir, 'Swordsman', guild='Mark of the Sword')
    ctx, _ = _menu(_Player('Boss', *_DM), 'l', '9', '1', '', 'q')
    assert '    1.  Rulan' in ctx.out
    assert 'Swordsman' not in ctx.text
    assert 'Please enter a number from 1 to 1.' in ctx.text
    assert 'Level      : 4' in ctx.text and 'Druid' in ctx.text
    assert '1,234 silver' in ctx.text


def test_member_list_uses_live_guild_for_online_players(run_dir):
    _save_character(run_dir, 'Leaver', guild='Mark of the Claw')
    boss = _Player('Boss', *_DM, guild=Guild.SWORD)
    ctx = _Ctx(boss, '')
    ctx.server.clients = {
        1: SimpleNamespace(ctx=SimpleNamespace(player=_Player('Leaver', guild=Guild.OUTLAW))),
        2: SimpleNamespace(ctx=SimpleNamespace(player=_Player('Joiner')))}
    asyncio.run(guildmaster_menu._list_members(ctx, 'CLAW'))
    assert 'Joiner' in ctx.text and 'Leaver' not in ctx.text


# --- getting into the HQ ---------------------------------------------------

@pytest.mark.parametrize('flags,welcome', [((), False), (_DM, True),
                                           ((PlayerFlags.ADMIN,), True)])
def test_only_staff_may_visit_another_guilds_hq(monkeypatch, flags, welcome):
    async def nothing(*_a, **_kw):
        pass
    monkeypatch.setattr('presence.enter_area', nothing)
    monkeypatch.setattr('presence.leave_area', nothing)
    ctx = _Ctx(_Player('Visitor', *flags, guild=Guild.SWORD), 'q')
    asyncio.run(hq_main(ctx, 'CLAW'))
    assert ('visiting as staff' in ctx.text) is welcome
    assert ('gruff guard' in ctx.text) is not welcome
    assert ("Guildmaster's chair is empty" in ctx.text) is welcome


# --- the login reminder ----------------------------------------------------

def test_login_reminds_a_dungeon_master_until_they_answer(run_dir):
    _save_character(run_dir, 'Boss', *_DM)
    _save_character(run_dir, 'Other', *_DM)
    boss = _Player('Boss', *_DM)
    guildmaster.stand_in('FIST', 'Boss')
    guildmaster.turn_down('SWORD', 'Boss')
    text = '\n'.join(reminder_lines(boss))
    assert 'Mark of the Claw: 7 days left' in text
    assert 'Sword' not in text and 'Fist' not in text
    guildmaster.turn_down('CLAW', 'Boss')
    assert reminder_lines(boss) == []


def test_any_login_moves_an_unanswered_job_on(run_dir):
    guildmaster.refresh_all()
    _age(run_dir, 'CLAW', 8)
    assert reminder_lines(_Player('Rulan')) == []
    assert json.loads((run_dir / 'guildmasters.json').read_text())['CLAW']['kind'] == 'npc'
