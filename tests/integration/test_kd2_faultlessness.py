import sqlite3
import tempfile
import unittest
from contextlib import closing, ExitStack
from pathlib import Path
from unittest.mock import patch

from app.database import db_setup
from app.services import multiple_aquarium_logic as aquariums
from app.services import search_and_add_fish as additions
from app.services import remove_fish_from_aquarium as removals
from app.services import aquarium_editing_save_logic as editing
from app.services import aquarium_load, fish_pair_logic, fish_logic


class TestFaultlessness(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = str(Path(temp.name) / 'kd2.db')
        stack = ExitStack()
        self.addCleanup(stack.close)
        for module in (db_setup, aquariums, additions, removals, editing,
                       aquarium_load, fish_logic):
            stack.enter_context(patch.object(module, 'APP_DB', self.db))
        fish_pair_logic.build_compatibility_matrix.cache_clear()
        self.addCleanup(fish_pair_logic.build_compatibility_matrix.cache_clear)
        db_setup.create_tables()
        with closing(sqlite3.connect(self.db)) as conn:
            conn.executemany('INSERT INTO fish_list (id, fish_name, aggression, size, temp_min, temp_max, ph_min, ph_max) VALUES (?, ?, ?, ?, ?, ?, ?, ?)', [
                (1, 'Neon', 'PEACEFUL', 3, 22, 26, 6, 8),
                (2, 'Guppy', 'PEACEFUL', 4, 23, 27, 6.5, 8),
                (3, 'Cichlid', 'AGGRESSIVE', 10, 23, 27, 6.5, 8)])
            conn.commit()

    def rows(self, sql, args=()):
        with closing(sqlite3.connect(self.db)) as conn:
            return conn.execute(sql, args).fetchall()

    def seed_aquarium(self, quantity=0):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute('INSERT INTO aquarium (id, aquarium_name, volume) VALUES (1, ?, 60)', ('Test',))
            conn.executemany('INSERT INTO fish_in_aquarium (aquarium_id, fish_id) VALUES (1, 1)', [() for _ in range(quantity)])
            conn.commit()

    def check_create(self, volume):
        result = aquariums.create_aquarium('KD2', volume)
        self.assertTrue(result['success'])
        self.assertEqual(self.rows('SELECT aquarium_name, volume FROM aquarium'), [('KD2', volume)])

    def check_add(self, quantity):
        self.seed_aquarium()
        self.assertTrue(additions.add_fish_to_aquarium(1, 1, quantity)['success'])
        self.assertEqual(self.rows('SELECT aquarium_id, fish_id FROM fish_in_aquarium'), [(1, 1)] * quantity)

    def check_remove(self, quantity):
        self.seed_aquarium(quantity)
        result = removals.remove_fish_from_aquarium(1, 1)
        self.assertTrue(result['success'])
        self.assertEqual(self.rows('SELECT aquarium_id, fish_id FROM fish_in_aquarium'), [(1, 1)] * (quantity - 1))
        self.assertEqual(result['new_balance'], 'EMPTY' if quantity == 1 else 'GREEN')

    def check_pair(self, second, expected):
        result = fish_pair_logic.build_compatibility_matrix()
        names = result['fish']
        i, j = names.index('Neon'), names.index(second)
        self.assertEqual(result['matrix'][i][j], expected)
        self.assertEqual(result['matrix'][j][i], expected)

    def check_save(self, name, volume):
        self.seed_aquarium()
        result = editing.update_aquarium(1, name, volume)
        self.assertTrue(result['success'])
        self.assertEqual(self.rows('SELECT aquarium_name, volume FROM aquarium WHERE id=1'), [(name, volume)])

    def test_01_create_60(self): self.check_create(60)
    def test_02_create_200(self): self.check_create(200)
    def test_03_add_one(self): self.check_add(1)
    def test_04_add_five(self): self.check_add(5)
    def test_05_remove_from_three(self): self.check_remove(3)
    def test_06_remove_last(self): self.check_remove(1)
    def test_07_compatible(self): self.check_pair('Guppy', 1)
    def test_08_incompatible(self): self.check_pair('Cichlid', 3)
    def test_09_save_name(self): self.check_save('Updated', 60)
    def test_10_save_volume(self): self.check_save('Test', 200)


if __name__ == '__main__':
    unittest.main(verbosity=2)
