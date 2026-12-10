"""Domain data models, password hashing, and pure input validation helpers."""

from dataclasses import dataclass
from datetime import date, datetime
import hashlib
import re
from typing import Optional

from exceptions import ValidationError

DATE_FORMAT = "%Y-%m-%d"
DEFAULT_LOAN_DAYS = 14
DEFAULT_FINE_PER_DAY = 5.0
MAX_ACTIVE_LOANS_PER_MEMBER = 3
DEFAULT_STUDENT_PIN = "1234"

_EMAIL_PATTERN = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_ISBN_PATTERN = re.compile(r"^(?:\d{10}|\d{13})$")
_NAME_PATTERN = re.compile(r"^[A-Za-z][A-Za-z\s.'-]{1,79}$")


def hash_secret(raw_secret: str) -> str:
    """Return a SHA-256 hex digest for storing PINs and passwords safely."""
    return hashlib.sha256(raw_secret.encode("utf-8")).hexdigest()


def validate_non_empty(value: str, field_name: str) -> str:
    """Return stripped non-empty text or raise ValidationError."""
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field_name} cannot be empty.")
    return " ".join(value.strip().split())


def validate_positive_int(value, field_name: str, minimum: int = 1) -> int:
    """Parse and validate an integer greater than or equal to ``minimum``."""
    if isinstance(value, bool):
        raise ValidationError(f"{field_name} must be a whole number.")
    try:
        parsed = int(str(value).strip())
    except (ValueError, TypeError) as exc:
        raise ValidationError(f"{field_name} must be a valid integer.") from exc

    if parsed < minimum:
        raise ValidationError(f"{field_name} must be at least {minimum}.")
    return parsed


def validate_isbn(raw_isbn: str) -> str:
    """Normalize hyphens/spaces and validate a 10- or 13-digit ISBN."""
    text = validate_non_empty(raw_isbn, "ISBN")
    cleaned = text.replace("-", "").replace(" ", "")
    if not _ISBN_PATTERN.match(cleaned):
        raise ValidationError("ISBN must contain exactly 10 or 13 numeric digits.")
    return cleaned


def validate_email(raw_email: str) -> str:
    """Validate and normalize an email address to lowercase."""
    email = validate_non_empty(raw_email, "Email").lower()
    if not _EMAIL_PATTERN.match(email):
        raise ValidationError("Please enter a valid email address (e.g., user@example.com).")
    return email


def validate_person_name(raw_name: str) -> str:
    """Validate a student or member full name (2-80 alphabetic/name characters)."""
    name = validate_non_empty(raw_name, "Full Name")
    if len(name) < 2 or len(name) > 80:
        raise ValidationError("Full Name must be between 2 and 80 characters.")
    if not _NAME_PATTERN.match(name):
        raise ValidationError("Full Name must start with a letter and contain only letters, spaces, '.', '-', or '''.")
    return name


def validate_phone(raw_phone: str) -> str:
    """Validate a phone number containing 7 to 15 digits."""
    phone = validate_non_empty(raw_phone, "Phone")
    digits = re.sub(r"[\s+\-()]", "", phone)
    if not digits.isdigit() or not (7 <= len(digits) <= 15):
        raise ValidationError("Phone number must contain between 7 and 15 digits.")
    if len(set(digits)) == 1:
        raise ValidationError("Please enter a valid phone number.")
    return phone


def validate_pin(raw_pin: str) -> str:
    """Validate a 4- to 20-character PIN with no whitespace."""
    if not isinstance(raw_pin, str) or not raw_pin:
        raise ValidationError("PIN cannot be empty.")
    if any(ch.isspace() for ch in raw_pin):
        raise ValidationError("PIN cannot contain spaces or whitespace.")
    if len(raw_pin) < 4 or len(raw_pin) > 20:
        raise ValidationError("PIN must be between 4 and 20 characters.")
    return raw_pin


def parse_iso_date(date_text: Optional[str]) -> Optional[date]:
    """Parse a YYYY-MM-DD string into a ``date`` object."""
    if not date_text:
        return None
    return datetime.strptime(date_text, DATE_FORMAT).date()


@dataclass
class UserSession:
    """Represents the authenticated portal session (Librarian or Student)."""

    role: str  # "librarian" or "student"
    username: str
    display_name: str
    member_id: Optional[int] = None

    @property
    def is_librarian(self) -> bool:
        return self.role == "librarian"

    @property
    def is_student(self) -> bool:
        return self.role == "student"


@dataclass
class Book:
    """Represents a book title in the library catalog."""

    id: int
    title: str
    author: str
    isbn: str
    category: str
    total_copies: int
    available_copies: int

    @property
    def is_available(self) -> bool:
        """Return True when at least one copy can be borrowed."""
        return self.available_copies > 0

    @property
    def issued_copies(self) -> int:
        """Return the number of copies currently on loan."""
        return max(0, self.total_copies - self.available_copies)


@dataclass
class Member:
    """Represents a registered student/library member."""

    id: int
    name: str
    email: str
    phone: str
    joined_date: str


@dataclass
class Transaction:
    """Represents a book borrowing/returning record."""

    id: int
    book_id: int
    member_id: int
    book_title: str
    member_name: str
    issue_date: str
    due_date: str
    return_date: Optional[str]
    status: str
    fine_amount: float = 0.0

    def calculate_overdue_days(self, as_of: Optional[date] = None) -> int:
        """Return overdue days relative to ``as_of`` (or return_date when returned)."""
        due = parse_iso_date(self.due_date)
        if due is None:
            return 0
        if self.status == "Returned" and self.return_date:
            reference = parse_iso_date(self.return_date) or due
        else:
            reference = as_of or date.today()
        return max(0, (reference - due).days)

    def estimate_fine(
        self,
        fine_per_day: float = DEFAULT_FINE_PER_DAY,
        as_of: Optional[date] = None,
    ) -> float:
        """Return computed or stored late fine for this transaction."""
        if self.status == "Returned":
            return round(float(self.fine_amount), 2)
        return round(self.calculate_overdue_days(as_of=as_of) * fine_per_day, 2)


@dataclass
class LibraryStats:
    """Aggregated library inventory and circulation metrics."""

    unique_titles: int
    total_copies: int
    available_copies: int
    total_members: int
    active_loans: int
    overdue_loans: int
    total_fines_collected: float


@dataclass
class StudentSummary:
    """Personal circulation summary for a logged-in student."""

    member: Member
    active_loans: int
    max_loans: int
    remaining_quota: int
    overdue_loans: int
    pending_fines: float
    total_returned: int
