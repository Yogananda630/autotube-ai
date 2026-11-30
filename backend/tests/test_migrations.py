from sqlalchemy import create_engine, inspect, text
from app.migrations import run_migrations


def test_additive_migration_preserves_legacy_projects(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'legacy.db'}")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE projects (id VARCHAR(36) PRIMARY KEY, title VARCHAR(160) NOT NULL)")
        connection.exec_driver_sql("INSERT INTO projects(id, title) VALUES ('legacy-id', 'Legacy project')")
    run_migrations(engine)
    run_migrations(engine)
    with engine.connect() as connection:
        row = connection.execute(text("SELECT id, title, owner_id FROM projects WHERE id='legacy-id'")).one()
    assert row == ("legacy-id", "Legacy project", None)
    assert "owner_id" in {column["name"] for column in inspect(engine).get_columns("projects")}
    assert "assets" in inspect(engine).get_table_names()
    assert {column["name"] for column in inspect(engine).get_columns("assets")} >= {
        "id", "project_id", "scene_id", "original_filename", "storage_ref",
        "mime_type", "file_size", "created_at", "updated_at", "cleanup_pending",
    }
    with engine.connect() as connection:
        assert connection.execute(text("SELECT COUNT(*) FROM projects")).scalar_one() == 1
        versions = connection.execute(text("SELECT version FROM schema_migrations ORDER BY version")).scalars().all()
    assert versions.count("2026_11_30_project_assets") == 1
    engine.dispose()
