from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.db.seed import seed_all  # noqa: E402
from app.db.session import SessionLocal, init_db  # noqa: E402
from app.models import (  # noqa: E402
    Achievement,
    CapabilityCard,
    Demand,
    Dispatch,
    Docking,
    Enterprise,
    Team,
    User,
)


def main() -> None:
    init_db()
    db = SessionLocal()
    try:
        seed_all(db)
        print("数据库初始化完成：")
        for model in (User, Enterprise, Team, CapabilityCard, Demand, Achievement, Dispatch, Docking):
            print(f"  {model.__name__:<16} {db.query(model).count()}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
