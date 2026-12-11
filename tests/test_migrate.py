"""tools/migrate.py on a folder of its own migrations, against Postgres: needs BI_TEST_DSN (see
test_db in tests/conftest.py). Every applied file is kept with a checksum, and a run stops before
applying anything when an applied file was edited or deleted."""
from __future__ import annotations

from pathlib import Path

import pytest

from tools.migrate import MigrationError, checksum, migrate

FILES = {"001_first.sql": "create table meta.mig_first (id int);\n",
         "002_second.sql": "-- the second\ncreate table meta.mig_second (id int);\n"}


@pytest.fixture
def sql_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "sql"
    folder.mkdir()
    for name, text in FILES.items():
        (folder / name).write_text(text, encoding="utf-8", newline="\n")
    return folder


def recorded(conn) -> dict[str, str | None]:
    return dict(conn.execute("select filename, checksum from meta.schema_migration").fetchall())


def test_each_file_runs_once_with_its_checksum(test_db, sql_dir):
    assert migrate(test_db, sql_dir, echo=False) == list(FILES)
    assert migrate(test_db, sql_dir, echo=False) == []
    assert recorded(test_db) == {name: checksum(sql_dir / name) for name in FILES}


def test_an_edited_migration_stops_the_run(test_db, sql_dir):
    migrate(test_db, sql_dir, echo=False)
    (sql_dir / "001_first.sql").write_text("create table meta.mig_first (id int, extra int);\n", encoding="utf-8")
    (sql_dir / "003_third.sql").write_text("create table meta.mig_third (id int);\n", encoding="utf-8")
    with pytest.raises(MigrationError, match="001_first.sql changed after being applied"):
        migrate(test_db, sql_dir, echo=False)
    assert "003_third.sql" not in recorded(test_db)                     # nothing applied
    # a harmless edit, accepted: its new checksum is kept and the run goes on
    assert migrate(test_db, sql_dir, echo=False, accept_changed=("001_first.sql",)) == ["003_third.sql"]
    assert recorded(test_db)["001_first.sql"] == checksum(sql_dir / "001_first.sql")
    assert migrate(test_db, sql_dir, echo=False) == []


def test_line_endings_and_byte_order_mark_are_no_edit(test_db, sql_dir):
    migrate(test_db, sql_dir, echo=False)
    path = sql_dir / "002_second.sql"
    path.write_bytes(b"\xef\xbb\xbf" + FILES["002_second.sql"].replace("\n", "\r\n").encode("utf-8"))
    assert migrate(test_db, sql_dir, echo=False) == []


def test_a_deleted_migration_stops_the_run(test_db, sql_dir):
    migrate(test_db, sql_dir, echo=False)
    (sql_dir / "002_second.sql").unlink()
    with pytest.raises(MigrationError, match="002_second.sql applied to the database but missing"):
        migrate(test_db, sql_dir, echo=False)


def test_migrations_applied_before_checksums_get_theirs(test_db, sql_dir, capsys):
    """A database migrated before checksums were kept: the column is added and every applied file's
    current checksum recorded, once."""
    migrate(test_db, sql_dir, echo=False)
    test_db.execute("alter table meta.schema_migration drop column checksum")
    assert migrate(test_db, sql_dir) == []
    assert "recorded the checksums of 2 migration(s)" in capsys.readouterr().out
    assert recorded(test_db) == {name: checksum(sql_dir / name) for name in FILES}


def test_only_an_applied_file_can_be_accepted(test_db, sql_dir):
    migrate(test_db, sql_dir, echo=False)
    with pytest.raises(MigrationError, match="no applied migration has this name"):
        migrate(test_db, sql_dir, echo=False, accept_changed=("001_frist.sql",))
