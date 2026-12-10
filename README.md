# Library Management System

Role-based Library Management System built with Python, MongoDB (`pymongo`), SQLite3, Streamlit, and CustomTkinter, providing separate **Librarian** and **Student** portals.

## Modules

- [exceptions.py](exceptions.py) — Custom exception hierarchy (`LibraryError` base class).
- [models.py](models.py) — Domain dataclasses, SHA-256 secret hashing, and input validators.
- [database.py](database.py) — `LibraryRepository` SQLite persistence layer with foreign keys and schema migration.
- [mongo_repository.py](mongo_repository.py) — `MongoLibraryRepository` MongoDB (NoSQL) persistence layer with atomic counters, unique indexes, and initial catalog sync from `library.db`.
- [library_manager.py](library_manager.py) — `LibraryManager` service layer selecting MongoDB or SQLite automatically and enforcing role access, borrow limits, overdue fines, and CSV export.
- [web_library.py](web_library.py) & [streamlit_app.py](streamlit_app.py) — Streamlit web application (Librarian & Student portals, modal dialogs, paginated catalog tables, custom light theme in [.streamlit/config.toml](.streamlit/config.toml)).
- [cli_app.py](cli_app.py) — Menu-driven console interface.
- [main.py](main.py) — CustomTkinter desktop application.
- [library.db](library.db) — Pre-populated SQLite catalog (`120` books across `10` categories, `30` registered students, `30` circulation records).
- [tests/test_library_system.py](tests/test_library_system.py) — Automated `unittest` suite (`19` test cases covering SQLite, MongoDB repository, validation, RBAC, and CLI).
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

## Database Persistence (MongoDB / SQLite)

- **Automatic Backend Selection:** `LibraryManager` automatically connects to **MongoDB** (`mongo_repository.py`) whenever `MONGODB_URI` is set in environment variables or `.streamlit/secrets.toml` (for Streamlit Community Cloud deployments), and falls back to local **SQLite** (`library.db`) otherwise.
- **Zero-Downtime Initial Seed:** On first connection to an empty MongoDB database, `MongoLibraryRepository` automatically imports the initial catalog, students, and loan history from `library.db`.
- **Cloud Secrets Configuration:** Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` locally or paste `MONGODB_URI` and optional `MONGODB_DB = "library_management"` into **Streamlit Cloud -> App Settings -> Secrets**.
