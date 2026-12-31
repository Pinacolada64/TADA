"""tests/scenery/test_level_files.py — the scenery files the game ships.

The server skips an object it can't use, so a typo would go unnoticed in
play. This fails instead, and says what is wrong.
"""
import unittest
from pathlib import Path

from base_classes import Map
from scenery.data import load_scenery

_SERVER = Path(__file__).resolve().parents[2]


class TestSceneryFiles(unittest.TestCase):

    def test_every_object_is_usable(self):
        game_map = Map()
        for level in range(1, 9):
            game_map.read_map(str(_SERVER / f'level_{level}.json'), level=level)
        problems: list[str] = []
        scenery = load_scenery(game_map, problems=problems)
        self.assertEqual(problems, [])
        self.assertIn((8, 5), scenery)
        for path in (_SERVER / 'scenery').glob('level_*.json'):
            self.assertIn(int(path.stem.removeprefix('level_')), game_map.levels)

    def test_the_way_down_from_the_settlement(self):
        """Room 252 led back to room 5 by "up" in the 2014 map."""
        game_map = Map()
        game_map.read_map(str(_SERVER / 'level_8.json'), level=8)
        self.assertEqual(game_map.get_room(8, 5).get_exit('u'), 252)
        self.assertEqual(game_map.get_room(8, 252).get_exit('d'), 5)
        self.assertIsNone(game_map.get_room(8, 252).get_exit('u'))


if __name__ == '__main__':
    unittest.main()
