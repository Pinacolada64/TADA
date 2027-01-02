"""dialogue_help.py — everything the dialogue editor says to explain itself:
a guide for each menu ('?' or 'h'), and a line about each menu choice ('h'
and its number). The staff manual (tools/gen_help_pdf.py) prints it too.
"""
from __future__ import annotations

# What 'h' and a number shows in the menus
HELP = {
    'guide':    'Explains this menu. h on its own does the same.',
    'speaker':  'Opens the list of lines for this character. The number is how many there are.',
    'save':     'Puts your changes in the files. Until then, only you see them.',
    'line':     'Shows this line in full, and lets you change it or remove it.',
    'add':      'Adds a new line at the end of the list.',
    'read_all': 'Shows every line here from start to finish. The menu cuts long ones short.',
}

# The same lines as they're called in the menus, for the staff manual
MENU_LINES = [
    ('The first menu', {"A character, such as Inn: the bard": 'speaker', 'Save': 'save'}),
    ("A character's lines", {
        'Any numbered line': 'line', 'Add a line': 'add',
        'Read all the lines in full': 'read_all'}),
]

# What '?' shows, for each menu
GUIDES = {
    'main': [
        '|heading|What is this for?|reset|',
        '',
        'Some characters in the game say something now and then. Each has a list of lines, '
        'and the game picks from them at random. Here you can add lines, change them, and '
        'take them out.',
        '',
        '- |heading|The bard, the dwarf and the traveler|reset| chat in the Inn while a '
        'player is there.',
        '- |heading|The little girl|reset| gives a hint to somebody who is kind to her.',
        '',
        "They don't answer players. They only say their lines.",
        '',
        '|heading|Try it: a new line for the bard|reset|',
        '',
        ' 1. Type |command|1|reset| for the bard.',
        ' 2. Type |command|a|reset| to add a line.',
        ' 3. Type |command|The bard plays a tune about a brave frog.|reset|',
        ' 4. Press {key} to go back to the first menu, then type |command|s|reset| to save.',
        '',
        'Now leave the editor and go to the Inn. If somebody is there already, the new line '
        'waits until the Inn has been empty. The lines come a minute or two apart in a random '
        'order, so yours can take half an hour to turn up.',
        '',
        'Nothing changes until you save, so you can look around safely. Type '
        '|command|?|reset| or |command|h|reset| in any menu for help with that menu.',
    ],
    'lines': [
        "|heading|One character's lines|reset|",
        '',
        'Pick a line by its number to read all of it. Then you can:',
        '',
        '- type a whole new line in its place',
        '- type |command|/old/new/|reset| to change a few words, such as '
        '|command|/lute/harp/|reset|',
        '- type |command|-|reset| to remove it',
        '- press {key} to leave it alone',
        '',
        '|heading|Writing a good line|reset|',
        '',
        '- |heading|In the Inn|reset|, write the whole sentence, and say who it is. Put '
        'quotation marks around anything said out loud: '
        '|command|"Mind your silver," says the traveler.|reset|',
        "- |heading|For the little girl|reset|, write only the hint. The game adds the "
        'quotation marks.',
        '- Players see a line many times, so short ones wear better.',
    ],
}
