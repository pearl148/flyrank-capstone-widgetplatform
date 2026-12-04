"""Data layer: every database query lives here. No business rules, no HTTP."""
from datetime import datetime

from sqlalchemy import delete as sa_delete
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from models import Submission, Tenant, User, Widget


class DuplicateEmail(Exception):
    pass


class DuplicateSubmission(Exception):
    pass


# ---------- users / tenants ----------

def get_user_by_email(session: Session, email: str) -> User | None:
    return session.exec(select(User).where(User.email == email)).first()


def get_user(session: Session, user_id) -> User | None:
    if not isinstance(user_id, int):
        return None
    return session.get(User, user_id)


def create_tenant_with_user(session: Session, company_name: str, email: str, password_hash: str) -> User:
    """Create tenant and user in ONE transaction: both rows are saved, or neither."""
    tenant = Tenant(name=company_name)
    session.add(tenant)
    session.flush()  # gives tenant.id without committing
    user = User(tenant_id=tenant.id, email=email, password_hash=password_hash)
    session.add(user)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise DuplicateEmail()
    session.refresh(user)
    return user


# ---------- widgets ----------

def add_widget(session: Session, widget: Widget) -> Widget:
    session.add(widget)
    session.commit()
    session.refresh(widget)
    return widget


def save_widget(session: Session, widget: Widget) -> Widget:
    return add_widget(session, widget)


def list_widgets(session: Session, tenant_id: int) -> list[Widget]:
    return list(session.exec(select(Widget).where(Widget.tenant_id == tenant_id)).all())


def get_owned_widget(session: Session, tenant_id: int, widget_id: int) -> Widget | None:
    # The tenant filter lives INSIDE the query, so it cannot be forgotten afterwards.
    return session.exec(
        select(Widget).where(Widget.id == widget_id, Widget.tenant_id == tenant_id)
    ).first()


def get_owned_widget_by_public_id(session: Session, tenant_id: int, public_id: str) -> Widget | None:
    return session.exec(
        select(Widget).where(Widget.public_id == public_id, Widget.tenant_id == tenant_id)
    ).first()


def get_widget_by_public_id(session: Session, public_id: str) -> Widget | None:
    return session.exec(select(Widget).where(Widget.public_id == public_id)).first()


def delete_widget(session: Session, widget: Widget) -> None:
    # Remove the widget's submissions first: Postgres enforces the foreign key,
    # SQLite (by default) does not.
    session.execute(sa_delete(Submission).where(Submission.widget_id == widget.id))
    session.delete(widget)
    session.commit()


# ---------- submissions ----------

def find_submission_by_key(session: Session, widget_id: int, key: str) -> Submission | None:
    return session.exec(
        select(Submission).where(
            Submission.widget_id == widget_id,
            Submission.idempotency_key == key,
        )
    ).first()


def insert_submission(session: Session, submission: Submission) -> Submission:
    try:
        session.add(submission)
        session.commit()
    except IntegrityError:
        session.rollback()
        raise DuplicateSubmission()
    session.refresh(submission)
    return submission


def submissions_page(session: Session, tenant_id: int, widget_pk: int | None, limit: int, offset: int):
    conditions = [Submission.tenant_id == tenant_id]
    if widget_pk is not None:
        conditions.append(Submission.widget_id == widget_pk)
    total = session.exec(select(func.count()).select_from(Submission).where(*conditions)).one()
    rows = session.exec(
        select(Submission, Widget)
        .join(Widget, Submission.widget_id == Widget.id)
        .where(*conditions)
        .order_by(Submission.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return total, rows


def stats(session: Session, tenant_id: int, since: datetime) -> dict:
    base = [Submission.tenant_id == tenant_id, Submission.created_at >= since]

    day_expr = func.date(Submission.created_at)
    day_rows = session.exec(
        select(day_expr.label("day"), func.count().label("total"))
        .where(*base)
        .group_by(day_expr)
        .order_by(day_expr)
    ).all()

    widget_rows = session.exec(
        select(Widget.public_id, Widget.title, func.count(Submission.id).label("total"))
        .select_from(Submission)
        .join(Widget, Submission.widget_id == Widget.id)
        .where(*base)
        .group_by(Widget.public_id, Widget.title)
        .order_by(func.count(Submission.id).desc())
    ).all()

    country_expr = func.coalesce(Submission.country, "Unknown")
    country_rows = session.exec(
        select(country_expr.label("country"), func.count().label("total"))
        .where(*base)
        .group_by(country_expr)
        .order_by(func.count().desc())
    ).all()

    return {
        "by_day": [{"day": str(r.day), "count": r.total} for r in day_rows],
        "by_widget": [
            {"widget_public_id": r.public_id, "title": r.title, "count": r.total}
            for r in widget_rows
        ],
        "by_country": [{"country": r.country, "count": r.total} for r in country_rows],
    }