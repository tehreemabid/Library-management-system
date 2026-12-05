"""
Online Library Management System
Run with:  streamlit run app.py
"""

import sqlite3
from contextlib import closing
from datetime import date

import pandas as pd
import streamlit as st

DB_FILE = "library.db"  # created automatically on first run
CATEGORIES = [
    "Fiction", "Non-Fiction", "Science", "Technology", "Mathematics",
    "History", "Biography", "Literature", "Business", "Other",
]


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------
def run_query(sql, params=()):
    """Run an INSERT / UPDATE / DELETE and return the number of rows changed."""
    with closing(sqlite3.connect(DB_FILE)) as conn:
        with conn:  # saves (commits) the change automatically
            return conn.execute(sql, params).rowcount


def create_table():
    run_query("""
        CREATE TABLE IF NOT EXISTS books (
            book_id      TEXT PRIMARY KEY COLLATE NOCASE,
            title        TEXT NOT NULL,
            author       TEXT NOT NULL,
            category     TEXT NOT NULL,
            student_name TEXT,   -- empty (NULL) means the book is available
            student_id   TEXT,
            issue_date   TEXT
        )
    """)


def get_books():
    """Return all books as a pandas DataFrame, with a Status column."""
    with closing(sqlite3.connect(DB_FILE)) as conn:
        df = pd.read_sql_query("SELECT * FROM books ORDER BY title", conn)
    df["status"] = df["student_name"].apply(
        lambda name: "Issued" if pd.notna(name) else "Available"
    )
    return df


def add_book(book_id, title, author, category):
    """Return False if the Book ID is already used."""
    try:
        run_query(
            "INSERT INTO books (book_id, title, author, category) VALUES (?, ?, ?, ?)",
            (book_id, title, author, category),
        )
        return True
    except sqlite3.IntegrityError:
        return False


def update_book(book_id, title, author, category):
    return run_query(
        "UPDATE books SET title = ?, author = ?, category = ? WHERE book_id = ?",
        (title, author, category, book_id),
    )


def issue_book(book_id, student_name, student_id, issue_date):
    # "student_name IS NULL" stops the same book being issued twice
    return run_query(
        """UPDATE books SET student_name = ?, student_id = ?, issue_date = ?
           WHERE book_id = ? AND student_name IS NULL""",
        (student_name, student_id, issue_date, book_id),
    )


def return_book(book_id):
    return run_query(
        """UPDATE books SET student_name = NULL, student_id = NULL, issue_date = NULL
           WHERE book_id = ?""",
        (book_id,),
    )


def delete_book(book_id):
    # Issued books must be returned before they can be deleted
    return run_query(
        "DELETE FROM books WHERE book_id = ? AND student_name IS NULL", (book_id,)
    )


# ---------------------------------------------------------------------------
# UI helpers
# ---------------------------------------------------------------------------
def finish(message):
    """Remember a success message, then reload the page to show fresh data."""
    st.session_state["message"] = message
    st.rerun()


def show_table(df):
    columns = {
        "book_id": "Book ID",
        "title": "Title",
        "author": "Author",
        "category": "Category",
        "status": "Status",
        "student_name": "Issued To",
        "student_id": "Student ID",
        "issue_date": "Issue Date",
    }
    table = df[list(columns)].rename(columns=columns).fillna("-")
    st.dataframe(table, hide_index=True)


def pick_book(label, df, key):
    """A dropdown of books. Returns the selected Book ID."""
    titles = dict(zip(df["book_id"], df["title"]))
    return st.selectbox(
        label,
        list(titles),
        format_func=lambda book_id: f"{book_id} - {titles[book_id]}",
        key=key,
    )


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------
def dashboard_page():
    st.title("📊 Dashboard")
    df = get_books()
    total = len(df)
    issued = int((df["status"] == "Issued").sum())

    col1, col2, col3 = st.columns(3)
    col1.metric("📚 Total Books", total, border=True)
    col2.metric("📤 Issued Books", issued, border=True)
    col3.metric("✅ Available Books", total - issued, border=True)

    if df.empty:
        st.info("The library is empty. Open **Add Book** in the sidebar to begin.")
        return

    st.subheader("Books by Category")
    st.bar_chart(df["category"].value_counts())

    st.subheader("Currently Issued")
    issued_df = df[df["status"] == "Issued"]
    if issued_df.empty:
        st.info("No books are issued right now.")
    else:
        show_table(issued_df)


def books_page():
    st.title("📖 Browse and Search Books")
    df = get_books()
    if df.empty:
        st.info("No books yet. Add one first.")
        return

    col1, col2, col3 = st.columns([3, 1, 1])
    search = col1.text_input("🔍 Search by title or author").strip()
    category = col2.selectbox("Category", ["All"] + sorted(df["category"].unique()))
    status = col3.selectbox("Status", ["All", "Available", "Issued"])

    if search:
        # case=False ignores capitals; regex=False treats symbols as plain text
        matches_title = df["title"].str.contains(search, case=False, regex=False)
        matches_author = df["author"].str.contains(search, case=False, regex=False)
        df = df[matches_title | matches_author]
    if category != "All":
        df = df[df["category"] == category]
    if status != "All":
        df = df[df["status"] == status]

    st.caption(f"{len(df)} book(s) found")
    if df.empty:
        st.warning("No books match your search.")
    else:
        show_table(df)


def add_page():
    st.title("➕ Add a New Book")

    # Changing the form number gives us a fresh, empty form after saving.
    # If there is an error, the typed values stay on screen.
    number = st.session_state.setdefault("add_form_number", 0)

    with st.form(f"add_form_{number}"):
        book_id = st.text_input("Book ID *", placeholder="e.g. B001", key=f"id_{number}")
        title = st.text_input("Title *", key=f"title_{number}")
        author = st.text_input("Author *", key=f"author_{number}")
        category = st.selectbox("Category", CATEGORIES, key=f"category_{number}")
        submitted = st.form_submit_button("Add Book", type="primary")

    if submitted:
        book_id, title, author = book_id.strip(), title.strip(), author.strip()
        if not (book_id and title and author):
            st.error("Please fill in the Book ID, Title and Author.")
        elif not add_book(book_id, title, author, category):
            st.error(f"Book ID '{book_id}' already exists. Use a different ID.")
        else:
            st.session_state["add_form_number"] += 1
            finish(f"'{title}' was added to the library.")


def issue_return_page():
    st.title("🔄 Issue and Return Books")
    df = get_books()
    available = df[df["status"] == "Available"]
    issued = df[df["status"] == "Issued"]
    issue_tab, return_tab = st.tabs(["📤 Issue Book", "📥 Return Book"])

    with issue_tab:
        if available.empty:
            st.info("There are no available books to issue.")
        else:
            with st.form("issue_form"):
                book_id = pick_book("Select a book", available, key="issue_book")
                student_name = st.text_input("Student Name *")
                student_id = st.text_input("Student ID *")
                issue_date = st.date_input("Issue Date", value=date.today())
                submitted = st.form_submit_button("Issue Book", type="primary")

            if submitted:
                student_name, student_id = student_name.strip(), student_id.strip()
                if not (student_name and student_id):
                    st.error("Please enter the student's name and ID.")
                elif issue_book(book_id, student_name, student_id, issue_date.isoformat()):
                    finish(f"Book {book_id} was issued to {student_name}.")
                else:
                    st.error("This book is no longer available.")

    with return_tab:
        if issued.empty:
            st.info("No books are currently issued.")
        else:
            book_id = pick_book("Select a book to return", issued, key="return_book")
            book = issued[issued["book_id"] == book_id].iloc[0]
            st.write("**Issued to:**", book["student_name"], f"({book['student_id']})")
            st.write("**Issued on:**", book["issue_date"])
            if st.button("Return Book", type="primary"):
                return_book(book_id)
                finish(f"Book {book_id} was returned.")


def manage_page():
    st.title("🛠️ Update or Delete Books")
    df = get_books()
    if df.empty:
        st.info("No books yet. Add one first.")
        return

    book_id = pick_book("Select a book", df, key="manage_book")
    book = df[df["book_id"] == book_id].iloc[0]
    update_tab, delete_tab = st.tabs(["✏️ Update", "🗑️ Delete"])

    with update_tab:
        categories = CATEGORIES.copy()
        if book["category"] not in categories:
            categories.append(book["category"])

        # The Book ID is part of each key, so the fields refresh for each book
        with st.form(f"update_form_{book_id}"):
            st.text_input("Book ID (cannot be changed)", book_id, disabled=True,
                          key=f"show_id_{book_id}")
            title = st.text_input("Title", book["title"], key=f"edit_title_{book_id}")
            author = st.text_input("Author", book["author"], key=f"edit_author_{book_id}")
            category = st.selectbox("Category", categories,
                                    index=categories.index(book["category"]),
                                    key=f"edit_category_{book_id}")
            submitted = st.form_submit_button("Save Changes", type="primary")

        if submitted:
            if not (title.strip() and author.strip()):
                st.error("Title and Author cannot be empty.")
            else:
                update_book(book_id, title.strip(), author.strip(), category)
                finish(f"Book {book_id} was updated.")

    with delete_tab:
        if book["status"] == "Issued":
            st.warning("This book is issued. Return it before deleting it.")
        else:
            st.write(f"You are about to delete **{book['title']}**. This cannot be undone.")
            confirm = st.checkbox("Yes, delete this book", key=f"confirm_{book_id}")
            if st.button("Delete Book", disabled=not confirm):
                if delete_book(book_id):
                    finish(f"Book {book_id} was deleted.")
                else:
                    st.error("The book could not be deleted. It may have been issued.")


# ---------------------------------------------------------------------------
# Main app
# ---------------------------------------------------------------------------
def main():
    st.set_page_config(page_title="Library Management System", page_icon="📚",
                       layout="wide")
    create_table()

    pages = {
        "📊 Dashboard": dashboard_page,
        "📖 View & Search": books_page,
        "➕ Add Book": add_page,
        "🔄 Issue & Return": issue_return_page,
        "🛠️ Update & Delete": manage_page,
    }

    st.sidebar.title("📚 Library System")
    choice = st.sidebar.radio("Navigation", list(pages))

    # Show the success message saved before the last reload
    if "message" in st.session_state:
        st.success(st.session_state.pop("message"))

    pages[choice]()


if __name__ == "__main__":
    main()
