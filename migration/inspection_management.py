"""Apply the inspection management schema to the explicitly selected MariaDB database."""
from ..iris_v2_models import InspectionManagementEvent


def apply_migration(engine):
    with engine.begin() as connection:
        connection.exec_driver_sql("ALTER TABLE iris_inspection ADD COLUMN IF NOT EXISTS excluded_at DATETIME NULL")
        InspectionManagementEvent.__table__.create(connection, checkfirst=True)
        connection.exec_driver_sql(
            "CREATE OR REPLACE SQL SECURITY INVOKER VIEW active_iris_inspection AS "
            "SELECT * FROM iris_inspection WHERE excluded_at IS NULL"
        )


if __name__ == "__main__":
    import argparse

    from ..db_config import load_database_config
    from .migrate_all import engine_for

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schema", required=True)
    args = parser.parse_args()
    if not args.schema.startswith("iris2") or not args.schema.replace("_", "").isalnum():
        parser.error("Use an approved application schema")
    engine = engine_for(load_database_config(admin=True), args.schema)
    try:
        apply_migration(engine)
    finally:
        engine.dispose()
