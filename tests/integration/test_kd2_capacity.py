"""KD2 – Našumo efektyvumas: talpa (Capacity).

Talpa – didžiausias žuvų įrašų skaičius kataloge, kuriam žuvų katalogo paieška
nė viename iš 30 matavimų neviršija 1000 ms.

Testiniai duomenys: sintetinės SQLite DB su 1 000, 10 000 ir 40 000 žuvų įrašų.
Matuojama dviem lygiais:
  CAP-1 – paieškos funkcija search_fish() (paslaugų sluoksnis);
  CAP-2 – paieška per tikrą programos langą „Aquarium Fish Management“:
          tekstas įvedamas į paieškos lauką, matuojama, kol rezultatų sąrašas
          užpildomas ir apdorojami Qt įvykiai (naudotojo matomas laikas).

PASS: talpa >= 40 000 įrašų. FAIL: talpa < 40 000 įrašų.

Vykdymas:
  python -m unittest discover -s tests/integration -p "test_kd2_capacity.py" -v
"""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from statistics import mean
from time import perf_counter
from unittest.mock import patch

from app.database import db_setup
from app.services import aquarium_indicator_logic
from app.services import aquarium_load
from app.services import multiple_aquarium_logic
from app.services import remove_fish_from_aquarium
from app.services import search_and_add_fish

try:
    from PySide6.QtWidgets import QApplication
    from app.ui import aquarium_management_page
    HAS_GUI = True
except ImportError:
    HAS_GUI = False


CATALOG_SIZES = (1_000, 10_000, 40_000)
REPETITIONS = 30
LIMIT_MS = 1000
REQUIRED_CAPACITY = 40_000
QUERIES = ("Fish 1", "Fish 2")  # abu grąžina vienodą įrašų kiekį (~11 %)

PATCHED_MODULES = [
    db_setup,
    aquarium_indicator_logic,
    aquarium_load,
    multiple_aquarium_logic,
    remove_fish_from_aquarium,
    search_and_add_fish,
]
if HAS_GUI:
    PATCHED_MODULES.append(aquarium_management_page)


def fill_catalog(db_path, count):
    """Sukuria sintetinį žuvų katalogą ir vieną akvariumą."""
    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute("DELETE FROM fish_in_aquarium")
        conn.execute("DELETE FROM fish_list")
        conn.execute("DELETE FROM aquarium")
        aggression = ("PEACEFUL", "PEACEFUL", "SEMI_AGGRESSIVE", "AGGRESSIVE")
        conn.executemany(
            "INSERT INTO fish_list (fish_name, aggression, size, temp_min, temp_max, ph_min, ph_max) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            ((f"Fish {i}", aggression[i % 4], 3, 22, 26, 6, 8) for i in range(count)),
        )
        conn.execute("INSERT INTO aquarium (aquarium_name, volume) VALUES ('Test', 100)")
        conn.commit()


class TestCapacity(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.results = {}

    @classmethod
    def tearDownClass(cls):
        for level, rows in cls.results.items():
            print(f"\n\nKD2 | Capacity | {level}")
            print(f"{'Įrašų':>8}{'Rasta':>8}{'N':>5}{'MIN (ms)':>11}{'AVG (ms)':>11}{'MAX (ms)':>11}{'Riba':>7}  Atitiktis")
            capacity = 0
            for count, found, times in rows:
                ok = max(times) <= LIMIT_MS
                if ok:
                    capacity = max(capacity, count)
                print(
                    f"{count:>8}{found:>8}{len(times):>5}{min(times):>11.3f}{mean(times):>11.3f}"
                    f"{max(times):>11.3f}{LIMIT_MS:>7}  {'PASS' if ok else 'FAIL'}"
                )
            verdict = "PASS" if capacity >= REQUIRED_CAPACITY else "FAIL"
            print(f"Talpa: {capacity} įrašų (reikalaujama >= {REQUIRED_CAPACITY}) -> {verdict}")

    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp_dir.cleanup)
        self.db_path = str(Path(temp_dir.name) / "test.db")

        for module in PATCHED_MODULES:
            patcher = patch.object(module, "APP_DB", self.db_path)
            patcher.start()
            self.addCleanup(patcher.stop)

        db_setup.create_tables()

    def _record(self, level, count, found, times):
        self.results.setdefault(level, []).append((count, found, times))
        print(
            f"\n{level} | {count} įrašų | rasta {found} | "
            f"MIN {min(times):.3f} ms | AVG {mean(times):.3f} ms | MAX {max(times):.3f} ms | riba {LIMIT_MS} ms"
        )

    def test_CAP1_search_function(self):
        """CAP-1: paieškos funkcija neviršija 1000 ms su 1 000, 10 000 ir 40 000 įrašų."""
        level = "CAP-1 Paieškos funkcija search_fish()"

        for count in CATALOG_SIZES:
            with self.subTest(catalog_size=count):
                fill_catalog(self.db_path, count)
                times = []
                found = 0

                for i in range(REPETITIONS):
                    start = perf_counter()
                    rows = search_and_add_fish.search_fish(QUERIES[i % 2])
                    times.append((perf_counter() - start) * 1000)
                    found = len(rows)

                self._record(level, count, found, times)
                self.assertLessEqual(max(times), LIMIT_MS)

    @unittest.skipUnless(HAS_GUI, "PySide6 neįdiegtas – GUI matavimas praleidžiamas")
    def test_CAP2_search_in_gui(self):
        """CAP-2: paieška programos lange neviršija 1000 ms su 1 000, 10 000 ir 40 000 įrašų."""
        level = "CAP-2 Paieška programos lange"
        qt_app = QApplication.instance() or QApplication([])

        for count in CATALOG_SIZES:
            with self.subTest(catalog_size=count):
                fill_catalog(self.db_path, count)

                page = aquarium_management_page.AquariumManagementPage()
                try:
                    page.show()
                    qt_app.processEvents()

                    times = []
                    for i in range(REPETITIONS):
                        start = perf_counter()
                        page.search_input.setText(QUERIES[i % 2])
                        qt_app.processEvents()
                        times.append((perf_counter() - start) * 1000)

                    found = page.search_results.count()
                finally:
                    page.close()
                    page.deleteLater()
                    qt_app.processEvents()

                self._record(level, count, found, times)
                self.assertLessEqual(max(times), LIMIT_MS)


if __name__ == "__main__":
    unittest.main(verbosity=2)
