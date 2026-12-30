"""Seed the same credential-bound session used by the panel in isolated API tests."""
from contextlib import closing


def bind_admin_session(web, session, name, csrf=None):
    session.update(admin=name, login_at=web.time.time())
    if csrf is not None:
        session["csrf"] = csrf
    if name:
        with closing(web.db()) as db:
            db.execute("INSERT OR IGNORE INTO admins(username, password_hash) VALUES (?, 'fixture')", (name,))
            db.commit()
            row = db.execute("SELECT rowid, username, password_hash FROM admins WHERE username=?", (name,)).fetchone()
            session["admin_tag"] = web.admin_session_tag(row)
