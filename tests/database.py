import os
from contextlib import contextmanager
from unittest.mock import patch
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo


@contextmanager
def temporary_database():
    # Use a separate maintenance connection, never the application DATABASE_URL.
    admin_url = os.getenv("TEST_POSTGRES_ADMIN_URL") or "dbname=postgres"
    name = "parisi_test_" + uuid4().hex
    with psycopg.connect(admin_url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            with patch.dict(os.environ, DATABASE_URL=make_conninfo(admin_url, dbname=name)):
                yield
        finally:
            admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
