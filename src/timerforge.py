'''Render systemd service and timer units from a small INI spec.'''

from __future__ import annotations

import argparse
import configparser
import hashlib
import re
import sqlite3
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional, Tuple

NAME_PATTERN = re.compile(r'[a-z][a-z0-9_-]{0,62}')
REQUIRED_FIELDS = ('name', 'command', 'schedule')


class SpecError(ValueError):
    '''Raised when a job spec is missing data or contains unsafe values.'''


@dataclass(frozen=True)
class JobSpec:
    name: str
    command: str
    schedule: str
    description: str
    working_directory: Optional[str]
    user: Optional[str]

    @property
    def digest(self) -> str:
        payload = '\n'.join(
            [
                self.name,
                self.command,
                self.schedule,
                self.description,
                self.working_directory or '',
                self.user or '',
            ]
        )
        return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def _clean(value: str) -> str:
    return ' '.join(value.split())


def _single_line(value: str, field: str) -> str:
    if '\n' in value or '\r' in value:
        raise SpecError(f'{field} must be a single line')
    return value


def load_spec(path: Path) -> JobSpec:
    parser = configparser.RawConfigParser()
    try:
        with path.open('r', encoding='utf-8') as handle:
            parser.read_file(handle)
    except OSError as exc:
        raise SpecError(f'cannot read spec: {path}') from exc
    except configparser.Error as exc:
        raise SpecError(f'invalid ini file: {exc}') from exc

    if not parser.has_section('job'):
        raise SpecError('spec must contain a [job] section')

    values = {}
    for field in REQUIRED_FIELDS:
        if not parser.has_option('job', field):
            raise SpecError(f'missing required field: {field}')
        value = _clean(parser.get('job', field))
        if not value:
            raise SpecError(f'empty required field: {field}')
        values[field] = _single_line(value, field)

    name = values['name']
    if not NAME_PATTERN.fullmatch(name):
        raise SpecError('name must match [a-z][a-z0-9_-]{0,62}')

    description = _clean(
        parser.get('job', 'description', fallback=f'timerforge job {name}')
    )
    working_directory = parser.get('job', 'working_directory', fallback='').strip()
    user = parser.get('job', 'user', fallback='').strip()

    return JobSpec(
        name=name,
        command=values['command'],
        schedule=values['schedule'],
        description=_single_line(description, 'description'),
        working_directory=_single_line(working_directory, 'working_directory') or None,
        user=_single_line(user, 'user') or None,
    )


def render_service(spec: JobSpec) -> str:
    lines = [
        '[Unit]',
        f'Description={spec.description}',
        '',
        '[Service]',
        'Type=oneshot',
        f'ExecStart={spec.command}',
    ]
    if spec.working_directory:
        lines.append(f'WorkingDirectory={spec.working_directory}')
    if spec.user:
        lines.append(f'User={spec.user}')
    lines.append('')
    return '\n'.join(lines)


def render_timer(spec: JobSpec) -> str:
    return '\n'.join(
        [
            '[Unit]',
            f'Description=Schedule for {spec.name}',
            '',
            '[Timer]',
            f'OnCalendar={spec.schedule}',
            'Persistent=true',
            f'Unit={spec.name}.service',
            '',
            '[Install]',
            'WantedBy=timers.target',
            '',
        ]
    )


def record_render(
    db_path: Path, spec: JobSpec, service_path: Path, timer_path: Path
) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    created_at = datetime.now(timezone.utc).isoformat(timespec='seconds')
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            '''
            CREATE TABLE IF NOT EXISTS renders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_name TEXT NOT NULL,
                schedule TEXT NOT NULL,
                service_path TEXT NOT NULL,
                timer_path TEXT NOT NULL,
                spec_digest TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            '''
        )
        connection.execute(
            '''
            INSERT INTO renders
                (job_name, schedule, service_path, timer_path, spec_digest, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ''',
            (
                spec.name,
                spec.schedule,
                str(service_path),
                str(timer_path),
                spec.digest,
                created_at,
            ),
        )
        connection.commit()


def render_spec(
    spec_path: Path, out_dir: Path, db_path: Optional[Path] = None
) -> Tuple[Path, Path]:
    spec = load_spec(Path(spec_path))
    output = Path(out_dir).expanduser()
    if output.exists() and not output.is_dir():
        raise SpecError(f'output path is not a directory: {output}')
    output.mkdir(parents=True, exist_ok=True)

    service_path = output / f'{spec.name}.service'
    timer_path = output / f'{spec.name}.timer'
    service_path.write_text(render_service(spec), encoding='utf-8')
    timer_path.write_text(render_timer(spec), encoding='utf-8')

    if db_path is not None:
        record_render(Path(db_path), spec, service_path, timer_path)
    return service_path, timer_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='timerforge',
        description='Render systemd service and timer units from an INI job spec.',
    )
    parser.add_argument('spec', type=Path, help='path to the job ini file')
    parser.add_argument('--out', type=Path, required=True, help='unit output directory')
    parser.add_argument(
        '--db',
        type=Path,
        default=None,
        help='sqlite render log (defaults to <out>/timerforge.sqlite3)',
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    db_path = args.db if args.db is not None else args.out / 'timerforge.sqlite3'
    try:
        service_path, timer_path = render_spec(args.spec, args.out, db_path)
    except (SpecError, OSError, sqlite3.Error) as exc:
        print(f'timerforge: {exc}', file=sys.stderr)
        return 2
    print(f'wrote {service_path}')
    print(f'wrote {timer_path}')
    print(f'recorded {db_path}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
