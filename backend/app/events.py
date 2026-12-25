"""Domain events and in-app notifications for the website."""
from . import db

_subscribers = []


def subscribe(fn):
    _subscribers.append(fn)


def emit(name: str, **payload):
    for fn in _subscribers:
        try:
            fn(name, payload)
        except Exception:
            # Notification delivery should not break case workflows.
            pass


def notify(user_id, type_, title, body=None, case_id=None):
    db.run("INSERT INTO notifications(user_id,type,case_id,title,body,created_at) VALUES(?,?,?,?,?,?)",
           (user_id, type_, case_id, title, body, db.now()))
