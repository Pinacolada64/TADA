"""flight.py — who flies and who climbs when a Pixie leads the way.

FLY (commands/fly.py) works out a Flight before moving and leaves it in
ctx.flying while the move runs. Everyone in the party goes the way they
can: Pixies fly, the rest climb (up and down) or follow (any other way).
simple_server.py's _move() uses it for what everybody reads, and
scenery/rules.py for who the planks can hurt.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from base_classes import PlayerRace

_FLYING_RACES = {PlayerRace.PIXIE}


def can_fly(player) -> bool:
    return getattr(player, 'char_race', None) in _FLYING_RACES


@dataclass
class Climber:
    """Someone going along on foot."""
    name: str
    ctx: object = None    # a follower who is playing right now
    ally: object = None   # one of the leader's allies
    # neither: a guildmate who has logged off


@dataclass
class Flight:
    flyers: list[str] = field(default_factory=list)      # besides the leader
    climbers: list[Climber] = field(default_factory=list)
    carried: list[str] = field(default_factory=list)     # out cold, or dead

    @property
    def climber_names(self) -> list[str]:
        return [climber.name for climber in self.climbers]

    def is_flying(self, name: str) -> bool:
        return name in self.flyers


def plan_flight(ctx) -> Flight:
    """Sort everyone who goes along with ctx's player."""
    import guild_follow
    from bar.allies import owned_allies
    from bar.ally_data import AllyStatus

    flight = Flight()
    for ally in owned_allies(ctx.player):
        if ally.status in (AllyStatus.UNCONSCIOUS, AllyStatus.DEAD):
            flight.carried.append(ally.name)
        else:
            flight.climbers.append(Climber(ally.name, ally=ally))   # no ally has wings yet

    group = guild_follow.gather_group(
        ctx, from_level=int(getattr(ctx.player, 'map_level', 1) or 1),
        from_room=int(getattr(ctx.client, 'room', 1) or 1))
    playing = {fctx.player.name: fctx for fctx in group.moving}
    for name in group.following:
        fctx = playing.get(name)
        if fctx is not None and can_fly(fctx.player):
            flight.flyers.append(name)
        else:
            flight.climbers.append(Climber(name, ctx=fctx))
    flight.carried += group.unconscious
    return flight


def flight_of(ctx) -> Flight | None:
    """The flight under way, or None if ctx's player isn't flying."""
    flight = getattr(ctx, 'flying', None)
    # isinstance: a bare test double's .flying isn't a real Flight
    return flight if isinstance(flight, Flight) else None
