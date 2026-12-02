
import unittest
import tempfile

from pathlib import Path
from unittest.mock import patch
from time import perf_counter
from statistics import mean

from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest

from app.database import db_setup
from app.services import multiple_aquarium_logic as aquarium
from app.services import fish_logic
from app.services import fish_pair_logic
from app.services import aquarium_load
from app.services import aquarium_indicator_logic
from app.services import search_and_add_fish
from app.services import remove_fish_from_aquarium

from app.ui import all_fish_matrix_window
from app.ui import aquarium_management_page


class TestTimeBehaviour(unittest.TestCase):

    REPETITIONS = 30

    @classmethod
    def setUpClass(cls):
        cls.qt_app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)

        db_path = Path(temp_dir.name) / "test.db"

        modules = [
            db_setup,
            aquarium,
            fish_logic,
            aquarium_load,
            aquarium_indicator_logic,
            search_and_add_fish,
            remove_fish_from_aquarium,
            aquarium_management_page,
        ]

        for module in modules:
            patcher = patch.object(module, "APP_DB", db_path)
            patcher.start()
            self.addCleanup(patcher.stop)

        fish_pair_logic.build_compatibility_matrix.cache_clear()

        self.addCleanup(
            fish_pair_logic.build_compatibility_matrix.cache_clear
        )

        db_setup.create_tables()

    def _print_results(self, requirement, scenario, times, limit):
        print(f"\n{requirement} | {scenario}")
        print(f"Measurements: {len(times)}")
        print(f"MIN: {min(times):.3f} ms")
        print(f"AVG: {mean(times):.3f} ms")
        print(f"MAX: {max(times):.3f} ms")
        print(f"LIMIT: {limit} ms")

    def _prepare_matrix_data(self, count):
        fish_logic.clear_fish_table()

        for i in range(count):
            aggression = [
                "PEACEFUL",
                "PEACEFUL",
                "SEMI_AGGRESSIVE",
                "AGGRESSIVE",
            ][i % 4]

            fish_logic.add_fish(
                f"Fish {i + 1}",
                aggression,
                3, 22, 26, 6, 8
            )

    def test_KAN_7_matrix_generation_time(self):
        """Matrica sugeneruojama per ne daugiau kaip 2000 ms."""

        for count in (100, 500):
            with self.subTest(fish_count=count):
                self._prepare_matrix_data(count)

                times = []

                for _ in range(self.REPETITIONS):
                    fish_pair_logic.build_compatibility_matrix.cache_clear()

                    start = perf_counter()

                    window = all_fish_matrix_window.AllFishMatrixWindow()

                    try:
                        window.show()

                        deadline = start + 10

                        while not window._matrix_loaded:
                            self.qt_app.processEvents()

                            if perf_counter() > deadline:
                                self.fail("Matrix loading timed out")

                            QTest.qWait(1)

                        self.qt_app.processEvents()

                        elapsed = (perf_counter() - start) * 1000
                        times.append(elapsed)

                        model = window.matrix_table.model()

                        self.assertEqual(model.rowCount(), count)
                        self.assertEqual(model.columnCount(), count)

                    finally:
                        thread = window._loader_thread

                        if thread is not None and thread.isRunning():
                            thread.quit()
                            thread.wait()

                        window.close()
                        self.qt_app.processEvents()

                self._print_results(
                    "KAN-7",
                    f"{count} fish",
                    times,
                    2000
                )

                self.assertLessEqual(max(times), 2000)

    def test_KAN_12_KAN_78_indicator_time(self):
        """Suderinamumo indikatorius pateikiamas realiu laiku."""

        result = aquarium.create_aquarium(
            "Performance Tank", 100
        )

        aquarium_id = result["aquarium"]["id"]

        existing = fish_logic.add_fish(
            "Existing Fish",
            "PEACEFUL",
            3, 22, 26, 6, 8
        )

        aquarium.add_fish_to_aquarium(
            aquarium_id, existing["id"]
        )

        fish_logic.add_fish(
            "Compatible Fish",
            "PEACEFUL",
            3, 22, 26, 6, 8
        )

        fish_logic.add_fish(
            "Predator Fish",
            "AGGRESSIVE",
            5, 22, 26, 6, 8
        )

        page = aquarium_management_page.AquariumManagementPage()

        self.addCleanup(page.close)

        page.show()
        self.qt_app.processEvents()

        cases = [
            ("Compatible Fish", "GREEN"),
            ("Predator Fish", "RED"),
        ]

        for name, status in cases:
            with self.subTest(fish=name):
                page.search_input.setText(name)

                self.assertEqual(
                    page.search_results.count(), 1
                )

                target = page.search_results.item(0)

                times = []

                for _ in range(self.REPETITIONS):
                    page.search_results.setCurrentRow(-1)

                    self.qt_app.processEvents()

                    start = perf_counter()

                    page.search_results.setCurrentItem(target)

                    self.qt_app.processEvents()

                    elapsed = (perf_counter() - start) * 1000
                    times.append(elapsed)

                    self.assertEqual(
                        page.candidate_indicator_button.text(),
                        f"Status: {status}"
                    )

                    self.assertTrue(
                        page.candidate_indicator_button.isVisible()
                    )

                self._print_results(
                    "KAN-12", name, times, 500
                )

                self._print_results(
                    "KAN-78", name, times, 1500
                )

                with self.subTest(requirement="KAN-12"):
                    self.assertLess(max(times), 500)

                with self.subTest(requirement="KAN-78"):
                    self.assertLessEqual(max(times), 1500)


if __name__ == "__main__":
    unittest.main(verbosity=2)
