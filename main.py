"""CustomTkinter desktop GUI with separate Librarian and Student portals."""

import logging
import tkinter.messagebox as messagebox
from typing import Dict, Optional
import customtkinter as ctk

from exceptions import (
    AuthenticationError,
    DatabaseError,
    DuplicateRecordError,
    LibraryError,
    ValidationError,
)
from library_manager import LibraryManager
from models import UserSession

logger = logging.getLogger(__name__)

ctk.set_appearance_mode("System")
ctk.set_default_color_theme("blue")


class App(ctk.CTk):
    """Main desktop application window."""

    def __init__(self) -> None:
        super().__init__()
        self.manager = LibraryManager()
        self.active_container: Optional[ctk.CTkFrame] = None

        self.title("Library Management System")
        self.geometry("1180x740")
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self.show_login()

    def _set_container(self, frame: ctk.CTkFrame) -> None:
        if self.active_container is not None:
            self.active_container.destroy()
        self.active_container = frame
        self.active_container.grid(row=0, column=0, sticky="nsew")

    def show_login(self) -> None:
        self._set_container(LoginFrame(self, self.manager, self.show_workspace))

    def show_workspace(self, session: UserSession) -> None:
        self._set_container(WorkspaceFrame(self, self.manager, session, self.show_login))


class LoginFrame(ctk.CTkFrame):
    """Authentication frame for Librarian and Student portals."""

    def __init__(self, parent, manager: LibraryManager, on_login) -> None:
        super().__init__(parent)
        self.manager = manager
        self.on_login = on_login
        self.grid_columnconfigure((0, 1), weight=1)
        self.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(self, text="Library Management System", font=ctk.CTkFont(size=28, weight="bold")).grid(
            row=0, column=0, columnspan=2, pady=(30, 15)
        )

        lib_card = ctk.CTkFrame(self, corner_radius=12)
        lib_card.grid(row=1, column=0, sticky="nsew", padx=25, pady=25)
        ctk.CTkLabel(lib_card, text="Librarian", font=ctk.CTkFont(size=22, weight="bold")).pack(pady=(30, 15))
        self.lib_user = ctk.CTkEntry(lib_card, placeholder_text="Username", width=260)
        self.lib_user.pack(pady=8)
        self.lib_pass = ctk.CTkEntry(lib_card, placeholder_text="Password", show="*", width=260)
        self.lib_pass.pack(pady=8)
        ctk.CTkButton(lib_card, text="Sign In", width=260, command=self.login_librarian).pack(pady=20)

        stu_card = ctk.CTkFrame(self, corner_radius=12)
        stu_card.grid(row=1, column=1, sticky="nsew", padx=25, pady=25)
        ctk.CTkLabel(stu_card, text="Student", font=ctk.CTkFont(size=22, weight="bold")).pack(pady=(20, 8))

        stu_tabs = ctk.CTkTabview(stu_card, width=300, height=340)
        stu_tabs.pack(padx=20, pady=(0, 15), fill="both", expand=True)
        tab_signin = stu_tabs.add("Sign In")
        tab_register = stu_tabs.add("Register")

        self.stu_id = ctk.CTkEntry(tab_signin, placeholder_text="Student ID or Email", width=260)
        self.stu_id.pack(pady=10)
        self.stu_pin = ctk.CTkEntry(tab_signin, placeholder_text="PIN", show="*", width=260)
        self.stu_pin.pack(pady=10)
        ctk.CTkButton(tab_signin, text="Sign In", width=260, command=self.login_student).pack(pady=16)

        self.reg_name = ctk.CTkEntry(tab_register, placeholder_text="Full Name", width=260)
        self.reg_name.pack(pady=6)
        self.reg_email = ctk.CTkEntry(tab_register, placeholder_text="Email", width=260)
        self.reg_email.pack(pady=6)
        self.reg_phone = ctk.CTkEntry(tab_register, placeholder_text="Phone", width=260)
        self.reg_phone.pack(pady=6)
        self.reg_pin = ctk.CTkEntry(tab_register, placeholder_text="PIN", show="*", width=260)
        self.reg_pin.pack(pady=6)
        self.reg_confirm_pin = ctk.CTkEntry(tab_register, placeholder_text="Confirm PIN", show="*", width=260)
        self.reg_confirm_pin.pack(pady=6)
        ctk.CTkButton(tab_register, text="Create Account", width=260, command=self.register_student).pack(pady=12)

    def login_librarian(self) -> None:
        try:
            self.on_login(self.manager.authenticate_librarian(self.lib_user.get(), self.lib_pass.get()))
        except (ValidationError, AuthenticationError) as exc:
            messagebox.showerror("Login Failed", str(exc))
        except LibraryError as exc:
            messagebox.showerror("Login Failed", str(exc))

    def login_student(self) -> None:
        try:
            self.on_login(self.manager.authenticate_student(self.stu_id.get(), self.stu_pin.get()))
        except (ValidationError, AuthenticationError) as exc:
            messagebox.showerror("Login Failed", str(exc))
        except LibraryError as exc:
            messagebox.showerror("Login Failed", str(exc))

    def register_student(self) -> None:
        try:
            pin = self.reg_pin.get()
            member = self.manager.register_member(
                self.reg_name.get(),
                self.reg_email.get(),
                self.reg_phone.get(),
                pin=pin,
                confirm_pin=self.reg_confirm_pin.get(),
            )
            session = self.manager.authenticate_student(member.email, pin)
            messagebox.showinfo("Account Created", f"Welcome, {member.name}! Your Student ID is #{member.id}.")
            self.on_login(session)
        except ValidationError as exc:
            messagebox.showerror("Validation Error", str(exc))
        except DuplicateRecordError as exc:
            messagebox.showerror("Duplicate Account", str(exc))
        except DatabaseError as exc:
            logger.exception("Database error during GUI registration")
            messagebox.showerror("Database Error", str(exc))
        except LibraryError as exc:
            messagebox.showerror("Registration Failed", str(exc))
        except Exception:
            logger.exception("Unexpected error during GUI registration")
            messagebox.showerror("Error", "Unable to complete registration right now.")


class WorkspaceFrame(ctk.CTkFrame):
    """Role-specific sidebar workspace."""

    def __init__(self, parent, manager: LibraryManager, session: UserSession, on_logout) -> None:
        super().__init__(parent, fg_color="transparent")
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)

        sidebar = ctk.CTkFrame(self, width=210, corner_radius=0)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_rowconfigure(6, weight=1)

        role_title = "Librarian" if session.is_librarian else "Student"
        ctk.CTkLabel(sidebar, text=role_title, font=ctk.CTkFont(size=20, weight="bold")).grid(row=0, column=0, padx=20, pady=(20, 4))
        ctk.CTkLabel(sidebar, text=session.display_name, text_color="gray").grid(row=1, column=0, padx=20, pady=(0, 20))

        self.frames: Dict[str, ctk.CTkFrame] = {}
        if session.is_librarian:
            self.frames = {
                "Dashboard": DashboardFrame(self, manager),
                "Books": BooksFrame(self, manager, session),
                "Students": MembersFrame(self, manager, session),
                "Loans": TransactionsFrame(self, manager, session),
            }
            nav = [("Dashboard", "Dashboard"), ("Books", "Books"), ("Students", "Students"), ("Issue / Return", "Loans")]
        else:
            self.frames = {
                "Dashboard": StudentDashboardFrame(self, manager, session),
                "Browse": StudentBrowseFrame(self, manager, session),
                "Return": StudentReturnFrame(self, manager, session),
            }
            nav = [("My Dashboard", "Dashboard"), ("Browse & Borrow", "Browse"), ("Return & History", "Return")]

        for row, (label, key) in enumerate(nav, start=2):
            ctk.CTkButton(sidebar, text=label, command=lambda k=key: self.show_frame(k)).grid(row=row, column=0, padx=20, pady=8)

        ctk.CTkOptionMenu(sidebar, values=["System", "Light", "Dark"], command=ctk.set_appearance_mode).grid(
            row=7, column=0, padx=20, pady=8
        )
        ctk.CTkButton(sidebar, text="Sign Out", fg_color="#d32f2f", hover_color="#b71c1c", command=on_logout).grid(
            row=8, column=0, padx=20, pady=(8, 20)
        )

        for frame in self.frames.values():
            frame.grid(row=0, column=1, sticky="nsew", padx=20, pady=20)
        self.show_frame("Dashboard")

    def show_frame(self, name: str) -> None:
        frame = self.frames[name]
        if hasattr(frame, "refresh_data"):
            frame.refresh_data()
        frame.tkraise()


def _populate_grid(frame: ctk.CTkScrollableFrame, headers, rows, action_builder=None, action_col: int = 0) -> None:
    for w in frame.winfo_children():
        w.destroy()
    for col, h in enumerate(headers):
        ctk.CTkLabel(frame, text=h, font=ctk.CTkFont(weight="bold")).grid(row=0, column=col, padx=5, pady=5, sticky="w")
    for row_idx, values in enumerate(rows, start=1):
        for col, val in enumerate(values):
            ctk.CTkLabel(frame, text=str(val)).grid(row=row_idx, column=col, padx=5, pady=2, sticky="w")
        if action_builder:
            btn = action_builder(row_idx - 1)
            if btn is not None:
                btn.grid(row=row_idx, column=action_col, padx=5, pady=2)


class DashboardFrame(ctk.CTkFrame):
    def __init__(self, parent, manager: LibraryManager) -> None:
        super().__init__(parent, fg_color="transparent")
        self.manager = manager
        self.grid_columnconfigure((0, 1, 2), weight=1)
        self.grid_rowconfigure((1, 2), weight=1)

        ctk.CTkLabel(self, text="Dashboard", font=ctk.CTkFont(size=26, weight="bold")).grid(
            row=0, column=0, columnspan=3, pady=(0, 15), sticky="w"
        )
        self.cards = {
            "total": self._card("Total Copies", 1, 0),
            "avail": self._card("Available Copies", 1, 1),
            "students": self._card("Students", 1, 2),
            "active": self._card("Active Loans", 2, 0),
            "overdue": self._card("Overdue Loans", 2, 1, "#c62828"),
            "fines": self._card("Fines Collected (INR)", 2, 2, "#2e7d32"),
        }

    def _card(self, title: str, row: int, col: int, color: str = "#1f6aa5"):
        box = ctk.CTkFrame(self, corner_radius=12)
        box.grid(row=row, column=col, sticky="nsew", padx=8, pady=8)
        ctk.CTkLabel(box, text=title, font=ctk.CTkFont(size=16)).pack(pady=(18, 4))
        lbl = ctk.CTkLabel(box, text="0", font=ctk.CTkFont(size=34, weight="bold"), text_color=color)
        lbl.pack(pady=(4, 18))
        return lbl

    def refresh_data(self) -> None:
        s = self.manager.get_stats()
        self.cards["total"].configure(text=str(s.total_copies))
        self.cards["avail"].configure(text=str(s.available_copies))
        self.cards["students"].configure(text=str(s.total_members))
        self.cards["active"].configure(text=str(s.active_loans))
        self.cards["overdue"].configure(text=str(s.overdue_loans))
        self.cards["fines"].configure(text=f"{s.total_fines_collected:.2f}")


class BooksFrame(ctk.CTkFrame):
    def __init__(self, parent, manager: LibraryManager, session: UserSession) -> None:
        super().__init__(parent, fg_color="transparent")
        self.manager = manager
        self.session = session
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        ctk.CTkLabel(self, text="Books", font=ctk.CTkFont(size=24, weight="bold")).grid(row=0, column=0, pady=(0, 10), sticky="w")
        form = ctk.CTkFrame(self)
        form.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        form.grid_columnconfigure((0, 1, 2, 3, 4), weight=1)

        self.e_title = ctk.CTkEntry(form, placeholder_text="Title")
        self.e_author = ctk.CTkEntry(form, placeholder_text="Author")
        self.e_isbn = ctk.CTkEntry(form, placeholder_text="ISBN")
        self.e_cat = ctk.CTkEntry(form, placeholder_text="Category")
        self.e_copies = ctk.CTkEntry(form, placeholder_text="Copies")
        for idx, entry in enumerate((self.e_title, self.e_author, self.e_isbn, self.e_cat, self.e_copies)):
            entry.grid(row=0, column=idx, padx=5, pady=8, sticky="ew")
        ctk.CTkButton(form, text="Add", command=self.add_book).grid(row=0, column=5, padx=5, pady=8)

        self.search_entry = ctk.CTkEntry(self, placeholder_text="Search books...")
        self.search_entry.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        self.search_entry.bind("<KeyRelease>", lambda _e: self.refresh_data())

        self.list_frame = ctk.CTkScrollableFrame(self)
        self.list_frame.grid(row=3, column=0, sticky="nsew")
        self.list_frame.grid_columnconfigure((0, 1, 2, 3, 4, 5, 6), weight=1)

    def add_book(self) -> None:
        try:
            self.manager.add_book(
                self.e_title.get(), self.e_author.get(), self.e_isbn.get(),
                self.e_copies.get(), self.e_cat.get().strip() or "General", session=self.session,
            )
            for e in (self.e_title, self.e_author, self.e_isbn, self.e_cat, self.e_copies):
                e.delete(0, "end")
            self.refresh_data()
        except LibraryError as exc:
            messagebox.showerror("Error", str(exc))

    def refresh_data(self) -> None:
        books = self.manager.search_books(self.search_entry.get())
        rows = [[b.id, b.title, b.author, b.isbn, b.category, b.total_copies, b.available_copies] for b in books]
        _populate_grid(
            self.list_frame,
            ["ID", "Title", "Author", "ISBN", "Category", "Total", "Available", "Action"],
            rows,
            lambda i: ctk.CTkButton(
                self.list_frame, text="Delete", width=65, fg_color="#d32f2f", hover_color="#b71c1c",
                command=lambda b_id=books[i].id: self.delete_book(b_id),
            ),
            action_col=7,
        )

    def delete_book(self, book_id: int) -> None:
        try:
            self.manager.delete_book(book_id, session=self.session)
            self.refresh_data()
        except LibraryError as exc:
            messagebox.showerror("Error", str(exc))


class MembersFrame(ctk.CTkFrame):
    def __init__(self, parent, manager: LibraryManager, session: UserSession) -> None:
        super().__init__(parent, fg_color="transparent")
        self.manager = manager
        self.session = session
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        ctk.CTkLabel(self, text="Students", font=ctk.CTkFont(size=24, weight="bold")).grid(row=0, column=0, pady=(0, 10), sticky="w")
        form = ctk.CTkFrame(self)
        form.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        form.grid_columnconfigure((0, 1, 2, 3, 4), weight=1)

        self.e_name = ctk.CTkEntry(form, placeholder_text="Full Name")
        self.e_email = ctk.CTkEntry(form, placeholder_text="Email")
        self.e_phone = ctk.CTkEntry(form, placeholder_text="Phone")
        self.e_pin = ctk.CTkEntry(form, placeholder_text="PIN", show="*")
        self.e_confirm_pin = ctk.CTkEntry(form, placeholder_text="Confirm PIN", show="*")
        for idx, entry in enumerate((self.e_name, self.e_email, self.e_phone, self.e_pin, self.e_confirm_pin)):
            entry.grid(row=0, column=idx, padx=5, pady=8, sticky="ew")
        ctk.CTkButton(form, text="Register", command=self.add_member).grid(row=0, column=5, padx=5, pady=8)

        self.search_entry = ctk.CTkEntry(self, placeholder_text="Search students...")
        self.search_entry.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        self.search_entry.bind("<KeyRelease>", lambda _e: self.refresh_data())

        self.list_frame = ctk.CTkScrollableFrame(self)
        self.list_frame.grid(row=3, column=0, sticky="nsew")
        self.list_frame.grid_columnconfigure((0, 1, 2, 3, 4), weight=1)

    def add_member(self) -> None:
        try:
            self.manager.register_member(
                self.e_name.get(),
                self.e_email.get(),
                self.e_phone.get(),
                pin=self.e_pin.get(),
                confirm_pin=self.e_confirm_pin.get(),
            )
            for e in (self.e_name, self.e_email, self.e_phone, self.e_pin, self.e_confirm_pin):
                e.delete(0, "end")
            self.refresh_data()
        except ValidationError as exc:
            messagebox.showerror("Validation Error", str(exc))
        except DuplicateRecordError as exc:
            messagebox.showerror("Duplicate Account", str(exc))
        except DatabaseError as exc:
            logger.exception("Database error adding student")
            messagebox.showerror("Database Error", str(exc))
        except LibraryError as exc:
            messagebox.showerror("Error", str(exc))
        except Exception:
            logger.exception("Unexpected error adding student")
            messagebox.showerror("Error", "Unable to register student right now.")

    def refresh_data(self) -> None:
        members = self.manager.search_members(self.search_entry.get(), session=self.session)
        rows = [[m.id, m.name, m.email, m.phone, m.joined_date] for m in members]
        _populate_grid(
            self.list_frame,
            ["ID", "Name", "Email", "Phone", "Joined", "Action"],
            rows,
            lambda i: ctk.CTkButton(
                self.list_frame, text="Delete", width=65, fg_color="#d32f2f", hover_color="#b71c1c",
                command=lambda m_id=members[i].id: self.delete_member(m_id),
            ),
            action_col=5,
        )

    def delete_member(self, member_id: int) -> None:
        try:
            self.manager.delete_member(member_id, session=self.session)
            self.refresh_data()
        except LibraryError as exc:
            messagebox.showerror("Error", str(exc))


class TransactionsFrame(ctk.CTkFrame):
    def __init__(self, parent, manager: LibraryManager, session: UserSession) -> None:
        super().__init__(parent, fg_color="transparent")
        self.manager = manager
        self.session = session
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        ctk.CTkLabel(self, text="Issue & Return", font=ctk.CTkFont(size=24, weight="bold")).grid(row=0, column=0, pady=(0, 10), sticky="w")
        form = ctk.CTkFrame(self)
        form.grid(row=1, column=0, sticky="ew", pady=(0, 15))
        form.grid_columnconfigure((0, 1), weight=1)
        self.e_book = ctk.CTkEntry(form, placeholder_text="Book ID")
        self.e_member = ctk.CTkEntry(form, placeholder_text="Student ID")
        self.e_book.grid(row=0, column=0, padx=8, pady=8, sticky="ew")
        self.e_member.grid(row=0, column=1, padx=8, pady=8, sticky="ew")
        ctk.CTkButton(form, text="Issue Book", command=self.issue_book).grid(row=0, column=2, padx=8, pady=8)

        self.list_frame = ctk.CTkScrollableFrame(self)
        self.list_frame.grid(row=2, column=0, sticky="nsew")
        self.list_frame.grid_columnconfigure((0, 1, 2, 3, 4, 5), weight=1)

    def issue_book(self) -> None:
        try:
            txn = self.manager.issue_book(self.e_book.get(), self.e_member.get(), session=self.session)
            self.e_book.delete(0, "end")
            self.e_member.delete(0, "end")
            self.refresh_data()
            messagebox.showinfo("Issued", f"Txn #{txn.id} due {txn.due_date}")
        except LibraryError as exc:
            messagebox.showerror("Error", str(exc))

    def refresh_data(self) -> None:
        txns = self.manager.list_active_loans()
        rows = [[t.id, t.book_title, t.member_name, t.issue_date, t.due_date, f"INR {t.estimate_fine(self.manager.fine_per_day):.2f}"] for t in txns]
        _populate_grid(
            self.list_frame,
            ["Txn ID", "Book", "Student", "Issued", "Due", "Fine", "Action"],
            rows,
            lambda i: ctk.CTkButton(
                self.list_frame, text="Return", width=65, fg_color="#388e3c", hover_color="#1b5e20",
                command=lambda tid=txns[i].id: self.return_book(tid),
            ),
            action_col=6,
        )

    def return_book(self, txn_id: int) -> None:
        try:
            done = self.manager.return_book(txn_id, session=self.session)
            self.refresh_data()
            messagebox.showinfo("Returned", f"Fine: INR {done.fine_amount:.2f}")
        except LibraryError as exc:
            messagebox.showerror("Error", str(exc))


class StudentDashboardFrame(ctk.CTkFrame):
    def __init__(self, parent, manager: LibraryManager, session: UserSession) -> None:
        super().__init__(parent, fg_color="transparent")
        self.manager = manager
        self.session = session
        self.grid_columnconfigure((0, 1, 2, 3), weight=1)
        self.grid_rowconfigure(2, weight=1)

        ctk.CTkLabel(self, text="My Dashboard", font=ctk.CTkFont(size=24, weight="bold")).grid(
            row=0, column=0, columnspan=4, pady=(0, 10), sticky="w"
        )
        self.cards = {
            "borrowed": self._card("Borrowed", 0),
            "quota": self._card("Quota Left", 1),
            "overdue": self._card("Overdue", 2, "#c62828"),
            "fines": self._card("Pending Fines", 3, "#2e7d32"),
        }
        self.list_frame = ctk.CTkScrollableFrame(self)
        self.list_frame.grid(row=2, column=0, columnspan=4, sticky="nsew", pady=(12, 0))
        self.list_frame.grid_columnconfigure((0, 1, 2, 3, 4), weight=1)

    def _card(self, title: str, col: int, color: str = "#1f6aa5"):
        box = ctk.CTkFrame(self, corner_radius=12)
        box.grid(row=1, column=col, sticky="nsew", padx=6, pady=4)
        ctk.CTkLabel(box, text=title, font=ctk.CTkFont(size=15)).pack(pady=(12, 4))
        lbl = ctk.CTkLabel(box, text="0", font=ctk.CTkFont(size=26, weight="bold"), text_color=color)
        lbl.pack(pady=(4, 12))
        return lbl

    def refresh_data(self) -> None:
        assert self.session.member_id is not None
        s = self.manager.get_student_summary(self.session.member_id)
        self.cards["borrowed"].configure(text=f"{s.active_loans} / {s.max_loans}")
        self.cards["quota"].configure(text=str(s.remaining_quota))
        self.cards["overdue"].configure(text=str(s.overdue_loans))
        self.cards["fines"].configure(text=f"INR {s.pending_fines:.2f}")

        txns = self.manager.list_active_loans(member_id=self.session.member_id)
        rows = [[t.id, t.book_title, t.issue_date, t.due_date, f"INR {t.estimate_fine(self.manager.fine_per_day):.2f}"] for t in txns]
        _populate_grid(self.list_frame, ["Txn ID", "Book", "Issued", "Due", "Fine"], rows)


class StudentBrowseFrame(ctk.CTkFrame):
    def __init__(self, parent, manager: LibraryManager, session: UserSession) -> None:
        super().__init__(parent, fg_color="transparent")
        self.manager = manager
        self.session = session
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        ctk.CTkLabel(self, text="Browse & Borrow", font=ctk.CTkFont(size=24, weight="bold")).grid(row=0, column=0, pady=(0, 10), sticky="w")
        self.search_entry = ctk.CTkEntry(self, placeholder_text="Search books...")
        self.search_entry.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        self.search_entry.bind("<KeyRelease>", lambda _e: self.refresh_data())

        self.list_frame = ctk.CTkScrollableFrame(self)
        self.list_frame.grid(row=2, column=0, sticky="nsew")
        self.list_frame.grid_columnconfigure((0, 1, 2, 3, 4), weight=1)

    def refresh_data(self) -> None:
        books = self.manager.search_books(self.search_entry.get())
        rows = [[b.id, b.title, b.author, b.category, b.available_copies] for b in books]
        _populate_grid(
            self.list_frame,
            ["ID", "Title", "Author", "Category", "Available", "Action"],
            rows,
            lambda i: ctk.CTkButton(
                self.list_frame,
                text="Borrow" if books[i].is_available else "Unavailable",
                width=80,
                state="normal" if books[i].is_available else "disabled",
                command=lambda b_id=books[i].id: self.borrow(b_id),
            ),
            action_col=5,
        )

    def borrow(self, book_id: int) -> None:
        assert self.session.member_id is not None
        try:
            txn = self.manager.issue_book(book_id, self.session.member_id, session=self.session)
            self.refresh_data()
            messagebox.showinfo("Borrowed", f"Borrowed '{txn.book_title}' (Due {txn.due_date}).")
        except LibraryError as exc:
            messagebox.showerror("Error", str(exc))


class StudentReturnFrame(ctk.CTkFrame):
    def __init__(self, parent, manager: LibraryManager, session: UserSession) -> None:
        super().__init__(parent, fg_color="transparent")
        self.manager = manager
        self.session = session
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(self, text="Return & History", font=ctk.CTkFont(size=24, weight="bold")).grid(row=0, column=0, pady=(0, 10), sticky="w")
        self.list_frame = ctk.CTkScrollableFrame(self)
        self.list_frame.grid(row=1, column=0, sticky="nsew")
        self.list_frame.grid_columnconfigure((0, 1, 2, 3, 4, 5), weight=1)

    def refresh_data(self) -> None:
        assert self.session.member_id is not None
        txns = self.manager.list_all_transactions(member_id=self.session.member_id)
        rows = [[t.id, t.book_title, t.issue_date, t.due_date, t.status, f"INR {t.estimate_fine(self.manager.fine_per_day):.2f}"] for t in txns]
        _populate_grid(
            self.list_frame,
            ["Txn ID", "Book", "Issued", "Due", "Status", "Fine", "Action"],
            rows,
            lambda i: (
                ctk.CTkButton(
                    self.list_frame, text="Return", width=70, fg_color="#388e3c", hover_color="#1b5e20",
                    command=lambda tid=txns[i].id: self.return_book(tid),
                )
                if txns[i].status == "Issued"
                else None
            ),
            action_col=6,
        )

    def return_book(self, txn_id: int) -> None:
        try:
            done = self.manager.return_book(txn_id, session=self.session)
            self.refresh_data()
            messagebox.showinfo("Returned", f"Fine: INR {done.fine_amount:.2f}")
        except LibraryError as exc:
            messagebox.showerror("Error", str(exc))


if __name__ == "__main__":
    App().mainloop()
