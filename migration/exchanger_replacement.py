"""Install the exchanger replacement ledger before deploying the new application."""
from sqlalchemy import inspect

from ..iris_v2_models import ExchangerReplacementRevision


def apply_migration(engine):
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "ALTER TABLE heat_exchanger "
            "ADD COLUMN IF NOT EXISTS latest_replacement_date DATE NULL, "
            "ADD COLUMN IF NOT EXISTS replacement_count INT NOT NULL DEFAULT 0"
        )
        ExchangerReplacementRevision.__table__.create(connection, checkfirst=True)
        columns = {column["name"] for column in inspect(connection).get_columns("exchanger_replacement_revision")}
        if columns != set(ExchangerReplacementRevision.__table__.columns.keys()):
            raise RuntimeError("Unexpected exchanger replacement revision schema")


if __name__ == "__main__":
    import argparse

    from ..db_config import load_database_config
    from .migrate_all import engine_for

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schema", required=True, help="Exact MariaDB schema to migrate")
    args = parser.parse_args()
    config = load_database_config(admin=True)
    if not args.schema.startswith("iris2") or not args.schema.replace("_", "").isalnum():
        parser.error("Use an approved i-HMS schema")
    engine = engine_for(config, args.schema)
    try:
        apply_migration(engine)
    finally:
        engine.dispose()
