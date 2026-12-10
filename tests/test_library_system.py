"""Automated test suite for the Library Management System."""

import csv
from datetime import date, timedelta
import io
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
from typing import Any, Dict, List, Optional
import unittest
from unittest.mock import patch

try:
    from pymongo import ReturnDocument
    from pymongo.errors import DuplicateKeyError

    HAS_PYMONGO = True
except ImportError:
    HAS_PYMONGO = False
    ReturnDocument = None  # type: ignore[assignment]
    DuplicateKeyError = Exception  # type: ignore[assignment,misc]

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from cli_app import LibraryCLI
from exceptions import (
    ActiveLoanError,
    AuthenticationError,
    AuthorizationError,
    BookNotAvailableError,
    BorrowLimitExceededError,
    DuplicateRecordError,
    RecordNotFoundError,
    ValidationError,
)
from library_manager import LibraryManager


class LibrarySystemTestCase(unittest.TestCase):
    """Covers authentication, RBAC, validation, circulation, migration, and CLI."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_library.db")
        self.manager = LibraryManager(db_path=self.db_path, loan_days=14, fine_per_day=5.0, max_active_loans=3)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_librarian_and_student_authentication(self) -> None:
        lib = self.manager.authenticate_librarian("admin", "admin123")
        self.assertTrue(lib.is_librarian)
        with self.assertRaises(AuthenticationError):
            self.manager.authenticate_librarian("admin", "wrongpass")

        member = self.manager.register_member("Aarav Sharma", "aarav@bmsce.ac.in", "9876543210", pin="4321")
        self.assertEqual(self.manager.authenticate_student("aarav@bmsce.ac.in", "4321").member_id, member.id)
        self.assertEqual(self.manager.authenticate_student(str(member.id), "4321").member_id, member.id)
        with self.assertRaises(AuthenticationError):
            self.manager.authenticate_student("aarav@bmsce.ac.in", "0000")

    def test_role_based_access_boundaries(self) -> None:
        lib = self.manager.authenticate_librarian("admin", "admin123")
        book = self.manager.add_book("Clean Code", "Robert Martin", "9780132350884", 2, session=lib)
        m1 = self.manager.register_member("Aarav", "aarav@example.com", "9876543210", pin="1234")
        m2 = self.manager.register_member("Diya", "diya@example.com", "9876501234", pin="1234")
        stu1 = self.manager.authenticate_student(m1.email, "1234")
        stu2 = self.manager.authenticate_student(m2.email, "1234")

        with self.assertRaises(AuthorizationError):
            self.manager.add_book("Test", "Author", "1234567890", 1, session=stu1)
        with self.assertRaises(AuthorizationError):
            self.manager.update_book_copies(book.id, 5, session=stu1)
        with self.assertRaises(AuthorizationError):
            self.manager.delete_book(book.id, session=stu1)
        with self.assertRaises(AuthorizationError):
            self.manager.list_members(session=stu1)
        with self.assertRaises(AuthorizationError):
            self.manager.delete_member(m2.id, session=stu1)
        with self.assertRaises(AuthorizationError):
            self.manager.export_books_csv(os.path.join(self.temp_dir.name, "x.csv"), session=stu1)
        with self.assertRaises(AuthorizationError):
            self.manager.issue_book(book.id, m2.id, session=stu1)

        txn = self.manager.issue_book(book.id, m1.id, session=stu1)
        with self.assertRaises(AuthorizationError):
            self.manager.return_book(txn.id, session=stu2)

        summary = self.manager.get_student_summary(m1.id)
        self.assertEqual(summary.active_loans, 1)
        self.assertEqual(summary.remaining_quota, 2)
        self.assertEqual(self.manager.return_book(txn.id, session=stu1).status, "Returned")

    def test_add_and_search_books(self) -> None:
        book = self.manager.add_book("  Python   Crash Course ", "Eric Matthes", "978-1-59327-928-8", 3, "Programming")
        self.assertEqual(book.title, "Python Crash Course")
        self.assertEqual(book.isbn, "9781593279288")
        self.assertEqual(self.manager.search_books("Matthes")[0].id, book.id)
        self.assertEqual(len(self.manager.search_books("Program")), 1)

    def test_book_validation_errors(self) -> None:
        with self.assertRaises(ValidationError):
            self.manager.add_book("", "Author", "1234567890", 2)
        with self.assertRaises(ValidationError):
            self.manager.add_book("Title", "Author", "BAD-ISBN", 2)
        with self.assertRaises(ValidationError):
            self.manager.add_book("Title", "Author", "1234567890", 0)
        with self.assertRaises(ValidationError):
            self.manager.add_book("Title", "Author", "1234567890", -5)
        with self.assertRaises(ValidationError):
            self.manager.add_book("Title", "Author", "1234567890", "two")  # type: ignore[arg-type]

    def test_duplicate_isbn_raises_error(self) -> None:
        self.manager.add_book("Book One", "Author A", "1234567890", 2)
        with self.assertRaises(DuplicateRecordError):
            self.manager.add_book("Book Two", "Author B", "1234567890", 1)

    def test_update_book_copies_respects_issued_count(self) -> None:
        book = self.manager.add_book("Clean Code", "Robert Martin", "9780132350884", 2)
        m1 = self.manager.register_member("Aarav", "aarav@example.com", "9876543210")
        m2 = self.manager.register_member("Diya", "diya@example.com", "9876543211")
        self.manager.issue_book(book.id, m1.id)

        updated = self.manager.update_book_copies(book.id, 4)
        self.assertEqual((updated.total_copies, updated.available_copies), (4, 3))

        self.manager.issue_book(book.id, m2.id)
        with self.assertRaises(ValidationError):
            self.manager.update_book_copies(book.id, 1)

    def test_register_and_validate_members(self) -> None:
        member = self.manager.register_member(
            "Diya Nair", "DIYA@Example.COM", "+91 98765 01234", pin="5678", confirm_pin="5678"
        )
        self.assertEqual(member.email, "diya@example.com")
        with self.assertRaises(DuplicateRecordError):
            self.manager.register_member("Dup", "diya@example.com", "9876501234", pin="5678", confirm_pin="5678")
        with self.assertRaises(ValidationError):
            self.manager.register_member("12345", "num@example.com", "9876501234")
        with self.assertRaises(ValidationError):
            self.manager.register_member("A", "short@example.com", "9876501234")
        with self.assertRaises(ValidationError):
            self.manager.register_member("Bad Email", "invalid", "9876501234")
        with self.assertRaises(ValidationError):
            self.manager.register_member("Short Phone", "v@example.com", "123")
        with self.assertRaises(ValidationError):
            self.manager.register_member("Dummy Phone", "v1@example.com", "0000000000")
        with self.assertRaises(ValidationError):
            self.manager.register_member("Short PIN", "v2@example.com", "9876543210", pin="12")
        with self.assertRaises(ValidationError):
            self.manager.register_member("Space PIN", "v3@example.com", "9876543210", pin="12 34")
        with self.assertRaises(ValidationError):
            self.manager.register_member("Mismatch PIN", "v4@example.com", "9876543210", pin="1234", confirm_pin="9999")

    def test_issue_return_and_fine_calculation(self) -> None:
        book = self.manager.add_book("Fluent Python", "Luciano Ramalho", "9781492056355", 1)
        m1 = self.manager.register_member("Rohan", "rohan@example.com", "9123456789")
        m2 = self.manager.register_member("Meera", "meera@example.com", "9123456780")

        issue_dt = date(2026, 1, 1)
        txn = self.manager.issue_book(book.id, m1.id, issue_date=issue_dt)
        self.assertEqual(txn.due_date, "2026-01-15")
        self.assertEqual(self.manager.get_book(book.id).available_copies, 0)

        with self.assertRaises(BookNotAvailableError):
            self.manager.issue_book(book.id, m2.id, issue_date=issue_dt)

        overdue = self.manager.list_overdue_loans(as_of=date(2026, 1, 18))
        self.assertEqual(len(overdue), 1)
        self.assertEqual(overdue[0].calculate_overdue_days(as_of=date(2026, 1, 18)), 3)

        returned = self.manager.return_book(txn.id, return_date=date(2026, 1, 19))
        self.assertEqual(returned.fine_amount, 20.0)
        self.assertEqual(self.manager.get_book(book.id).available_copies, 1)

        with self.assertRaises(ValidationError):
            self.manager.return_book(txn.id, return_date=date(2026, 1, 20))

    def test_on_time_return_has_zero_fine(self) -> None:
        book = self.manager.add_book("Clean Architecture", "Robert Martin", "9780134494166", 2)
        member = self.manager.register_member("Ananya", "ananya@example.com", "9000011111")
        txn = self.manager.issue_book(book.id, member.id, issue_date=date(2026, 2, 1))
        self.assertEqual(self.manager.return_book(txn.id, return_date=date(2026, 2, 10)).fine_amount, 0.0)

    def test_borrow_limits_and_duplicate_active_loan(self) -> None:
        member = self.manager.register_member("Kiran", "kiran@example.com", "9988776655")
        b1 = self.manager.add_book("Book 1", "A1", "1111111111", 3)
        b2 = self.manager.add_book("Book 2", "A2", "2222222222", 2)
        b3 = self.manager.add_book("Book 3", "A3", "3333333333", 2)
        b4 = self.manager.add_book("Book 4", "A4", "4444444444", 2)

        self.manager.issue_book(b1.id, member.id)
        with self.assertRaises(BorrowLimitExceededError):
            self.manager.issue_book(b1.id, member.id)

        self.manager.issue_book(b2.id, member.id)
        self.manager.issue_book(b3.id, member.id)
        with self.assertRaises(BorrowLimitExceededError):
            self.manager.issue_book(b4.id, member.id)

    def test_delete_protection_while_active_loan_exists(self) -> None:
        book = self.manager.add_book("Refactoring", "Martin Fowler", "9780134757599", 1)
        member = self.manager.register_member("Vikram", "vikram@example.com", "9112233445")
        txn = self.manager.issue_book(book.id, member.id)

        with self.assertRaises(ActiveLoanError):
            self.manager.delete_book(book.id)
        with self.assertRaises(ActiveLoanError):
            self.manager.delete_member(member.id)

        self.manager.return_book(txn.id)
        self.manager.delete_book(book.id)
        self.manager.delete_member(member.id)
        with self.assertRaises(RecordNotFoundError):
            self.manager.get_book(book.id)

    def test_nonexistent_records_raise_not_found(self) -> None:
        with self.assertRaises(RecordNotFoundError):
            self.manager.issue_book(999, 1)
        book = self.manager.add_book("Valid Book", "Author", "5555555555", 1)
        with self.assertRaises(RecordNotFoundError):
            self.manager.issue_book(book.id, 999)
        with self.assertRaises(RecordNotFoundError):
            self.manager.return_book(999)

    def test_persistence_and_csv_exports(self) -> None:
        b1 = self.manager.add_book("Python Crash Course", "Eric Matthes", "9781593279288", 3, "Programming")
        m1 = self.manager.register_member("Aarav", "aarav@example.com", "9876543210")
        self.manager.issue_book(b1.id, m1.id)

        reopened = LibraryManager(db_path=self.db_path)
        stats = reopened.get_stats()
        self.assertEqual((stats.unique_titles, stats.total_members, stats.active_loans), (1, 1, 1))

        books_csv = os.path.join(self.temp_dir.name, "books.csv")
        txns_csv = os.path.join(self.temp_dir.name, "txns.csv")
        reopened.export_books_csv(books_csv)
        reopened.export_transactions_csv(txns_csv)

        with open(books_csv, newline="", encoding="utf-8") as f:
            self.assertEqual(len(list(csv.reader(f))), 2)
        with open(txns_csv, newline="", encoding="utf-8") as f:
            self.assertEqual(len(list(csv.reader(f))), 2)

    def test_schema_migration_from_legacy_database(self) -> None:
        legacy_path = os.path.join(self.temp_dir.name, "legacy.db")
        conn = sqlite3.connect(legacy_path)
        conn.execute("CREATE TABLE books (id INTEGER PRIMARY KEY, title TEXT, author TEXT, isbn TEXT UNIQUE, total_copies INTEGER, available_copies INTEGER)")
        conn.execute("CREATE TABLE members (id INTEGER PRIMARY KEY, name TEXT, email TEXT UNIQUE, phone TEXT)")
        conn.execute("CREATE TABLE transactions (id INTEGER PRIMARY KEY, book_id INTEGER, member_id INTEGER, issue_date DATE, return_date DATE, status TEXT)")
        conn.execute("INSERT INTO books VALUES (1, 'Legacy Book', 'Old Author', '1234567890', 2, 2)")
        conn.execute("INSERT INTO members VALUES (1, 'Legacy Student', 'legacy@example.com', '9876543210')")
        conn.commit()
        conn.close()

        migrated = LibraryManager(db_path=legacy_path)
        self.assertEqual(migrated.list_books()[0].category, "General")
        self.assertEqual(migrated.authenticate_student("legacy@example.com", "1234").member_id, 1)

    def test_production_database_integrity(self) -> None:
        prod_db = PROJECT_ROOT / "library.db"
        self.assertTrue(prod_db.exists())
        prod_mgr = LibraryManager(db_path=str(prod_db))
        stats = prod_mgr.get_stats()
        self.assertGreaterEqual(stats.unique_titles, 100)
        self.assertGreaterEqual(stats.total_members, 25)
        self.assertEqual(stats.available_copies, stats.total_copies - stats.active_loans)

    def test_cli_librarian_and_student_portals(self) -> None:
        cli = LibraryCLI(self.manager)
        inputs = [
            "9",            # Invalid choice
            "3",            # Register student
            "Aarav",
            "aarav@bmsce.ac.in",
            "9876543210",
            "1234",
            "1234",
            "1",            # Librarian login
            "admin",
            "admin123",
            "4",            # Add book
            "Python Crash Course",
            "Eric Matthes",
            "9781593279288",
            "3",
            "Programming",
            "0",            # Sign out librarian
            "2",            # Student login
            "1",
            "1234",
            "4",            # Borrow book
            "1",
            "5",            # Return book
            "1",
            "0",            # Sign out student
            "0",            # Exit
        ]
        captured = io.StringIO()
        with patch("builtins.input", side_effect=inputs), patch("sys.stdout", new=captured):
            cli.run()
        out = captured.getvalue()
        self.assertIn("Invalid option.", out)
        self.assertIn("Added 'Python Crash Course'", out)
        self.assertIn("Borrowed 'Python Crash Course'", out)
        self.assertIn("Returned 'Python Crash Course'", out)
        self.assertIn("Goodbye!", out)

    def test_cli_registration_exception_recovery(self) -> None:
        cli = LibraryCLI(self.manager)
        inputs = [
            "3", "Aarav", "aarav@bmsce.ac.in", "9876543210", "1234", "9999",  # Mismatched PIN
            "3", "Aarav", "bad-email", "9876543210", "1234", "1234",          # Bad email
            "3", "Aarav", "aarav@bmsce.ac.in", "9876543210", "1234", "1234",  # Valid registration
            "3", "Aarav", "aarav@bmsce.ac.in", "9876543210", "1234", "1234",  # Duplicate email
            "0",
        ]
        captured = io.StringIO()
        with patch("builtins.input", side_effect=inputs), patch("sys.stdout", new=captured):
            cli.run()
        out = captured.getvalue()
        self.assertIn("[Validation Error] PIN and Confirm PIN do not match.", out)
        self.assertIn("[Validation Error] Please enter a valid email address", out)
        self.assertIn("Registered 'Aarav' (ID=1).", out)
        self.assertIn("[Duplicate Account]", out)


def _match_mongo_filter(doc: Dict[str, Any], filt: Optional[Dict[str, Any]]) -> bool:
    if not filt:
        return True
    for key, expected in filt.items():
        if key == "$or":
            if not any(_match_mongo_filter(doc, clause) for clause in expected):
                return False
            continue
        actual = doc.get(key)
        if isinstance(expected, re.Pattern):
            if actual is None or not expected.search(str(actual)):
                return False
        elif isinstance(expected, dict):
            if "$gt" in expected and not (actual is not None and actual > expected["$gt"]):
                return False
            if "$in" in expected and actual not in expected["$in"]:
                return False
        elif actual != expected:
            return False
    return True


def _apply_mongo_update(doc: Dict[str, Any], update: Dict[str, Any]) -> None:
    for op, fields in update.items():
        if op == "$set":
            for k, v in fields.items():
                doc[k] = v
        elif op == "$inc":
            for k, v in fields.items():
                doc[k] = doc.get(k, 0) + v
        elif op == "$max":
            for k, v in fields.items():
                doc[k] = max(doc.get(k, v), v)


class _FakeCursor:
    def __init__(self, docs: List[Dict[str, Any]]) -> None:
        self._docs = docs

    def sort(self, field: str, direction: int = 1) -> "_FakeCursor":
        self._docs.sort(key=lambda d: (d.get(field) is None, d.get(field)), reverse=(direction == -1))
        return self

    def limit(self, count: int) -> "_FakeCursor":
        self._docs = self._docs[:count]
        return self

    def __iter__(self):
        return iter(self._docs)


class _FakeCollection:
    def __init__(self) -> None:
        self._docs: List[Dict[str, Any]] = []
        self._unique_indexes: List[tuple] = [("_id",)]

    def create_index(self, keys: List[tuple], unique: bool = False) -> None:
        if unique:
            spec = tuple(k for k, _ in keys)
            if spec not in self._unique_indexes:
                self._unique_indexes.append(spec)

    def _validate_unique(self, candidate: Dict[str, Any], exclude_idx: Optional[int] = None) -> None:
        for idx, existing in enumerate(self._docs):
            if idx == exclude_idx:
                continue
            for spec in self._unique_indexes:
                if all(k in candidate and k in existing and candidate[k] == existing[k] for k in spec):
                    raise DuplicateKeyError(f"Duplicate value for unique index {spec}")

    def insert_one(self, doc: Dict[str, Any]) -> None:
        stored = dict(doc)
        stored.setdefault("_id", f"oid_{len(self._docs) + 1}")
        self._validate_unique(stored)
        self._docs.append(stored)

    def insert_many(self, docs: List[Dict[str, Any]]) -> None:
        for doc in docs:
            self.insert_one(doc)

    def find_one(self, filt: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        for doc in self._docs:
            if _match_mongo_filter(doc, filt):
                return dict(doc)
        return None

    def find(self, filt: Optional[Dict[str, Any]] = None, projection: Optional[Dict[str, int]] = None) -> _FakeCursor:
        matched: List[Dict[str, Any]] = []
        for doc in self._docs:
            if _match_mongo_filter(doc, filt):
                if projection:
                    matched.append({k: doc[k] for k in projection if projection[k] and k in doc})
                else:
                    matched.append(dict(doc))
        return _FakeCursor(matched)

    def find_one_and_update(
        self,
        filt: Dict[str, Any],
        update: Dict[str, Any],
        upsert: bool = False,
        return_document: Any = None,
    ) -> Optional[Dict[str, Any]]:
        for idx, doc in enumerate(self._docs):
            if _match_mongo_filter(doc, filt):
                before = dict(doc)
                after = dict(doc)
                _apply_mongo_update(after, update)
                self._validate_unique(after, exclude_idx=idx)
                self._docs[idx] = after
                if ReturnDocument is not None and return_document == ReturnDocument.AFTER:
                    return dict(after)
                return before

        if not upsert:
            return None
        created = {k: v for k, v in filt.items() if not k.startswith("$") and not isinstance(v, dict)}
        created.setdefault("_id", f"oid_{len(self._docs) + 1}")
        _apply_mongo_update(created, update)
        self._validate_unique(created)
        self._docs.append(created)
        if ReturnDocument is not None and return_document == ReturnDocument.AFTER:
            return dict(created)
        return None

    def update_one(self, filt: Dict[str, Any], update: Dict[str, Any], upsert: bool = False) -> None:
        self.find_one_and_update(filt, update, upsert=upsert)

    def delete_one(self, filt: Dict[str, Any]) -> None:
        for idx, doc in enumerate(self._docs):
            if _match_mongo_filter(doc, filt):
                del self._docs[idx]
                return

    def delete_many(self, filt: Dict[str, Any]) -> None:
        self._docs = [d for d in self._docs if not _match_mongo_filter(d, filt)]

    def count_documents(self, filt: Optional[Dict[str, Any]] = None) -> int:
        return sum(1 for doc in self._docs if _match_mongo_filter(doc, filt))

    def aggregate(self, pipeline: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        docs = [dict(d) for d in self._docs]
        for stage in pipeline:
            if "$match" in stage:
                docs = [d for d in docs if _match_mongo_filter(d, stage["$match"])]
            elif "$group" in stage:
                if not docs:
                    return []
                grouped: Dict[str, Any] = {"_id": stage["$group"].get("_id")}
                for out_field, expr in stage["$group"].items():
                    if out_field == "_id" or "$sum" not in expr:
                        continue
                    operand = expr["$sum"]
                    if operand == 1:
                        grouped[out_field] = len(docs)
                    elif isinstance(operand, str) and operand.startswith("$"):
                        src = operand[1:]
                        grouped[out_field] = sum(d.get(src, 0) or 0 for d in docs)
                docs = [grouped]
        return docs


class _FakeDatabase:
    def __init__(self) -> None:
        self._collections: Dict[str, _FakeCollection] = {}

    def __getattr__(self, name: str) -> _FakeCollection:
        if name not in self._collections:
            self._collections[name] = _FakeCollection()
        return self._collections[name]


class _FakeAdmin:
    def command(self, name: str) -> Dict[str, Any]:
        return {"ok": 1.0, "command": name}


class _FakeMongoClient:
    def __init__(self) -> None:
        self.admin = _FakeAdmin()
        self._dbs: Dict[str, _FakeDatabase] = {}

    def __getitem__(self, name: str) -> _FakeDatabase:
        if name not in self._dbs:
            self._dbs[name] = _FakeDatabase()
        return self._dbs[name]


@unittest.skipUnless(HAS_PYMONGO, "pymongo is not installed in this Python interpreter")
class MongoLibrarySystemTestCase(unittest.TestCase):
    """Covers MongoLibraryRepository seeding, persistence, atomic stock, and indexes."""

    def test_mongo_seeding_persistence_and_duplicate_checks(self) -> None:
        client = _FakeMongoClient()
        manager = LibraryManager(mongo_client=client, mongo_db_name="lms_seeded")
        self.assertEqual(manager.storage_backend, "MongoDB")

        stats = manager.get_stats()
        self.assertGreaterEqual(stats.unique_titles, 100)
        self.assertGreaterEqual(stats.total_members, 25)

        created = manager.register_member("Rohan Kulkarni", "rohan.new@bmsce.ac.in", "9876500111", pin="2468")
        self.assertGreater(created.id, 30)

        reopened = LibraryManager(mongo_client=client, mongo_db_name="lms_seeded")
        self.assertEqual(reopened.get_stats().total_members, stats.total_members + 1)
        self.assertEqual(reopened.authenticate_student("rohan.new@bmsce.ac.in", "2468").member_id, created.id)
        self.assertEqual(reopened.authenticate_student(str(created.id), "2468").member_id, created.id)

        with self.assertRaises(DuplicateRecordError):
            reopened.register_member("Rohan Clone", "ROHAN.NEW@bmsce.ac.in", "9876500999", pin="2468")

    def test_mongo_atomic_circulation_fines_and_delete_guards(self) -> None:
        client = _FakeMongoClient()
        manager = LibraryManager(db_path=":memory:", mongo_client=client, mongo_db_name="lms_ops")
        lib = manager.authenticate_librarian("admin", "admin123")

        empty_stats = manager.get_stats()
        self.assertEqual(empty_stats.unique_titles, 0)
        self.assertEqual(empty_stats.total_fines_collected, 0.0)

        book = manager.add_book("Designing Data-Intensive Applications", "Martin Kleppmann", "9781449373320", 1, "Systems", session=lib)
        with self.assertRaises(DuplicateRecordError):
            manager.add_book("Duplicate", "Someone", "978-1-44937-332-0", 1, session=lib)

        student = manager.register_member("Meera Nair", "meera.mongo@bmsce.ac.in", "9876511223", pin="5678")
        self.assertEqual(len(manager.search_books("Kleppmann")), 1)
        self.assertEqual(len(manager.search_members("meera.mongo")), 1)

        issue_day = date(2026, 3, 1)
        txn = manager.issue_book(book.id, student.id, issue_date=issue_day, session=lib)
        self.assertEqual(manager.get_book(book.id).available_copies, 0)

        with self.assertRaises(ActiveLoanError):
            manager.delete_book(book.id, session=lib)
        with self.assertRaises(ActiveLoanError):
            manager.delete_member(student.id, session=lib)

        returned = manager.return_book(txn.id, return_date=issue_day + timedelta(days=17), session=lib)
        self.assertEqual(returned.fine_amount, 15.0)
        self.assertEqual(manager.get_book(book.id).available_copies, 1)
        self.assertEqual(manager.get_stats().total_fines_collected, 15.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
