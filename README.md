# timerforge-cli

Timerforge turns a small INI job spec into a matching systemd service and timer pair. It was built for webhook maintenance jobs that need a predictable unit layout without hand-editing two files for every deployment.

## What it does

- reads a `[job]` section with `name`, `command`, and `schedule`
- writes `<name>.service` and `<name>.timer` into the output directory
- records each render in a local SQLite table for later inspection
- defaults the database to `<out>/timerforge.sqlite3`
- keeps output paths tied to the validated job name

## Usage

```sh
python -m src.timerforge examples/webhook-job.ini --out units/
```

```ini
[job]
name = webhook-drain
command = /usr/local/bin/python -m webhook_worker --drain
schedule = *-*-* 03:30:00
description = Drain queued webhook payloads
working_directory = /srv/webhook
user = webhook
```

The command prints the service, timer, and database paths it wrote. Pass `--db state.sqlite3` when the render log should live outside the unit directory.

## Edges and limits

- `name` must match `[a-z][a-z0-9_-]*` so it cannot escape the output directory
- required fields are rejected when missing or empty
- command and schedule values must stay on one line
- no unit files are installed or enabled; copy them into `/etc/systemd/system/` yourself
- the SQLite table stores render metadata only, not the full unit text
- timer schedules use systemd `OnCalendar` syntax rather than cron expressions

## Tests

```sh
python -m unittest discover -s tests -v
```
