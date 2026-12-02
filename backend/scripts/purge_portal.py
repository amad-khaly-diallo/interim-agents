"""Delete the expired accesses of the candidate portal (table `portal_accesses`).

Usage (from `backend/`):
    uv run python scripts/purge_portal.py            # dry run: only counts
    uv run python scripts/purge_portal.py --apply    # deletes

Only the accesses are deleted, never the candidates nor their applications. An expired token was
already refused, so nothing changes for its owner. The recorded consent (`consent_at`,
`consent_version`) lives on the same row and is deleted with it.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import SessionLocal  # noqa: E402
from app.services import portal  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Purge des accès expirés du portail candidat.")
    parser.add_argument("--apply", action="store_true", help="supprime (sinon simulation)")
    args = parser.parse_args(argv)
    with SessionLocal() as db:
        if args.apply:
            print(f"Accès expirés supprimés : {portal.purge_expired(db)}")
        else:
            print(f"Simulation : {portal.count_expired(db)} accès expirés (--apply pour supprimer)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
