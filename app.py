import hashlib
import random
import sqlite3
from flask import Flask, render_template, request, redirect, url_for, session

app = Flask(__name__)
app.secret_key = "hood-for-uci-dev-secret-key"

DEFAULT_COURSES = [
    "General Campus",
    "ICS 31",
    "ICS 32",
    "Math 2A",
    "Math 2B",
    "Writing 45",
    "Bio 93",
    "Chem 1A",
]

def generate_handle():
    names = ["Anteater", "Zot", "Petr", "Aldrich", "Mesa", "Middle Earth"]
    number = random.randint(100, 999)
    return f"Anonymous {random.choice(names)} #{number}"

def init_db():
    conn = sqlite3.connect("hood.db")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            course TEXT NOT NULL,
            author TEXT NOT NULL,
            message TEXT NOT NULL,
            upvotes INTEGER DEFAULT 0
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email_hash TEXT UNIQUE NOT NULL,
            selected_courses TEXT DEFAULT ''
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS votes (
            user_hash TEXT NOT NULL,
            post_id INTEGER NOT NULL,
            PRIMARY KEY (user_hash, post_id)
        )
    """)
    # New table linking each reply to a specific post_id
    conn.execute("""
        CREATE TABLE IF NOT EXISTS replies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id INTEGER NOT NULL,
            author TEXT NOT NULL,
            message TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()

init_db()

def get_user_courses(conn, user_hash):
    row = conn.execute(
        "SELECT selected_courses FROM users WHERE email_hash = ?",
        (user_hash,)
    ).fetchone()
    if row and row[0]:
        return [c for c in row[0].split(",") if c]
    return []

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()

        if not email.endswith("@uci.edu") or len(email) <= len("@uci.edu"):
            return render_template("login.html", error="Please enter a valid @uci.edu email address.")

        code = str(random.randint(100000, 999999))
        session["pending_email"] = email
        session["pending_code"] = code

        print("\n" + "=" * 45)
        print(f"VERIFICATION CODE FOR {email}: {code}")
        print("=" * 45 + "\n")

        return redirect(url_for("verify"))

    return render_template("login.html")

@app.route("/verify", methods=["GET", "POST"])
def verify():
    pending_email = session.get("pending_email")
    pending_code = session.get("pending_code")

    if not pending_email or not pending_code:
        return redirect(url_for("login"))

    if request.method == "POST":
        entered_code = request.form.get("code", "").strip()

        if entered_code == pending_code:
            email_hash = hashlib.sha256(pending_email.encode()).hexdigest()

            conn = sqlite3.connect("hood.db")
            conn.execute(
                "INSERT OR IGNORE INTO users (email_hash) VALUES (?)",
                (email_hash,)
            )
            conn.commit()
            saved_courses = get_user_courses(conn, email_hash)
            conn.close()

            session.pop("pending_email", None)
            session.pop("pending_code", None)
            session["user_hash"] = email_hash

            if not saved_courses:
                return redirect(url_for("select_classes"))

            return redirect(url_for("home"))
        else:
            return render_template("verify.html", email=pending_email, error="Incorrect code. Try again.")

    return render_template("verify.html", email=pending_email)

@app.route("/classes", methods=["GET", "POST"])
def select_classes():
    if "user_hash" not in session:
        return redirect(url_for("login"))

    conn = sqlite3.connect("hood.db")
    current_courses = get_user_courses(conn, session["user_hash"])

    if request.method == "POST":
        chosen = request.form.getlist("courses")
        custom = request.form.get("custom_course", "").strip()
        if custom and custom not in chosen:
            chosen.append(custom)

        courses_string = ",".join(chosen)
        conn.execute(
            "UPDATE users SET selected_courses = ? WHERE email_hash = ?",
            (courses_string, session["user_hash"])
        )
        conn.commit()
        conn.close()
        return redirect(url_for("home"))

    conn.close()
    all_choices = list(dict.fromkeys(DEFAULT_COURSES + current_courses))
    return render_template(
        "classes.html",
        all_courses=all_choices,
        user_courses=current_courses
    )

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/upvote/<int:post_id>", methods=["POST"])
def upvote(post_id):
    if "user_hash" not in session:
        return redirect(url_for("login"))

    user_hash = session["user_hash"]
    conn = sqlite3.connect("hood.db")

    existing = conn.execute(
        "SELECT 1 FROM votes WHERE user_hash = ? AND post_id = ?",
        (user_hash, post_id)
    ).fetchone()

    if existing:
        conn.execute(
            "DELETE FROM votes WHERE user_hash = ? AND post_id = ?",
            (user_hash, post_id)
        )
        conn.execute(
            "UPDATE posts SET upvotes = upvotes - 1 WHERE id = ?",
            (post_id,)
        )
    else:
        conn.execute(
            "INSERT INTO votes (user_hash, post_id) VALUES (?, ?)",
            (user_hash, post_id)
        )
        conn.execute(
            "UPDATE posts SET upvotes = upvotes + 1 WHERE id = ?",
            (post_id,)
        )

    conn.commit()
    conn.close()
    return redirect(request.referrer or url_for("home"))

# --- NEW ROUTE: Add a Reply to a Specific Post ---
@app.route("/reply/<int:post_id>", methods=["POST"])
def reply(post_id):
    if "user_hash" not in session:
        return redirect(url_for("login"))

    reply_text = request.form.get("reply_message", "").strip()
    if reply_text:
        author = generate_handle()
        conn = sqlite3.connect("hood.db")
        conn.execute(
            "INSERT INTO replies (post_id, author, message) VALUES (?, ?, ?)",
            (post_id, author, reply_text)
        )
        conn.commit()
        conn.close()

    return redirect(request.referrer or url_for("home"))

@app.route("/", methods=["GET", "POST"])
def home():
    if "user_hash" not in session:
        return redirect(url_for("login"))

    conn = sqlite3.connect("hood.db")
    user_courses = get_user_courses(conn, session["user_hash"])
    my_tabs = ["General Campus"] + [c for c in user_courses if c != "General Campus"]

    if request.method == "POST":
        course = request.form.get("course")
        new_post = request.form.get("message")
        if new_post:
            author = generate_handle()
            conn.execute(
                "INSERT INTO posts (course, author, message, upvotes) VALUES (?, ?, ?, 0)",
                (course, author, new_post)
            )
            conn.commit()
        conn.close()
        return redirect(url_for("home"))

    selected_course = request.args.get("course")

    if selected_course:
        posts = conn.execute(
            "SELECT id, course, author, message, upvotes FROM posts WHERE course = ? ORDER BY id DESC",
            (selected_course,)
        ).fetchall()
    else:
        placeholders = ",".join(["?"] * len(my_tabs))
        posts = conn.execute(
            f"SELECT id, course, author, message, upvotes FROM posts WHERE course IN ({placeholders}) ORDER BY id DESC",
            my_tabs
        ).fetchall()

    voted_rows = conn.execute(
        "SELECT post_id FROM votes WHERE user_hash = ?",
        (session["user_hash"],)
    ).fetchall()
    upvoted_ids = {row[0] for row in voted_rows}

    # Load all replies in chronological order (oldest first, like a real thread)
    all_replies = conn.execute(
        "SELECT post_id, author, message FROM replies ORDER BY id ASC"
    ).fetchall()

    # Group replies into a dictionary keyed by post_id
    replies_by_post = {}
    for post_id, author, message in all_replies:
        replies_by_post.setdefault(post_id, []).append((author, message))

    conn.close()
    return render_template(
        "index.html",
        posts=posts,
        courses=my_tabs,
        selected_course=selected_course,
        upvoted_ids=upvoted_ids,
        replies_by_post=replies_by_post
    )

app.run(debug=True)