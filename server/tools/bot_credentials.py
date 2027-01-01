#!/usr/bin/env python3
"""bot_credentials.py — Shared, gitignored credential storage for tools/
bot scripts.

Every bot_*.py script here connects to a test account (botdummy, botlasso,
botdruid, ...). Most of those accounts are admins and this repository is
public, so a password must never be written in a script: call
load_password(username) instead.

The setup_*_accounts.py scripts give each account its own random password,
and change_bot_passwords.py replaces the passwords of accounts that already
exist. Both record them in tools/.bot_credentials.json, which git ignores
(see server/.gitignore):

    {
      "botdummy": "<its password>",
      "botlasso": "<its password>"
    }

To log in as a bot yourself, look its password up in that file.
"""
from __future__ import annotations

import json
import secrets
from pathlib import Path
from typing import Optional

CREDENTIALS_FILE = Path(__file__).resolve().parent / '.bot_credentials.json'

# Passwords are compared in lowercase (net_common.hash_password()), and every
# one of these can be typed on a C64. No l/1 or o/0: too easy to mix up.
_PASSWORD_CHARS = 'abcdefghijkmnpqrstuvwxyz23456789'


def load_credentials(path: Optional[Path] = None) -> dict:
    """Return the full credentials dict. {} if the file is missing/unreadable."""
    path = path or CREDENTIALS_FILE
    try:
        if path.exists():
            return json.loads(path.read_text())
    except Exception:
        pass
    return {}


def save_credentials(creds: dict, path: Optional[Path] = None) -> None:
    """Write the file so that only you can read it. It's written beside the
    old one and then swapped in, so a crash can't lose the passwords."""
    path = path or CREDENTIALS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_name(path.name + '.new')
    new.unlink(missing_ok=True)
    new.touch(mode=0o600)
    new.write_text(json.dumps(creds, indent=2))
    new.replace(path)


def load_password(username: str, path: Optional[Path] = None) -> str:
    """Return *username*'s password, or stop the script with an explanation
    if the file doesn't have one."""
    password = load_credentials(path).get(username)
    if not password:
        raise SystemExit(
            f'No password for {username!r} in {path or CREDENTIALS_FILE}.\n'
            f'Create the account with one of the setup_*_accounts.py scripts, '
            f'or add its password to that file.')
    return password


def new_password() -> str:
    return ''.join(secrets.choice(_PASSWORD_CHARS) for _ in range(16))


def set_password(username: str, password: str, path: Optional[Path] = None) -> None:
    """Record *username*'s password."""
    creds = load_credentials(path)
    creds[username] = password
    save_credentials(creds, path)


def password_for_setup(username: str, path: Optional[Path] = None) -> str:
    """The password a setup script should give *username*: the one already
    recorded, so setting up a second server doesn't lock the scripts out of
    the first, or else a new random one, which is recorded."""
    password = load_credentials(path).get(username)
    if not password:
        password = new_password()
        set_password(username, password, path)
    return password
