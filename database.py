"""SQLite persistence layer for the Library Management System."""

from contextlib import contextmanager
import logging
import os
from pathlib import Path
import sqlite3
from typing import Any, Dict, Iterator, List, Optional, Tuple

from exceptions import (
    ActiveLoanError,
    BookNotAvailableError,
    DatabaseError,
    DuplicateRecordError,
    RecordNotFoundError,
)
from models import (
    DEFAULT_STUDENT_PIN,
    Book,
    Member,
    Transaction,
    hash_secret,
)

DATABASE_NAME = str(Path(__file__).resolve().parent / "library.db")
logger = logging.getLogger(__name__)


class LibraryRepository:
    """Manages SQLite persistence with safe connections and foreign-key enforcement."""

    backend_name = "SQLite"

    def __init__(self, db_path: str = DATABASE_NAME) -> None:
        self.db_path = db_path
        self.init_db()

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """Yield a SQLite connection with commit/rollback and guaranteed close."""
        conn: Optional[sqlite3.Connection] = None
        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            yield conn
            conn.commit()
        except sqlite3.Error as exc:
            if conn is not None:
                conn.rollback()
            logger.exception("SQLite error during database operation")
            raise DatabaseError(f"Database operation failed: {exc}") from exc
        finally:
            if conn is not None:
                conn.close()

    def init_db(self) -> None:
        """Initialize tables, migrate older schemas, and ensure default admin exists."""
        with self.connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS books (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    author TEXT NOT NULL,
                    isbn TEXT UNIQUE NOT NULL,
                    category TEXT NOT NULL DEFAULT 'General',
                    total_copies INTEGER NOT NULL DEFAULT 1 CHECK (total_copies >= 1),
                    available_copies INTEGER NOT NULL DEFAULT 1 CHECK (available_copies >= 0)
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS members (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    email TEXT UNIQUE NOT NULL,
                    phone TEXT NOT NULL,
                    pin_hash TEXT NOT NULL DEFAULT '',
                    joined_date TEXT NOT NULL DEFAULT (date('now'))
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS librarians (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    display_name TEXT NOT NULL,
                    password_hash TEXT NOT NULL
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS transactions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    book_id INTEGER NOT NULL,
                    member_id INTEGER NOT NULL,
                    issue_date TEXT NOT NULL DEFAULT (date('now')),
                    due_date TEXT NOT NULL DEFAULT (date('now', '+14 days')),
                    return_date TEXT,
                    status TEXT NOT NULL DEFAULT 'Issued',
                    fine_amount REAL NOT NULL DEFAULT 0.0,
                    FOREIGN KEY (book_id) REFERENCES books(id),
                    FOREIGN KEY (member_id) REFERENCES members(id)
                )
                """
            )
            self._migrate_schema(cursor)
            self._ensure_default_librarian(cursor)

    def _migrate_schema(self, cursor: sqlite3.Cursor) -> None:
        """Add columns if opening an older database file."""
        default_pin_hash = hash_secret(DEFAULT_STUDENT_PIN)
        book_cols = {r["name"] for r in cursor.execute("PRAGMA table_info(books)").fetchall()}
        if "category" not in book_cols:
            cursor.execute("ALTER TABLE books ADD COLUMN category TEXT NOT NULL DEFAULT 'General'")

        member_cols = {r["name"] for r in cursor.execute("PRAGMA table_info(members)").fetchall()}
        if "pin_hash" not in member_cols:
            cursor.execute("ALTER TABLE members ADD COLUMN pin_hash TEXT NOT NULL DEFAULT ''")
        cursor.execute(
            "UPDATE members SET pin_hash = ? WHERE pin_hash = '' OR pin_hash IS NULL",
            (default_pin_hash,),
        )
        if "joined_date" not in member_cols:
            cursor.execute("ALTER TABLE members ADD COLUMN joined_date TEXT NOT NULL DEFAULT ''")
            cursor.execute("UPDATE members SET joined_date = date('now') WHERE joined_date = ''")

        txn_cols = {r["name"] for r in cursor.execute("PRAGMA table_info(transactions)").fetchall()}
        if "due_date" not in txn_cols:
            cursor.execute("ALTER TABLE transactions ADD COLUMN due_date TEXT NOT NULL DEFAULT ''")
            cursor.execute("UPDATE transactions SET due_date = date(issue_date, '+14 days') WHERE due_date = ''")
        if "fine_amount" not in txn_cols:
            cursor.execute("ALTER TABLE transactions ADD COLUMN fine_amount REAL NOT NULL DEFAULT 0.0")

    def _ensure_default_librarian(self, cursor: sqlite3.Cursor) -> None:
        if cursor.execute("SELECT COUNT(*) FROM librarians").fetchone()[0] == 0:
            admin_user = os.getenv("LMS_ADMIN_USER", "admin")
            admin_pass = os.getenv("LMS_ADMIN_PASS", "admin123")
            cursor.execute(
                "INSERT INTO librarians (username, display_name, password_hash) VALUES (?, ?, ?)",
                (admin_user, "Head Librarian", hash_secret(admin_pass)),
            )

    @staticmethod
    def _to_book(row: sqlite3.Row) -> Book:
        return Book(
            id=row["id"],
            title=row["title"],
            author=row["author"],
            isbn=row["isbn"],
            category=row["category"],
            total_copies=row["total_copies"],
            available_copies=row["available_copies"],
        )

    @staticmethod
    def _to_member(row: sqlite3.Row) -> Member:
        return Member(
            id=row["id"],
            name=row["name"],
            email=row["email"],
            phone=row["phone"],
            joined_date=row["joined_date"],
        )

    @staticmethod
    def _to_transaction(row: sqlite3.Row) -> Transaction:
        return Transaction(
            id=row["id"],
            book_id=row["book_id"],
            member_id=row["member_id"],
            book_title=row["book_title"],
            member_name=row["member_name"],
            issue_date=row["issue_date"],
            due_date=row["due_date"],
            return_date=row["return_date"],
            status=row["status"],
            fine_amount=float(row["fine_amount"] or 0.0),
        )

    # ---- Authentication ----

    def find_librarian(self, username: str, password_hash: str) -> Optional[Tuple[str, str]]:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT username, display_name FROM librarians WHERE username = ? AND password_hash = ?",
                (username, password_hash),
            ).fetchone()
        return (str(row["username"]), str(row["display_name"])) if row else None

    def find_member_for_login(self, identifier: str, pin_hash: str) -> Optional[Member]:
        with self.connection() as conn:
            if identifier.isdigit():
                row = conn.execute(
                    "SELECT * FROM members WHERE id = ? AND pin_hash = ?",
                    (int(identifier), pin_hash),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM members WHERE LOWER(email) = LOWER(?) AND pin_hash = ?",
                    (identifier, pin_hash),
                ).fetchone()
        return self._to_member(row) if row else None

    # ---- Books ----

    def insert_book(self, title: str, author: str, isbn: str, total_copies: int, category: str) -> Book:
        try:
            with self.connection() as conn:
                cursor = conn.execute(
                    """
                    INSERT INTO books (title, author, isbn, category, total_copies, available_copies)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (title, author, isbn, category, total_copies, total_copies),
                )
                book_id = cursor.lastrowid
        except DatabaseError as exc:
            if "UNIQUE constraint failed" in str(exc):
                raise DuplicateRecordError(f"ISBN '{isbn}' already exists.") from exc
            raise
        return self.get_book_by_id(book_id)

    def get_book_by_id(self, book_id: int) -> Book:
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
        if row is None:
            raise RecordNotFoundError(f"Book ID {book_id} not found.")
        return self._to_book(row)

    def get_all_books(self) -> List[Book]:
        with self.connection() as conn:
            rows = conn.execute("SELECT * FROM books ORDER BY id ASC").fetchall()
        return [self._to_book(r) for r in rows]

    def search_books(self, term: str) -> List[Book]:
        like = f"%{term}%"
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM books
                WHERE title LIKE ? OR author LIKE ? OR isbn LIKE ? OR category LIKE ?
                ORDER BY title ASC
                """,
                (like, like, like, like),
            ).fetchall()
        return [self._to_book(r) for r in rows]

    def update_book_copies(self, book_id: int, new_total: int, new_available: int) -> Book:
        with self.connection() as conn:
            cursor = conn.execute(
                "UPDATE books SET total_copies = ?, available_copies = ? WHERE id = ?",
                (new_total, new_available, book_id),
            )
            if cursor.rowcount == 0:
                raise RecordNotFoundError(f"Book ID {book_id} not found.")
        return self.get_book_by_id(book_id)

    def delete_book(self, book_id: int) -> None:
        with self.connection() as conn:
            if not conn.execute("SELECT 1 FROM books WHERE id = ?", (book_id,)).fetchone():
                raise RecordNotFoundError(f"Book ID {book_id} not found.")
            active = conn.execute(
                "SELECT COUNT(*) FROM transactions WHERE book_id = ? AND status = 'Issued'",
                (book_id,),
            ).fetchone()[0]
            if active > 0:
                raise ActiveLoanError(f"Book ID {book_id} has {active} active loan(s).")
            conn.execute("DELETE FROM transactions WHERE book_id = ? AND status = 'Returned'", (book_id,))
            conn.execute("DELETE FROM books WHERE id = ?", (book_id,))

    # ---- Members ----

    def insert_member(
        self,
        name: str,
        email: str,
        phone: str,
        joined_date: str,
        pin_hash: Optional[str] = None,
    ) -> Member:
        effective_hash = pin_hash or hash_secret(DEFAULT_STUDENT_PIN)
        try:
            with self.connection() as conn:
                cursor = conn.execute(
                    "INSERT INTO members (name, email, phone, pin_hash, joined_date) VALUES (?, ?, ?, ?, ?)",
                    (name, email, phone, effective_hash, joined_date),
                )
                member_id = cursor.lastrowid
        except DatabaseError as exc:
            if "UNIQUE constraint failed" in str(exc):
                raise DuplicateRecordError(f"Email '{email}' is already registered.") from exc
            raise
        return self.get_member_by_id(member_id)

    def get_member_by_id(self, member_id: int) -> Member:
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM members WHERE id = ?", (member_id,)).fetchone()
        if row is None:
            raise RecordNotFoundError(f"Student ID {member_id} not found.")
        return self._to_member(row)

    def get_all_members(self) -> List[Member]:
        with self.connection() as conn:
            rows = conn.execute("SELECT * FROM members ORDER BY id ASC").fetchall()
        return [self._to_member(r) for r in rows]

    def search_members(self, term: str) -> List[Member]:
        like = f"%{term}%"
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM members
                WHERE name LIKE ? OR email LIKE ? OR phone LIKE ?
                ORDER BY name ASC
                """,
                (like, like, like),
            ).fetchall()
        return [self._to_member(r) for r in rows]

    def delete_member(self, member_id: int) -> None:
        with self.connection() as conn:
            if not conn.execute("SELECT 1 FROM members WHERE id = ?", (member_id,)).fetchone():
                raise RecordNotFoundError(f"Student ID {member_id} not found.")
            active = conn.execute(
                "SELECT COUNT(*) FROM transactions WHERE member_id = ? AND status = 'Issued'",
                (member_id,),
            ).fetchone()[0]
            if active > 0:
                raise ActiveLoanError(f"Student ID {member_id} holds {active} active book(s).")
            conn.execute("DELETE FROM transactions WHERE member_id = ? AND status = 'Returned'", (member_id,))
            conn.execute("DELETE FROM members WHERE id = ?", (member_id,))

    # ---- Transactions ----

    def count_active_loans_for_member(self, member_id: int) -> int:
        with self.connection() as conn:
            return int(
                conn.execute(
                    "SELECT COUNT(*) FROM transactions WHERE member_id = ? AND status = 'Issued'",
                    (member_id,),
                ).fetchone()[0]
            )

    def has_active_loan(self, book_id: int, member_id: int) -> bool:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT 1 FROM transactions WHERE book_id = ? AND member_id = ? AND status = 'Issued' LIMIT 1",
                (book_id, member_id),
            ).fetchone()
        return row is not None

    def create_issue_transaction(
        self, book_id: int, member_id: int, issue_date: str, due_date: str
    ) -> Transaction:
        with self.connection() as conn:
            updated = conn.execute(
                "UPDATE books SET available_copies = available_copies - 1 WHERE id = ? AND available_copies > 0",
                (book_id,),
            )
            if updated.rowcount == 0:
                raise BookNotAvailableError(f"Book ID {book_id} has no available copies.")
            cursor = conn.execute(
                """
                INSERT INTO transactions (book_id, member_id, issue_date, due_date, status, fine_amount)
                VALUES (?, ?, ?, ?, 'Issued', 0.0)
                """,
                (book_id, member_id, issue_date, due_date),
            )
            txn_id = cursor.lastrowid
        return self.get_transaction_by_id(txn_id)

    def complete_return_transaction(
        self, transaction_id: int, return_date: str, fine_amount: float
    ) -> Transaction:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT id, book_id, status FROM transactions WHERE id = ?",
                (transaction_id,),
            ).fetchone()
            if row is None:
                raise RecordNotFoundError(f"Transaction ID {transaction_id} not found.")
            if row["status"] != "Issued":
                raise BookNotAvailableError(f"Transaction ID {transaction_id} is already returned.")
            conn.execute(
                "UPDATE transactions SET status = 'Returned', return_date = ?, fine_amount = ? WHERE id = ?",
                (return_date, fine_amount, transaction_id),
            )
            conn.execute(
                "UPDATE books SET available_copies = available_copies + 1 WHERE id = ?",
                (row["book_id"],),
            )
        return self.get_transaction_by_id(transaction_id)

    def get_transaction_by_id(self, transaction_id: int) -> Transaction:
        with self.connection() as conn:
            row = conn.execute(
                """
                SELECT t.*, b.title AS book_title, m.name AS member_name
                FROM transactions t
                JOIN books b ON t.book_id = b.id
                JOIN members m ON t.member_id = m.id
                WHERE t.id = ?
                """,
                (transaction_id,),
            ).fetchone()
        if row is None:
            raise RecordNotFoundError(f"Transaction ID {transaction_id} not found.")
        return self._to_transaction(row)

    def get_transactions(
        self,
        status: Optional[str] = None,
        member_id: Optional[int] = None,
        limit: int = 500,
    ) -> List[Transaction]:
        clauses: List[str] = []
        params: List[Any] = []
        if status:
            clauses.append("t.status = ?")
            params.append(status)
        if member_id is not None:
            clauses.append("t.member_id = ?")
            params.append(member_id)
        where_sql = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        query = (
            "SELECT t.*, b.title AS book_title, m.name AS member_name "
            "FROM transactions t "
            "JOIN books b ON t.book_id = b.id "
            "JOIN members m ON t.member_id = m.id"
            f"{where_sql} "
            "ORDER BY t.id DESC LIMIT ?"
        )
        params.append(limit)
        with self.connection() as conn:
            rows = conn.execute(query, tuple(params)).fetchall()
        return [self._to_transaction(r) for r in rows]

    def get_raw_metrics(self) -> Dict[str, Any]:
        with self.connection() as conn:
            books = conn.execute(
                """
                SELECT
                    COUNT(*) AS unique_titles,
                    COALESCE(SUM(total_copies), 0) AS total_copies,
                    COALESCE(SUM(available_copies), 0) AS available_copies
                FROM books
                """
            ).fetchone()
            total_members = conn.execute("SELECT COUNT(*) FROM members").fetchone()[0]
            active_loans = conn.execute(
                "SELECT COUNT(*) FROM transactions WHERE status = 'Issued'"
            ).fetchone()[0]
            total_fines = conn.execute(
                "SELECT COALESCE(SUM(fine_amount), 0.0) FROM transactions WHERE status = 'Returned'"
            ).fetchone()[0]
        return {
            "unique_titles": int(books["unique_titles"]),
            "total_copies": int(books["total_copies"]),
            "available_copies": int(books["available_copies"]),
            "total_members": int(total_members),
            "active_loans": int(active_loans),
            "total_fines_collected": round(float(total_fines), 2),
        }
