# 0002 SQLite is the runtime state
**Status:** accepted
**Context:** work must survive interruption and agent changes.
**Decision:** stdlib `sqlite3`, WAL, numbered SQL migrations, no ORM. Folders are views of the DB.
**Consequences:** transactions are explicit SQL. Keep the database on a local disk, not a network
share or a live-synced folder.
