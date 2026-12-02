import sqlite3
import tempfile
import unittest
from contextlib import closing, ExitStack
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtWidgets import QApplication, QDialog
from app.database import db_setup
from app.services import multiple_aquarium_logic as aquariums
from app.services import aquarium_editing_save_logic as editing
from app.services import aquarium_load
from app.services import remove_fish_from_aquarium as removals
from app.ui import aquarium_page as ui


class TestFaultTolerance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = str(Path(temp.name) / 'kd2_faults.db')
        stack = ExitStack()
        self.addCleanup(stack.close)
        for module in (db_setup, aquariums, editing, aquarium_load, removals, ui):
            stack.enter_context(patch.object(module, 'APP_DB', self.db))
        db_setup.create_tables()
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("INSERT INTO aquarium (id, aquarium_name, volume) VALUES (1, 'Existing', 60)")
            conn.execute("INSERT INTO fish_list VALUES (1, 'Neon', 'PEACEFUL', 3, 22, 26, 6, 8)")
            conn.execute('INSERT INTO fish_in_aquarium (aquarium_id, fish_id) VALUES (1, 1)')
            conn.execute("INSERT INTO compatibility_history (timestamp, aquarium_id, aquarium_name, fish_names, result) VALUES ('2026-01-01', 1, 'Existing', 'Neon', 'GREEN')")
            conn.commit()
        self.page = ui.AquariumPage()
        self.addCleanup(self.close_page)
        self.page.show()
        self.app.processEvents()
        self.assertTrue(self.page.isVisible())
        self.assertEqual(self.page._selected_aquarium_id(), 1)

    def close_page(self):
        self.page.close()
        self.page.deleteLater()
        self.app.processEvents()

    def snapshot(self):
        with closing(sqlite3.connect(self.db)) as conn:
            return tuple(conn.iterdump())

    def measure(self, scenario, action, injection, values=None):
        before = self.snapshot()
        self.page.feedback_label.clear()
        escaped = None
        with ExitStack() as stack:
            warning = stack.enter_context(patch.object(ui.QMessageBox, 'warning'))
            fault = stack.enter_context(injection)
            if values is not None:
                dialog = stack.enter_context(patch.object(ui, 'AquariumDetailsDialog'))
                dialog.return_value.exec.return_value = QDialog.DialogCode.Accepted
                dialog.return_value.get_values.return_value = values
            try:
                action()
            except Exception as exc:
                escaped = exc
            self.app.processEvents()
            self.assertTrue(fault.called, 'Fault injection was not reached')
            message = self.page.feedback_label.text().strip()
            informed = warning.called and bool(message)
            if warning.called:
                informed = informed and warning.call_args.args[2] == message
        alive = escaped is None and self.page.isVisible()
        intact = self.snapshot() == before
        checks = {'No unhandled exception and window visible': alive,
                  'User error message requested': informed,
                  'Stored data unchanged': intact}
        print(f'\n{scenario}', flush=True)
        for criterion, passed in checks.items():
            print(f'  {criterion}: {"PASS" if passed else "FAIL"}', flush=True)
        if escaped is not None:
            print(f'  Unhandled exception: {escaped!r}', flush=True)
        print(f'  UI feedback: {message!r}', flush=True)
        self.assertTrue(all(checks.values()), str(checks))

    def test_01_read_error(self):
        self.measure('FTOL-01: DB read error', self.page._load_aquariums,
                     patch.object(aquariums, 'get_db_connection',
                                  side_effect=sqlite3.OperationalError('simulated read error')))

    def test_02_write_error(self):
        # Execute a real INSERT, then fail before the transaction can commit.
        real = aquariums.get_db_connection()
        self.addCleanup(real.close)
        connection = Mock(wraps=real)
        connection.commit.side_effect = sqlite3.OperationalError('simulated write error')
        self.measure('FTOL-02: DB write error', self.page._open_create_dialog,
                     patch.object(aquariums, 'get_db_connection', return_value=connection),
                     ('New aquarium', 120))
        connection.commit.assert_called_once()

    def test_03_locked_database(self):
        self.measure('FTOL-03: DB locked', self.page._open_edit_dialog,
                     patch.object(editing, 'get_db_connection',
                                  side_effect=sqlite3.OperationalError('database is locked')),
                     ('Changed', 120))


if __name__ == '__main__':
    unittest.main(verbosity=2)
