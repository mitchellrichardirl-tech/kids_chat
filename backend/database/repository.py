"""
Repository layer for the Kids Chat database.
Provides CRUD operations for the three tables — users, conversations,
and messages — wrapping the raw SQL behind small, testable classes.
Each repository takes a `ConnectionManager` (the same one created in the
app lifespan) and uses:
    - `transaction()` for writes (auto commit / rollback)
    - `get_connection()` for reads
Rows are returned as `sqlite3.Row` objects (dict-like: row["username"]).
Lookups that expect a record to exist raise `RecordNotFound` when it's
missing, so callers can map that to HTTP 404.
Note on security: these repositories store whatever `pin_hash` they are
given. Hashing/verifying PINs is the auth layer's responsibility, NOT the
repository's — never pass a raw PIN to `UserRepository.create`.
"""

import sqlite3
from typing import Optional

from backend.utils.logging import ContextLogger
from .connection import ConnectionManager, RecordNotFound, DatabaseError

logger = ContextLogger(__name__)


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------
class UserRepository:
    """CRUD operations for the `users` table."""
    def __init__(self, connection_manager: ConnectionManager):
        self.db = connection_manager

    def create(
        self,
        username: str,
        pin_hash: str,
        display_name: Optional[str] = None,
    ) -> sqlite3.Row:
        """Insert a new user and return the created row.
        Raises:
            DatabaseError: If the username already exists.
        """
        try:
            with self.db.transaction() as conn:
                cursor = conn.execute(
                    "INSERT INTO users (username, pin_hash, display_name) "
                    "VALUES (?, ?, ?)",
                    (username, pin_hash, display_name),
                )
                user_id = cursor.lastrowid
            logger.info(f"Created user id={user_id} username={username!r}")
            return self.get_by_id(user_id)
        except sqlite3.IntegrityError as e:
            logger.warning(f"User creation failed for {username!r}: {e}")
            raise DatabaseError(f"User '{username}' already exists") from e

    def get_by_id(self, user_id: int) -> sqlite3.Row:
        """Return the user with the given id.
        Raises:
            RecordNotFound: If no such user exists.
        """
        with self.db.get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE id = ?", (user_id,)
            ).fetchone()
        if row is None:
            raise RecordNotFound("User", id=user_id)
        return row

    def get_by_username(self, username: str) -> Optional[sqlite3.Row]:
        """Return the user with the given username, or None if not found.
        Returns None (rather than raising) because the auth/login flow
        needs to distinguish "no such user" from an error without a
        try/except.
        """
        with self.db.get_connection() as conn:
            return conn.execute(
                "SELECT * FROM users WHERE username = ?", (username,)
            ).fetchone()

    def list_all(self) -> list[sqlite3.Row]:
        """Return all users, ordered by display name / username.
        Handy for a 'pick your profile' screen.
        """
        with self.db.get_connection() as conn:
            return conn.execute(
                "SELECT * FROM users ORDER BY COALESCE(display_name, username)"
            ).fetchall()

    def update_pin(self, user_id: int, pin_hash: str) -> sqlite3.Row:
        """Update a user's PIN hash. Raises RecordNotFound if absent."""
        with self.db.transaction() as conn:
            cursor = conn.execute(
                "UPDATE users SET pin_hash = ? WHERE id = ?",
                (pin_hash, user_id),
            )
            if cursor.rowcount == 0:
                raise RecordNotFound("User", id=user_id)
        logger.info(f"Updated PIN for user id={user_id}")
        return self.get_by_id(user_id)

    def update_display_name(
        self, user_id: int, display_name: str
    ) -> sqlite3.Row:
        """Update a user's display name. Raises RecordNotFound if absent."""
        with self.db.transaction() as conn:
            cursor = conn.execute(
                "UPDATE users SET display_name = ? WHERE id = ?",
                (display_name, user_id),
            )
            if cursor.rowcount == 0:
                raise RecordNotFound("User", id=user_id)
        return self.get_by_id(user_id)

    def delete(self, user_id: int) -> None:
        """Delete a user and all their conversations and messages.
        Because the schema has no ON DELETE CASCADE, we delete children
        explicitly within a single transaction to respect foreign keys.
        """
        with self.db.transaction() as conn:
            conn.execute(
                "DELETE FROM messages WHERE conversation_id IN "
                "(SELECT id FROM conversations WHERE user_id = ?)",
                (user_id,),
            )
            conn.execute(
                "DELETE FROM conversations WHERE user_id = ?", (user_id,)
            )
            cursor = conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
            if cursor.rowcount == 0:
                raise RecordNotFound("User", id=user_id)
        logger.info(f"Deleted user id={user_id} and all their data")


# ---------------------------------------------------------------------------
# Conversations
# ---------------------------------------------------------------------------
class ConversationRepository:
    """CRUD operations for the `conversations` table."""
    def __init__(self, connection_manager: ConnectionManager):
        self.db = connection_manager

    def create(
        self, user_id: int, title: Optional[str] = None
    ) -> sqlite3.Row:
        """Create a new conversation for a user and return the row."""
        with self.db.transaction() as conn:
            cursor = conn.execute(
                "INSERT INTO conversations (user_id, title) VALUES (?, ?)",
                (user_id, title),
            )
            conversation_id = cursor.lastrowid
        logger.info(
            f"Created conversation id={conversation_id} for user id={user_id}"
        )
        return self.get_by_id(conversation_id)

    def get_by_id(self, conversation_id: int) -> sqlite3.Row:
        """Return a conversation by id. Raises RecordNotFound if absent."""
        with self.db.get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM conversations WHERE id = ?", (conversation_id,)
            ).fetchone()
        if row is None:
            raise RecordNotFound("Conversation", id=conversation_id)
        return row

    def list_for_user(self, user_id: int) -> list[sqlite3.Row]:
        """Return all conversations for a user, newest first."""
        with self.db.get_connection() as conn:
            return conn.execute(
                "SELECT * FROM conversations WHERE user_id = ? "
                "ORDER BY created_at DESC",
                (user_id,),
            ).fetchall()

    def update_title(self, conversation_id: int, title: str) -> sqlite3.Row:
        """Rename a conversation. Raises RecordNotFound if absent."""
        with self.db.transaction() as conn:
            cursor = conn.execute(
                "UPDATE conversations SET title = ? WHERE id = ?",
                (title, conversation_id),
            )
            if cursor.rowcount == 0:
                raise RecordNotFound("Conversation", id=conversation_id)
        return self.get_by_id(conversation_id)

    def delete(self, conversation_id: int) -> None:
        """Delete a conversation and its messages in one transaction."""
        with self.db.transaction() as conn:
            conn.execute(
                "DELETE FROM messages WHERE conversation_id = ?",
                (conversation_id,),
            )
            cursor = conn.execute(
                "DELETE FROM conversations WHERE id = ?", (conversation_id,)
            )
            if cursor.rowcount == 0:
                raise RecordNotFound("Conversation", id=conversation_id)
        logger.info(f"Deleted conversation id={conversation_id}")


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------
class MessageRepository:
    """CRUD operations for the `messages` table."""
    VALID_ROLES = {"user", "assistant"}

    def __init__(self, connection_manager: ConnectionManager):
        self.db = connection_manager

    def add(
        self, conversation_id: int, role: str, content: str
    ) -> sqlite3.Row:
        """Append a message to a conversation and return the row.
        Raises:
            ValueError: If `role` is not 'user' or 'assistant'.
        """
        if role not in self.VALID_ROLES:
            raise ValueError(
                f"Invalid role {role!r}; expected one of {self.VALID_ROLES}"
            )
        with self.db.transaction() as conn:
            cursor = conn.execute(
                "INSERT INTO messages (conversation_id, role, content) "
                "VALUES (?, ?, ?)",
                (conversation_id, role, content),
            )
            message_id = cursor.lastrowid
        return self.get_by_id(message_id)

    def get_by_id(self, message_id: int) -> sqlite3.Row:
        """Return a message by id. Raises RecordNotFound if absent."""
        with self.db.get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM messages WHERE id = ?", (message_id,)
            ).fetchone()
        if row is None:
            raise RecordNotFound("Message", id=message_id)
        return row

    def list_for_conversation(
        self, conversation_id: int, limit: Optional[int] = None
    ) -> list[sqlite3.Row]:
        """Return messages for a conversation in chronological order.
        If `limit` is given, returns only the most recent `limit`
        messages (still in chronological order) — useful for feeding a
        bounded history window into the prompt.
        """
        with self.db.get_connection() as conn:
            if limit is None:
                return conn.execute(
                    "SELECT * FROM messages WHERE conversation_id = ? "
                    "ORDER BY id ASC",
                    (conversation_id,),
                ).fetchall()
            # Grab the newest `limit`, then re-sort ascending for display.
            rows = conn.execute(
                "SELECT * FROM messages WHERE conversation_id = ? "
                "ORDER BY id DESC LIMIT ?",
                (conversation_id, limit),
            ).fetchall()
            return list(reversed(rows))

    def count_for_conversation(self, conversation_id: int) -> int:
        """Return the number of messages in a conversation."""
        with self.db.get_connection() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM messages WHERE conversation_id = ?",
                (conversation_id,),
            ).fetchone()
        return row["n"]

    def delete_for_conversation(self, conversation_id: int) -> int:
        """Delete all messages in a conversation. Returns rows deleted.
        Useful for a 'clear this chat but keep it' / reset action.
        """
        with self.db.transaction() as conn:
            cursor = conn.execute(
                "DELETE FROM messages WHERE conversation_id = ?",
                (conversation_id,),
            )
        logger.info(
            f"Deleted {cursor.rowcount} messages from "
            f"conversation id={conversation_id}"
        )
        return cursor.rowcount
