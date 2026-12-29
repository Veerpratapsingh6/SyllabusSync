"""CLI helper to import an admin-curated NPTEL/SWAYAM CSV catalog into PostgreSQL."""

import sys
from pathlib import Path

from sqlalchemy import select

from app.database import SessionLocal
from app.integrations.nptel_swayam_catalog import import_nptel_swayam_csv
from app.models.user import User


def main() -> None:
    if len(sys.argv) != 2:
        print("Usage: python -m scripts.import_nptel_csv <path-to-curated-file.csv>")
        raise SystemExit(2)

    csv_path = Path(sys.argv[1])
    if not csv_path.exists():
        print(f"File not found: {csv_path}")
        raise SystemExit(1)

    with SessionLocal() as db:
        admin = db.execute(select(User).where(User.role == "admin")).scalars().first()
        if admin is None:
            print("No admin user found. Create an admin account before importing.")
            raise SystemExit(1)
        report = import_nptel_swayam_csv(db, csv_bytes=csv_path.read_bytes(), actor=admin)
        print("Import report:", report)


if __name__ == "__main__":
    main()
