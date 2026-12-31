"""commands/tie.py — TIE ROPE: hang a rope for others to climb (see
scenery/rope.py), and TIE <monster>: tie up the monster you're fighting, or
are about to (see combat/tie_up.py). New in TADA."""
import re

from commands.base_command import Command, CommandResult, Mode
from commands.help import Help, HelpCategory
from network_context import GameContext

_FILLER = {'up', 'rope', 'the', 'a', 'to', 'around', 'with'}


class TieCommand(Command):
    name    = 'tie'
    modes   = {Mode.GAME}

    help = Help(
        summary     = 'Tie up a monster, or tie a rope where others can climb it.',
        description = (
            'A Thief or an Assassin can tie up a monster with a rope. It '
            'can\'t attack or stop you leaving until it breaks free. A '
            'Thief also goes through its pockets, and an Assassin\'s next '
            'hit does double damage. You get the rope back at the end of '
            'the fight, unless it snaps or you leave without it. A rope one '
            'of your allies is carrying will do, and so will '
            '|command|USE ROPE|reset|. Strong '
            'monsters take two of you.\n\n'
            'TIE ROPE ties your rope to whatever is here, if there is something to '
            'tie it to. Anyone can climb it until you take it back with '
            '|command|GET ROPE|reset|, or until it falls down after a day.'
        ),
        category = HelpCategory.INTERACTION,
        usage    = [('tie <monster>', 'Tie up a monster (Thieves and Assassins).'),
                    ('tie rope', 'Tie your rope here.')],
        see_also = ['shoot'],
    )

    async def execute(self, ctx: GameContext, *args) -> CommandResult:
        words = [word.lower() for word in self.parse_args(*args)[0]]
        target = ' '.join(word for word in words if word not in _FILLER)
        session = _fight_here(ctx)
        fighting = session is not None and ctx in session.attackers
        if 'arrow' in words and not fighting:   # TIE ROPE TO ARROW
            await ctx.send('Good idea! |command|SHOOT ROPE UP|reset| ties it and shoots it.')
            return CommandResult.ok()

        monster = session.monster if session is not None else _monster_here(ctx)
        if monster is not None and (target or fighting) and target in monster['name'].lower():
            return await self._tie_monster(ctx, monster, session)

        if words and words[0] == 'rope':
            from scenery.rope import tie_rope
            if await tie_rope(ctx):
                return CommandResult.ok()
            return _refused()
        if target:
            await ctx.send(f'There is no "{target}" here to tie up.')
        else:
            await ctx.send('Tie what? Try |command|TIE ROPE|reset|.')
        return _refused()

    async def _tie_monster(self, ctx, monster: dict, session) -> CommandResult:
        from combat.tie_up import try_tie, why_not
        if session is None:
            # Not a fight yet: this starts one, with the rope as the first move
            refusal = why_not(ctx, monster)
            if refusal is not None:
                await ctx.send(refusal)
                return _refused()
            from combat import enter_combat
            await enter_combat(ctx, monster, opening='tie')
            return CommandResult.ok()
        return CommandResult.ok() if await try_tie(ctx, session) else _refused()


_TIP_ONCE_PER_DAY_KEY = 'tie_monster_tip_seen'


async def use_rope_on_monster(ctx: GameContext) -> CommandResult | None:
    """USE ROPE (commands/use.py) with a monster here is TIE <monster>. None
    if there's no monster, or nobody in the party has a rope."""
    from combat.tie_up import party_rope, why_not
    session = _fight_here(ctx)
    monster = session.monster if session is not None else _monster_here(ctx)
    if monster is None or party_rope(ctx.player) is None:
        return None
    if why_not(ctx, monster, session) is None:
        await _show_tip(ctx, monster)
    return await TieCommand()._tie_monster(ctx, monster, session)


async def _show_tip(ctx, monster: dict) -> None:
    """Tell players who aren't in Expert Mode about TIE, once a day (as
    with Gollum's riddle tip)."""
    player = ctx.player
    if player.is_expert or _TIP_ONCE_PER_DAY_KEY in player.once_per_day:
        return
    player.once_per_day.append(_TIP_ONCE_PER_DAY_KEY)
    player.unsaved_changes = True
    from formatting import titled_box
    word = re.sub(r'[^\w ]', '', monster['name']).split()[-1]
    await ctx.send(titled_box(
        ctx, 'Tip', f'When a monster is here, |command|USE ROPE|reset| ties it up. '
                    f'You can also type |command|TIE {word}|reset|.'))


def _refused() -> CommandResult:
    """Nothing happened, so it doesn't use up a turn in a fight."""
    return CommandResult(success=False, error='cannot_tie', data={'free_turn': True})


def _fight_here(ctx):
    active = getattr(ctx.server, 'active_combats', None)
    session = active.get(getattr(ctx.client, 'room', None)) if isinstance(active, dict) else None
    return session if session is not None and not session._done.is_set() else None


def _monster_here(ctx) -> dict | None:
    """The monster in this room, if *ctx*'s player still has it to fight."""
    from combat.engine import monster_gone_for
    from commands.attack import _monster_in_room
    monster = _monster_in_room(ctx)
    if monster is None or monster_gone_for(
            ctx.player, monster.get('number'), room_no=getattr(ctx.client, 'room', None),
            level=int(getattr(ctx.player, 'map_level', 1) or 1)):
        return None
    return monster
