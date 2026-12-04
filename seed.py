import os
from datetime import datetime, timedelta

from dotenv import load_dotenv
from sqlmodel import Session, select

from auth import hash_password
from config import BASE_URL, BUNDLE_VERSION
from database import engine
from models import Submission, Tenant, User, Widget, WidgetType

load_dotenv()

EMAIL = os.getenv("SEED_EMAIL", "demo@example.com")
PASSWORD = os.getenv("SEED_PASSWORD", "demo-password-123")
DEMO_PUBLIC_ID = "demo-widget"

# (name, email, country, city, days_ago, hours_ago)
# 203.0.113.x is a reserved documentation IP range and example.com is a reserved
# domain, so none of this can belong to a real person.
SAMPLE_SUBMISSIONS = [
    ("Asha Rao",      "asha@example.com",   "India",         "Pune",      0, 1),
    ("Liam Carter",   "liam@example.com",   "United States", "Austin",    0, 5),
    ("Mia Schmidt",   "mia@example.com",    "Germany",       "Berlin",    1, 2),
    ("Ravi Patel",    "ravi@example.com",   "India",         "Mumbai",    2, 3),
    ("Sofia Lima",    "sofia@example.com",  "Brazil",        "Recife",    3, 4),
    ("Noah Brooks",   "noah@example.com",   "United States", "Seattle",   4, 6),
    ("Unknown Guest", "guest1@example.com", None,            None,        5, 2),
    ("Unknown Guest", "guest2@example.com", None,            None,        6, 7),
]


def seed() -> None:
    with Session(engine) as session:
        # 1. Safe to run twice: stop if the demo data is already there.
        existing_widget = session.exec(
            select(Widget).where(Widget.public_id == DEMO_PUBLIC_ID)
        ).first()
        if existing_widget:
            print("Already seeded. Nothing changed.")
            return

        existing_user = session.exec(select(User).where(User.email == EMAIL)).first()
        if existing_user:
            print(
                f"A user with email {EMAIL} already exists but the demo widget does not.\n"
                "Change SEED_EMAIL in .env, or delete app.db and run again."
            )
            return

        # 2. Tenant first. flush() sends the INSERT so tenant.id exists,
        #    without committing yet.
        tenant = Tenant(name="Demo Co")
        session.add(tenant)
        session.flush()

        user = User(
            tenant_id=tenant.id,
            email=EMAIL,
            password_hash=hash_password(PASSWORD),
        )
        session.add(user)

        # 3. The widget, with a FIXED public_id so the test page and the
        #    evidence commands never go stale after a reset.
        widget = Widget(
            tenant_id=tenant.id,
            public_id=DEMO_PUBLIC_ID,
            type=WidgetType("signup_form"),
            title="Join our list",
            description="Demo widget",
            button_text="Sign up",
            display_options={},
            fields={
                "fullName": {"type": "text", "label": "Your name", "required": True},
                "email": {"type": "email", "label": "Your email", "required": True},
            },
        )
        session.add(widget)
        session.flush()

        # 4. Sample submissions spread over a week, in a few countries,
        #    including some with no geo data (the "Unknown" group).
        now = datetime.utcnow()
        for n, (name, email, country, city, days_ago, hours_ago) in enumerate(
            SAMPLE_SUBMISSIONS, start=1
        ):
            session.add(
                Submission(
                    tenant_id=tenant.id,
                    widget_id=widget.id,
                    data={"fullName": name, "email": email},
                    ip_address=f"203.0.113.{n}",
                    country=country,
                    city=city,
                    created_at=now - timedelta(days=days_ago, hours=hours_ago),
                )
            )

        # 5. One commit: seeding is all-or-nothing.
        session.commit()

    # 6. Tell the person how to use what was created.
    print("Seeded demo data.")
    print(f"  Login email   : {EMAIL}")
    print(f"  Login password: {PASSWORD}")
    print("  Embed snippet :")
    print(f'  <script src="{BASE_URL}/widget.{BUNDLE_VERSION}.js?id={DEMO_PUBLIC_ID}"></script>')


if __name__ == "__main__":
    seed()