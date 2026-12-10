"""Menu-driven CLI for Librarian and Student portals."""

import argparse
import logging
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from exceptions import (
    DatabaseError,
    DuplicateRecordError,
    LibraryError,
    ValidationError,
)
from library_manager import LibraryManager
from models import Book, Member, Transaction, UserSession

logging.basicConfig(
    filename="library.log",
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


def print_table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> None:
    if not rows:
        print("  (No records found.)")
        return
    widths = [len(str(h)) for h in headers]
    str_rows = [[str(c) for c in r] for r in rows]
    for row in str_rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))
    line = "+-" + "-+-".join("-" * w for w in widths) + "-+"
    print(line)
    print("| " + " | ".join(str(h).ljust(widths[i]) for i, h in enumerate(headers)) + " |")
    print(line)
    for row in str_rows:
        print("| " + " | ".join(row[i].ljust(widths[i]) for i in range(len(headers))) + " |")
    print(line)


def display_books(books: List[Book]) -> None:
    print_table(
        ["ID", "Title", "Author", "ISBN", "Category", "Total", "Avail"],
        [[b.id, b.title, b.author, b.isbn, b.category, b.total_copies, b.available_copies] for b in books],
    )


def display_members(members: List[Member]) -> None:
    print_table(
        ["ID", "Name", "Email", "Phone", "Joined"],
        [[m.id, m.name, m.email, m.phone, m.joined_date] for m in members],
    )


def display_transactions(txns: List[Transaction], fine_per_day: float) -> None:
    print_table(
        ["Txn ID", "Book", "Student", "Issued", "Due", "Returned", "Status", "Fine (INR)"],
        [
            [
                t.id,
                f"{t.book_title} (#{t.book_id})",
                f"{t.member_name} (#{t.member_id})",
                t.issue_date,
                t.due_date,
                t.return_date or "-",
                t.status,
                f"{t.estimate_fine(fine_per_day):.2f}",
            ]
            for t in txns
        ],
    )


class LibraryCLI:
    """Interactive console application for Librarian and Student roles."""

    def __init__(self, manager: LibraryManager) -> None:
        self.manager = manager
        self.session: Optional[UserSession] = None
        self.librarian_actions: Dict[str, Tuple[str, Callable[[], None]]] = {
            "1": ("Dashboard", self.lib_dashboard),
            "2": ("View Books", self.view_books),
            "3": ("Search Books", self.search_books),
            "4": ("Add Book", self.lib_add_book),
            "5": ("Update Book Copies", self.lib_update_copies),
            "6": ("Delete Book", self.lib_delete_book),
            "7": ("View Students", self.lib_list_members),
            "8": ("Register Student", self.register_student),
            "9": ("Delete Student", self.lib_delete_member),
            "10": ("Issue Book", self.lib_issue_book),
            "11": ("Return Book", self.lib_return_book),
            "12": ("Active & Overdue Loans", self.lib_view_loans),
            "13": ("Export CSV Reports", self.lib_export_csv),
        }
        self.student_actions: Dict[str, Tuple[str, Callable[[], None]]] = {
            "1": ("My Dashboard", self.stu_dashboard),
            "2": ("Browse Books", self.view_books),
            "3": ("Search Books", self.search_books),
            "4": ("Borrow Book", self.stu_borrow),
            "5": ("Return Book", self.stu_return),
            "6": ("My History", self.stu_history),
        }

    def run(self) -> None:
        print("=== LIBRARY MANAGEMENT SYSTEM ===")
        while True:
            print("\n1. Librarian Login\n2. Student Login\n3. Register Student\n0. Exit")
            try:
                choice = input("Select (0-3): ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nGoodbye!")
                break

            if choice == "0":
                print("Goodbye!")
                break
            try:
                if choice == "1":
                    self._login_librarian()
                elif choice == "2":
                    self._login_student()
                elif choice == "3":
                    self.register_student()
                else:
                    print("Invalid option.")
            except LibraryError as exc:
                print(f"[Error] {exc}")
            except (EOFError, KeyboardInterrupt):
                print("\nGoodbye!")
                break

    def _login_librarian(self) -> None:
        self.session = self.manager.authenticate_librarian(input("Username: "), input("Password: "))
        self._role_loop("LIBRARIAN", self.librarian_actions)
        self.session = None

    def _login_student(self) -> None:
        self.session = self.manager.authenticate_student(input("Student ID or Email: "), input("PIN: "))
        self._role_loop("STUDENT", self.student_actions)
        self.session = None

    def _role_loop(self, title: str, menu: Dict[str, Tuple[str, Callable[[], None]]]) -> None:
        while True:
            print(f"\n--- {title}: {self.session.display_name if self.session else ''} ---")
            for k, (label, _) in menu.items():
                print(f"  {k.rjust(2)}. {label}")
            print("   0. Sign Out")
            try:
                choice = input("Option: ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if choice == "0":
                break
            entry = menu.get(choice)
            if not entry:
                print("Invalid option.")
                continue
            try:
                entry[1]()
            except LibraryError as exc:
                print(f"[Error] {exc}")
            except (EOFError, KeyboardInterrupt):
                print("\nCancelled.")

    def view_books(self) -> None:
        display_books(self.manager.list_books())

    def search_books(self) -> None:
        display_books(self.manager.search_books(input("Keyword: ")))

    def register_student(self) -> None:
        try:
            name = input("Full Name: ")
            email = input("Email: ")
            phone = input("Phone: ")
            pin = input("PIN: ")
            confirm_pin = input("Confirm PIN: ")
            member = self.manager.register_member(name, email, phone, pin=pin, confirm_pin=confirm_pin)
            print(f"Registered '{member.name}' (ID={member.id}).")
        except ValidationError as exc:
            print(f"[Validation Error] {exc}")
        except DuplicateRecordError as exc:
            print(f"[Duplicate Account] {exc}")
        except DatabaseError as exc:
            logging.exception("Database error during student registration")
            print(f"[Database Error] {exc}")
        except LibraryError as exc:
            print(f"[Registration Error] {exc}")
        except (EOFError, KeyboardInterrupt):
            print("\nRegistration cancelled.")
        except Exception:
            logging.exception("Unexpected CLI registration error")
            print("[Error] Unable to register right now. Please try again.")

    def lib_dashboard(self) -> None:
        s = self.manager.get_stats()
        print(
            f"Titles={s.unique_titles} | Total={s.total_copies} | Available={s.available_copies} | "
            f"Students={s.total_members} | Active={s.active_loans} | Overdue={s.overdue_loans} | "
            f"Fines=INR {s.total_fines_collected:.2f}"
        )

    def lib_add_book(self) -> None:
        b = self.manager.add_book(
            input("Title: "), input("Author: "), input("ISBN: "), input("Copies: "),
            input("Category [General]: ") or "General", session=self.session,
        )
        print(f"Added '{b.title}' (ID={b.id}).")

    def lib_update_copies(self) -> None:
        b = self.manager.update_book_copies(input("Book ID: "), input("New Total Copies: "), session=self.session)
        print(f"Updated '{b.title}' (Total={b.total_copies}, Avail={b.available_copies}).")

    def lib_delete_book(self) -> None:
        b_id = input("Book ID: ")
        self.manager.delete_book(b_id, session=self.session)
        print(f"Deleted Book ID {b_id}.")

    def lib_list_members(self) -> None:
        display_members(self.manager.list_members(session=self.session))

    def lib_delete_member(self) -> None:
        m_id = input("Student ID: ")
        self.manager.delete_member(m_id, session=self.session)
        print(f"Deleted Student ID {m_id}.")

    def lib_issue_book(self) -> None:
        t = self.manager.issue_book(input("Book ID: "), input("Student ID: "), session=self.session)
        print(f"Issued '{t.book_title}' to {t.member_name} (Txn #{t.id}, Due {t.due_date}).")

    def lib_return_book(self) -> None:
        active = self.manager.list_active_loans()
        display_transactions(active, self.manager.fine_per_day)
        if active:
            done = self.manager.return_book(input("Transaction ID: "), session=self.session)
            print(f"Returned '{done.book_title}' (Fine: INR {done.fine_amount:.2f}).")

    def lib_view_loans(self) -> None:
        print("Active Loans:")
        display_transactions(self.manager.list_active_loans(), self.manager.fine_per_day)
        print("Overdue Loans:")
        display_transactions(self.manager.list_overdue_loans(), self.manager.fine_per_day)

    def lib_export_csv(self) -> None:
        b_path = self.manager.export_books_csv("exports/books_report.csv", session=self.session)
        t_path = self.manager.export_transactions_csv("exports/transactions_report.csv", session=self.session)
        print(f"Exported:\n  {b_path}\n  {t_path}")

    def stu_dashboard(self) -> None:
        assert self.session and self.session.member_id
        s = self.manager.get_student_summary(self.session.member_id)
        print(
            f"Borrowed={s.active_loans}/{s.max_loans} | Quota Left={s.remaining_quota} | "
            f"Overdue={s.overdue_loans} | Pending Fines=INR {s.pending_fines:.2f} | Returned={s.total_returned}"
        )

    def stu_borrow(self) -> None:
        assert self.session and self.session.member_id
        t = self.manager.issue_book(input("Book ID: "), self.session.member_id, session=self.session)
        print(f"Borrowed '{t.book_title}' (Txn #{t.id}, Due {t.due_date}).")

    def stu_return(self) -> None:
        assert self.session and self.session.member_id
        my_active = self.manager.list_active_loans(member_id=self.session.member_id)
        display_transactions(my_active, self.manager.fine_per_day)
        if my_active:
            done = self.manager.return_book(input("Transaction ID: "), session=self.session)
            print(f"Returned '{done.book_title}' (Fine: INR {done.fine_amount:.2f}).")

    def stu_history(self) -> None:
        assert self.session and self.session.member_id
        display_transactions(self.manager.list_all_transactions(member_id=self.session.member_id), self.manager.fine_per_day)


def main() -> None:
    parser = argparse.ArgumentParser(description="Library Management System CLI")
    parser.add_argument("--db", default="library.db", help="Path to SQLite database file")
    args = parser.parse_args()
    LibraryCLI(LibraryManager(db_path=args.db)).run()


if __name__ == "__main__":
    main()
