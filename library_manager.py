"""Business logic and role-based access control for the Library Management System."""

import csv
from datetime import date, timedelta
import logging
import os
from pathlib import Path
import sys
from typing import Any, List, Optional, Tuple

from database import DATABASE_NAME, LibraryRepository
from mongo_repository import MongoLibraryRepository
from exceptions import (
    AuthenticationError,
    AuthorizationError,
    BookNotAvailableError,
    BorrowLimitExceededError,
    ValidationError,
)
from models import (
    DATE_FORMAT,
    DEFAULT_FINE_PER_DAY,
    DEFAULT_LOAN_DAYS,
    DEFAULT_STUDENT_PIN,
    MAX_ACTIVE_LOANS_PER_MEMBER,
    Book,
    LibraryStats,
    Member,
    StudentSummary,
    Transaction,
    UserSession,
    hash_secret,
    parse_iso_date,
    validate_email,
    validate_isbn,
    validate_non_empty,
    validate_person_name,
    validate_phone,
    validate_pin,
    validate_positive_int,
)

logger = logging.getLogger(__name__)


def _resolve_mongo_settings() -> Tuple[Optional[str], str]:
    """Read MONGODB_URI and optional MONGODB_DB from env or active Streamlit secrets."""
    uri = os.getenv("MONGODB_URI", "").strip()
    db_name = os.getenv("MONGODB_DB", "library_management").strip() or "library_management"

    if not uri and "streamlit" in sys.modules:
        try:
            st = sys.modules["streamlit"]
            if hasattr(st, "runtime") and st.runtime.exists():
                uri = str(st.secrets.get("MONGODB_URI", "")).strip()
                db_name = str(st.secrets.get("MONGODB_DB", db_name)).strip() or db_name
        except Exception:
            pass

    return (uri or None), db_name


class LibraryManager:
    """Service layer handling authentication, validation, circulation, and reporting."""

    def __init__(
        self,
        db_path: str = DATABASE_NAME,
        loan_days: int = DEFAULT_LOAN_DAYS,
        fine_per_day: float = DEFAULT_FINE_PER_DAY,
        max_active_loans: int = MAX_ACTIVE_LOANS_PER_MEMBER,
        mongo_uri: Optional[str] = None,
        mongo_db_name: Optional[str] = None,
        mongo_client: Any = None,
    ) -> None:
        if mongo_uri is not None or mongo_client is not None:
            self.repo: Any = MongoLibraryRepository(
                uri=mongo_uri or "mongodb://localhost:27017",
                db_name=mongo_db_name or "library_management",
                seed_sqlite_path=DATABASE_NAME if db_path == DATABASE_NAME else None,
                client=mongo_client,
            )
        elif db_path == DATABASE_NAME:
            env_uri, env_db = _resolve_mongo_settings()
            if env_uri:
                self.repo = MongoLibraryRepository(
                    uri=env_uri,
                    db_name=mongo_db_name or env_db,
                    seed_sqlite_path=DATABASE_NAME,
                )
            else:
                self.repo = LibraryRepository(db_path=db_path)
        else:
            self.repo = LibraryRepository(db_path=db_path)

        self.storage_backend: str = getattr(self.repo, "backend_name", "SQLite")
        self.loan_days = loan_days
        self.fine_per_day = fine_per_day
        self.max_active_loans = max_active_loans

    # ---- Authentication & Authorization ----

    def authenticate_librarian(self, username: str, password: str) -> UserSession:
        clean_user = validate_non_empty(username, "Username").lower()
        clean_pass = validate_non_empty(password, "Password")
        found = self.repo.find_librarian(clean_user, hash_secret(clean_pass))
        if found is None:
            raise AuthenticationError("Invalid librarian credentials.")
        uname, display_name = found
        return UserSession(role="librarian", username=uname, display_name=display_name)

    def authenticate_student(self, identifier: str, pin: str) -> UserSession:
        clean_id = validate_non_empty(identifier, "Student ID or Email").lower()
        clean_pin = validate_non_empty(pin, "PIN")
        member = self.repo.find_member_for_login(clean_id, hash_secret(clean_pin))
        if member is None:
            raise AuthenticationError("Invalid student ID/email or PIN.")
        return UserSession(role="student", username=member.email, display_name=member.name, member_id=member.id)

    @staticmethod
    def _require_librarian(session: Optional[UserSession]) -> None:
        if session is not None and not session.is_librarian:
            raise AuthorizationError("Librarian access required.")

    # ---- Books ----

    def add_book(
        self,
        title: str,
        author: str,
        isbn: str,
        total_copies: int,
        category: str = "General",
        session: Optional[UserSession] = None,
    ) -> Book:
        self._require_librarian(session)
        return self.repo.insert_book(
            title=validate_non_empty(title, "Title"),
            author=validate_non_empty(author, "Author"),
            isbn=validate_isbn(isbn),
            total_copies=validate_positive_int(total_copies, "Copies"),
            category=validate_non_empty(category or "General", "Category"),
        )

    def update_book_copies(
        self,
        book_id: int,
        new_total_copies: int,
        session: Optional[UserSession] = None,
    ) -> Book:
        self._require_librarian(session)
        b_id = validate_positive_int(book_id, "Book ID")
        new_total = validate_positive_int(new_total_copies, "Copies")
        book = self.repo.get_book_by_id(b_id)
        if new_total < book.issued_copies:
            raise ValidationError(f"Copies cannot be below issued count ({book.issued_copies}).")
        return self.repo.update_book_copies(b_id, new_total, new_total - book.issued_copies)

    def get_book(self, book_id: int) -> Book:
        return self.repo.get_book_by_id(validate_positive_int(book_id, "Book ID"))

    def list_books(self) -> List[Book]:
        return self.repo.get_all_books()

    def search_books(self, query: str) -> List[Book]:
        cleaned = query.strip()
        return self.repo.search_books(cleaned) if cleaned else self.list_books()

    def delete_book(self, book_id: int, session: Optional[UserSession] = None) -> None:
        self._require_librarian(session)
        self.repo.delete_book(validate_positive_int(book_id, "Book ID"))

    # ---- Members ----

    def register_member(
        self,
        name: str,
        email: str,
        phone: str,
        pin: str = DEFAULT_STUDENT_PIN,
        confirm_pin: Optional[str] = None,
        joined_date: Optional[date] = None,
    ) -> Member:
        """Validate student details, confirm PIN match, and persist new account."""
        clean_name = validate_person_name(name)
        clean_email = validate_email(email)
        clean_phone = validate_phone(phone)
        clean_pin = validate_pin(pin)
        if confirm_pin is not None and clean_pin != confirm_pin:
            raise ValidationError("PIN and Confirm PIN do not match.")
        return self.repo.insert_member(
            name=clean_name,
            email=clean_email,
            phone=clean_phone,
            joined_date=(joined_date or date.today()).strftime(DATE_FORMAT),
            pin_hash=hash_secret(clean_pin),
        )

    def get_member(self, member_id: int) -> Member:
        return self.repo.get_member_by_id(validate_positive_int(member_id, "Student ID"))

    def list_members(self, session: Optional[UserSession] = None) -> List[Member]:
        self._require_librarian(session)
        return self.repo.get_all_members()

    def search_members(self, query: str, session: Optional[UserSession] = None) -> List[Member]:
        self._require_librarian(session)
        cleaned = query.strip()
        return self.repo.search_members(cleaned) if cleaned else self.list_members(session=session)

    def delete_member(self, member_id: int, session: Optional[UserSession] = None) -> None:
        self._require_librarian(session)
        self.repo.delete_member(validate_positive_int(member_id, "Student ID"))

    # ---- Circulation ----

    def issue_book(
        self,
        book_id: int,
        member_id: int,
        issue_date: Optional[date] = None,
        session: Optional[UserSession] = None,
    ) -> Transaction:
        b_id = validate_positive_int(book_id, "Book ID")
        m_id = validate_positive_int(member_id, "Student ID")

        if session is not None and session.is_student and session.member_id != m_id:
            raise AuthorizationError("Students can only borrow for their own account.")

        book = self.repo.get_book_by_id(b_id)
        member = self.repo.get_member_by_id(m_id)

        if not book.is_available:
            raise BookNotAvailableError(f"'{book.title}' is out of stock.")
        if self.repo.has_active_loan(book.id, member.id):
            raise BorrowLimitExceededError(f"{member.name} already holds '{book.title}'.")
        if self.repo.count_active_loans_for_member(member.id) >= self.max_active_loans:
            raise BorrowLimitExceededError(f"Maximum limit of {self.max_active_loans} active books reached.")

        issue_dt = issue_date or date.today()
        due_dt = issue_dt + timedelta(days=self.loan_days)
        return self.repo.create_issue_transaction(
            book_id=book.id,
            member_id=member.id,
            issue_date=issue_dt.strftime(DATE_FORMAT),
            due_date=due_dt.strftime(DATE_FORMAT),
        )

    def return_book(
        self,
        transaction_id: int,
        return_date: Optional[date] = None,
        session: Optional[UserSession] = None,
    ) -> Transaction:
        t_id = validate_positive_int(transaction_id, "Transaction ID")
        txn = self.repo.get_transaction_by_id(t_id)

        if session is not None and session.is_student and session.member_id != txn.member_id:
            raise AuthorizationError("Students can only return their own books.")
        if txn.status != "Issued":
            raise ValidationError(f"Transaction ID {t_id} is already returned.")

        return_dt = return_date or date.today()
        issue_dt = parse_iso_date(txn.issue_date)
        if issue_dt and return_dt < issue_dt:
            raise ValidationError("Return date cannot precede issue date.")

        fine = txn.estimate_fine(fine_per_day=self.fine_per_day, as_of=return_dt)
        return self.repo.complete_return_transaction(t_id, return_dt.strftime(DATE_FORMAT), fine)

    def list_active_loans(self, member_id: Optional[int] = None) -> List[Transaction]:
        return self.repo.get_transactions(status="Issued", member_id=member_id)

    def list_overdue_loans(
        self,
        as_of: Optional[date] = None,
        member_id: Optional[int] = None,
    ) -> List[Transaction]:
        ref = as_of or date.today()
        return [t for t in self.list_active_loans(member_id=member_id) if t.calculate_overdue_days(as_of=ref) > 0]

    def list_all_transactions(self, limit: int = 500, member_id: Optional[int] = None) -> List[Transaction]:
        return self.repo.get_transactions(status=None, member_id=member_id, limit=limit)

    def get_stats(self, as_of: Optional[date] = None) -> LibraryStats:
        raw = self.repo.get_raw_metrics()
        return LibraryStats(
            unique_titles=raw["unique_titles"],
            total_copies=raw["total_copies"],
            available_copies=raw["available_copies"],
            total_members=raw["total_members"],
            active_loans=raw["active_loans"],
            overdue_loans=len(self.list_overdue_loans(as_of=as_of)),
            total_fines_collected=raw["total_fines_collected"],
        )

    def get_student_summary(self, member_id: int, as_of: Optional[date] = None) -> StudentSummary:
        m_id = validate_positive_int(member_id, "Student ID")
        member = self.repo.get_member_by_id(m_id)
        txns = self.repo.get_transactions(member_id=m_id, limit=500)
        active = [t for t in txns if t.status == "Issued"]
        returned = [t for t in txns if t.status == "Returned"]
        ref = as_of or date.today()
        overdue = [t for t in active if t.calculate_overdue_days(as_of=ref) > 0]
        pending_fines = round(sum(t.estimate_fine(self.fine_per_day, as_of=ref) for t in active), 2)
        return StudentSummary(
            member=member,
            active_loans=len(active),
            max_loans=self.max_active_loans,
            remaining_quota=max(0, self.max_active_loans - len(active)),
            overdue_loans=len(overdue),
            pending_fines=pending_fines,
            total_returned=len(returned),
        )

    # ---- CSV Export ----

    def export_books_csv(self, output_path: str, session: Optional[UserSession] = None) -> str:
        self._require_librarian(session)
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["ID", "Title", "Author", "ISBN", "Category", "Total", "Available"])
            for b in self.list_books():
                writer.writerow([b.id, b.title, b.author, b.isbn, b.category, b.total_copies, b.available_copies])
        return str(path.resolve())

    def export_transactions_csv(self, output_path: str, session: Optional[UserSession] = None) -> str:
        self._require_librarian(session)
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["Txn ID", "Book ID", "Title", "Student ID", "Student", "Issued", "Due", "Returned", "Status", "Fine"])
            for t in self.list_all_transactions(limit=1000):
                writer.writerow([t.id, t.book_id, t.book_title, t.member_id, t.member_name, t.issue_date, t.due_date, t.return_date or "", t.status, f"{t.fine_amount:.2f}"])
        return str(path.resolve())
