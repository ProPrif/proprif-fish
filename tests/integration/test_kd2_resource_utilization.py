"""KD2 – Našumo efektyvumas: išteklių naudojimas (Resource utilization).

Matuojamas neuždarytų SQLite duomenų bazės jungčių skaičius.

Nuo Python 3.13 kiekvienai SQLite jungčiai, kuriai nebuvo iškviestas close(),
išvedamas įspėjimas „ResourceWarning: unclosed database“. Testas paleidžia
originalias sistemos funkcijas, surenka visus tokius įspėjimus ir juos suskaičiuoja.

Testiniai atvejai:
  RU-1 – įprastas naudojimas, kiekviena operacija kartojama 10 ir 100 kartų;
  RU-2 – DB klaida (prieiga prie DB atmetama), kiekviena operacija kartojama 10 ir 100 kartų.

PASS: 0 neuždarytų jungčių. FAIL: >= 1 neuždaryta jungtis.

Vykdymas:
  python -X dev -m unittest discover -s tests/integration -p "test_kd2_resource_utilization.py" -v
"""

import gc
import io
import sqlite3
import sys
import tempfile
import unittest
import warnings
from collections import Counter
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from app.database import db_setup
from app.services import aquarium_editing_save_logic
from app.services import aquarium_indicator_logic
from app.services import aquarium_load
from app.services import fish_comparison_logic
from app.services import fish_list
from app.services import fish_logic
from app.services import fish_select_logic
from app.services import multiple_aquarium_logic
from app.services import remove_fish_from_aquarium
from app.services import search_and_add_fish


PATCHED_MODULES = [
    db_setup,
    aquarium_editing_save_logic,
    aquarium_indicator_logic,
    aquarium_load,
    fish_comparison_logic,
    fish_list,
    fish_logic,
    fish_select_logic,
    multiple_aquarium_logic,
    remove_fish_from_aquarium,
    search_and_add_fish,
]

REAL_CONNECT = sqlite3.connect
REPETITIONS = (10, 100)
LIMIT = 0


def _deny_data_access(action, *_args):
    # Techninės PRAGMA komandos leidžiamos, atmetamos visos duomenų užklausos
    # (SELECT, INSERT, UPDATE, DELETE, CREATE ir kt.).
    if action == sqlite3.SQLITE_PRAGMA:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def connect_with_db_error(*args, **kwargs):
    """Tikra SQLite jungtis, kuri atmeta duomenų užklausas.

    Jungtis atidaroma sėkmingai, tačiau kiekviena duomenų užklausa iškelia
    sqlite3.DatabaseError („not authorized“) – taip imituojamas DB gedimas
    operacijos metu (pvz., prieiga prie DB atmesta ar DB nepasiekiama).
    """
    conn = REAL_CONNECT(*args, **kwargs)
    conn.set_authorizer(_deny_data_access)
    return conn


@unittest.skipUnless(
    sys.version_info >= (3, 13),
    "Reikia Python 3.13 ar naujesnės: senesnės versijos neišveda ResourceWarning neuždarytoms SQLite jungtims.",
)
class TestResourceUtilization(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.results = []

    @classmethod
    def tearDownClass(cls):
        print("\n\nKD2 | Resource utilization | neuždarytų DB jungčių skaičius")
        print(f"Python {sys.version.split()[0]}")
        print(f"{'Atvejis':<34}{'Kartojimai':>11}{'Operacijos':>12}{'Neuždaryta':>12}{'Riba':>6}  Atitiktis")
        for case, reps, operations, leaks in cls.results:
            verdict = "PASS" if leaks <= LIMIT else "FAIL"
            print(f"{case:<34}{reps:>11}{operations:>12}{leaks:>12}{LIMIT:>6}  {verdict}")

    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp_dir.cleanup)
        self.db_path = Path(temp_dir.name) / "test.db"

        for module in PATCHED_MODULES:
            patcher = patch.object(module, "APP_DB", str(self.db_path))
            patcher.start()
            self.addCleanup(patcher.stop)

        db_setup.create_tables()
        self.base_fish_ids = [
            self._insert_fish("Neon", "PEACEFUL", 3, 22, 26, 6, 8),
            self._insert_fish("Guppy", "PEACEFUL", 4, 23, 27, 6.5, 8),
        ]
        self.base_aquarium_id = self._insert_aquarium("Base", 100)

    # --- pagalbiniai metodai (patys visada uždaro savo jungtis) ---

    def _insert_fish(self, name, aggression, size, t_min, t_max, ph_min, ph_max):
        with closing(REAL_CONNECT(self.db_path)) as conn:
            cur = conn.execute(
                "INSERT INTO fish_list (fish_name, aggression, size, temp_min, temp_max, ph_min, ph_max) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (name, aggression, size, t_min, t_max, ph_min, ph_max),
            )
            conn.commit()
            return cur.lastrowid

    def _insert_aquarium(self, name, volume):
        with closing(REAL_CONNECT(self.db_path)) as conn:
            cur = conn.execute(
                "INSERT INTO aquarium (aquarium_name, volume) VALUES (?, ?)", (name, volume)
            )
            conn.commit()
            return cur.lastrowid

    # --- operacijos, atitinkančios naudotojo veiksmus ---

    def _operations(self, i):
        aq = self.base_aquarium_id
        fish_a, fish_b = self.base_fish_ids
        return [
            ("Akvariumo sukūrimas", lambda: multiple_aquarium_logic.create_aquarium(f"Aquarium {i}", 60)),
            ("Akvariumų sąrašas", lambda: multiple_aquarium_logic.get_all_aquariums()),
            ("Žuvies įtraukimas į katalogą", lambda: fish_logic.add_fish(f"Fish {i}", "PEACEFUL", 3, 22, 26, 6, 8)),
            ("Žuvų katalogas", lambda: fish_logic.get_all_fish()),
            ("Žuvų paieška", lambda: search_and_add_fish.search_fish("Fish")),
            ("Žuvies pridėjimas į akvariumą", lambda: search_and_add_fish.add_fish_to_aquarium(aq, fish_a, 1)),
            ("Akvariumo apkrova", lambda: aquarium_load.calculate_tank_load(aq)),
            ("Suderinamumo indikatorius", lambda: aquarium_indicator_logic.CompatibilityChecker.evaluate_candidate_for_aquarium(aq, fish_b, 1)),
            ("Žuvų palyginimas", lambda: fish_comparison_logic.compare_selected_fish([fish_a, fish_b])),
            ("Patikros išsaugojimas istorijoje", lambda: fish_list.save_to_history([{"name": "Neon"}, {"name": "Guppy"}], "GREEN", aq, "Base")),
            ("Istorijos peržiūra", lambda: fish_list.get_history_entries()),
            ("Akvariumo redagavimas", lambda: aquarium_editing_save_logic.update_aquarium(aq, "Base", 100)),
            ("Žuvies pašalinimas iš akvariumo", lambda: remove_fish_from_aquarium.remove_fish_from_aquarium(aq, fish_a)),
        ]

    def _run_scenario(self, repetitions):
        """Paleidžia visas operacijas nurodytą kartų skaičių.

        Grąžina (operacijų skaičius, neuždarytos jungtys, neuždarytos jungtys pagal operaciją).
        """
        operations = 0
        leaks_by_operation = Counter()

        for i in range(repetitions):
            for name, operation in self._operations(i):
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always", ResourceWarning)
                    try:
                        with redirect_stdout(io.StringIO()):
                            operation()
                    except Exception:
                        # Klaidos tvarkymas vertinamas atskirai (fault tolerance);
                        # čia svarbu tik tai, ar po klaidos jungtis buvo uždaryta.
                        pass
                    gc.collect()
                operations += 1
                leaks_by_operation[name] += sum(
                    1
                    for w in caught
                    if issubclass(w.category, ResourceWarning) and "unclosed database" in str(w.message)
                )

        return operations, sum(leaks_by_operation.values()), leaks_by_operation

    def _measure(self, case, error_mode):
        for reps in REPETITIONS:
            with self.subTest(case=case, repetitions=reps):
                if error_mode:
                    with patch("sqlite3.connect", new=connect_with_db_error):
                        operations, leaks, by_operation = self._run_scenario(reps)
                else:
                    operations, leaks, by_operation = self._run_scenario(reps)

                self.results.append((case, reps, operations, leaks))

                print(f"\n{case} | kartojimai: {reps} | operacijų: {operations} | neuždaryta jungčių: {leaks}")
                for name, count in by_operation.items():
                    if count:
                        print(f"   {name}: {count}")

                self.assertLessEqual(
                    leaks, LIMIT,
                    f"{case}, {reps} kartojimų: rasta {leaks} neuždarytų DB jungčių",
                )

    def test_RU1_normal_usage(self):
        """RU-1: įprastas naudojimas – neturi likti neuždarytų jungčių."""
        self._measure("RU-1 Įprastas naudojimas", error_mode=False)

    def test_RU2_database_error(self):
        """RU-2: DB klaida operacijos metu – jungtis vis tiek turi būti uždaryta."""
        self._measure("RU-2 DB klaida", error_mode=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
