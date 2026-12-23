"""Manage the read-only Cyberpunk adapter. Install CET separately first."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dsany.addons import Addons  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", required=True, type=Path, help="Cyberpunk 2077 installation folder")
    parser.add_argument("--remove", action="store_true")
    options = parser.parse_args()
    manager = Addons(ROOT, ROOT / "runtime")
    try:
        result = manager.apply("cyberpunk", options.game, "remove" if options.remove else "install")
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
    print(result)


if __name__ == "__main__":
    main()
