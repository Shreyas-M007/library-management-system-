"""Streamlit web application with separate Librarian and Student portals."""

import csv
import html
import io
import logging
from typing import List, Optional, Tuple
import streamlit as st

from exceptions import (
    AuthenticationError,
    DatabaseError,
    DuplicateRecordError,
    LibraryError,
    ValidationError,
)
from library_manager import LibraryManager, _resolve_mongo_settings
from models import Book, Member, Transaction, UserSession

PAGE_SIZE = 15
logger = logging.getLogger(__name__)


def inject_styles() -> None:
    """Apply cohesive editorial design tokens and responsive table styling."""
    st.markdown(
        """
        <style>
        :root {
            --bg-page: #F7F5F0;
            --bg-surface: #FFFFFF;
            --bg-subtle: #F2EFE8;
            --ink-primary: #171C22;
            --ink-secondary: #525A65;
            --accent: #1D3E63;
            --accent-tint: #EBF0F6;
            --border-card: #DCD6CA;
            --border-input: #8A8375;
            --warn-ink: #9A3412;
            --warn-bg: #FEF3C7;
            --ok-ink: #166534;
            --ok-bg: #DCFCE7;
            --radius: 8px;
        }

        .stApp {
            background-color: var(--bg-page);
            color: var(--ink-primary);
            color-scheme: light;
        }

        header[data-testid="stHeader"],
        [data-testid="stToolbar"],
        [data-testid="stHeaderActionElements"],
        [data-testid="stDecoration"],
        [data-testid="stDeployButton"],
        [data-testid="stAppDeployButton"],
        [data-testid="InputInstructions"],
        #MainMenu,
        footer {
            display: none !important;
        }

        .block-container {
            padding-top: 1.75rem;
            padding-bottom: 3rem;
            max-width: 1180px;
        }

        .lms-title {
            font-family: Georgia, "Times New Roman", serif;
            font-size: clamp(1.35rem, 1.1rem + 0.75vw, 1.8rem);
            font-weight: 700;
            letter-spacing: -0.02em;
            color: var(--ink-primary);
            margin: 0;
            line-height: 1.15;
        }

        .lms-login-header {
            text-align: center;
            max-width: 760px;
            margin: 1.5rem auto 1.15rem auto;
            padding-bottom: 0.9rem;
            border-bottom: 1px solid var(--border-card);
        }

        .lms-login-header .lms-title {
            font-size: clamp(1.85rem, 1.35rem + 1.5vw, 3.05rem);
            line-height: 1.08;
            text-align: center;
        }

        .lms-login-line2 {
            display: inline-block;
            white-space: nowrap;
        }

        .lms-header-identity {
            display: flex;
            justify-content: flex-end;
            align-items: center;
            min-height: 40px;
            color: var(--ink-secondary);
            font-size: 0.875rem;
            font-weight: 500;
            white-space: nowrap;
        }

        .lms-header-identity strong {
            color: var(--ink-primary);
            font-weight: 600;
        }

        .lms-divider {
            margin: 0.65rem 0 1rem 0;
            border: none;
            border-top: 1px solid var(--border-card);
        }

        .lms-summary-bar {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
            background: var(--bg-surface);
            border: 1px solid var(--border-card);
            border-radius: var(--radius);
            margin: 0.25rem 0 1.25rem 0;
            overflow: hidden;
        }

        .lms-summary-cell {
            padding: 0.95rem 1.2rem;
            border-right: 1px solid var(--border-card);
        }

        .lms-summary-cell:last-child {
            border-right: none;
        }

        .lms-summary-label {
            font-size: 0.75rem;
            font-weight: 600;
            color: var(--ink-secondary);
            margin-bottom: 0.3rem;
        }

        .lms-summary-val {
            font-size: 1.45rem;
            font-weight: 700;
            font-variant-numeric: tabular-nums;
            color: var(--ink-primary);
            line-height: 1.15;
        }

        .lms-summary-note {
            margin-top: 0.25rem;
            font-size: 0.78rem;
            color: var(--ink-secondary);
        }

        .lms-summary-note-warn {
            color: var(--warn-ink);
            font-weight: 600;
        }

        .lms-table-wrap {
            background: var(--bg-surface);
            border: 1px solid var(--border-card);
            border-radius: var(--radius);
            overflow-x: auto;
            max-block-size: min(560px, 72dvh);
            container-type: inline-size;
        }

        .lms-table {
            width: 100%;
            border-collapse: separate;
            border-spacing: 0;
            font-size: 0.875rem;
            line-height: 1.4;
            color: var(--ink-primary);
        }

        .lms-table thead th {
            position: sticky;
            inset-block-start: 0;
            z-index: 1;
            background: var(--bg-subtle);
            color: var(--ink-secondary);
            font-size: 0.74rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            text-align: left;
            padding: 0.7rem 0.9rem;
            border-bottom: 1px solid var(--border-card);
            white-space: nowrap;
        }

        .lms-table tbody td {
            padding: 0.72rem 0.9rem;
            border-bottom: 1px solid #ECE8DF;
            vertical-align: middle;
        }

        .lms-table tbody tr:last-child td {
            border-bottom: none;
        }

        .lms-table tbody tr:hover td {
            background-color: #FAF8F3;
        }

        .lms-cell-primary {
            font-weight: 600;
            color: var(--ink-primary);
        }

        .lms-cell-sub {
            font-size: 0.78rem;
            color: var(--ink-secondary);
            margin-top: 0.1rem;
        }

        .lms-num {
            font-variant-numeric: tabular-nums;
            white-space: nowrap;
        }

        .lms-mono {
            font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
            font-size: 0.8rem;
            color: var(--ink-secondary);
            white-space: nowrap;
        }

        .lms-status {
            display: inline-block;
            padding: 0.14rem 0.52rem;
            border-radius: 4px;
            font-size: 0.74rem;
            font-weight: 600;
            white-space: nowrap;
        }

        .lms-status-ok {
            background: var(--ok-bg);
            color: var(--ok-ink);
        }

        .lms-status-warn {
            background: var(--warn-bg);
            color: var(--warn-ink);
        }

        .lms-status-neutral {
            background: var(--bg-subtle);
            color: var(--ink-secondary);
        }

        .lms-empty {
            background: var(--bg-surface);
            border: 1px solid var(--border-card);
            border-radius: var(--radius);
            padding: 2rem 1.25rem;
            text-align: center;
            color: var(--ink-secondary);
            font-size: 0.9rem;
        }

        .lms-page-info {
            display: flex;
            align-items: center;
            min-height: 38px;
            font-size: 0.82rem;
            color: var(--ink-secondary);
            font-variant-numeric: tabular-nums;
        }

        .stTextInput input,
        .stNumberInput input,
        [data-baseweb="select"] > div {
            background-color: var(--bg-surface) !important;
            border-color: var(--border-input) !important;
            color: var(--ink-primary) !important;
        }

        [data-testid="stForm"] {
            background: var(--bg-surface);
            border: 1px solid var(--border-card);
            border-radius: var(--radius);
            padding: 1.1rem;
        }

        .stButton > button,
        .stDownloadButton > button,
        [data-testid="stFormSubmitButton"] > button {
            border-radius: 6px;
            font-weight: 600;
        }

        @container (width < 640px) {
            .lms-table thead {
                display: none;
            }
            .lms-table,
            .lms-table tbody,
            .lms-table tr,
            .lms-table td {
                display: block;
                width: 100%;
            }
            .lms-table tbody tr {
                border-bottom: 1px solid var(--border-card);
                padding: 0.5rem 0;
            }
            .lms-table tbody td {
                border-bottom: none;
                padding: 0.25rem 0.9rem;
            }
        }

        @media (forced-colors: active) {
            .lms-summary-bar,
            .lms-table-wrap,
            .lms-empty,
            [data-testid="stForm"] {
                border: 1px solid CanvasText;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def set_flash(level: str, message: str) -> None:
    st.session_state["flash"] = (level, message)


def render_flash() -> None:
    flash = st.session_state.pop("flash", None)
    if flash:
        level, msg = flash
        getattr(st, level if level in ("success", "warning", "info", "error") else "info")(msg)


def render_summary_bar(items: List[Tuple[str, str, str, bool]]) -> None:
    """Render one unified horizontal summary strip divided by hairlines."""
    cells = []
    for label, value, note, warn in items:
        note_cls = "lms-summary-note lms-summary-note-warn" if warn else "lms-summary-note"
        cells.append(
            '<div class="lms-summary-cell">'
            f'<div class="lms-summary-label">{html.escape(label)}</div>'
            f'<div class="lms-summary-val">{html.escape(value)}</div>'
            f'<div class="{note_cls}">{html.escape(note)}</div>'
            "</div>"
        )
    st.markdown(f'<div class="lms-summary-bar">{"".join(cells)}</div>', unsafe_allow_html=True)


def render_html_table(label: str, headers: List[str], rows_html: List[str], empty_text: str) -> None:
    """Render an accessible, responsive HTML table inside a bordered card."""
    if not rows_html:
        st.markdown(f'<div class="lms-empty">{html.escape(empty_text)}</div>', unsafe_allow_html=True)
        return
    th_html = "".join(f'<th scope="col">{html.escape(h)}</th>' for h in headers)
    st.markdown(
        f'<div tabindex="0" role="region" aria-label="{html.escape(label)}" class="lms-table-wrap">'
        f'<table class="lms-table"><thead><tr>{th_html}</tr></thead>'
        f'<tbody>{"".join(rows_html)}</tbody></table></div>',
        unsafe_allow_html=True,
    )


def paginate_items(items: list, key_prefix: str, page_size: int = PAGE_SIZE) -> list:
    """Slice list items by session page index and render compact pagination controls."""
    total = len(items)
    if total <= page_size:
        return items

    total_pages = (total + page_size - 1) // page_size
    page_key = f"{key_prefix}_page"
    page = max(1, min(st.session_state.get(page_key, 1), total_pages))
    st.session_state[page_key] = page

    start = (page - 1) * page_size
    end = min(start + page_size, total)

    info_col, prev_col, next_col = st.columns([3.5, 0.75, 0.75], vertical_alignment="center")
    info_col.markdown(
        f'<div class="lms-page-info">Showing {start + 1}&ndash;{end} of {total} &middot; Page {page} of {total_pages}</div>',
        unsafe_allow_html=True,
    )
    if prev_col.button("Previous", key=f"{key_prefix}_prev", disabled=page <= 1, width="stretch"):
        st.session_state[page_key] = page - 1
        st.rerun()
    if next_col.button("Next", key=f"{key_prefix}_next", disabled=page >= total_pages, width="stretch"):
        st.session_state[page_key] = page + 1
        st.rerun()
    return items[start:end]


def to_csv(headers: List[str], rows: List[List[object]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(rows)
    return buf.getvalue()


def build_book_rows(books: List[Book], include_isbn: bool = True) -> List[str]:
    rows = []
    for b in books:
        status_cls = "lms-status-ok" if b.is_available else "lms-status-warn"
        status_txt = "Available" if b.is_available else "Checked Out"
        title_cell = (
            f'<td><div class="lms-cell-primary">{html.escape(b.title)}</div>'
            f'<div class="lms-cell-sub">{html.escape(b.author)}</div></td>'
        )
        isbn_cell = f'<td class="lms-mono">{html.escape(b.isbn)}</td>' if include_isbn else ""
        stock_txt = f"{b.available_copies} / {b.total_copies}" if include_isbn else str(b.available_copies)
        rows.append(
            "<tr>"
            f'<td class="lms-num">#{b.id}</td>'
            f"{title_cell}"
            f"{isbn_cell}"
            f"<td>{html.escape(b.category)}</td>"
            f'<td class="lms-num">{stock_txt}</td>'
            f'<td><span class="lms-status {status_cls}">{status_txt}</span></td>'
            "</tr>"
        )
    return rows


def build_transaction_rows(txns: List[Transaction], fine_per_day: float, include_student: bool = True) -> List[str]:
    rows = []
    for t in txns:
        overdue_days = t.calculate_overdue_days()
        if t.status == "Issued" and overdue_days > 0:
            status_html = f'<span class="lms-status lms-status-warn">Overdue · {overdue_days}d</span>'
        elif t.status == "Issued":
            status_html = '<span class="lms-status lms-status-neutral">Issued</span>'
        else:
            status_html = '<span class="lms-status lms-status-ok">Returned</span>'

        fine = t.estimate_fine(fine_per_day)
        fine_txt = f"INR {fine:.2f}" if fine > 0 else "-"
        student_cell = f"<td>{html.escape(t.member_name)}</td>" if include_student else ""
        rows.append(
            "<tr>"
            f'<td class="lms-num">#{t.id}</td>'
            f'<td class="lms-cell-primary">{html.escape(t.book_title)}</td>'
            f"{student_cell}"
            f'<td class="lms-num">{html.escape(t.issue_date)}</td>'
            f'<td class="lms-num">{html.escape(t.due_date)}</td>'
            f'<td class="lms-num">{html.escape(t.return_date or "-")}</td>'
            f"<td>{status_html}</td>"
            f'<td class="lms-num">{fine_txt}</td>'
            "</tr>"
        )
    return rows


def build_student_rows(members: List[Member]) -> List[str]:
    return [
        "<tr>"
        f'<td class="lms-num">#{m.id}</td>'
        f'<td class="lms-cell-primary">{html.escape(m.name)}</td>'
        f"<td>{html.escape(m.email)}</td>"
        f'<td class="lms-num">{html.escape(m.phone)}</td>'
        f'<td class="lms-num">{html.escape(m.joined_date)}</td>'
        "</tr>"
        for m in members
    ]


def filter_catalog(manager: LibraryManager, key_prefix: str) -> List[Book]:
    c_search, c_cat, c_stock = st.columns([2.2, 1.3, 1.0])
    query = c_search.text_input("Search", placeholder="Title, author, or ISBN", key=f"{key_prefix}_search", label_visibility="collapsed")
    categories = ["All Categories"] + sorted({b.category for b in manager.list_books()})
    cat = c_cat.selectbox("Category", categories, key=f"{key_prefix}_cat", label_visibility="collapsed")
    stock = c_stock.selectbox("Availability", ["All Stock", "Available", "Out of Stock"], key=f"{key_prefix}_stock", label_visibility="collapsed")

    books = manager.search_books(query)
    if cat != "All Categories":
        books = [b for b in books if b.category == cat]
    if stock == "Available":
        books = [b for b in books if b.is_available]
    elif stock == "Out of Stock":
        books = [b for b in books if not b.is_available]
    return books


# ---- Modal Dialogs ----

@st.dialog("Add Book")
def dialog_add_book(manager: LibraryManager, session: UserSession) -> None:
    with st.form("dlg_add_book"):
        title = st.text_input("Title")
        author = st.text_input("Author")
        c1, c2 = st.columns(2)
        isbn = c1.text_input("ISBN (10 or 13 digits)")
        copies = c2.number_input("Copies", min_value=1, step=1, value=1)
        category = st.text_input("Category", value="General")
        if st.form_submit_button("Save Book", type="primary", width="stretch"):
            try:
                added = manager.add_book(title, author, isbn, int(copies), category, session=session)
                set_flash("success", f"Added '{added.title}' (#{added.id}).")
                st.rerun()
            except LibraryError as exc:
                st.error(str(exc))


@st.dialog("Update Book Stock")
def dialog_update_stock(manager: LibraryManager, session: UserSession) -> None:
    books = manager.list_books()
    if not books:
        st.info("No books in catalog.")
        return
    b_map = {f"#{b.id} — {b.title} ({b.available_copies}/{b.total_copies})": b for b in books}
    chosen = st.selectbox("Select Book", list(b_map.keys()))
    new_total = st.number_input("New Total Copies", min_value=1, step=1, value=b_map[chosen].total_copies)
    if st.button("Update Copies", type="primary", width="stretch"):
        try:
            updated = manager.update_book_copies(b_map[chosen].id, int(new_total), session=session)
            set_flash("success", f"Updated '{updated.title}' to {updated.total_copies} total copies.")
            st.rerun()
        except LibraryError as exc:
            st.error(str(exc))


@st.dialog("Remove Book")
def dialog_remove_book(manager: LibraryManager, session: UserSession) -> None:
    books = manager.list_books()
    if not books:
        st.info("No books in catalog.")
        return
    b_map = {f"#{b.id} — {b.title}": b.id for b in books}
    selected = st.selectbox("Select Book to Remove", list(b_map.keys()))
    if st.button("Remove Book", type="primary", width="stretch"):
        try:
            manager.delete_book(b_map[selected], session=session)
            set_flash("success", f"Removed {selected}.")
            st.rerun()
        except LibraryError as exc:
            st.error(str(exc))


def _handle_registration(
    manager: LibraryManager,
    name: str,
    email: str,
    phone: str,
    pin: str,
    confirm_pin: str,
    auto_login: bool = False,
) -> None:
    """Register a student with layered exception handling and inline error feedback."""
    try:
        member = manager.register_member(name, email, phone, pin=pin, confirm_pin=confirm_pin)
        if auto_login:
            st.session_state["user_session"] = manager.authenticate_student(member.email, pin)
            set_flash("success", f"Account created. Assigned Student ID #{member.id}.")
        else:
            set_flash("success", f"Registered '{member.name}' (#{member.id}).")
        st.rerun()
    except (ValidationError, DuplicateRecordError, AuthenticationError) as exc:
        st.error(str(exc))
    except DatabaseError as exc:
        logger.exception("Database error during student registration")
        st.error(f"Registration could not be saved: {exc}")
    except LibraryError as exc:
        st.error(str(exc))
    except Exception:
        logger.exception("Unexpected error during student registration")
        st.error("Unable to complete registration right now. Please verify your inputs and try again.")


@st.dialog("Register Student")
def dialog_register_student(manager: LibraryManager) -> None:
    with st.form("dlg_add_student", clear_on_submit=False):
        name = st.text_input("Full Name")
        email = st.text_input("Email")
        phone = st.text_input("Phone")
        c1, c2 = st.columns(2)
        pin = c1.text_input("PIN", type="password")
        confirm_pin = c2.text_input("Confirm PIN", type="password")
        if st.form_submit_button("Register Student", type="primary", width="stretch"):
            _handle_registration(manager, name, email, phone, pin, confirm_pin, auto_login=False)


@st.dialog("Remove Student")
def dialog_remove_student(manager: LibraryManager, session: UserSession) -> None:
    members = manager.list_members(session=session)
    if not members:
        st.info("No registered students.")
        return
    m_map = {f"#{m.id} — {m.name} ({m.email})": m.id for m in members}
    selected = st.selectbox("Select Student", list(m_map.keys()))
    if st.button("Remove Student", type="primary", width="stretch"):
        try:
            manager.delete_member(m_map[selected], session=session)
            set_flash("success", f"Removed {selected}.")
            st.rerun()
        except LibraryError as exc:
            st.error(str(exc))


@st.dialog("Issue Book")
def dialog_issue_book(manager: LibraryManager, session: UserSession) -> None:
    avail = [b for b in manager.list_books() if b.is_available]
    students = manager.list_members(session=session)
    if not avail or not students:
        st.info("Ensure at least one available book and one registered student exist.")
        return
    b_map = {f"#{b.id} — {b.title} ({b.available_copies} avail)": b.id for b in avail}
    s_map = {f"#{m.id} — {m.name}": m.id for m in students}
    with st.form("dlg_issue"):
        sel_b = st.selectbox("Book", list(b_map.keys()))
        sel_s = st.selectbox("Student", list(s_map.keys()))
        if st.form_submit_button("Confirm Issue", type="primary", width="stretch"):
            try:
                txn = manager.issue_book(b_map[sel_b], s_map[sel_s], session=session)
                set_flash("success", f"Issued '{txn.book_title}' to {txn.member_name} (Due {txn.due_date}).")
                st.rerun()
            except LibraryError as exc:
                st.error(str(exc))


@st.dialog("Return Book")
def dialog_return_book(manager: LibraryManager, session: UserSession) -> None:
    member_id = session.member_id if session.is_student else None
    active = manager.list_active_loans(member_id=member_id)
    if not active:
        st.info("No active loans to return.")
        return
    t_map = {
        f"#{t.id}: {t.book_title} — {t.member_name} (Fine INR {t.estimate_fine(manager.fine_per_day):.2f})": t.id
        for t in active
    }
    with st.form("dlg_return"):
        sel_t = st.selectbox("Active Loan", list(t_map.keys()))
        if st.form_submit_button("Confirm Return", type="primary", width="stretch"):
            try:
                done = manager.return_book(t_map[sel_t], session=session)
                set_flash("success", f"Returned '{done.book_title}' (Fine: INR {done.fine_amount:.2f}).")
                st.rerun()
            except LibraryError as exc:
                st.error(str(exc))


@st.dialog("Borrow Book")
def dialog_student_borrow(manager: LibraryManager, session: UserSession) -> None:
    assert session.member_id is not None
    avail = [b for b in manager.list_books() if b.is_available]
    if not avail:
        st.info("No copies are currently available.")
        return
    b_map = {f"#{b.id} — {b.title} ({b.available_copies} avail)": b.id for b in avail}
    with st.form("dlg_stu_borrow"):
        sel_b = st.selectbox("Book", list(b_map.keys()))
        if st.form_submit_button("Borrow Book", type="primary", width="stretch"):
            try:
                txn = manager.issue_book(b_map[sel_b], session.member_id, session=session)
                set_flash("success", f"Borrowed '{txn.book_title}'. Due date: {txn.due_date}.")
                st.rerun()
            except LibraryError as exc:
                st.error(str(exc))


# ---- Login & Workspaces ----

def render_login(manager: LibraryManager) -> None:
    st.markdown(
        '<div class="lms-login-header"><h1 class="lms-title">'
        'Library<br><span class="lms-login-line2">Management System</span>'
        "</h1></div>",
        unsafe_allow_html=True,
    )
    _, center, _ = st.columns([1.0, 1.55, 1.0])
    with center:
        render_flash()
        role = st.segmented_control("Portal", ["Librarian", "Student"], default="Librarian", width="stretch")

        if role == "Librarian":
            with st.form("librarian_login"):
                username = st.text_input("Username")
                password = st.text_input("Password", type="password")
                if st.form_submit_button("Sign In", type="primary", width="stretch"):
                    try:
                        st.session_state["user_session"] = manager.authenticate_librarian(username, password)
                        st.rerun()
                    except LibraryError as exc:
                        st.error(str(exc))
        else:
            mode = st.segmented_control("Account", ["Sign In", "Register"], default="Sign In", width="stretch")
            if mode == "Sign In":
                with st.form("student_login"):
                    identifier = st.text_input("Student ID or Email")
                    pin = st.text_input("PIN", type="password")
                    if st.form_submit_button("Sign In", type="primary", width="stretch"):
                        try:
                            st.session_state["user_session"] = manager.authenticate_student(identifier, pin)
                            st.rerun()
                        except LibraryError as exc:
                            st.error(str(exc))
            else:
                with st.form("student_register", clear_on_submit=False):
                    name = st.text_input("Full Name")
                    email = st.text_input("Email")
                    phone = st.text_input("Phone")
                    c1, c2 = st.columns(2)
                    pin = c1.text_input("PIN", type="password")
                    confirm_pin = c2.text_input("Confirm PIN", type="password")
                    if st.form_submit_button("Create Account", type="primary", width="stretch"):
                        _handle_registration(manager, name, email, phone, pin, confirm_pin, auto_login=True)


def render_workspace_header(session: UserSession, nav_options: List[str], nav_key: str) -> str:
    """Render top header, identity, sign-out, and primary navigation."""
    identity_html = (
        f'<strong>{html.escape(session.display_name)}</strong>'
        if session.is_librarian
        else f'<strong>{html.escape(session.display_name)}</strong> &middot; ID #{session.member_id}'
    )

    left, mid, right = st.columns([2.9, 1.7, 0.85], vertical_alignment="center")
    with left:
        st.markdown('<h1 class="lms-title">Library Management System</h1>', unsafe_allow_html=True)
    with mid:
        st.markdown(f'<div class="lms-header-identity">{identity_html}</div>', unsafe_allow_html=True)
    with right:
        if st.button("Sign Out", width="stretch"):
            st.session_state.pop("user_session", None)
            st.rerun()

    st.markdown('<hr class="lms-divider">', unsafe_allow_html=True)
    selected = st.segmented_control(
        "Section",
        nav_options,
        default=st.session_state.get(nav_key, nav_options[0]),
        key=nav_key,
        label_visibility="collapsed",
    )
    return selected or nav_options[0]


def render_librarian_portal(manager: LibraryManager, session: UserSession) -> None:
    section = render_workspace_header(session, ["Overview", "Catalog", "Students", "Circulation"], "lib_nav")
    render_flash()

    if section == "Overview":
        stats = manager.get_stats()
        avail_pct = round((stats.available_copies / stats.total_copies) * 100) if stats.total_copies else 0
        render_summary_bar(
            [
                ("Available Copies", f"{stats.available_copies} / {stats.total_copies}", f"{stats.unique_titles} titles ({avail_pct}% in stock)", False),
                ("Registered Students", str(stats.total_members), f"Active accounts · {manager.storage_backend}", False),
                ("Active Loans", str(stats.active_loans), f"{stats.overdue_loans} overdue" if stats.overdue_loans else "None overdue", stats.overdue_loans > 0),
                ("Fines Collected", f"INR {stats.total_fines_collected:.2f}", "Completed returns", False),
            ]
        )

        c_filt, c_issue, c_ret, c_bcsv, c_lcsv = st.columns([1.6, 0.95, 1.0, 0.95, 0.95], vertical_alignment="center")
        loan_filter = c_filt.segmented_control("Loans", ["All Active", "Overdue Only"], default="All Active", label_visibility="collapsed")
        if c_issue.button("Issue Book", type="primary", width="stretch"):
            dialog_issue_book(manager, session)
        if c_ret.button("Return Book", width="stretch"):
            dialog_return_book(manager, session)

        books_csv = to_csv(
            ["ID", "Title", "Author", "ISBN", "Category", "Total", "Available"],
            [[b.id, b.title, b.author, b.isbn, b.category, b.total_copies, b.available_copies] for b in manager.list_books()],
        )
        loans_csv = to_csv(
            ["Txn ID", "Book ID", "Title", "Student ID", "Student", "Issued", "Due", "Returned", "Status", "Fine"],
            [
                [t.id, t.book_id, t.book_title, t.member_id, t.member_name, t.issue_date, t.due_date, t.return_date or "", t.status, f"{t.fine_amount:.2f}"]
                for t in manager.list_all_transactions(limit=1000)
            ],
        )
        c_bcsv.download_button("Books CSV", books_csv, "books.csv", "text/csv", width="stretch")
        c_lcsv.download_button("Loans CSV", loans_csv, "transactions.csv", "text/csv", width="stretch")

        loans = manager.list_overdue_loans() if loan_filter == "Overdue Only" else manager.list_active_loans()
        render_html_table(
            "Active Circulation",
            ["Txn", "Book", "Student", "Issued", "Due", "Returned", "Status", "Fine"],
            build_transaction_rows(loans, manager.fine_per_day),
            "No matching active loans.",
        )

    elif section == "Catalog":
        h_left, h_add, h_upd, h_del = st.columns([3.2, 0.9, 0.95, 0.85], vertical_alignment="center")
        h_left.subheader("Book Catalog")
        if h_add.button("Add Book", type="primary", width="stretch"):
            dialog_add_book(manager, session)
        if h_upd.button("Edit Stock", width="stretch"):
            dialog_update_stock(manager, session)
        if h_del.button("Remove", width="stretch"):
            dialog_remove_book(manager, session)

        books = filter_catalog(manager, "lib")
        page_books = paginate_items(books, "lib_cat_pg")
        render_html_table(
            "Book Catalog",
            ["ID", "Title & Author", "ISBN", "Category", "Stock", "Status"],
            build_book_rows(page_books, include_isbn=True),
            "No matching books found.",
        )

    elif section == "Students":
        c_search, c_reg, c_rem = st.columns([3.5, 1.25, 0.85], vertical_alignment="center")
        query = c_search.text_input("Search students", placeholder="Search by name, email, or phone", key="lib_stu_search", label_visibility="collapsed")
        if c_reg.button("Register Student", type="primary", width="stretch"):
            dialog_register_student(manager)
        if c_rem.button("Remove", width="stretch"):
            dialog_remove_student(manager, session)

        members = manager.search_members(query, session=session)
        page_members = paginate_items(members, "lib_stu_pg")
        render_html_table(
            "Registered Students",
            ["ID", "Name", "Email", "Phone", "Joined"],
            build_student_rows(page_members),
            "No matching students found.",
        )

    elif section == "Circulation":
        c_filt, c_issue, c_ret = st.columns([3.6, 0.95, 0.95], vertical_alignment="center")
        status_pick = c_filt.segmented_control("Status", ["All", "Issued", "Overdue", "Returned"], default="All", label_visibility="collapsed")
        if c_issue.button("Issue Book", type="primary", width="stretch"):
            dialog_issue_book(manager, session)
        if c_ret.button("Return Book", width="stretch"):
            dialog_return_book(manager, session)

        if status_pick == "Issued":
            history = manager.list_active_loans()
        elif status_pick == "Overdue":
            history = manager.list_overdue_loans()
        elif status_pick == "Returned":
            history = [t for t in manager.list_all_transactions(limit=500) if t.status == "Returned"]
        else:
            history = manager.list_all_transactions(limit=500)

        page_txns = paginate_items(history, "lib_txn_pg")
        render_html_table(
            "Transaction Ledger",
            ["Txn", "Book", "Student", "Issued", "Due", "Returned", "Status", "Fine"],
            build_transaction_rows(page_txns, manager.fine_per_day),
            "No matching transactions.",
        )


def render_student_portal(manager: LibraryManager, session: UserSession) -> None:
    assert session.member_id is not None
    summary = manager.get_student_summary(session.member_id)
    section = render_workspace_header(session, ["My Books", "Catalog", "History"], "stu_nav")
    render_flash()

    if section == "My Books":
        render_summary_bar(
            [
                ("Borrowed", f"{summary.active_loans} / {summary.max_loans}", f"{summary.remaining_quota} slot(s) available", False),
                ("Overdue", str(summary.overdue_loans), "Return promptly" if summary.overdue_loans else "On schedule", summary.overdue_loans > 0),
                ("Pending Fines", f"INR {summary.pending_fines:.2f}", "Active loans", summary.pending_fines > 0),
                ("Completed", str(summary.total_returned), "Books returned", False),
            ]
        )

        my_active = manager.list_active_loans(member_id=session.member_id)
        c_title, c_borrow, c_ret = st.columns([3.6, 0.95, 0.95], vertical_alignment="center")
        c_title.subheader("Active Loans")
        if c_borrow.button("Borrow Book", type="primary", width="stretch"):
            dialog_student_borrow(manager, session)
        if c_ret.button("Return Book", disabled=not my_active, width="stretch"):
            dialog_return_book(manager, session)

        render_html_table(
            "My Active Loans",
            ["Txn", "Book", "Issued", "Due", "Returned", "Status", "Fine"],
            build_transaction_rows(my_active, manager.fine_per_day, include_student=False),
            "You have no active borrowed books.",
        )

    elif section == "Catalog":
        c_filt, c_borrow = st.columns([4.4, 1.0], vertical_alignment="top")
        with c_filt:
            books = filter_catalog(manager, "stu")
        if c_borrow.button("Borrow Book", type="primary", width="stretch"):
            dialog_student_borrow(manager, session)

        page_books = paginate_items(books, "stu_cat_pg")
        render_html_table(
            "Library Catalog",
            ["ID", "Title & Author", "Category", "Available", "Status"],
            build_book_rows(page_books, include_isbn=False),
            "No matching books found.",
        )

    elif section == "History":
        history = manager.list_all_transactions(member_id=session.member_id)
        page_txns = paginate_items(history, "stu_hist_pg")
        render_html_table(
            "Borrowing History",
            ["Txn", "Book", "Issued", "Due", "Returned", "Status", "Fine"],
            build_transaction_rows(page_txns, manager.fine_per_day, include_student=False),
            "No borrowing history recorded.",
        )


@st.cache_resource(show_spinner=False)
def get_manager(mongo_uri: Optional[str], mongo_db_name: str) -> LibraryManager:
    """Create and cache one LibraryManager instance per database configuration."""
    return LibraryManager(mongo_uri=mongo_uri, mongo_db_name=mongo_db_name)


def run_app() -> None:
    """Configure page, apply theme, and route to Login or Role Portal."""
    st.set_page_config(page_title="Library Management System", layout="wide")
    inject_styles()
    mongo_uri, mongo_db_name = _resolve_mongo_settings()
    try:
        manager = get_manager(mongo_uri, mongo_db_name)
    except DatabaseError as exc:
        st.error(f"Database connection error: {exc}")
        return
    session: Optional[UserSession] = st.session_state.get("user_session")

    if session is None:
        render_login(manager)
    elif session.is_librarian:
        render_librarian_portal(manager, session)
    else:
        render_student_portal(manager, session)


if __name__ == "__main__":
    run_app()
