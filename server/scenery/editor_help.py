"""scenery/editor_help.py — everything the scenery editor says to explain
itself: a guide for each menu ('?' or 'h'), a line about each menu choice ('h'
and its number), and names to pick from for a new state.

The staff manual (tools/gen_help_pdf.py) prints all of this too.

README.md in this directory explains the same words for anyone editing the
JSON files by hand.
"""
from __future__ import annotations

# What 'h' and a number shows in the menus
HELP = {
    # words in the file
    'words':    'Other names a player can use with LOOK, with commas between them.',
    'replaces': "A sentence in the room's own description that this object takes over. "
                "Without one, the object's line is added at the end.",
    'same_as':  'For one object seen from two rooms, like planks seen from the ground and '
                'from the treetop. When one end breaks, so does the other.',
    'room':     "The line shown in the room's description while the object is like this. "
                "Leave this and LOOK empty, and nobody can see it.",
    'look':     'What LOOK and EXAMINE say. Without it, they show the room line.',
    'dark':     'In a dark room, what a player without a light feels or hears.',
    'on':       'What happens when a player leaves the room a certain way.',
    'do':       'Something a player can do to the object, such as "get key" or "pull lever".',
    'mend':     'Changes the object by itself after a number of hours.',
    'chance':   'How often this happens, from 1 to 100. 100 is always.',
    'say':      'What the player sees.',
    'others':   "What everyone else in the room sees. {name} is the player's name.",
    'damage':   'Hit points lost, picked between the two numbers. It never takes the last one.',
    'stop':     'Yes keeps the player where they are.',
    'become':   'The state the object changes to.',
    'unless':   'Skips this rule while another object in the room is in a certain state, '
                'such as a rope that is tied.',
    'fly_past': 'Yes means a Pixie who flies misses all this.',
    'gives':    'The item the player ends up with.',
    'elsewhere': 'What players see in the other rooms with this object in them.',
    # the other choices
    'guide':       'Explains this menu. h on its own does the same.',
    'this_room':   'Shows the objects in the room your character is standing in.',
    'other_room':  'Asks for a level and a room number, so you can edit a room from anywhere.',
    'all':         'Lists every object in the game. A good way to see how others are made.',
    'check':       'Looks for mistakes, such as a state that is mentioned but not there.',
    'save':        'Puts your changes in the files and in the game. Until then, only you see them.',
    'open_object': 'Opens this object, to change it.',
    'add_object':  'Asks for a name, a state to start in, and what players see.',
    'preview':     "Shows the room's description the way players would see it after you save.",
    'name':        'What the object is called. Players use it with LOOK.',
    'state':       'Opens this state: what players see, and what can happen, while the object '
                   'is like this.',
    'add_state':   'Adds another way the object can be. You get a list of names to pick from.',
    'explain':     'Tells you in plain words what this object does.',
    'remove':      "Takes this out. It asks first, and nothing is final until you save.",
    'first':       'Makes this the state the object is in when nothing has happened to it yet.',
    'rename':      'Changes the name everywhere it is used. Players never see state names.',
    'put_now':     'Changes the real object in the game to this state, so you can try it out. '
                   'Save first.',
}

# The same lines as they're called in the menus, for the staff manual
MENU_LINES = [
    ('The first menu', {
        'The room you are in': 'this_room', 'Another room': 'other_room',
        'All scenery': 'all', 'Check for mistakes': 'check', 'Save': 'save'}),
    ('A room', {
        'Add an object': 'add_object', 'Show the room with these changes': 'preview'}),
    ('An object', {
        'Name': 'name', 'Other names': 'words', 'Takes over': 'replaces',
        'Same object as': 'same_as', 'Add a state': 'add_state',
        'Explain this object': 'explain', 'Remove this object': 'remove'}),
    ('A state', {
        'Room line': 'room', 'LOOK says': 'look', 'In the dark': 'dark',
        'Add a rule for going somewhere': 'on', 'Add something players can do': 'do',
        'Changes alone': 'mend', 'Make this how it starts': 'first',
        'Rename this state': 'rename', 'Put it like this in the game now': 'put_now',
        'Remove this state': 'remove'}),
    ('A rule', {
        'Gives item': 'gives', 'Player sees': 'say', 'Others see': 'others',
        'Seen elsewhere': 'elsewhere',
        'Changes to': 'become', 'Chance': 'chance', 'Damage': 'damage',
        'Stops player': 'stop', 'Can fly past': 'fly_past', 'Skipped while': 'unless',
        'Remove this': 'remove'}),
]

# What '?' shows, for each menu
GUIDES = {
    'main': [
        '|heading|What is scenery?|reset|',
        '',
        'Scenery is anything in a room that can change: a door that opens, a branch that '
        'breaks, a torch that burns out. There are three parts to it:',
        '',
        '- An |heading|object|reset| is the thing itself, such as a door.',
        '- A |heading|state|reset| is how it is right now: shut, or open. Each state has its '
        'own text. An object is always in one state.',
        '- A |heading|rule|reset| says what makes it change: "if a player goes up, then the '
        'branch breaks".',
        '',
        '|heading|Try it: a branch that breaks|reset|',
        '',
        'Stand in a room you can leave, and type |command|editscenery|reset|. Then type each of '
        'these:',
        '',
        ' 1. Type |command|r|reset| for the room you are in, then |command|a|reset| to add an '
        'object.',
        ' 2. Name: |command|branch|reset|. Its first state: |command|whole|reset|.',
        ' 3. Room line: |command|A branch hangs over the path.|reset|',
        ' 4. LOOK says: |command|It creaks in the wind.|reset|',
        ' 5. Type |command|a|reset| to add a state, and call it |command|broken|reset|.',
        ' 6. Type |command|1|reset| for its room line: |command|A broken branch lies here.|reset| '
        'Then press {key} to go back.',
        ' 7. Pick "State: whole" by its number, then type |command|g|reset| for a rule about going '
        'somewhere. Pick a way out.',
        ' 8. Pick "Player sees", and type |command|The branch snaps!|reset|',
        ' 9. Pick "Changes to", and pick |command|broken|reset|.',
        '10. Press {key} until you are back at the first menu, then type |command|s|reset| to '
        'save.',
        '',
        'Now leave the editor and walk that way. Come back, and the branch is broken. To '
        'take it out again, open it in the editor, type |command|x|reset|, and save.',
        '',
        "You can't break anything by looking around. Nothing changes until you save. Type "
        '|command|?|reset| or |command|h|reset| in any menu for help with that menu.',
    ],
    'room': [
        '|heading|The objects in one room|reset|',
        '',
        'The numbered lines are the objects here, with the states each one can be in. Pick one '
        'to change it, or type |command|a|reset| to add one.',
        '',
        '|command|v|reset| shows the room the way players will see it. Use it often: it shows '
        'changes you have not saved yet.',
    ],
    'object': [
        '|heading|One object|reset|',
        '',
        'The top lines are about the object itself. Only the name is needed. Below them are '
        'its states. Most objects need at least two, or there is nothing to change to.',
        '',
        'The state marked "(start)" is how the object is before anything happens to it.',
        '',
        'A good order: add all the states first, then open each one and write its text, then '
        'add the rules that lead from one state to another.',
        '',
        '|command|e|reset| tells you in plain words what the object does so far.',
    ],
    'state': [
        '|heading|One state of an object|reset|',
        '',
        'Everything here counts only while the object is in this state.',
        '',
        '- |heading|Text|reset|: the room line is part of the room\'s description. LOOK gives '
        'a closer look.',
        '- |heading|Going somewhere|reset|: "if a player leaves this way, then...". It can '
        'hurt, stop them, or change the object.',
        '- |heading|Something players can do|reset|: "if a player types GET KEY, then...". '
        'It can be "get" or "pull" and one word, such as PULL LEVER, and a few others that '
        'the editor lists.',
        '- |heading|Changes alone|reset|: the object changes by itself after some hours, such '
        'as a broken branch that grows back.',
        '',
        'If nothing here changes the object, it stays in this state for good.',
    ],
    'on': [
        '|heading|If a player goes this way, then...|reset|',
        '',
        'Fill in only what you need. Everything else can stay as it is.',
        '',
        'To block the way, set "Stops player" to Yes and write what the player sees, such as '
        '"The gate is shut."',
        '',
        'To make something happen now and then, set the chance. 25 is one time in four.',
        '',
        '"Changes to" is the state the object is in afterwards.',
    ],
    'do': [
        '|heading|If a player does this, then...|reset|',
        '',
        'Write what the player sees, and what the others in the room see. "Changes to" is the '
        'state the object is in afterwards: when somebody takes a key, a full hand becomes an '
        'empty one.',
        '',
        'For something they pull, "Seen elsewhere" is for the other rooms the object is in. '
        'Pull a lever in one room, and a lift starts to hum in another.',
    ],
}

# Names that go together, for "Add a state"
STATE_NAMES = [
    ('Opens',       ['shut', 'open', 'locked']),
    ('Breaks',      ['whole', 'cracked', 'broken']),
    ('Burns',       ['unlit', 'lit', 'burned out']),
    ('Holds',       ['full', 'empty']),
    ('Hides',       ['hidden', 'found']),
    ('Switches',    ['off', 'on']),
    ('Moves',       ['up', 'down']),
    ('Gets tied',   ['untied', 'tied']),
    ('Grows',       ['seed', 'sprout', 'grown', 'withered']),
]


def state_names(taken) -> tuple[list[str], list[str]]:
    """The names nobody has used yet: as lines to show, and as a list that
    the numbers in those lines count through."""
    lines, names = [], []
    for kind, group in STATE_NAMES:
        free = [name for name in group if name not in taken]
        if free:
            numbered = [f'|light_green|{len(names) + n}.|reset| {name}'
                        for n, name in enumerate(free, 1)]
            lines.append(f'{kind}: ' + '  '.join(numbered))
            names += free
    return lines, names
