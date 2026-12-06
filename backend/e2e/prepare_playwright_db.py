import json
import os
from pathlib import Path
from uuid import uuid4

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.db.base import Base
from app.models import Merchant, User


def main() -> None:
    database_url = os.environ.get("E2E_DATABASE_URL")
    context_path = os.environ.get("E2E_CONTEXT_PATH")
    if not database_url or not context_path:
        raise RuntimeError("E2E_DATABASE_URL and E2E_CONTEXT_PATH are required")

    database = make_url(database_url)
    if database.database != "coffee_voucher_test":
        raise RuntimeError("E2E setup only permits coffee_voucher_test")
    if database.host not in {"localhost", "127.0.0.1"}:
        raise RuntimeError("E2E setup only permits a local PostgreSQL database")

    engine = create_engine(database_url)
    with engine.connect() as connection:
        current_database = connection.execute(text("SELECT current_database()"))
        if current_database.scalar_one() != "coffee_voucher_test":
            raise RuntimeError("Connected database is not coffee_voucher_test")

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)

    seed = uuid4().hex[:12]
    with Session(engine) as session:
        merchant = Merchant(name=f"M3 Playwright Merchant {seed}")
        user = User(
            display_name=f"M3 Playwright User {seed}",
            email=f"m3-playwright-{seed}@example.invalid",
        )
        session.add_all([merchant, user])
        session.commit()
        context = {"merchant_id": merchant.id, "user_id": user.id}

    Path(context_path).write_text(json.dumps(context), encoding="utf-8")


if __name__ == "__main__":
    main()
