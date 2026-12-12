import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

import timerforge


class TimerForgeTest(unittest.TestCase):
    def write_spec(self, directory, name='webhook-drain', schedule='*-*-* 03:30:00'):
        spec = directory / 'job.ini'
        spec.write_text(
            '[job]\n'
            f'name = {name}\n'
            'command = /usr/bin/env python -m webhook_worker --drain\n'
            f'schedule = {schedule}\n'
            'description = Drain queued webhook payloads\n'
            'working_directory = /srv/webhook\n'
            'user = webhook\n',
            encoding='utf-8',
        )
        return spec

    def test_render_writes_units_and_database(self):
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            spec_path = self.write_spec(base)
            out = base / 'units'
            db = base / 'state.sqlite3'
            service, timer = timerforge.render_spec(spec_path, out, db)
            self.assertTrue(service.exists())
            self.assertTrue(timer.exists())
            service_text = service.read_text(encoding='utf-8')
            self.assertIn('ExecStart=/usr/bin/env python -m webhook_worker --drain', service_text)
            self.assertIn('WorkingDirectory=/srv/webhook', service_text)
            timer_text = timer.read_text(encoding='utf-8')
            self.assertIn('OnCalendar=*-*-* 03:30:00', timer_text)
            self.assertIn('Unit=webhook-drain.service', timer_text)
            with sqlite3.connect(db) as connection:
                row = connection.execute(
                    'SELECT job_name, schedule FROM renders'
                ).fetchone()
            self.assertEqual(row, ('webhook-drain', '*-*-* 03:30:00'))

    def test_missing_required_field_is_reported(self):
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            spec_path = base / 'bad.ini'
            spec_path.write_text(
                '[job]\nname = webhook-drain\ncommand = /bin/true\n',
                encoding='utf-8',
            )
            with self.assertRaises(timerforge.SpecError) as caught:
                timerforge.load_spec(spec_path)
            self.assertIn('schedule', str(caught.exception))

    def test_unsafe_name_is_rejected(self):
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            spec_path = self.write_spec(base, name='../escape')
            with self.assertRaises(timerforge.SpecError):
                timerforge.load_spec(spec_path)

    def test_cli_reports_paths(self):
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            spec_path = self.write_spec(base)
            out = base / 'units'
            db = base / 'state.sqlite3'
            code = timerforge.main(
                [str(spec_path), '--out', str(out), '--db', str(db)]
            )
            self.assertEqual(code, 0)


if __name__ == '__main__':
    unittest.main()
