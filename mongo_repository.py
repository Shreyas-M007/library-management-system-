"""MongoDB (NoSQL) persistence layer mirroring LibraryRepository."""

import logging
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from exceptions import (
    ActiveLoanError,
    BookNotAvailableError,
    DatabaseError,
    DuplicateRecordError,
    RecordNotFoundError,
)
from models import DEFAULT_STUDENT_PIN, Book, Member, Transaction, hash_secret

logger = logging.getLogger(__name__)


class MongoLibraryRepository:
    """Manages MongoDB persistence with atomic counters, unique indexes, and initial sync."""

    backend_name = "MongoDB"

    def __init__(
        self,
        uri: str,
        db_name: str = "library_management",
        seed_sqlite_path: Optional[str] = None,
        client: Any = None,
    ) -> None:
        try:
            import certifi
            from pymongo import ASCENDING, MongoClient, ReturnDocument
            from pymongo.errors import DuplicateKeyError, PyMongoError
        except ImportError as exc:
            raise DatabaseError(
                "MongoDB support requires 'pymongo' and 'dnspython' packages."
            ) from exc

        self._ASCENDING = ASCENDING
        self._ReturnDocument = ReturnDocument
        self._DuplicateKeyError = DuplicateKeyError
        self._PyMongoError = PyMongoError

        self.uri = uri
        self.db_name = db_name
        self.seed_sqlite_path = seed_sqlite_path

        if client is not None:
            self.client = client
        else:
            kwargs: Dict[str, Any] = {"serverSelectionTimeoutMS": 5000}
            lowered = uri.lower()
            if lowered.startswith("mongodb+srv://") or "tls=true" in lowered or "ssl=true" in lowered:
                kwargs["tlsCAFile"] = certifi.where()
            self.client = MongoClient(uri, **kwargs)

        self.db = self.client[db_name]
        self.init_db()

    def init_db(self) -> None:
        """Verify connectivity, create unique indexes, seed librarian and initial data."""
        try:
            self.client.admin.command("ping")
            self.db.books.create_index([("id", self._ASCENDING)], unique=True)
            self.db.books.create_index([("isbn", self._ASCENDING)], unique=True)
            self.db.members.create_index([("id", self._ASCENDING)], unique=True)
            self.db.members.create_index([("email", self._ASCENDING)], unique=True)
            self.db.librarians.create_index([("username", self._ASCENDING)], unique=True)
            self.db.transactions.create_index([("id", self._ASCENDING)], unique=True)

            self._ensure_default_librarian()
            self._seed_from_sqlite_if_empty()
        except self._PyMongoError as exc:
            logger.exception("MongoDB initialization failed")
            raise DatabaseError(f"MongoDB connection failed: {exc}") from exc

    def _next_id(self, name: str) -> int:
        doc = self.db.counters.find_one_and_update(
            {"_id": name},
            {"$inc": {"seq": 1}},
            upsert=True,
            return_document=self._ReturnDocument.AFTER,
        )
        return int(doc["seq"])

    def _set_counter_floor(self, name: str, minimum: int) -> None:
        if minimum <= 0:
            return
        self.db.counters.update_one(
            {"_id": name},
            {"$max": {"seq": int(minimum)}},
            upsert=True,
        )

    def _ensure_default_librarian(self) -> None:
        if self.db.librarians.count_documents({}) == 0:
            admin_user = os.getenv("LMS_ADMIN_USER", "admin")
            admin_pass = os.getenv("LMS_ADMIN_PASS", "admin123")
            self.db.librarians.insert_one(
                {
                    "id": self._next_id("librarians"),
                    "username": admin_user,
                    "display_name": "Head Librarian",
                    "password_hash": hash_secret(admin_pass),
                }
            )

    def _seed_from_sqlite_if_empty(self) -> None:
        if not self.seed_sqlite_path or not Path(self.seed_sqlite_path).exists():
            return
        if self.db.books.count_documents({}) > 0 or self.db.members.count_documents({}) > 0:
            return

        conn = sqlite3.connect(self.seed_sqlite_path)
        conn.row_factory = sqlite3.Row
        try:
            books = conn.execute("SELECT * FROM books ORDER BY id ASC").fetchall()
            members = conn.execute("SELECT * FROM members ORDER BY id ASC").fetchall()
            txns = conn.execute("SELECT * FROM transactions ORDER BY id ASC").fetchall()
        except sqlite3.Error:
            return
        finally:
            conn.close()

        if books:
            book_docs = [
                {
                    "id": int(r["id"]),
                    "title": r["title"],
                    "author": r["author"],
                    "isbn": r["isbn"],
                    "category": r["category"] if "category" in r.keys() else "General",
                    "total_copies": int(r["total_copies"]),
                    "available_copies": int(r["available_copies"]),
                }
                for r in books
            ]
            self.db.books.insert_many(book_docs)
            self._set_counter_floor("books", max(d["id"] for d in book_docs))

        if members:
            default_pin = hash_secret(DEFAULT_STUDENT_PIN)
            member_docs = [
                {
                    "id": int(r["id"]),
                    "name": r["name"],
                    "email": r["email"].lower(),
                    "phone": r["phone"],
                    "pin_hash": (r["pin_hash"] if "pin_hash" in r.keys() and r["pin_hash"] else default_pin),
                    "joined_date": r["joined_date"] if "joined_date" in r.keys() else "",
                }
                for r in members
            ]
            self.db.members.insert_many(member_docs)
            self._set_counter_floor("members", max(d["id"] for d in member_docs))

        if txns:
            txn_docs = [
                {
                    "id": int(r["id"]),
                    "book_id": int(r["book_id"]),
                    "member_id": int(r["member_id"]),
                    "issue_date": r["issue_date"],
                    "due_date": r["due_date"] if "due_date" in r.keys() else "",
                    "return_date": r["return_date"],
                    "status": r["status"],
                    "fine_amount": float(r["fine_amount"] or 0.0) if "fine_amount" in r.keys() else 0.0,
                }
                for r in txns
            ]
            self.db.transactions.insert_many(txn_docs)
            self._set_counter_floor("transactions", max(d["id"] for d in txn_docs))

    @staticmethod
    def _to_book(doc: Dict[str, Any]) -> Book:
        return Book(
            id=int(doc["id"]),
            title=str(doc["title"]),
            author=str(doc["author"]),
            isbn=str(doc["isbn"]),
            category=str(doc.get("category", "General")),
            total_copies=int(doc["total_copies"]),
            available_copies=int(doc["available_copies"]),
        )

    @staticmethod
    def _to_member(doc: Dict[str, Any]) -> Member:
        return Member(
            id=int(doc["id"]),
            name=str(doc["name"]),
            email=str(doc["email"]),
            phone=str(doc["phone"]),
            joined_date=str(doc.get("joined_date", "")),
        )

    def _hydrate_transactions(self, docs: List[Dict[str, Any]]) -> List[Transaction]:
        if not docs:
            return []
        book_ids = {int(d["book_id"]) for d in docs}
        member_ids = {int(d["member_id"]) for d in docs}
        book_titles = {
            int(b["id"]): str(b["title"])
            for b in self.db.books.find({"id": {"$in": list(book_ids)}}, {"id": 1, "title": 1})
        }
        member_names = {
            int(m["id"]): str(m["name"])
            for m in self.db.members.find({"id": {"$in": list(member_ids)}}, {"id": 1, "name": 1})
        }
        return [
            Transaction(
                id=int(d["id"]),
                book_id=int(d["book_id"]),
                member_id=int(d["member_id"]),
                book_title=book_titles.get(int(d["book_id"]), f"Book #{d['book_id']}"),
                member_name=member_names.get(int(d["member_id"]), f"Student #{d['member_id']}"),
                issue_date=str(d["issue_date"]),
                due_date=str(d["due_date"]),
                return_date=d.get("return_date"),
                status=str(d["status"]),
                fine_amount=float(d.get("fine_amount") or 0.0),
            )
            for d in docs
        ]

    # ---- Authentication ----

    def find_librarian(self, username: str, password_hash: str) -> Optional[Tuple[str, str]]:
        try:
            doc = self.db.librarians.find_one({"username": username, "password_hash": password_hash})
            return (str(doc["username"]), str(doc["display_name"])) if doc else None
        except self._PyMongoError as exc:
            raise DatabaseError(f"MongoDB query failed: {exc}") from exc

    def find_member_for_login(self, identifier: str, pin_hash: str) -> Optional[Member]:
        try:
            query: Dict[str, Any]
            if identifier.isdigit():
                query = {"id": int(identifier), "pin_hash": pin_hash}
            else:
                query = {"email": identifier.lower(), "pin_hash": pin_hash}
            doc = self.db.members.find_one(query)
            return self._to_member(doc) if doc else None
        except self._PyMongoError as exc:
            raise DatabaseError(f"MongoDB query failed: {exc}") from exc

    # ---- Books ----

    def insert_book(self, title: str, author: str, isbn: str, total_copies: int, category: str) -> Book:
        doc = {
            "id": self._next_id("books"),
            "title": title,
            "author": author,
            "isbn": isbn,
            "category": category,
            "total_copies": total_copies,
            "available_copies": total_copies,
        }
        try:
            self.db.books.insert_one(doc)
        except self._DuplicateKeyError as exc:
            raise DuplicateRecordError(f"ISBN '{isbn}' already exists.") from exc
        except self._PyMongoError as exc:
            raise DatabaseError(f"MongoDB insert failed: {exc}") from exc
        return self._to_book(doc)

    def get_book_by_id(self, book_id: int) -> Book:
        try:
            doc = self.db.books.find_one({"id": book_id})
        except self._PyMongoError as exc:
            raise DatabaseError(f"MongoDB lookup failed: {exc}") from exc
        if doc is None:
            raise RecordNotFoundError(f"Book ID {book_id} not found.")
        return self._to_book(doc)

    def get_all_books(self) -> List[Book]:
        try:
            docs = list(self.db.books.find().sort("id", self._ASCENDING))
        except self._PyMongoError as exc:
            raise DatabaseError(f"MongoDB query failed: {exc}") from exc
        return [self._to_book(d) for d in docs]

    def search_books(self, term: str) -> List[Book]:
        pattern = re.compile(re.escape(term), re.IGNORECASE)
        query = {
            "$or": [
                {"title": pattern},
                {"author": pattern},
                {"isbn": pattern},
                {"category": pattern},
            ]
        }
        try:
            docs = list(self.db.books.find(query).sort("title", self._ASCENDING))
        except self._PyMongoError as exc:
            raise DatabaseError(f"MongoDB search failed: {exc}") from exc
        return [self._to_book(d) for d in docs]

    def update_book_copies(self, book_id: int, new_total: int, new_available: int) -> Book:
        try:
            doc = self.db.books.find_one_and_update(
                {"id": book_id},
                {"$set": {"total_copies": new_total, "available_copies": new_available}},
                return_document=self._ReturnDocument.AFTER,
            )
        except self._PyMongoError as exc:
            raise DatabaseError(f"MongoDB update failed: {exc}") from exc
        if doc is None:
            raise RecordNotFoundError(f"Book ID {book_id} not found.")
        return self._to_book(doc)

    def delete_book(self, book_id: int) -> None:
        try:
            if self.db.books.find_one({"id": book_id}) is None:
                raise RecordNotFoundError(f"Book ID {book_id} not found.")
            active = self.db.transactions.count_documents({"book_id": book_id, "status": "Issued"})
            if active > 0:
                raise ActiveLoanError(f"Book ID {book_id} has {active} active loan(s).")
            self.db.transactions.delete_many({"book_id": book_id, "status": "Returned"})
            self.db.books.delete_one({"id": book_id})
        except self._PyMongoError as exc:
            raise DatabaseError(f"MongoDB delete failed: {exc}") from exc

    # ---- Members ----

    def insert_member(
        self,
        name: str,
        email: str,
        phone: str,
        joined_date: str,
        pin_hash: Optional[str] = None,
    ) -> Member:
        normalized_email = email.lower()
        doc = {
            "id": self._next_id("members"),
            "name": name,
            "email": normalized_email,
            "phone": phone,
            "pin_hash": pin_hash or hash_secret(DEFAULT_STUDENT_PIN),
            "joined_date": joined_date,
        }
        try:
            self.db.members.insert_one(doc)
        except self._DuplicateKeyError as exc:
            raise DuplicateRecordError(f"Email '{normalized_email}' is already registered.") from exc
        except self._PyMongoError as exc:
            raise DatabaseError(f"MongoDB insert failed: {exc}") from exc
        return self._to_member(doc)

    def get_member_by_id(self, member_id: int) -> Member:
        try:
            doc = self.db.members.find_one({"id": member_id})
        except self._PyMongoError as exc:
            raise DatabaseError(f"MongoDB lookup failed: {exc}") from exc
        if doc is None:
            raise RecordNotFoundError(f"Student ID {member_id} not found.")
        return self._to_member(doc)

    def get_all_members(self) -> List[Member]:
        try:
            docs = list(self.db.members.find().sort("id", self._ASCENDING))
        except self._PyMongoError as exc:
            raise DatabaseError(f"MongoDB query failed: {exc}") from exc
        return [self._to_member(d) for d in docs]

    def search_members(self, term: str) -> List[Member]:
        pattern = re.compile(re.escape(term), re.IGNORECASE)
        query = {"$or": [{"name": pattern}, {"email": pattern}, {"phone": pattern}]}
        try:
            docs = list(self.db.members.find(query).sort("name", self._ASCENDING))
        except self._PyMongoError as exc:
            raise DatabaseError(f"MongoDB search failed: {exc}") from exc
        return [self._to_member(d) for d in docs]

    def delete_member(self, member_id: int) -> None:
        try:
            if self.db.members.find_one({"id": member_id}) is None:
                raise RecordNotFoundError(f"Student ID {member_id} not found.")
            active = self.db.transactions.count_documents({"member_id": member_id, "status": "Issued"})
            if active > 0:
                raise ActiveLoanError(f"Student ID {member_id} holds {active} active book(s).")
            self.db.transactions.delete_many({"member_id": member_id, "status": "Returned"})
            self.db.members.delete_one({"id": member_id})
        except self._PyMongoError as exc:
            raise DatabaseError(f"MongoDB delete failed: {exc}") from exc

    # ---- Transactions ----

    def count_active_loans_for_member(self, member_id: int) -> int:
        try:
            return int(self.db.transactions.count_documents({"member_id": member_id, "status": "Issued"}))
        except self._PyMongoError as exc:
            raise DatabaseError(f"MongoDB count failed: {exc}") from exc

    def has_active_loan(self, book_id: int, member_id: int) -> bool:
        try:
            return self.db.transactions.find_one({"book_id": book_id, "member_id": member_id, "status": "Issued"}) is not None
        except self._PyMongoError as exc:
            raise DatabaseError(f"MongoDB lookup failed: {exc}") from exc

    def create_issue_transaction(
        self, book_id: int, member_id: int, issue_date: str, due_date: str
    ) -> Transaction:
        try:
            updated = self.db.books.find_one_and_update(
                {"id": book_id, "available_copies": {"$gt": 0}},
                {"$inc": {"available_copies": -1}},
                return_document=self._ReturnDocument.AFTER,
            )
            if updated is None:
                raise BookNotAvailableError(f"Book ID {book_id} has no available copies.")

            txn_doc = {
                "id": self._next_id("transactions"),
                "book_id": book_id,
                "member_id": member_id,
                "issue_date": issue_date,
                "due_date": due_date,
                "return_date": None,
                "status": "Issued",
                "fine_amount": 0.0,
            }
            try:
                self.db.transactions.insert_one(txn_doc)
            except self._PyMongoError:
                self.db.books.update_one({"id": book_id}, {"$inc": {"available_copies": 1}})
                raise
            return self._hydrate_transactions([txn_doc])[0]
        except self._PyMongoError as exc:
            raise DatabaseError(f"MongoDB issue transaction failed: {exc}") from exc

    def complete_return_transaction(
        self, transaction_id: int, return_date: str, fine_amount: float
    ) -> Transaction:
        try:
            existing = self.db.transactions.find_one({"id": transaction_id})
            if existing is None:
                raise RecordNotFoundError(f"Transaction ID {transaction_id} not found.")
            if existing["status"] != "Issued":
                raise BookNotAvailableError(f"Transaction ID {transaction_id} is already returned.")

            updated = self.db.transactions.find_one_and_update(
                {"id": transaction_id, "status": "Issued"},
                {"$set": {"status": "Returned", "return_date": return_date, "fine_amount": float(fine_amount)}},
                return_document=self._ReturnDocument.AFTER,
            )
            if updated is None:
                raise BookNotAvailableError(f"Transaction ID {transaction_id} is already returned.")

            self.db.books.update_one({"id": int(updated["book_id"])}, {"$inc": {"available_copies": 1}})
            return self._hydrate_transactions([updated])[0]
        except self._PyMongoError as exc:
            raise DatabaseError(f"MongoDB return transaction failed: {exc}") from exc

    def get_transaction_by_id(self, transaction_id: int) -> Transaction:
        try:
            doc = self.db.transactions.find_one({"id": transaction_id})
        except self._PyMongoError as exc:
            raise DatabaseError(f"MongoDB lookup failed: {exc}") from exc
        if doc is None:
            raise RecordNotFoundError(f"Transaction ID {transaction_id} not found.")
        return self._hydrate_transactions([doc])[0]

    def get_transactions(
        self,
        status: Optional[str] = None,
        member_id: Optional[int] = None,
        limit: int = 500,
    ) -> List[Transaction]:
        query: Dict[str, Any] = {}
        if status:
            query["status"] = status
        if member_id is not None:
            query["member_id"] = member_id
        try:
            docs = list(self.db.transactions.find(query).sort("id", -1).limit(limit))
        except self._PyMongoError as exc:
            raise DatabaseError(f"MongoDB query failed: {exc}") from exc
        return self._hydrate_transactions(docs)

    def get_raw_metrics(self) -> Dict[str, Any]:
        try:
            book_agg = list(
                self.db.books.aggregate(
                    [
                        {
                            "$group": {
                                "_id": None,
                                "unique_titles": {"$sum": 1},
                                "total_copies": {"$sum": "$total_copies"},
                                "available_copies": {"$sum": "$available_copies"},
                            }
                        }
                    ]
                )
            )
            book_stats = book_agg[0] if book_agg else {"unique_titles": 0, "total_copies": 0, "available_copies": 0}
            total_members = self.db.members.count_documents({})
            active_loans = self.db.transactions.count_documents({"status": "Issued"})
            fine_agg = list(
                self.db.transactions.aggregate(
                    [
                        {"$match": {"status": "Returned"}},
                        {"$group": {"_id": None, "total_fines": {"$sum": "$fine_amount"}}},
                    ]
                )
            )
            total_fines = fine_agg[0]["total_fines"] if fine_agg else 0.0
        except self._PyMongoError as exc:
            raise DatabaseError(f"MongoDB aggregation failed: {exc}") from exc

        return {
            "unique_titles": int(book_stats["unique_titles"]),
            "total_copies": int(book_stats["total_copies"]),
            "available_copies": int(book_stats["available_copies"]),
            "total_members": int(total_members),
            "active_loans": int(active_loans),
            "total_fines_collected": round(float(total_fines), 2),
        }
