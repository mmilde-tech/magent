---
name: sql-database
description: Design tables, write SQL queries and migrations (SQLite, PostgreSQL, MySQL) safely, and check them against a real database.
triggers: sql, sqlite, postgres, mysql, database, schema, migration, query the
version: 1.0.0
---

# sql-database

## Schema
- Every table: integer or UUID primary key, `NOT NULL` where a value is required, `UNIQUE` for natural keys
  (email), foreign keys with `ON DELETE` chosen on purpose, `created_at` timestamp. Index the columns used
  in `WHERE`/`JOIN`.
- Money as integer cents or `NUMERIC(12,2)`, never float. Times in UTC.
- SQLite: run `PRAGMA foreign_keys = ON;` per connection (off by default).

## Queries
- **Always parameterised** (`?` / `%s` / `$1` / named) — never build SQL with string formatting from input.
- Select the columns you need. Check `JOIN` conditions so rows do not multiply; `LEFT JOIN` when the right
  side may be missing.
- Aggregates: every non-aggregated selected column is in `GROUP BY`.

## Changing data
- Migrations are files that run in order (`migrations/001_create_users.sql` or the project's tool:
  Alembic, Prisma, Knex, Django). Never edit a migration that already ran elsewhere — add a new one.
- `UPDATE`/`DELETE` always with a `WHERE`; run the same `WHERE` as a `SELECT COUNT(*)` first and report the
  count. Use a transaction for multi-step changes.
- Never run destructive SQL on a database the user did not point you to; work on a copy or a dev database.

## Check
Run the schema and queries against a real database (SQLite file or the dev DB): `sqlite3 dev.db ".read
schema.sql"` or a short Python script with `sqlite3`. Quote row counts / results. `EXPLAIN QUERY PLAN`
(SQLite) or `EXPLAIN` (Postgres) when speed matters.
