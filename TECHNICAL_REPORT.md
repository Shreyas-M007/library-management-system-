# Technical Report: Library Management System

**Course:** Advanced Python Programming – Real-World Mini-Project  
**Repository:** [README.md](README.md)

> **Submission Details**  
> - **Student Name(s) / USN:** `[Add Team Member Names & USNs]`  
> - **Department & Semester:** `[Department, Semester]`  
> - **Faculty Guide:** `[Faculty Name]`  
> - **Academic Year:** `2026–2027`

---

## 1. Problem Statement and Project Objectives

### 1.1 Problem Statement
Manual library registers fail to track real-time copy availability, enforce borrowing quotas, separate student access from staff administration, or compute overdue fines accurately. Mistakes such as negative stock, unreturned-book deletions, and duplicate ISBNs corrupt inventory records.

### 1.2 Project Objectives
1. Build a modular **Library Management System** in Python supporting **MongoDB (NoSQL)** via `pymongo` with automatic local **SQLite** (`library.db`) fallback and clear separation between data models, persistence, business rules, and user interfaces.
2. Enforce **role-based access** separating **Librarian** administration from **Student** self-service.
3. Validate all inputs, protect credentials with SHA-256 hashing, enforce foreign-key integrity, and handle errors through custom exceptions.
4. Provide a realistic catalog database (`120` titles, `507` copies, `30` students, `30` historical/active loans) and verify correctness with automated `unittest` cases.

### 1.3 Scope and Expected Functionality
| Portal | Capabilities |
| :--- | :--- |
| **Librarian Portal** | Authenticate with username/password; view inventory/overdue/fine metrics; add, search, filter by category, update copies, and delete books; register, search, and delete students; issue and return books; export CSV reports. |
| **Student Portal** | Authenticate with ID/email and PIN or self-register; view personal quota (`max 3`), active loans, and pending fines; search/filter books; borrow available books for self; return own books; inspect personal borrowing history. |

### 1.4 Inputs and Expected Outputs
| Operation | Required Inputs | Validation / Constraints | Expected Output |
| :--- | :--- | :--- | :--- |
| **Authentication** | Username + password or Student ID/email + PIN | Non-empty strings; matching SHA-256 digest | `UserSession` (`librarian` or `student`) or `AuthenticationError`. |
| **Add Book** | `title`, `author`, `isbn`, `category`, `total_copies` | Librarian role; 10/13-digit unique ISBN; `copies >= 1` | Persisted `Book` (`available = total`) or `ValidationError` / `DuplicateRecordError`. |
| **Register Student** | `name`, `email`, `phone`, `pin` | Valid unique email; 7–15 phone digits; 4–20 char PIN | Persisted `Member` with generated Student ID. |
| **Issue / Borrow** | `book_id`, `member_id` | Book available (`> 0`); no duplicate active loan; active loans `< 3`; student matches self | Atomic `Transaction` (`Issued`, `due_date = issue_date + 14 days`), `available_copies -= 1`. |
| **Return Book** | `transaction_id` | Active `'Issued'` loan; student owns loan (if student role); `return_date >= issue_date` | `status = 'Returned'`, `fine_amount = max(0, days_late) * 5.0`, `available_copies += 1`. |

---

## 2. Algorithm and Flowchart

### 2.1 Step-by-Step Algorithms

1. **Portal Authentication & Dispatch:**
   - Initialize `LibraryManager` (`library.db` schema creation/migration).
   - Prompt user for **Librarian Login**, **Student Login**, **Student Registration**, or **Exit**.
   - On valid credentials, store `UserSession` and launch the role-specific loop/tabs.
   - Catch `LibraryError` subclasses gracefully without terminating execution.
2. **Book Issue / Borrow Algorithm:**
   - Parse `book_id` and `member_id` as integers `>= 1`.
   - If `session.is_student` and `session.member_id != member_id`, raise `AuthorizationError`.
   - Fetch book and student records; verify `available_copies > 0`, no duplicate active loan for `(book_id, member_id)`, and `active_loans < 3`.
   - Compute `due_date = issue_date + 14 days`.
   - Atomically decrement `available_copies` and insert `'Issued'` transaction.
3. **Return & Fine Calculation Algorithm:**
   - Fetch transaction by `transaction_id`; verify `status == 'Issued'` and ownership if called by a student.
   - Compute `overdue_days = max(0, (return_date - due_date).days)` and `fine_amount = round(overdue_days * 5.0, 2)`.
   - Atomically mark `'Returned'`, save `return_date` and `fine_amount`, and increment `available_copies`.

### 2.2 Flowcharts

```mermaid
flowchart TD
    A(["Start"]) --> B["Initialize LibraryManager & library.db"]
    B --> C{"Select Portal"}
    C -->|"Librarian"| D["Authenticate Librarian"]
    D -->|"Invalid"| E["AuthenticationError"] --> C
    D -->|"Valid"| F["Librarian Workspace: Books / Students / Issue & Return / CSV"]
    C -->|"Student"| G["Authenticate Student or Register"]
    G -->|"Invalid"| E
    G -->|"Valid"| H["Student Workspace: Dashboard / Search & Borrow / Return & History"]
    H --> I{"Borrow or Return?"}
    I -->|"Borrow"| J["Check Stock > 0 & Quota < 3 & No Duplicate"] --> K["Decrement Stock & Save Issued Txn"] --> H
    I -->|"Return"| L["Check Ownership & Compute Late Fine"] --> M["Increment Stock & Mark Returned"] --> H
    C -->|"Exit"| Z(["End"])
```

```text
[START] -> [Init SQLite DB] -> <Role?>
                                 |-- Librarian -> [Auth] -> [Books / Students / Loans / CSV]
                                 |-- Student   -> [Auth] -> [Quota / Search / Borrow / Return]
                                 |-- Exit      -> [END]
```

---

## 3. System Architecture & Python Program Code

| File | Responsibility | Key Python Concepts |
| :--- | :--- | :--- |
| [exceptions.py](exceptions.py) | Custom error hierarchy (`LibraryError` subclasses) | Class inheritance, explicit exception types |
| [models.py](models.py) | Data models, validation, hashing | `@dataclass`, `@property`, `hashlib.sha256`, `re`, `datetime` |
| [database.py](database.py) | SQLite repository (`LibraryRepository`) | `@contextmanager`, `PRAGMA foreign_keys = ON`, schema migration, parameterized SQL |
| [mongo_repository.py](mongo_repository.py) | MongoDB repository (`MongoLibraryRepository`) | `pymongo`, unique indexes, atomic `$inc` updates, aggregation pipelines, SQLite initial seed |
| [library_manager.py](library_manager.py) | Business logic & RBAC (`LibraryManager`) | Automatic MongoDB/SQLite selection, role guards, quota checks, fine computation, `csv` exports |
| [web_library.py](web_library.py) & [streamlit_app.py](streamlit_app.py) | Streamlit web application ([.streamlit/config.toml](.streamlit/config.toml)) | Session state, `@st.dialog` modals, semantic responsive HTML tables, pagination, CSV downloads |
| [cli_app.py](cli_app.py) | Console interface (`LibraryCLI`) | Menu dispatch dicts, ASCII tables, signal/EOF handling |
| [main.py](main.py) | CustomTkinter desktop GUI | Frame switching, shared grid helper `_populate_grid` |
| [tests/test_library_system.py](tests/test_library_system.py) | Automated test suite | `unittest`, `tempfile`, `unittest.mock.patch` |

---

## 4. Explanation of Application Functionality

- **Production Database ([library.db](library.db)):** Pre-populated with `120` unique books (`507` copies across `10` categories), `30` registered students, `16` returned historical loans (`INR 105.00` collected fines), and `14` active loans (`4` overdue).
- **Librarian Operations:** View 7 real-time metrics, filter books by keyword and category, add/update/delete books (blocked if issued), register/search/delete students (blocked if holding active loans), issue/return any loan, and export CSV reports.
- **Student Operations:** View personal quota (`active / 3`), overdue count, and pending fines; search/filter the catalog; borrow available books for self; return own active loans; view personal borrowing history.

---

## 5. Sample Input and Output

Observed CLI session executed against a copy of `library.db`:

```text
=== LIBRARY MANAGEMENT SYSTEM ===

1. Librarian Login
2. Student Login
3. Register Student
0. Exit
Select (0-3): 1
Username: admin
Password: ********

--- LIBRARIAN: Head Librarian ---
Option: 1
Titles=120 | Total=507 | Available=493 | Students=30 | Active=14 | Overdue=4 | Fines=INR 105.00

Option: 3
Keyword: Clean Code
+----+------------+------------------+---------------+----------------------+-------+-------+
| ID | Title      | Author           | ISBN          | Category             | Total | Avail |
+----+------------+------------------+---------------+----------------------+-------+-------+
| 56 | Clean Code | Robert C. Martin | 9780132350884 | Software Engineering | 6     | 5     |
+----+------------+------------------+---------------+----------------------+-------+-------+

Option: 0

1. Librarian Login
2. Student Login
3. Register Student
0. Exit
Select (0-3): 2
Student ID or Email: 1
PIN: ****

--- STUDENT: Aarav Sharma ---
Option: 1
Borrowed=0/3 | Quota Left=3 | Overdue=0 | Pending Fines=INR 0.00 | Returned=1

Option: 4
Book ID: 1
Borrowed 'Python Crash Course' (Txn #31, Due 2026-12-23).

Option: 5
Transaction ID: 99
[Error] Transaction ID 99 not found.
```

---

## 6. Testing Procedures and Test Results

All `py_compile` checks and `19` `unittest` cases (`TC-01` to `TC-19`) pass in the project virtual environment (`17` SQLite/CLI tests pass and `2` MongoDB tests skip cleanly when run on a minimal stdlib interpreter without `pymongo`).

| ID | Test Case (`tests/test_library_system.py`) | Expected Outcome | Status |
| :--- | :--- | :--- | :--- |
| TC-01 | `test_librarian_and_student_authentication` | Valid credentials return `UserSession`; wrong credentials raise `AuthenticationError` | **PASS** |
| TC-02 | `test_role_based_access_boundaries` | Student blocked from admin actions and other students' loans (`AuthorizationError`) | **PASS** |
| TC-03 | `test_add_and_search_books` | Whitespace/ISBN normalized; search matches author and category | **PASS** |
| TC-04 | `test_book_validation_errors` | Empty title, bad ISBN, 0/negative/string copies raise `ValidationError` | **PASS** |
| TC-05 | `test_duplicate_isbn_raises_error` | Duplicate ISBN raises `DuplicateRecordError` | **PASS** |
| TC-06 | `test_update_book_copies_respects_issued_count` | Blocks reducing total copies below currently issued count | **PASS** |
| TC-07 | `test_register_and_validate_members` | Duplicate email, bad name/email/phone/PIN, whitespace PIN, mismatched Confirm PIN raise expected errors | **PASS** |
| TC-08 | `test_issue_return_and_fine_calculation` | Stock hits 0 (`BookNotAvailableError`), 4 days overdue charges `INR 20.00`, repeat return fails | **PASS** |
| TC-09 | `test_on_time_return_has_zero_fine` | On-time return records `0.0` fine | **PASS** |
| TC-10 | `test_borrow_limits_and_duplicate_active_loan` | Duplicate active book and exceeding `3`-book cap raise `BorrowLimitExceededError` | **PASS** |
| TC-11 | `test_delete_protection_while_active_loan_exists` | Deleting active book/student raises `ActiveLoanError`; succeeds after return | **PASS** |
| TC-12 | `test_nonexistent_records_raise_not_found` | Missing book, student, or transaction ID raises `RecordNotFoundError` | **PASS** |
| TC-13 | `test_persistence_and_csv_exports` | Reopened DB retains state; CSV exports contain header + records | **PASS** |
| TC-14 | `test_schema_migration_from_legacy_database` | Older schema migrates missing columns and hashes default PIN cleanly | **PASS** |
| TC-15 | `test_production_database_integrity` | `library.db` has `>= 100` books, `>= 25` students, consistent available counts | **PASS** |
| TC-16 | `test_cli_librarian_and_student_portals` | Interactive CLI handles invalid options, Librarian CRUD, Student borrow/return, and exit | **PASS** |
| TC-17 | `test_cli_registration_exception_recovery` | Interactive CLI handles mismatched PIN, bad email, duplicate account, and recovers cleanly | **PASS** |
| TC-18 | `test_mongo_seeding_persistence_and_duplicate_checks` | Seeds initial SQLite catalog/members into MongoDB, advances counters, persists across reopens, and rejects duplicate emails | **PASS** |
| TC-19 | `test_mongo_atomic_circulation_fines_and_delete_guards` | Verifies atomic MongoDB stock `$inc` issue/return, fine calculation (`INR 15.00`), and active-loan delete guards | **PASS** |

---

## 7. Errors Encountered and Debugging Techniques

| Error / Issue | Root Cause | Debugging Technique | Resolution |
| :--- | :--- | :--- | :--- |
| Literal `\n` displayed in `main.py` popups | Escaped `\\n` inside string literal | Source audit | Cleaned dialog messages and used `LibraryError` formatting. |
| SQLite connection leaks & disabled foreign keys | Missing `conn.close()` and missing `PRAGMA foreign_keys = ON` | Database lifecycle review | Wrapped DB access in `@contextmanager def connection()`. |
| `ALTER TABLE ADD COLUMN` error on legacy DBs | SQLite rejects non-constant defaults (`date('now')`) in `ALTER TABLE` | Automated migration test (`TC-14`) | Added column with `DEFAULT ''` and backfilled with `UPDATE`. |
| Disappearing alerts in Streamlit | `st.success()` called immediately before `st.rerun()` | Live browser testing | Stored feedback in `st.session_state["flash"]` across reruns. |
| Issuing to nonexistent IDs corrupted stock | Missing member lookup and non-integer guards | Unit test reproduction | Validated integer IDs and verified both records before updating stock. |
| Duplicate starter files & redundant wrappers | Multiple parallel scripts (`simple_*.py`, `simplest_*.py`) and procedural DB wrappers | Codebase cleanup | Consolidated onto a single modular core and removed duplicates. |

---

## 8. Teamwork and Presentation Plan

- **Team Split:** (1) Persistence & DB Schema (`database.py`, `mongo_repository.py`, `library.db`); (2) Validation, Security & Business Logic (`exceptions.py`, `models.py`, `library_manager.py`); (3) Web, CLI & Desktop UIs (`web_library.py`, `cli_app.py`, `main.py`); (4) Testing & Documentation (`tests/test_library_system.py`, `TECHNICAL_REPORT.md`).
- **Live Presentation Flow:** Run `unittest` -> open `web_library.py` -> inspect Librarian dashboard (`120` titles, `30` students, overdue & fines) -> search/add book -> sign out -> log in as Student -> self-borrow and return book.

---

## 9. Conclusion and Future Enhancements

The project delivers a clean, production-structured Library Management System with strict Librarian/Student role isolation, MongoDB (NoSQL) cloud persistence with automatic SQLite fallback over a `120`-book catalog, thorough validation and error handling, and `19/19` passing automated tests. Future enhancements include barcode ISBN scanning, email due-date alerts, waitlist reservations, and multi-branch replication.
