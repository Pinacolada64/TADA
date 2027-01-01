"""tests/shoppe/test_inn_regulars.py

The Inn's bard, dwarf and traveler (shoppe/inn_regulars.py). The waits are
shortened to nothing, so these don't take minutes.
"""
from __future__ import annotations

import asyncio
import json
import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import patch

from presence import visit_area
from shoppe import inn_regulars
from shoppe.inn_regulars import load_chatter, regulars


class _Ctx:
    def __init__(self, server, name, level=1):
        self.player = SimpleNamespace(name=name, map_level=level)
        self.server = server
        self.client = SimpleNamespace(room=1, ctx=self, virtual_location=None,
                                      presence_area=None)
        self.sent: list[str] = []
        server.clients[name] = self.client

    async def send(self, line):
        self.sent.append(line)

    def heard(self):
        return [line for line in self.sent if line in load_chatter()]


@asynccontextmanager
async def _in_inn(ctx):
    async with visit_area(ctx, 'Inn'), regulars(ctx, 'Inn'):
        yield


async def _a_while():
    for _ in range(60):
        await asyncio.sleep(0)


class TestRegulars(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.server = SimpleNamespace(clients={})
        for name in ('FIRST_WAIT', 'WAIT'):
            p = patch.object(inn_regulars, name, (0, 0))
            p.start()
            self.addCleanup(p.stop)

    async def test_everyone_in_this_inn_hears_the_same_lines(self):
        a, b = _Ctx(self.server, 'Rulan'), _Ctx(self.server, 'Gadget')
        upstairs, outside = _Ctx(self.server, 'Nik', level=2), _Ctx(self.server, 'Zed')
        upstairs.client.virtual_location = 'Inn'
        async with _in_inn(a), _in_inn(b):
            self.assertEqual(len(self.server.inn_chatter), 1)
            await _a_while()
        self.assertTrue(a.heard())
        self.assertEqual(a.heard(), b.heard())
        self.assertEqual(upstairs.heard() + outside.heard(), [])

    async def test_no_line_repeats_until_all_are_used(self):
        a = _Ctx(self.server, 'Rulan')
        async with _in_inn(a):
            while len(a.heard()) < len(load_chatter()):
                await asyncio.sleep(0)
        first_round = a.heard()[:len(load_chatter())]
        self.assertEqual(len(set(first_round)), len(load_chatter()))

    async def test_last_one_out_stops_it(self):
        a, b = _Ctx(self.server, 'Rulan'), _Ctx(self.server, 'Gadget')
        async with _in_inn(a):
            async with _in_inn(b):
                pass
            self.assertEqual(len(self.server.inn_chatter), 1)   # Rulan's still here
            task = next(iter(self.server.inn_chatter.values()))
        await _a_while()
        self.assertTrue(task.cancelled())
        self.assertEqual(self.server.inn_chatter, {})

    async def test_reading_news_is_not_interrupted(self):
        a = _Ctx(self.server, 'Rulan')
        async with _in_inn(a):
            a.client.virtual_location = 'Reading news'
            await _a_while()
            a.client.virtual_location = 'Inn'
        self.assertEqual(a.heard(), [])

    async def test_a_broken_file_only_makes_it_quiet(self):
        a = _Ctx(self.server, 'Rulan')
        with patch.object(inn_regulars, 'CHATTER_FILE') as f:
            f.read_text.return_value = '{"bard": ['
            async with _in_inn(a):
                await _a_while()
            self.assertEqual(a.heard(), [])

    def test_the_file_has_lines_for_each_of_them(self):
        data = json.loads(inn_regulars.CHATTER_FILE.read_text(encoding='utf-8'))
        for who in inn_regulars.REGULARS:
            self.assertGreaterEqual(len(data[who]), 5)
        for line in load_chatter():
            self.assertTrue(line.isascii() and '`' not in line, line)   # a C64 can show it


if __name__ == '__main__':
    unittest.main()
