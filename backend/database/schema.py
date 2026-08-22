"""
Database schema definition and creation for SQLite.

Defines every table, index, and trigger in the application database via
the `SchemaManager` class. All DDL uses `CREATE ... IF NOT EXISTS`, so
`init_db()` is safe to call on every startup.

Called automatically by `connection.init_app()` when `create_tables=True`.

Table dependency order (foreign keys flow downward):

    receipts
    categories
      └─ subcategories
           └─ types
                └─ parties
    uploads
      └─ upload_data
    accounts
    transactions  ← references accounts, uploads, parties, receipts
"""

from backend.utils.logging import ContextLogger
from .connection import ConnectionManager

logger = ContextLogger(__name__)


class SchemaManager:
    """Creates and manages the application's database schema.

    Encapsulates all table definitions in one place so the full schema
    is visible at a glance. Each private `_create_*` method is
    responsible for one table and its associated indexes / triggers.

    Attributes:
        TABLES: Ordered list of table names. Creation order respects
            foreign key constraints — referenced tables come first.
        db: The `ConnectionManager` used to obtain connections.
    """

    # Table creation order matters due to foreign key constraints
    TABLES = [
        'users',
        'conversations',
        'messages',
    ]

    def __init__(self, connection_manager: ConnectionManager):
        """Initialize with a connection manager.

        Args:
            connection_manager: The `ConnectionManager` instance to use
                for obtaining database connections.
        """
        self.db = connection_manager

    def init_db(self):
        """Create all application tables, indexes, and triggers.

        Calls each `_create_*` method in foreign-key-safe order. Every
        statement uses `IF NOT EXISTS`, so this is idempotent and safe to
        run against an already-initialized database.

        Raises:
            Exception: Propagates any database error after logging it.
        """
        logger.info(f"Initializing database schema ({len(self.TABLES)} tables)")

        try:
            self._create_users_table()
            self._create_conversations_table()
            self._create_messages_table() 

            logger.info("Database schema initialized successfully")
        except Exception as e:
            logger.error(f"Schema initialization failed: {e}")
            raise
    
    def _create_users_table(self):
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
              CREATE TABLE IF NOT EXISTS users (
                  id          INTEGER PRIMARY KEY,
                  username    TEXT UNIQUE,
                  pin_hash    TEXT,
                  display_name TEXT,
                  created_at  TEXT DEFAULT CURRENT_TIMESTAMP
              );
            ''')
            cursor.execute('''
              CREATE INDEX IF NOT EXISTS idx_users_username ON users(username);
            ''')
            conn.commit()
            logger.debug("Table ready: users")

    def _create_conversations_table(self):
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS conversations (
                    id          INTEGER PRIMARY KEY,
                    user_id     INTEGER NOT NULL REFERENCES users(id),
                    title       TEXT,
                    created_at  TEXT DEFAULT CURRENT_TIMESTAMP
                );
            ''')
            cursor.execute('''
              CREATE INDEX IF NOT EXISTS idx_conversations_user_id ON conversations(user_id);
            ''')
            conn.commit()
            logger.debug("Table ready: conversations")

    def _create_messages_table(self):
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
              CREATE TABLE IF NOT EXISTS messages (
                  id              INTEGER PRIMARY KEY,
                  conversation_id INTEGER NOT NULL REFERENCES conversations(id),
                  role            TEXT NOT NULL,     -- 'user' | 'assistant'
                  content         TEXT NOT NULL,
                  created_at      TEXT DEFAULT CURRENT_TIMESTAMP
              );
            ''')
            cursor.execute('''
              CREATE INDEX IF NOT EXISTS idx_messages_conversation_id ON messages(conversation_id);
            ''')
            conn.commit()
            logger.debug("Table ready: messages")


def initialize_schema(connection_manager: ConnectionManager):
    """Create all tables using the provided connection manager.

    Convenience wrapper around `SchemaManager` for callers that don't
    need to hold onto the manager instance.

    Args:
        connection_manager: The `ConnectionManager` to use for database
            access.
    """
    schema_manager = SchemaManager(connection_manager)
    schema_manager.init_db()
