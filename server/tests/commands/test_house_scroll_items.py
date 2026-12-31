"""tests/commands/test_house_scroll_items.py

The Scrolls of the House (#161) and Return (#162) hold SPUR's original item
numbers; the lasso and saddle that used them are now #168/#169.
"""
import json
import unittest
from pathlib import Path

from inventory import Inventory

_SERVER = Path(__file__).resolve().parents[2]


def _load(name, key):
    return {r['number']: r for r in json.loads((_SERVER / name).read_text())[key]}


class TestHouseScrollItems(unittest.TestCase):

    def test_item_numbers(self):
        items = _load('objects.json', 'items')
        names = {n: items[n]['name'] for n in (161, 162, 168, 169)}
        self.assertEqual(names, {161: 'Scroll of the House', 162: 'Scroll of Return',
                                 168: 'lasso', 169: 'saddle'})
        # get.py indexes items by position, so numbers must stay in order
        self.assertEqual(list(items), list(range(1, len(items) + 1)))

    def test_scrolls_are_placed_in_their_rooms(self):
        self.assertEqual(_load('level_1.json', 'rooms')[34]['item'], 161)
        self.assertEqual(_load('level_7.json', 'rooms')[31]['item'], 162)

    def test_old_saves_keep_their_lasso_and_saddle(self):
        saved = [{'item_id': 161, 'item_name': 'lasso', 'item_category': 'item'},
                 {'item_id': 162, 'item_name': 'saddle', 'item_category': 'item'},
                 {'item_id': 161, 'item_name': 'Scroll of the House', 'item_category': 'item'}]
        ids = [e.item.id_number for e in Inventory.from_json(saved).entries()]
        self.assertEqual(ids, [168, 169, 161])


if __name__ == '__main__':
    unittest.main()
