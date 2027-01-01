"""A player at the keyboard, for testing menus: answers come from a list."""
from types import SimpleNamespace

from flags import PlayerFlags


class EditorCtx:
    def __init__(self, server, answers=(), *, admin=True, level=8, room=5, columns=80):
        self.player = SimpleNamespace(
            name='Rulan', map_level=level, return_key='Enter',
            client_settings=SimpleNamespace(screen_columns=columns, return_key='Enter'),
            query_flag=lambda flag: admin and flag is PlayerFlags.ADMIN)
        self.server = server
        self.client = SimpleNamespace(room=room)
        self.answers = list(answers)
        self.sent: list[str] = []

    async def send(self, *args) -> None:
        for arg in args:
            self.sent.extend(map(str, arg) if isinstance(arg, (list, tuple, set)) else [str(arg)])

    async def prompt(self, prompt_text='', preamble_lines=None) -> str | None:
        if preamble_lines:
            await self.send(list(preamble_lines))
        return self.answers.pop(0) if self.answers else None   # None: connection gone

    @property
    def text(self) -> str:
        return '\n'.join(self.sent)
