from sqlalchemy import Engine, inspect, text


def run_migrations(engine: Engine) -> None:
    """Apply additive SQLite compatibility migrations after metadata.create_all()."""
    if engine.dialect.name != "sqlite":
        return
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE IF NOT EXISTS schema_migrations (version VARCHAR(80) PRIMARY KEY, applied_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
        applied = connection.execute(
            text("SELECT 1 FROM schema_migrations WHERE version = :version"),
            {"version": "2026_11_30_project_owner_nullable"},
        ).first()
        tables = inspect(connection).get_table_names()
        if not applied and "projects" in tables:
            columns = {column["name"] for column in inspect(connection).get_columns("projects")}
            if "owner_id" not in columns:
                # Existing projects remain readable in local development as unowned rows.
                connection.exec_driver_sql("ALTER TABLE projects ADD COLUMN owner_id VARCHAR(36) NULL")
            connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_projects_owner_id ON projects (owner_id)")
        if not applied:
            connection.execute(
                text("INSERT INTO schema_migrations(version) VALUES (:version)"),
                {"version": "2026_11_30_project_owner_nullable"},
            )
        asset_version = "2026_11_30_project_assets"
        asset_applied = connection.execute(
            text("SELECT 1 FROM schema_migrations WHERE version = :version"),
            {"version": asset_version},
        ).first()
        if not asset_applied:
            # Additive only: legacy files remain untouched and continue to be listed
            # from their existing project reference directories.
            connection.exec_driver_sql(
                "CREATE TABLE IF NOT EXISTS assets ("
                "id VARCHAR(36) PRIMARY KEY NOT NULL, "
                "project_id VARCHAR(36) NULL REFERENCES projects(id) ON DELETE SET NULL, "
                "scene_id VARCHAR(36) NULL REFERENCES scenes(id) ON DELETE SET NULL, "
                "original_filename VARCHAR(255) NOT NULL, "
                "storage_ref VARCHAR(1000) NOT NULL UNIQUE, "
                "mime_type VARCHAR(32) NOT NULL, file_size INTEGER NOT NULL, "
                "created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL, "
                "cleanup_pending BOOLEAN NOT NULL DEFAULT 0)"
            )
            connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_assets_project_id ON assets (project_id)")
            connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_assets_scene_id ON assets (scene_id)")
            connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_assets_cleanup_pending ON assets (cleanup_pending)")
            connection.execute(text("INSERT INTO schema_migrations(version) VALUES (:version)"), {"version": asset_version})
