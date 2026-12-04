# SQLite runs in WAL mode and an Assistant turn commits before every model call

Status: accepted (#480, audit `PLAT-01`).

## Context

Production (Azure VM) and staging (GCP VM) run one SQLite file from the same
image. The engine set no pragmas, so connections used the rollback journal and
Python's default 5 s busy timeout. A streamed Assistant turn ran on one request
session and committed only at the end, while its first flush (the user's
message) took SQLite's RESERVED lock and kept it across every LLM round trip of
the turn. The per-minute notification dispatch, the finance jobs, device syncs
and a second tab then waited 5 s and failed with `database is locked`. The
scheduler logs and swallows that error, so background work was skipped. On
staging this showed up as 500s on ordinary routes while e2e journeys ran four
workers (for example `POST /api/planner/slots`, 2026-12-04).

## Decision

- **Pragmas on every connection.** `core/db.py::make_engine` registers a
  `connect` listener on SQLite engines that sets `journal_mode=WAL`,
  `busy_timeout=10000` and `synchronous=NORMAL`. WAL lets readers run beside the
  single writer and stops a reader from blocking a commit. The busy timeout
  makes a second writer wait for the lock instead of failing. NORMAL is safe in
  WAL mode: an app crash loses nothing that was committed, and a power loss can
  lose the last commits but cannot corrupt the file. `foreign_keys` stays off:
  orphan rows exist (#485), and turning it on could start failing writes.
- **A turn never holds a write transaction across a model call.** `run_loop`
  takes `commit_steps`; `stream_turn` turns it on, so the session commits
  before every `llm.stream_chat` call. The first commit saves the user's message
  and the conversation row. Each later commit saves the previous step's tool
  writes (with their AssistantAction and audit rows), limitation captures and
  that step's telemetry row. Final persistence is unchanged: the route's last
  commit saves the reply and links the turn's applied actions to it.
- **The journal read is unchanged.** `journal.service` runs `read_entry` inside
  a savepoint so that a read that fails part-way is rolled back whole, and the
  retry does not apply a write twice. A commit inside that loop would break the
  savepoint, so the journal reader leaves `commit_steps` off. It still holds the
  write lock across its model calls. WAL and the longer busy timeout shorten
  the damage, but they do not remove it. Fixing that needs its own idempotency
  decision and is not part of this ADR.

## What a failure mid-turn leaves behind

A turn that raises or is abandoned part-way (a model error, a client disconnect)
now keeps whatever it committed: the user's message and every write already
applied in earlier steps. Only the step in flight rolls back. We accept this:

- Every applied write already has its AssistantAction, with an Undo capability,
  and an audit row. `/actions/{id}/undo` reverses it by id. The action has no
  `message_id` because no reply message was saved, so the transcript shows no
  receipt chip for it. The change shows in its own domain screen, and the
  user's message stays in the transcript.
- Before this change, an exception was already caught in `stream_turn` and the
  route then committed, so a failed turn already kept its writes. The only new
  case is a client disconnect, which used to roll the whole turn back.
- The user's message surviving a disconnect is better than losing what they
  typed.

Post-commit hooks (for example the Money-value extractor) now run at the first
commit after the write that marked them, so mid-turn, not at the end. Each hook
commits its own writes and swallows its own failures, so moving it earlier does
not change what ends up saved. It can add the hook's latency before the next
model step.

## Backups under WAL

Committed data can sit in `jarvis.db-wal` until a checkpoint, so a raw file
copy of `jarvis.db` alone would be stale. Neither backup path copies the raw
file:

- `deploy/vm/backup.sh` runs `sqlite3 "$DB" ".backup $TMP"` as root. The online
  backup API reads through a normal connection, so it sees the WAL. It copies a
  consistent snapshot under one read transaction, and in WAL mode that does
  not block the app's writer. The snapshot's header records WAL mode, so a
  restored file opens in WAL as the app expects. **Correct as is.**
- `deploy/scripts/db-pull.sh` opens `file:/mnt/data/jarvis.db?mode=ro` with
  Python's `sqlite3` under `sudo` and calls `backup()`. A read-only WAL
  connection needs the `-shm` file. While the app runs, `-wal` and `-shm`
  exist, and root can open both, so the reader sees committed WAL frames.
  When the app is stopped and neither file exists, SQLite 3.22+ opens a
  read-only WAL database without them. **Correct as is.**

Neither deploy file changes.

## Consequences

- `jarvis.db-wal` and `jarvis.db-shm` live next to the database on the data
  disk. They belong to the database and must stay on the same host and
  filesystem (WAL needs shared memory, so not a network share). Copy the
  database only through the backup API, never by `cp` of the main file alone.
- `tests/test_sqlite_concurrency.py` holds a turn in a slow model step after a
  tool write and requires a second session to commit within a second on a
  file-backed database. The test fails with `database is locked` on the old loop.
- The test suite's in-memory database ignores WAL. The pragmas are covered by
  the file-backed test.
