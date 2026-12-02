
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from PySide6.QtWidgets import QFormLayout
from app.services import aquarium_editing_save_logic
import sqlite3
from contextlib import closing

from app.database import db_setup
from app.services import multiple_aquarium_logic as aquarium
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt

from app.services import fish_logic
from app.services import aquarium_load
from app.services import aquarium_indicator_logic
from app.services import search_and_add_fish
from app.services import remove_fish_from_aquarium
from app.ui import aquarium_page
from app.ui import aquarium_management_page
from time import perf_counter
from app.services import fish_pair_logic
from app.ui import all_fish_matrix_window
import subprocess
import sys
import json
from PySide6.QtGui import QValidator

from app.services import fish_comparison_logic
from app.ui import fish_comparison_page

from PySide6.QtWidgets import QPushButton, QMessageBox
from app.ui import fish_catalog_crud_window

from datetime import datetime
from app.services import fish_list
from app.ui import history_window
from app.services import fish_select_logic
from app.ui import fish_select_window


class TestFunctionalCorrectness(unittest.TestCase):

    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)

        db_path = str(Path(temp_dir.name) / "test.db")

        for module in (
            db_setup,
            aquarium,
            fish_logic,
            aquarium_load,
            aquarium_indicator_logic,
            search_and_add_fish,
            remove_fish_from_aquarium,
            aquarium_page,
            aquarium_management_page,
            aquarium_editing_save_logic,
            fish_list,
            fish_select_logic,
            fish_comparison_logic,
        ):
            patcher = patch.object(module, "APP_DB", db_path)
            patcher.start()
            self.addCleanup(patcher.stop)

        db_setup.create_tables()

    def test_KAN_4_AC1_multiple_aquariums(self):
        """Vartotojas gali sukurti daugiau nei viena akvariuma."""

        first = aquarium.create_aquarium("Test A", 60)
        second = aquarium.create_aquarium("Test B", 200)

        self.assertTrue(first["success"])
        self.assertTrue(second["success"])

        result = aquarium.get_all_aquariums()
        self.assertEqual(len(result), 2)
        self.assertNotEqual(result[0]["id"], result[1]["id"])

    def test_KAN_4_AC2_aquarium_parameters(self):
        """Akvariumas turi pavadinima, turi, ID ir zuvu masyva."""

        for name, volume in [("Small", 60), ("Large", 200)]:
            with self.subTest(name=name, volume=volume):
                result = aquarium.create_aquarium(name, volume)
                self.assertTrue(result["success"])

                aquarium_id = result["aquarium"]["id"]

                saved = next(
                    item for item in aquarium.get_all_aquariums()
                    if item["id"] == aquarium_id
                )

                self.assertEqual(saved["name"], name)
                self.assertEqual(saved["volume"], volume)
                self.assertIsInstance(saved["id"], int)
                self.assertIsInstance(saved["fish"], list)


    def test_KAN_4_AC3_select_target_aquarium(self):
        """Galima pasirinkti akvariuma zuviai prideti."""

        app = QApplication.instance() or QApplication([])

        first = aquarium.create_aquarium("Test A", 60)
        second = aquarium.create_aquarium("Test B", 200)

        first_id = first["aquarium"]["id"]
        second_id = second["aquarium"]["id"]

        fish = fish_logic.add_fish(
            "Neon", "PEACEFUL", 3, 22, 26, 6, 8
        )

        page = aquarium_management_page.AquariumManagementPage()
        self.addCleanup(page.close)

        for aquarium_id in (first_id, second_id):
            with self.subTest(aquarium_id=aquarium_id):
                index = page.aquarium_selector.findData(aquarium_id)
                self.assertGreaterEqual(index, 0)

                page.aquarium_selector.setCurrentIndex(index)
                page.search_input.setText("Neon")
                page.search_results.setCurrentRow(0)
                page.quantity_input.setValue(1)

                page.add_button.click()

                saved = next(
                    item for item in aquarium.get_all_aquariums()
                    if item["id"] == aquarium_id
                )

                self.assertEqual(len(saved["fish"]), 1)
                self.assertEqual(
                    saved["fish"][0]["id"], fish["id"]
                )


    def test_KAN_4_AC4_aquarium_list_page(self):
        """Atskiras puslapis rodo visus akvariumus."""

        app = QApplication.instance() or QApplication([])

        page = aquarium_page.AquariumPage()
        self.addCleanup(page.close)

        self.assertEqual(page.aquarium_list.count(), 0)

        aquarium.create_aquarium("Test A", 60)
        aquarium.create_aquarium("Test B", 200)

        page._load_aquariums()

        self.assertEqual(page.aquarium_list.count(), 2)

        names = [
            page.aquarium_list.item(i).text()
            for i in range(page.aquarium_list.count())
        ]

        self.assertTrue(any("Test A" in name for name in names))
        self.assertTrue(any("Test B" in name for name in names))




    def _create_edit_dialog(self):
        self.qt_app = QApplication.instance() or QApplication([])

        dialog = aquarium_page.AquariumDetailsDialog(
            title="Edit Aquarium",
            helper_text="Edit parameters",
            confirm_label="Save Changes",
            initial_name="Test Aquarium",
            initial_volume=60,
        )

        self.addCleanup(dialog.close)
        return dialog

    def _edit_aquarium(self, new_volume, recalculation_mock=None):
        self.qt_app = QApplication.instance() or QApplication([])

        result = aquarium.create_aquarium("Test Aquarium", 60)
        aquarium_id = result["aquarium"]["id"]

        fish = fish_logic.add_fish(
            "Neon", "PEACEFUL", 3, 22, 26, 6, 8
        )

        aquarium.add_fish_to_aquarium(
            aquarium_id, fish["id"]
        )

        page = aquarium_page.AquariumPage()
        self.addCleanup(page.close)

        page._load_aquariums(selected_aquarium_id=aquarium_id)
        self.assertEqual(page._selected_aquarium_id(), aquarium_id)

        def simulate_dialog(dialog):
            dialog.volume_input.setValue(new_volume)
            dialog.accept()
            return dialog.result()

        with patch.object(
            aquarium_page.AquariumDetailsDialog,
            "exec",
            new=simulate_dialog
        ):
            if recalculation_mock is not None:
                recalculation_mock.reset_mock()
            page.edit_aquarium_button.click()

        return page, aquarium_id

    def test_KAN_5_AC1_edit_parameters(self):
        """Galima redaguoti temperatura, pH ir turi."""

        dialog = self._create_edit_dialog()

        labels = []

        for form in dialog.findChildren(QFormLayout):
            for row in range(form.rowCount()):
                item = form.itemAt(
                    row, QFormLayout.ItemRole.LabelRole
                )
                if item and item.widget():
                    labels.append(item.widget().text().lower())

        for parameter in ("temperature", "ph", "volume"):
            with self.subTest(parameter=parameter):
                self.assertTrue(
                    any(parameter in label for label in labels),
                    f"Missing parameter: {parameter}"
                )

    def test_KAN_5_AC2_input_fields(self):
        """Parametrai turi atskirus laukus ir vienetus."""

        dialog = self._create_edit_dialog()

        fields = {}

        for form in dialog.findChildren(QFormLayout):
            for row in range(form.rowCount()):
                label = form.itemAt(
                    row, QFormLayout.ItemRole.LabelRole
                )
                field = form.itemAt(
                    row, QFormLayout.ItemRole.FieldRole
                )

                if label and field:
                    fields[label.widget().text().lower()] = (
                        field.widget()
                    )

        for parameter, unit in [
            ("temperature", "C"),
            ("ph", ""),
            ("volume", "L"),
        ]:
            with self.subTest(parameter=parameter):
                matches = [
                    widget for label, widget in fields.items()
                    if parameter in label
                ]

                self.assertEqual(len(matches), 1)

                if unit:
                    self.assertTrue(
                        hasattr(matches[0], "suffix")
                    )
                    self.assertIn(unit, matches[0].suffix())

    def test_KAN_5_AC3_save_changes(self):
        """Pakeitimai issaugomi patvirtinus forma."""

        for volume in (80, 200):
            with self.subTest(volume=volume):
                page, aquarium_id = self._edit_aquarium(volume)

                saved = aquarium_editing_save_logic.get_aquarium_by_id(
                    aquarium_id
                )

                self.assertEqual(saved["volume"], volume)

    def test_KAN_5_AC4_recalculate_compatibility(self):
        """Po pakeitimu perskaiciuojamas suderinamumas."""

        for volume in (2, 120):
            with self.subTest(volume=volume):
                with patch.object(
                    aquarium_page,
                    "recalculate_aquarium_balance",
                    wraps=aquarium_page.recalculate_aquarium_balance
                ) as recalculate:

                    page, aquarium_id = self._edit_aquarium(
                        volume,
                        recalculation_mock=recalculate
                    )

                    recalculate.assert_called_with(aquarium_id)

    def test_KAN_5_AC5_update_indicator(self):
        """Atnaujinamas suderinamumo indikatorius."""

        page, aquarium_id = self._edit_aquarium(2)

        self.assertEqual(
            page.compatibility_badge.text(),
            "Status: RED"
        )

    def test_KAN_5_AC6_success_message(self):
        """Rodomas sekmingo atnaujinimo pranesimas."""

        page, aquarium_id = self._edit_aquarium(120)

        self.assertIn(
            "updated successfully",
            page.feedback_label.text().lower()
        )


    def test_KAN_6_AC1_save_aquarium_with_fish(self):
        """Akvariumas issaugomas su pasirinktomis zuvimis."""

        for name, volume, fish_name in [
            ("Small", 60, "Neon"),
            ("Large", 200, "Guppy"),
        ]:
            with self.subTest(name=name):
                result = aquarium.create_aquarium(name, volume)
                aquarium_id = result["aquarium"]["id"]

                fish = fish_logic.add_fish(
                    fish_name, "PEACEFUL", 3, 22, 26, 6, 8
                )

                aquarium.add_fish_to_aquarium(
                    aquarium_id, fish["id"]
                )

                saved = next(
                    item for item in aquarium.get_all_aquariums()
                    if item["id"] == aquarium_id
                )

                self.assertEqual(len(saved["fish"]), 1)
                self.assertEqual(
                    saved["fish"][0]["id"], fish["id"]
                )

    def test_KAN_6_AC2_database_storage(self):
        """Akvariumo duomenys saugomi SQLite bazeje."""

        for name, volume in [
            ("Test A", 60),
            ("Test B", 200),
        ]:
            with self.subTest(name=name):
                result = aquarium.create_aquarium(name, volume)
                aquarium_id = result["aquarium"]["id"]

                fish = fish_logic.add_fish(
                    "Neon", "PEACEFUL", 3, 22, 26, 6, 8
                )

                aquarium.add_fish_to_aquarium(
                    aquarium_id, fish["id"]
                )

                with closing(
                    sqlite3.connect(db_setup.APP_DB)
                ) as conn:
                    row = conn.execute(
                        "SELECT aquarium_name, volume "
                        "FROM aquarium WHERE id = ?",
                        (aquarium_id,)
                    ).fetchone()

                    self.assertEqual(row, (name, volume))

                    relation = conn.execute(
                        "SELECT fish_id FROM fish_in_aquarium "
                        "WHERE aquarium_id = ?",
                        (aquarium_id,)
                    ).fetchone()

                    self.assertEqual(relation, (fish["id"],))

    def test_KAN_6_AC3_view_saved_aquariums(self):
        """Galima perziureti issaugotu akvariumu sarasa."""

        self.qt_app = QApplication.instance() or QApplication([])

        aquarium.create_aquarium("Test A", 60)
        aquarium.create_aquarium("Test B", 200)

        page = aquarium_page.AquariumPage()
        self.addCleanup(page.close)

        self.assertEqual(page.aquarium_list.count(), 2)

        names = [
            page.aquarium_list.item(i).text()
            for i in range(page.aquarium_list.count())
        ]

        self.assertTrue(any("Test A" in name for name in names))
        self.assertTrue(any("Test B" in name for name in names))

    def test_KAN_6_AC4_edit_saved_aquarium(self):
        """Galima redaguoti issaugota akvariuma."""

        for volume in (100, 250):
            with self.subTest(volume=volume):
                page, aquarium_id = self._edit_aquarium(volume)

                saved = aquarium_editing_save_logic.get_aquarium_by_id(
                    aquarium_id
                )

                self.assertEqual(saved["volume"], volume)



    def _prepare_matrix_data(self, count):
        fish_pair_logic.build_compatibility_matrix.cache_clear()
        self.addCleanup(
            fish_pair_logic.build_compatibility_matrix.cache_clear
        )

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

    def test_KAN_7_AC1_matrix_generation_time(self):
        """Matrica sugeneruojama per 2 sekundes."""

        for count in (100, 500):
            with self.subTest(fish_count=count):
                self._prepare_matrix_data(count)

                times = []

                for _ in range(30):
                    fish_pair_logic.build_compatibility_matrix.cache_clear()

                    start = perf_counter()
                    result = fish_pair_logic.build_compatibility_matrix()
                    elapsed = (perf_counter() - start) * 1000

                    times.append(elapsed)

                print(
                    f"\nKAN-7: {count} fish, "
                    f"MAX = {max(times):.3f} ms"
                )

                self.assertEqual(len(result["matrix"]), count)
                self.assertLessEqual(max(times), 2000)

    def test_KAN_7_AC2_color_status(self):
        """Kiekviena zuvu pora turi spalvini statusa."""

        self.qt_app = QApplication.instance() or QApplication([])

        self._prepare_matrix_data(4)
        result = fish_pair_logic.build_compatibility_matrix()

        model = all_fish_matrix_window.FishMatrixTableModel(
            result["fish"], result["matrix"]
        )

        cases = [
            (0, 1, "G", "#22c55e"),
            (0, 2, "Y", "#facc15"),
            (0, 3, "R", "#ef4444"),
        ]

        for row, col, status, color in cases:
            with self.subTest(status=status):
                index = model.index(row, col)

                self.assertEqual(
                    model.data(index, Qt.DisplayRole),
                    status
                )

                brush = model.data(index, Qt.BackgroundRole)

                self.assertEqual(
                    brush.color().name(),
                    color
                )

    def test_KAN_7_AC3_database_source(self):
        """Matricos duomenys imami is SQLite bazes."""

        for count in (2, 4):
            with self.subTest(fish_count=count):
                self._prepare_matrix_data(count)

                with closing(
                    sqlite3.connect(db_setup.APP_DB)
                ) as conn:
                    rows = conn.execute(
                        "SELECT fish_name FROM fish_list ORDER BY id"
                    ).fetchall()

                expected = [row[0] for row in rows]

                result = fish_pair_logic.build_compatibility_matrix()

                self.assertEqual(len(expected), count)
                self.assertEqual(result["fish"], expected)

    def test_KAN_7_AC4_all_fish_pairs(self):
        """Matricoje rodomi visi galimi zuvu deriniai."""

        self.qt_app = QApplication.instance() or QApplication([])

        for count in (2, 4):
            with self.subTest(fish_count=count):
                self._prepare_matrix_data(count)

                result = fish_pair_logic.build_compatibility_matrix()

                model = all_fish_matrix_window.FishMatrixTableModel(
                    result["fish"], result["matrix"]
                )

                self.assertEqual(model.rowCount(), count)
                self.assertEqual(model.columnCount(), count)

                pairs = 0

                for i in range(count):
                    for j in range(i + 1, count):
                        status = model.data(
                            model.index(i, j),
                            Qt.DisplayRole
                        )

                        self.assertIn(status, ("G", "Y", "R"))

                        self.assertEqual(
                            status,
                            model.data(
                                model.index(j, i),
                                Qt.DisplayRole
                            )
                        )

                        pairs += 1

                self.assertEqual(
                    pairs,
                    count * (count - 1) // 2
                )



    def test_KAN_8_AC1_sqlite_storage(self):
        """Zuvu parametrai saugomi SQLite bazeje."""

        cases = [
            ("Neon", "PEACEFUL", 3, 22, 26, 6, 8),
            ("Oscar", "AGGRESSIVE", 30, 24, 28, 6, 7),
        ]

        for data in cases:
            with self.subTest(fish=data[0]):
                result = fish_logic.add_fish(*data)

                self.assertIsNotNone(result)

                with closing(
                    sqlite3.connect(db_setup.APP_DB)
                ) as conn:
                    row = conn.execute(
                        "SELECT fish_name, aggression, size, "
                        "temp_min, temp_max, ph_min, ph_max "
                        "FROM fish_list WHERE id = ?",
                        (result["id"],)
                    ).fetchone()

                self.assertEqual(row, data)

    def test_KAN_8_AC2_add_new_fish(self):
        """Vartotojas gali prideti nauja zuvi."""

        self.qt_app = QApplication.instance() or QApplication([])

        window = fish_catalog_crud_window.FishCatalogCrudWindow()
        self.addCleanup(window.close)

        buttons = {
            button.text(): button
            for button in window.findChildren(QPushButton)
        }

        cases = [
            ("Neon", "PEACEFUL", 3, 22, 26, 6, 8),
            ("Oscar", "AGGRESSIVE", 30, 24, 28, 6, 7),
        ]

        for name, aggression, size, tmin, tmax, pmin, pmax in cases:
            with self.subTest(fish=name):
                buttons["Add Fish"].click()

                window._form_name.setText(name)
                window._form_aggression.setCurrentText(aggression)
                window._form_size.setValue(size)
                window._form_temp_min.setValue(tmin)
                window._form_temp_max.setValue(tmax)
                window._form_ph_min.setValue(pmin)
                window._form_ph_max.setValue(pmax)

                with patch.object(QMessageBox, "information"):
                    buttons["Save"].click()

                saved = [
                    fish for fish in fish_logic.get_all_fish()
                    if fish["fish_name"] == name
                ]

                self.assertEqual(len(saved), 1)
                self.assertEqual(saved[0]["aggression"], aggression)
                self.assertEqual(saved[0]["size"], size)
                self.assertEqual(saved[0]["temp_min"], tmin)
                self.assertEqual(saved[0]["temp_max"], tmax)

        self.assertEqual(window._table.rowCount(), 2)

    def test_KAN_8_AC3_data_persistence(self):
        """Duomenys islieka paleidus nauja Python procesa."""

        first = fish_logic.add_fish(
            "Neon", "PEACEFUL", 3, 22, 26, 6, 8
        )

        second = fish_logic.add_fish(
            "Oscar", "AGGRESSIVE", 30, 24, 28, 6, 7
        )

        script = """
import sys
import json
import app.config

app.config.APP_DB = sys.argv[1]

from app.services import fish_logic

print(json.dumps(fish_logic.get_all_fish()))
"""

        process = subprocess.run(
            [sys.executable, "-c", script, db_setup.APP_DB],
            capture_output=True,
            text=True,
            check=True,
            timeout=30
        )

        restored = json.loads(process.stdout)

        self.assertEqual(len(restored), 2)
        self.assertEqual(restored, [first, second])



    def _prepare_history(self, count):
        with closing(sqlite3.connect(db_setup.APP_DB)) as conn:
            conn.execute("DELETE FROM compatibility_history")
            conn.commit()

        for i in range(count):
            fish_list.save_to_history(
                [{"name": f"Fish {i + 1}"}],
                "GREEN" if i % 2 == 0 else "RED"
            )

    def _open_history_window(self):
        self.qt_app = QApplication.instance() or QApplication([])

        window = history_window.HistoryWindow()
        self.addCleanup(window.close)

        return window

    def test_KAN_11_AC1_history_limit(self):
        """Saugoma ne daugiau kaip 10 istorijos irasu."""

        for count in (12, 15):
            with self.subTest(count=count):
                self._prepare_history(count)

                with closing(
                    sqlite3.connect(db_setup.APP_DB)
                ) as conn:
                    saved = conn.execute(
                        "SELECT COUNT(*) FROM compatibility_history"
                    ).fetchone()[0]

                print(f"\nSaved entries: {saved}")

                self.assertLessEqual(saved, 10)

    def test_KAN_11_AC2_view_results(self):
        """Galima perziureti tikrinimu rezultatus."""

        self._prepare_history(2)

        window = self._open_history_window()

        self.assertEqual(window._table.rowCount(), 2)

        results = {
            window._table.item(i, 4).text()
            for i in range(window._table.rowCount())
        }

        self.assertEqual(results, {"GREEN", "RED"})

    def test_KAN_11_AC3_date_and_fish_name(self):
        """Irasai turi data, laika ir zuvies pavadinima."""

        self._prepare_history(2)

        window = self._open_history_window()

        self.assertEqual(window._table.rowCount(), 2)

        names = set()

        for i in range(window._table.rowCount()):
            with self.subTest(row=i):
                timestamp = window._table.item(i, 1).text()
                fish_name = window._table.item(i, 3).text()

                parsed = datetime.strptime(
                    timestamp, "%Y-%m-%d %H:%M:%S"
                )

                self.assertEqual(
                    parsed.date(),
                    datetime.now().date()
                )

                names.add(fish_name)

        self.assertEqual(names, {"Fish 1", "Fish 2"})

    def test_KAN_11_AC4_delete_selected_entry(self):
        """Galima istrinti pasirinkta istorijos irasa."""

        self._prepare_history(3)
        window = self._open_history_window()

        delete_button = next(
            button for button in window.findChildren(QPushButton)
            if button.text() == "Delete Selected"
        )

        for row in (0, 1):
            with self.subTest(row=row):
                entry_id = int(window._table.item(row, 0).text())

                window._table.selectRow(row)
                delete_button.click()

                with closing(
                    sqlite3.connect(db_setup.APP_DB)
                ) as conn:
                    saved = conn.execute(
                        "SELECT id FROM compatibility_history "
                        "WHERE id = ?",
                        (entry_id,)
                    ).fetchone()

                self.assertIsNone(saved)

    def test_KAN_11_AC5_deleted_entry_not_visible(self):
        """Istrintas irasas neberodomas istorijoje."""

        self._prepare_history(3)
        window = self._open_history_window()

        delete_button = next(
            button for button in window.findChildren(QPushButton)
            if button.text() == "Delete Selected"
        )

        for remaining in (2, 1):
            with self.subTest(remaining=remaining):
                entry_id = window._table.item(0, 0).text()

                window._table.selectRow(0)
                delete_button.click()

                visible_ids = [
                    window._table.item(i, 0).text()
                    for i in range(window._table.rowCount())
                ]

                self.assertNotIn(entry_id, visible_ids)
                self.assertEqual(
                    window._table.rowCount(), remaining
                )



    def _prepare_indicator_page(self):
        self.qt_app = QApplication.instance() or QApplication([])

        result = aquarium.create_aquarium("Test Aquarium", 100)
        aquarium_id = result["aquarium"]["id"]

        fish_cases = [
            ("Compatible Fish", "PEACEFUL", 3, 22, 26, 6, 8),
            ("Caution Fish", "SEMI_AGGRESSIVE", 3, 22, 26, 6, 8),
            ("Predator Fish", "AGGRESSIVE", 5, 22, 26, 6, 8),
            ("Cold Fish", "PEACEFUL", 3, 10, 15, 6, 8),
        ]

        for data in fish_cases:
            fish_logic.add_fish(*data)

        fish = fish_logic.add_fish(
            "Existing Fish", "PEACEFUL", 3, 22, 26, 6, 8
        )

        aquarium.add_fish_to_aquarium(
            aquarium_id, fish["id"]
        )

        page = aquarium_management_page.AquariumManagementPage()
        self.addCleanup(page.close)

        page.show()
        self.qt_app.processEvents()

        return page

    def _select_indicator_fish(self, page, name):
        page.search_input.clear()

        items = page.search_results.findItems(
            name + " |",
            Qt.MatchFlag.MatchStartsWith
        )

        self.assertEqual(len(items), 1)
        page.search_results.setCurrentItem(items[0])

        self.qt_app.processEvents()

    def test_KAN_12_AC1_indicator_colors(self):
        """Indikatorius rodo tinkama spalva."""

        page = self._prepare_indicator_page()

        cases = [
            ("Compatible Fish", "GREEN", "#2F855A"),
            ("Caution Fish", "YELLOW", "#B7791F"),
            ("Predator Fish", "RED", "#C53030"),
            ("Cold Fish", "RED", "#C53030"),
        ]

        for name, status, color in cases:
            with self.subTest(fish=name):
                self._select_indicator_fish(page, name)

                self.assertEqual(
                    page.candidate_indicator_button.text(),
                    f"Status: {status}"
                )

                self.assertIn(
                    color.lower(),
                    page.candidate_indicator_button.styleSheet().lower()
                )

    def test_KAN_12_AC2_indicator_details(self):
        """Paspaudus indikatoriu rodomi klaidu kodai."""

        page = self._prepare_indicator_page()

        cases = [
            ("Predator Fish", "PREDATOR_ALERT"),
            ("Cold Fish", "TEMP_MISMATCH_CRITICAL"),
        ]

        for name, code in cases:
            with self.subTest(fish=name):
                self._select_indicator_fish(page, name)

                page.candidate_details_label.hide()

                page.candidate_indicator_button.click()

                self.assertTrue(
                    page.candidate_details_label.isVisible()
                )

                self.assertIn(
                    code,
                    page.candidate_details_label.text()
                )

    def test_KAN_12_AC3_indicator_time(self):
        """Indikatorius pateikiamas greiciau nei per 500 ms."""

        page = self._prepare_indicator_page()

        for name in ("Compatible Fish", "Predator Fish"):
            with self.subTest(fish=name):
                times = []

                self._select_indicator_fish(page, name)

                target = page.search_results.currentItem()

                for _ in range(30):
                    page.search_results.setCurrentRow(-1)

                    start = perf_counter()

                    page.search_results.setCurrentItem(target)
                    self.qt_app.processEvents()

                    elapsed = (perf_counter() - start) * 1000
                    times.append(elapsed)

                print(
                    f"\nKAN-12: {name}, "
                    f"MAX = {max(times):.3f} ms"
                )

                self.assertLess(max(times), 500)

    def test_KAN_12_AC4_indicator_persistence(self):
        """Indikatorius neisnyksta nepasirinkus kitos zuvies."""

        from PySide6.QtTest import QTest

        page = self._prepare_indicator_page()

        for name in ("Compatible Fish", "Predator Fish"):
            with self.subTest(fish=name):
                self._select_indicator_fish(page, name)

                initial_status = (
                    page.candidate_indicator_button.text()
                )

                self.assertNotEqual(initial_status, "Status: -")

                QTest.qWait(2000)

                self.assertTrue(
                    page.candidate_indicator_button.isVisible()
                )

                self.assertEqual(
                    page.candidate_indicator_button.text(),
                    initial_status
                )

    def _prepare_fish_selection(self):
        self.qt_app = QApplication.instance() or QApplication([])

        fish_logic.add_fish(
            "Neon", "PEACEFUL", 3, 22, 26, 6, 8
        )

        fish_logic.add_fish(
            "Oscar", "AGGRESSIVE", 30, 24, 28, 6, 7
        )

        window = fish_select_window.FishSelectWindow()
        self.addCleanup(window.close)

        window.show()
        self.qt_app.processEvents()

        return window

    def test_KAN_14_AC1_modal_information_window(self):
        """Pasirinkus zuvi atidaromas modalinis langas."""

        window = self._prepare_fish_selection()

        for row in (0, 1):
            with self.subTest(row=row):
                window._table.clearSelection()
                window._table.selectRow(row)
                self.qt_app.processEvents()

                modal = self.qt_app.activeModalWidget()

                self.assertIsNotNone(
                    modal,
                    "Fish information modal window is missing"
                )

    def test_KAN_14_AC2_detailed_fish_information(self):
        """Rodomi visi reikalaujami zuvies parametrai."""

        window = self._prepare_fish_selection()

        cases = [
            (0, "Neon", [
                "Temperature: 22.0-26.0",
                "pH: 6.0-8.0",
                "Size: 3.0 cm",
                "Behavior: PEACEFUL",
            ]),
            (1, "Oscar", [
                "Temperature: 24.0-28.0",
                "pH: 6.0-7.0",
                "Size: 30.0 cm",
                "Behavior: AGGRESSIVE",
            ]),
        ]

        for row, name, parameters in cases:
            window._table.selectRow(row)
            self.qt_app.processEvents()

            details = window._details.text()

            for parameter in parameters:
                with self.subTest(fish=name, parameter=parameter):
                    self.assertIn(parameter, details)

            with self.subTest(fish=name, parameter="description"):
                description = next(
                    (
                        line.split(":", 1)[1].strip()
                        for line in details.splitlines()
                        if line.lower().startswith("description:")
                    ),
                    ""
                )

                self.assertTrue(
                    description,
                    "Fish description is missing"
                )



    def _prepare_load_page(self, volume=10):
        self.qt_app = QApplication.instance() or QApplication([])

        result = aquarium.create_aquarium(
            "Load Test Aquarium", volume
        )
        aquarium_id = result["aquarium"]["id"]

        fish_logic.add_fish(
            "Test Fish", "PEACEFUL", 5, 22, 26, 6, 8
        )

        page = aquarium_management_page.AquariumManagementPage()
        self.addCleanup(page.close)

        page.search_input.setText("Test Fish")
        page.search_results.setCurrentRow(0)

        return page, aquarium_id

    def test_KAN_15_AC1_automatic_recalculation(self):
        """Apkrova perskaiciuojama pridejus ar pasalinus zuvi."""

        page, aquarium_id = self._prepare_load_page()

        for quantity in (1, 2):
            with self.subTest(quantity=quantity):
                page.quantity_input.setValue(1)
                page.add_button.click()

                self.assertIn(
                    f"Load: {quantity * 5:.2f}/10.00 L",
                    page.load_label.text()
                )

        page.aquarium_fish_list.setCurrentRow(0)
        page._handle_remove_fish()

        self.assertIn(
            "Load: 5.00/10.00 L",
            page.load_label.text()
        )

    def test_KAN_15_AC2_overload_warning(self):
        """Virsyjus akvariumo talpa rodomas ispejimas."""

        page, aquarium_id = self._prepare_load_page()

        page.quantity_input.setValue(1)
        page.add_button.click()

        self.assertEqual(
            page.compatibility_badge.text(),
            "Status: GREEN"
        )

        page.quantity_input.setValue(2)
        page.add_button.click()

        self.assertEqual(
            page.compatibility_badge.text(),
            "Status: RED"
        )

        load = aquarium_load.calculate_tank_load(
            aquarium_id
        )

        self.assertEqual(load["status"], "warning")

    def test_KAN_15_AC3_litres_per_fish_ratio(self):
        """Apkrova skaiciuojama pagal zuvu dydi ir turi."""

        cases = [
            (20, 3, 2, 6),
            (50, 8, 4, 32),
        ]

        for volume, size, quantity, expected in cases:
            with self.subTest(
                volume=volume, size=size, quantity=quantity
            ):
                result = aquarium.create_aquarium(
                    "Ratio Test", volume
                )

                aquarium_id = result["aquarium"]["id"]

                fish = fish_logic.add_fish(
                    "Ratio Fish", "PEACEFUL",
                    size, 22, 26, 6, 8
                )

                for _ in range(quantity):
                    aquarium.add_fish_to_aquarium(
                        aquarium_id, fish["id"]
                    )

                load = aquarium_load.calculate_tank_load(
                    aquarium_id
                )

                self.assertEqual(
                    load["needed_litres"], expected
                )

                self.assertEqual(
                    load["tank_volume"], volume
                )

    def test_KAN_15_AC4_update_without_reload(self):
        """Apkrova atnaujinama be puslapio perkrovimo."""

        page, aquarium_id = self._prepare_load_page()

        original_label = page.load_label

        for quantity in (1, 2):
            with self.subTest(quantity=quantity):
                page.quantity_input.setValue(1)
                page.add_button.click()

                self.assertIs(
                    page.load_label, original_label
                )

                self.assertIn(
                    f"Load: {quantity * 5:.2f}/10.00 L",
                    page.load_label.text()
                )

        page.aquarium_fish_list.setCurrentRow(0)
        page._handle_remove_fish()

        self.assertIs(page.load_label, original_label)

        self.assertIn(
            "Load: 5.00/10.00 L",
            page.load_label.text()
        )





    def _prepare_comparison_page(self):
        self.qt_app = QApplication.instance() or QApplication([])

        aquarium.create_aquarium("Comparison Tank", 200)

        cases = [
            ("Fish A", "PEACEFUL", 3, 22, 26, 6, 8),
            ("Fish B", "PEACEFUL", 4, 22, 26, 6, 8),
            ("Fish C", "AGGRESSIVE", 30, 28, 32, 7, 9),
            ("Fish D", "PEACEFUL", 5, 23, 27, 6, 8),
            ("Fish E", "PEACEFUL", 6, 22, 26, 6, 8),
            ("Fish F", "PEACEFUL", 7, 22, 26, 6, 8),
        ]

        for data in cases:
            fish_logic.add_fish(*data)

        page = fish_comparison_page.FishComparisonPage()
        self.addCleanup(page.close)

        return page

    def _select_comparison_fish(self, page, rows):
        page.clear_selection_button.click()

        for row in rows:
            page.catalog_list.setCurrentRow(row)
            page.add_candidate_button.click()

    def test_KAN_16_AC1_selection_limits(self):
        """Palyginimui galima pasirinkti nuo 2 iki 5 zuvu."""

        page = self._prepare_comparison_page()

        for count in (1, 2, 5, 6):
            with self.subTest(count=count):
                self._select_comparison_fish(
                    page, range(count)
                )

                self.assertEqual(
                    len(page.selected_fish_ids),
                    min(count, 5)
                )

                if count < 2:
                    self.assertEqual(
                        page.comparison_table.rowCount(), 0
                    )
                else:
                    self.assertGreater(
                        page.comparison_table.rowCount(), 0
                    )

    def test_KAN_16_AC2_required_parameters(self):
        """Rodomi visi reikalaujami palyginimo parametrai."""

        page = self._prepare_comparison_page()

        expected = [
            "temperature",
            "ph",
            "hardness",
            "size",
            "aggression",
            "volume",
        ]

        for selection in ([0, 1], [0, 2, 3]):
            self._select_comparison_fish(page, selection)

            labels = [
                page.comparison_table.item(i, 0).text().lower()
                for i in range(
                    page.comparison_table.rowCount()
                )
            ]

            for parameter in expected:
                with self.subTest(
                    selection=selection,
                    parameter=parameter
                ):
                    self.assertTrue(
                        any(parameter in label for label in labels),
                        f"Missing parameter: {parameter}"
                    )

    def test_KAN_16_AC3_significant_differences(self):
        """Reiksmingi skirtumai aiskiai pazymimi."""

        page = self._prepare_comparison_page()

        self._select_comparison_fish(page, [0, 1])

        self.assertIn(
            "No significant differences",
            page.highlights_label.text()
        )

        self._select_comparison_fish(page, [0, 2])

        for parameter in (
            "Temperature Range",
            "Maximum Size",
            "Aggression Level"
        ):
            with self.subTest(parameter=parameter):
                self.assertIn(
                    parameter,
                    page.highlights_label.text()
                )

    def test_KAN_16_AC4_single_comparison_window(self):
        """Palyginimas pateikiamas be lango perkrovimo."""

        page = self._prepare_comparison_page()

        original_table = page.comparison_table

        for count in (2, 5):
            with self.subTest(count=count):
                self._select_comparison_fish(
                    page, range(count)
                )

                self.assertIs(
                    page.comparison_table,
                    original_table
                )

                self.assertEqual(
                    page.comparison_table.columnCount(),
                    count + 2
                )

                self.assertGreater(
                    page.comparison_table.rowCount(), 0
                )

    def test_KAN_16_AC5_add_compared_fish(self):
        """Zuvis pridedama tiesiogiai is palyginimo lango."""

        page = self._prepare_comparison_page()

        self._select_comparison_fish(page, [0, 1])

        expected_ids = []

        for index in (0, 1):
            with self.subTest(index=index):
                page.add_fish_selector.setCurrentIndex(index)

                fish_id = page.add_fish_selector.currentData()

                expected_ids.append(fish_id)

                page.quantity_input.setValue(1)

                self.assertTrue(
                    page.add_to_aquarium_button.isEnabled()
                )

                page.add_to_aquarium_button.click()

                saved = aquarium.get_all_aquariums()[0]

                actual_ids = [
                    fish["id"] for fish in saved["fish"]
                ]

                self.assertCountEqual(
                    actual_ids,
                    expected_ids
                )





    def _find_parameter_field(self, dialog, parameter):
        for form in dialog.findChildren(QFormLayout):
            for row in range(form.rowCount()):
                label = form.itemAt(
                    row, QFormLayout.ItemRole.LabelRole
                )
                field = form.itemAt(
                    row, QFormLayout.ItemRole.FieldRole
                )

                if label and field:
                    if parameter in label.widget().text().lower():
                        return field.widget()

        return None

    def test_KAN_17_AC1_invalid_numeric_input(self):
        """Skaitiniai laukai nepriima neigiamu reiksmiu ir teksto."""

        dialog = self._create_edit_dialog()

        for value in ("-10", "-50", "abc", "test"):
            with self.subTest(value=value):
                state, _, _ = dialog.volume_input.validate(
                    value, len(value)
                )

                self.assertNotEqual(
                    state, QValidator.State.Acceptable
                )

    def test_KAN_17_AC2_temperature_limits(self):
        """Temperatura ribojama leistiname intervale."""

        dialog = self._create_edit_dialog()

        for value in (-1, 41):
            with self.subTest(value=value):
                field = self._find_parameter_field(
                    dialog, "temperature"
                )

                self.assertIsNotNone(
                    field, "Temperature field is missing"
                )

                field.setValue(value)

                self.assertGreaterEqual(field.value(), 0)
                self.assertLessEqual(field.value(), 40)

    def test_KAN_17_AC3_ph_limits(self):
        """pH reiksme ribojama intervale nuo 0 iki 14."""

        dialog = self._create_edit_dialog()

        for value in (-1, 15):
            with self.subTest(value=value):
                field = self._find_parameter_field(
                    dialog, "ph"
                )

                self.assertIsNotNone(
                    field, "pH field is missing"
                )

                field.setValue(value)

                self.assertGreaterEqual(field.value(), 0)
                self.assertLessEqual(field.value(), 14)

    def test_KAN_17_AC4_positive_volume(self):
        """Akvariumo turis turi buti didesnis uz nuli."""

        dialog = self._create_edit_dialog()

        for value in (0, -10):
            with self.subTest(value=value):
                dialog.volume_input.setValue(value)

                self.assertGreater(
                    dialog.volume_input.value(), 0
                )

                with self.assertRaises(
                    aquarium_editing_save_logic.AquariumUpdateError
                ):
                    aquarium_editing_save_logic.validate_aquarium_data(
                        "Test Aquarium", value
                    )

    def test_KAN_17_AC5_visual_error_highlight(self):
        """Netinkamas laukas pazymimas vizualiai."""

        for name in ("", "   "):
            with self.subTest(name=name):
                dialog = self._create_edit_dialog()

                initial_style = dialog.name_input.styleSheet()

                dialog.name_input.setText(name)

                with patch.object(QMessageBox, "warning"):
                    dialog.accept()

                self.assertNotEqual(
                    dialog.name_input.styleSheet(),
                    initial_style,
                    "Invalid field is not visually highlighted"
                )

    def test_KAN_17_AC6_specific_error_message(self):
        """Klaidos atveju pateikiamas konkretus paaiskinimas."""

        for name in ("", "   "):
            with self.subTest(name=name):
                dialog = self._create_edit_dialog()
                dialog.name_input.setText(name)

                with patch.object(
                    QMessageBox, "warning"
                ) as warning:

                    dialog.accept()

                    warning.assert_called_once()

                    message = warning.call_args.args[2]

                    self.assertIn(
                        "name is required",
                        message.lower()
                    )

        for volume in (0, -10):
            with self.subTest(volume=volume):
                with self.assertRaisesRegex(
                    aquarium_editing_save_logic.AquariumUpdateError,
                    "greater than 0"
                ):
                    aquarium_editing_save_logic.validate_aquarium_data(
                        "Test Aquarium", volume
                    )

    def test_KAN_17_AC7_prevent_invalid_save(self):
        """Netinkami duomenys negali buti issaugoti."""

        result = aquarium.create_aquarium(
            "Original Aquarium", 100
        )

        aquarium_id = result["aquarium"]["id"]

        cases = [
            ("", 100),
            ("   ", 100),
            ("Test Aquarium", 0),
            ("Test Aquarium", -10),
        ]

        for name, volume in cases:
            with self.subTest(name=name, volume=volume):
                with self.assertRaises(
                    aquarium_editing_save_logic.AquariumUpdateError
                ):
                    aquarium_editing_save_logic.update_aquarium(
                        aquarium_id, name, volume
                    )

                saved = aquarium_editing_save_logic.get_aquarium_by_id(
                    aquarium_id
                )

                self.assertEqual(
                    saved["name"], "Original Aquarium"
                )

                self.assertEqual(saved["volume"], 100)



    def test_KAN_76_AC1_temperature_mismatch(self):
        """Nesuderinamos zuvys nustatomos pagal temperatura."""

        fish_logic.add_fish(
            "Warm Fish", "PEACEFUL", 3, 30, 34, 6, 8
        )

        page = self._prepare_indicator_page()

        for name in ("Cold Fish", "Warm Fish"):
            with self.subTest(fish=name):
                self._select_indicator_fish(page, name)

                self.assertEqual(
                    page.candidate_indicator_button.text(),
                    "Status: RED"
                )

                self.assertIn(
                    "TEMP_MISMATCH_CRITICAL",
                    page.candidate_details_label.text()
                )

    def test_KAN_76_AC2_predator_warning(self):
        """Rodomas ispejimas derinant plesrias ir taikias zuvis."""

        page = self._prepare_indicator_page()

        self._select_indicator_fish(page, "Predator Fish")

        self.assertIn(
            "PREDATOR_ALERT",
            page.candidate_details_label.text()
        )

        page.candidate_details_label.hide()
        page.candidate_indicator_button.click()

        self.assertTrue(
            page.candidate_details_label.isVisible()
        )

        predator = next(
            fish for fish in fish_logic.get_all_fish()
            if fish["fish_name"] == "Predator Fish"
        )

        aquarium.add_fish_to_aquarium(
            page._current_aquarium_id(),
            predator["id"]
        )

        page._refresh_current_aquarium_view()

        self._select_indicator_fish(page, "Compatible Fish")

        self.assertEqual(
            page.candidate_indicator_button.text(),
            "Status: RED"
        )

        self.assertIn(
            "PREDATOR_ALERT",
            page.candidate_details_label.text()
        )

    def test_KAN_76_AC3_overstock_warning(self):
        """Virsyjus akvariumo turi rodomas ispejimas."""

        page = self._prepare_indicator_page()

        self._select_indicator_fish(page, "Compatible Fish")

        page.quantity_input.setValue(32)

        self.assertEqual(
            page.candidate_indicator_button.text(),
            "Status: GREEN"
        )

        for quantity in (33, 40):
            with self.subTest(quantity=quantity):
                page.quantity_input.setValue(quantity)

                self.assertEqual(
                    page.candidate_indicator_button.text(),
                    "Status: RED"
                )

                self.assertIn(
                    "VOLUME_LIMIT_EXCEEDED",
                    page.candidate_details_label.text()
                )




    def test_KAN_77_AC1_search_and_add_fish(self):
        """Zuvis randama paieskoje ir pridedama i akvariuma."""

        page = self._prepare_indicator_page()

        for name in ("Compatible Fish", "Cold Fish"):
            with self.subTest(fish=name):
                page.search_input.setText(name)

                self.assertEqual(
                    page.search_results.count(), 1
                )

                page.search_results.setCurrentRow(0)

                fish_id = page.search_results.currentItem().data(
                    Qt.UserRole
                )

                page.quantity_input.setValue(1)
                page.add_button.click()

                saved = aquarium.get_all_aquariums()[0]

                self.assertIn(
                    fish_id,
                    [fish["id"] for fish in saved["fish"]]
                )

    def test_KAN_77_AC2_fish_quantity(self):
        """Galima nurodyti kiekvienos zuvu rusies kieki."""

        page = self._prepare_indicator_page()

        cases = [
            ("Compatible Fish", 10),
            ("Caution Fish", 2),
        ]

        for name, quantity in cases:
            with self.subTest(fish=name, quantity=quantity):
                self._select_indicator_fish(page, name)

                page.quantity_input.setValue(quantity)
                page.add_button.click()

                saved = aquarium.get_all_aquariums()[0]

                count = sum(
                    fish["name"] == name
                    for fish in saved["fish"]
                )

                self.assertEqual(count, quantity)

                items = page.aquarium_fish_list.findItems(
                    name + " |",
                    Qt.MatchFlag.MatchStartsWith
                )

                self.assertEqual(len(items), 1)

                self.assertIn(
                    f"qty: {quantity}",
                    items[0].text()
                )

    def test_KAN_77_AC3_remove_and_recalculate(self):
        """Pasalinus zuvi iskart perskaiciuojamas balansas."""

        fish_logic.add_fish(
            "Warm Fish", "PEACEFUL", 3, 30, 34, 6, 8
        )

        page = self._prepare_indicator_page()

        for name in ("Cold Fish", "Warm Fish"):
            with self.subTest(fish=name):
                self._select_indicator_fish(page, name)

                page.quantity_input.setValue(1)
                page.add_button.click()

                self.assertEqual(
                    page.compatibility_badge.text(),
                    "Status: RED"
                )

                items = page.aquarium_fish_list.findItems(
                    name + " |",
                    Qt.MatchFlag.MatchStartsWith
                )

                self.assertEqual(len(items), 1)

                page.aquarium_fish_list.setCurrentItem(items[0])
                page.remove_button.click()

                saved = aquarium.get_all_aquariums()[0]

                self.assertNotIn(
                    name,
                    [fish["name"] for fish in saved["fish"]]
                )

                self.assertEqual(
                    page.compatibility_badge.text(),
                    "Status: GREEN"
                )







    def test_KAN_78_AC1_realtime_indicator(self):
        """Suderinamumo rezultatas pateikiamas per 1500 ms."""

        page = self._prepare_indicator_page()

        cases = [
            ("Compatible Fish", "GREEN"),
            ("Predator Fish", "RED"),
        ]

        for name, status in cases:
            with self.subTest(fish=name):
                self._select_indicator_fish(page, name)

                target = page.search_results.currentItem()
                times = []

                for _ in range(30):
                    page.search_results.setCurrentRow(-1)

                    start = perf_counter()

                    page.search_results.setCurrentItem(target)
                    self.qt_app.processEvents()

                    elapsed = (perf_counter() - start) * 1000
                    times.append(elapsed)

                    self.assertEqual(
                        page.candidate_indicator_button.text(),
                        f"Status: {status}"
                    )

                print(
                    f"\nKAN-78: {name}, "
                    f"MAX = {max(times):.3f} ms"
                )

                self.assertLessEqual(max(times), 1500)

    def test_KAN_78_AC3_loading_indicator(self):
        """Vykstant patikrai rodomas uzkrovimo indikatorius."""

        from PySide6.QtWidgets import QLabel, QProgressBar

        page = self._prepare_indicator_page()

        checker = aquarium_indicator_logic.CompatibilityChecker
        original = checker.evaluate_candidate_for_aquarium

        def loading_visible():
            texts = [
                label.text().lower()
                for label in page.findChildren(QLabel)
                if label.isVisible()
            ]

            texts.append(
                page.candidate_indicator_button.text().lower()
            )

            return (
                any(
                    word in text
                    for text in texts
                    for word in (
                        "loading",
                        "checking",
                        "tikrinama"
                    )
                )
                or any(
                    bar.isVisible()
                    for bar in page.findChildren(QProgressBar)
                )
            )

        cases = [
            ("Compatible Fish", "GREEN"),
            ("Predator Fish", "RED"),
        ]

        for name, status in cases:
            with self.subTest(fish=name):
                observed = []

                def inspect_loading(*args, **kwargs):
                    observed.append(loading_visible())
                    return original(*args, **kwargs)

                page.search_results.setCurrentRow(-1)

                with patch.object(
                    checker,
                    "evaluate_candidate_for_aquarium",
                    side_effect=inspect_loading
                ):
                    self._select_indicator_fish(page, name)

                self.assertEqual(
                    page.candidate_indicator_button.text(),
                    f"Status: {status}"
                )

                self.assertTrue(
                    observed,
                    "Compatibility check was not called"
                )

                self.assertTrue(
                    any(observed),
                    "Loading indicator is missing"
                )

                self.assertFalse(loading_visible())


if __name__ == "__main__":
    unittest.main(verbosity=2)
