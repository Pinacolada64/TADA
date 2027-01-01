# Server code

This directory contains code to run the game server.

- [`PROGRAMMERS_GUIDE.md`](PROGRAMMERS_GUIDE.md): how it works, and how to
  write a command
- [`FUNCTIONS.md`](FUNCTIONS.md): every module, function and command
- [`DATA_FILES.md`](DATA_FILES.md): every data and save file

## Game data files

The server needs several data files in `.json` format.
There is no need to convert data manually, since they already exist.
But if you wanted to, you could run the `convert_*.py` scripts in this directory.

**NOTE**: If you re-run the `convert_*.py` scripts, they will overwrite the `*.json` files in the repository with slightly outdated source files.
There will be some missing information about items in the level, since the original `.txt` files haven't been updated.

## Starting the server

Set up Python as in chapter 1 of the
[programmer's guide](PROGRAMMERS_GUIDE.md#1-getting-set-up), then:

    ./start_server_screen.sh

This keeps the server running in the background, in a `screen` session called
`tada`. `screen -x tada` shows its log.

To try something out, use a throwaway server instead. It has its own ports and
saves, so it can't touch real characters:

    .venv/bin/python tools/run_throwaway_server.py

Connect with `.venv/bin/python tada_client.py 127.0.0.1 34190 --guest`.

## Accounts

Players create their own characters by typing `new` at the login prompt.
`config` sets who may. Admins can use `password` to reset someone's password,
and `ban` to keep someone out.
