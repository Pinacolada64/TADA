#!/usr/bin/env python3
"""change_bot_passwords.py — Give test bots new random passwords.

The bots' old shared password was written in scripts that are public on
GitHub, and most of the bots are admins. This replaces it.

    .venv/bin/python3 tools/change_bot_passwords.py             shows what it would do
    .venv/bin/python3 tools/change_bot_passwords.py --yes       does it, for every bot
    .venv/bin/python3 tools/change_bot_passwords.py botdummy --yes    only this one

The new passwords are saved in tools/.bot_credentials.json, which git
ignores and only you can read. The server reads an account's password each
time somebody logs in, so it doesn't need restarting.

Only accounts whose names start with "bot" are changed unless you name
others: some scripts also use characters that people may play.
"""
import argparse
import json
import sys
from pathlib import Path

_SERVER_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_SERVER_DIR))

import net_common  # noqa: E402
from bot_credentials import new_password, set_password  # noqa: E402

DEFAULT_DIR = _SERVER_DIR / 'run' / 'server'


def login_files(server_dir: Path, names: list[str]) -> dict[str, Path]:
    """{account name: its login file}, for *names* or else every bot."""
    net = server_dir / 'net'
    if names:
        return {name: net / f'login-{name}.json' for name in names}
    return {f.stem.removeprefix('login-'): f for f in sorted(net.glob('login-bot*.json'))}


def change(name: str, login_file: Path, credentials: Path | None = None) -> None:
    """Save the new password where the scripts look first: if the second
    write fails, running this again puts it right."""
    data = json.loads(login_file.read_text())
    password = new_password()
    set_password(name, password, credentials)
    data['password'] = net_common.hash_password(password)
    login_file.write_text(json.dumps(data, indent=2))


def main() -> int:
    parser = argparse.ArgumentParser(description='Give test bots new random passwords.')
    parser.add_argument('names', nargs='*', help='accounts to change (default: every bot)')
    parser.add_argument('--dir', type=Path, default=DEFAULT_DIR, help='the run/server folder')
    parser.add_argument('--yes', action='store_true', help='really change them')
    args = parser.parse_args()

    files = login_files(args.dir, args.names)
    missing = [name for name, f in files.items() if not f.exists()]
    if missing or not files:
        print(f'No such account in {args.dir}: {", ".join(missing) or "(no bots)"}')
        return 1
    for name, login_file in files.items():
        if args.yes:
            change(name, login_file)
        print(f'{"Changed" if args.yes else "Would change"} {name}')
    if not args.yes:
        print('Nothing was changed. Add --yes to change them.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
