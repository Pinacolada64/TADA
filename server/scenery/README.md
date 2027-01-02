# Writing scenery

Scenery is anything in a room that can change: planks that snap, a door
that opens, a torch that burns out. You describe each object in a JSON
file. You don't need to write any Python.

There is one file per dungeon level, in this directory. `level_8.json`
holds the planks in room 5, and is a good one to copy from.

Restart the server to load your changes.

An Admin can also do all of this inside the game: `editscenery` has a menu
for everything described here, checks it, and puts it in the game without
a restart. In its first menu, type `?` for a guide with an example to
follow. In any menu, type `h` and a number to see what a line does.

## A small example

```json
{
  "42": [
    {
      "name": "branch",
      "states": {
        "whole": {
          "room": "A thick branch hangs over the path.",
          "look": "It creaks a little in the wind.",
          "on": {
            "north": {
              "chance": 25,
              "say": "The branch cracks and drops on your head!",
              "others": "The branch drops on {name}'s head!",
              "damage": [1, 3],
              "become": "fallen"
            }
          }
        },
        "fallen": {
          "room": "A broken branch lies across the path.",
          "look": "It landed on somebody, by the look of it.",
          "mend": { "hours": 48, "become": "whole" }
        }
      }
    }
  ]
}
```

`"42"` is the room number. The object starts in the first state you write,
here `whole`. Going north has a 1 in 4 chance of bringing the branch down.
Two days later, it's back.

## The object

| Word | What it does |
| --- | --- |
| `name` | What the object is called. Each object in a room needs its own name |
| `words` | Other names a player can use with `LOOK`. Left out, only `name` works |
| `replaces` | A sentence in the room's description that this object takes over. It must match exactly. Left out, the object's line is added at the end |
| `states` | Every state the object can be in |
| `same_as` | For one object seen from two rooms. See below |

## Each state

| Word | What it does |
| --- | --- |
| `room` | The line shown in the room's description |
| `look` | What `LOOK` and `EXAMINE` say. Left out, they show the `room` line |
| `dark` | In a dark room, what a player without a light notices: something they feel or hear |
| `do` | What players can do to it. See below |
| `on` | What happens when a player leaves `north`, `east`, `south`, `west`, `up` or `down` |
| `mend` | `hours` until the object changes by itself, and the state it will `become` |

## Each rule under `on`

| Word | What it does |
| --- | --- |
| `chance` | How often the rule happens, from 1 to 100. Left out, it always does |
| `say` | What the player sees |
| `others` | What everyone else in the room sees. `{name}` is the player's name |
| `damage` | Hit points lost, as `[lowest, highest]`. It never takes the last one |
| `stop` | `true` keeps the player where they are |
| `become` | The object's new state |
| `unless` | Skips the rule while another object in the room is in a certain state. `{ "rope": "tied" }` means nobody needs the planks while a rope hangs there |
| `fly_past` | `true` if a Pixie who types `FLY UP` misses all this. If the Pixie leads others who can't fly, it happens to one of them instead. Left out, flying makes no difference, as with a locked door |

## Things players can do

`do` lists what a player can do while the object is in that state. Each one
has the same `say`, `others` and `become` as a rule under `on`.

| Action | Who can do it |
| --- | --- |
| `shoot rope up`, or any other direction | An Archer with a rope, a readied bow and a loaded arrow |
| `tie rope` | Anyone with a rope |
| `get rope` | The player who put the rope there |
| `get key`, or `get` and any other word | Anyone who can see it. They also get an item: `"gives": 174` is that item's number in `objects.json`. A cursed item hurts them instead, the same as one lying on the ground |
| `pull lever`, or `pull` and any other word | Anyone who can see it. `"elsewhere"` is what players see in the other rooms that share the object |

A state with no `room` and no `look` can't be seen. That's how the oak's
rope starts out: its first state, `none`, only says where a rope could go.

## Dark rooms

A room is dark if its `flags` in the level's own file, such as
`level_1.json`, include `"dark"`. Without a light, players only see "It's
pitch black." and the `dark` line of each object there. The bottom of the
chasm, room 38 in `level_1.json`, is one.

## One object, two rooms

The planks can be seen from the ground (room 5) and from the top of the
tree (room 252). Room 252's planks have `"same_as": "5/planks"`, so when
one end breaks, so does the other. The second room has its own text and
rules, uses the same state names, and can leave out any state it has
nothing to say about. `mend` belongs with the first object.

One room can also work something in another. The mine's control panel (room
58 in `level_1.json`) is `on` or `off`, and the lifts in rooms 70 and 84 have
`"same_as": "58/panel"`, so pulling the lever starts them both.

## Checking your work

A mistake can't stop the server from starting. The object is left out, and
the log says why, for example:

    Scenery left out, level 8 room 5: "planks", state "cracked", "up": there is no state "borken"

To check every file without starting the server, run this from `server/`:

    .venv/bin/python3 -m pytest tests/scenery -q

An object's current state is kept in `run/server/scenery_state.json`. To
put everything back to how it started, stop the server and delete that
file.
