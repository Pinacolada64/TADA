"""tests/commands/test_get_pickup_log.py

commands/get.py logs each static item, weapon or ration picked up. The
message had four blanks and three values (the name was left out), so every
pickup printed a "--- Logging error ---" traceback in the server log.

Run with:
    python -m pytest tests/commands/test_get_pickup_log.py -v
"""
from __future__ import annotations

import unittest

from commands.get import _room_available_items
from tests.commands.test_get_hides_carried_static_items import _make_ctx, _padded


class TestPickupLog(unittest.TestCase):

    def test_each_pickup_is_logged_by_name(self):
        ctx = _make_ctx(items=_padded(62, "Adventurer's Guide", type='book'), room_item=62,
                        weapons=_padded(3, 'WOOD STAFF'), room_weapon=3)
        ctx.player.name = 'Rulan'
        available = _room_available_items(ctx)
        self.assertEqual(len(available), 2)

        # Recorded only after every entry is listed, as GET does, so each
        # one has to remember its own name.
        with self.assertLogs(level='DEBUG') as logs:
            for _, _, record in available:
                record()

        messages = [r.getMessage() for r in logs.records]
        self.assertIn("Rulan: recorded Adventurer's Guide (id=62) in item history", messages)
        self.assertIn('Rulan: recorded WOOD STAFF (id=3) in item history', messages)


if __name__ == '__main__':
    unittest.main()
