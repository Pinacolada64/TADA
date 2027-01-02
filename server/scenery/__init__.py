"""scenery — objects in a room that change, and change its description.

An object (the planks nailed up a tree, say) is always in one named
*state*: "sound", "cracked" or "broken". The state decides which line the
room description shows, what LOOK says, and what happens when a player
goes a certain way. The objects themselves are data, not code: one JSON
file per dungeon level, in this directory (level_8.json). README.md here
explains how to write one.

  - data.py   reads and checks the JSON files (Server._load_game_data())
  - state.py  remembers which objects have changed, across restarts
  - rules.py  room text, LOOK text, and what happens on a move

An object's state belongs to the world, not to a player: planks broken by
one player are broken for everyone.
"""
from scenery.data import SceneryObject, load_scenery
from scenery.rules import before_move, describe, describe_dark, look_text, named_look_text

__all__ = ['SceneryObject', 'before_move', 'describe', 'describe_dark', 'load_scenery', 'look_text',
           'named_look_text']
