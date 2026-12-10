"""Custom exception hierarchy for the Library Management System."""


class LibraryError(Exception):
    """Base exception for all Library Management System errors."""


class ValidationError(LibraryError):
    """Raised when user-supplied input fails validation rules."""


class AuthenticationError(LibraryError):
    """Raised when librarian or student login credentials are invalid."""


class AuthorizationError(LibraryError):
    """Raised when a user attempts an action outside their role permissions."""


class DuplicateRecordError(LibraryError):
    """Raised when attempting to insert a record with an existing unique field."""


class RecordNotFoundError(LibraryError):
    """Raised when a requested book, member, or transaction does not exist."""


class BookNotAvailableError(LibraryError):
    """Raised when no copies of a requested book are available to borrow."""


class BorrowLimitExceededError(LibraryError):
    """Raised when a member exceeds the active loan limit or repeats a loan."""


class ActiveLoanError(LibraryError):
    """Raised when deleting a book or member that still has active loans."""


class DatabaseError(LibraryError):
    """Raised when an unexpected SQLite database operation error occurs."""
