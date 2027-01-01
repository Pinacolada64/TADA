#!/usr/bin/env python3
"""popup_demo.py -- the smallest useful pop-up window, to learn from.

It doesn't connect to anything. From the server/ folder, run:

    .venv/bin/python3 tools/popup_demo.py

F1 (or Ctrl-O) opens the window, Tab moves between its parts, Space or
Enter presses one, Esc closes it, and Ctrl-C quits.

tada_client.py's settings window is built from the same five steps. Try
changing things: the title, the wording, or a second Checkbox.
"""
from prompt_toolkit import Application
from prompt_toolkit.filters import Condition
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout.containers import (
    ConditionalContainer, Float, FloatContainer, HSplit)
from prompt_toolkit.layout.layout import Layout
from prompt_toolkit.widgets import Button, Checkbox, Dialog, Label, TextArea

# What the program remembers. The window only changes these values.
settings = {'echo': False}
popup = {'open': False}


# Step 1: make the normal screen. HSplit stacks things top to bottom.
output = TextArea(text='Type something and press Enter.\nF1 opens the window.\n',
                  focusable=False)
typing = TextArea(prompt='> ', height=1, multiline=False)


def enter_pressed(buffer):
    if settings['echo']:
        output.text += f'> {buffer.text}\n'
    output.text += f'(the game got {len(buffer.text)} letters)\n'


typing.accept_handler = enter_pressed
screen = HSplit([output, typing])


# Step 2: make the window. Each Button names the function it runs.
def save():
    settings['echo'] = echo_box.checked
    close_popup()


def close_popup():
    popup['open'] = False
    app.layout.focus(typing)        # the keyboard goes back to the input line


echo_box = Checkbox(text='Show what I type in the output')
echo_box.show_scrollbar = False     # one line has nothing to scroll
window = Dialog(
    title='Settings',
    body=HSplit([Label('Space turns this on or off:'), echo_box]),
    buttons=[Button('Save', handler=save), Button('Cancel', handler=close_popup)],
)


# Step 3: float the window over the screen, but only while it's "open".
# The library asks popup_is_open() again every time it redraws.
popup_is_open = Condition(lambda: popup['open'])
everything = FloatContainer(
    content=screen,
    floats=[Float(ConditionalContainer(window, filter=popup_is_open))],
)


# Step 4: choose the keys. "filter" says when a key should work.
keys = KeyBindings()


@keys.add('f1', filter=~popup_is_open)      # ~ means "not"
@keys.add('c-o', filter=~popup_is_open)
def open_popup(event):
    echo_box.checked = settings['echo']     # show the current setting
    popup['open'] = True
    event.app.layout.focus(echo_box)        # the keyboard now goes to the window


@keys.add('escape', filter=popup_is_open)
def escape_pressed(event):
    close_popup()


@keys.add('c-c')
def quit_demo(event):
    event.app.exit()


# Step 5: put it together and run it.
app = Application(layout=Layout(everything, focused_element=typing),
                  key_bindings=keys, full_screen=True)

if __name__ == '__main__':
    app.run()
