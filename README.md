# Library Management System

Role-based Library Management System built with Python, SQLite3, Streamlit, and CustomTkinter, providing separate **Librarian** and **Student** portals.

## Modules

- [exceptions.py](exceptions.py) — Custom exception hierarchy (`LibraryError` base class).
- [models.py](models.py) — Domain dataclasses, SHA-256 secret hashing, and input validators.
- [database.py](database.py) — `LibraryRepository` SQLite persistence layer with foreign keys and schema migration.
- [library_manager.py](library_manager.py) — `LibraryManager` service layer enforcing role access, borrow limits, overdue fines, and CSV export.
- [web_library.py](web_library.py) & [streamlit_app.py](streamlit_app.py) — Streamlit web application (Librarian & Student portals, modal dialogs, paginated catalog tables, custom light theme in [.streamlit/config.toml](.streamlit/config.toml)).
- [cli_app.py](cli_app.py) — Menu-driven console interface.
- [main.py](main.py) — CustomTkinter desktop application.
- [library.db](library.db) — Pre-populated SQLite catalog (`120` books across `10` categories, `30` registered students, `30` circulation records).
- [tests/test_library_system.py](tests/test_library_system.py) — Automated `unittest` suite (`17` test cases).
- [TECHNICAL_REPORT.md](TECHNICAL_REPORT.md) — Project technical report.

## Run Commands

```bash
# Run automated tests
python3 -m unittest discover -s tests -v

# Start web application
streamlit run streamlit_app.py

# Start CLI application
python3 cli_app.py

# Start desktop GUI (requires: pip install -r requirements-desktop.txt)
python3 main.py
```

Default librarian credentials are configured via `LMS_ADMIN_USER` / `LMS_ADMIN_PASS` environment variables (`admin` / `admin123` on initial database bootstrap).
