"""
Custom Django database engine for SQLCipher.
"""

from django.db.backends.sqlite3.base import DatabaseWrapper as SQLiteDatabaseWrapper
from django.db.backends.sqlite3.features import DatabaseFeatures as SQLiteDatabaseFeatures
from django.db.backends.sqlite3.operations import DatabaseOperations as SQLiteDatabaseOperations
from django.db.backends.sqlite3.client import DatabaseClient as SQLiteDatabaseClient
from django.db.backends.sqlite3.creation import DatabaseCreation as SQLiteDatabaseCreation
from django.db.backends.sqlite3.introspection import DatabaseIntrospection as SQLiteDatabaseIntrospection
from django.db.backends.sqlite3.schema import DatabaseSchemaEditor as SQLiteDatabaseSchemaEditor

try:
    from pysqlcipher3 import dbapi2 as sqlcipher
except ImportError:
    raise ImportError("pysqlcipher3 is required for using SQLCipher engine")

class DatabaseWrapper(SQLiteDatabaseWrapper):
    """SQLCipher database wrapper."""

    def get_new_connection(self, conn_params):
        """Get a new connection to the database."""
        conn_params = conn_params.copy()
        password = conn_params.pop('password', '')
        database = conn_params.pop('database', ':memory:')
        
        # Create a connection with SQLCipher
        conn = sqlcipher.connect(database, **conn_params)
        
        # Set the encryption key
        conn.execute(f"PRAGMA key = '{password}'")
        
        # Important SQLite pragmas for Django
        conn.execute('PRAGMA foreign_keys = ON')
        
        return conn
