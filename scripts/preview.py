"""Hardware-free local UI review. Never binds UDP or attaches a virtual device."""

import argparse
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
import uvicorn  # noqa: E402 - project root added above for standalone scripts
from fastapi.responses import HTMLResponse  # noqa: E402

from dsany.library import Library  # noqa: E402
from dsany.server import create_app  # noqa: E402 - project root added above for standalone scripts

if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--examples", action="store_true", help="Only display sample catalogue entries")
    args = cli.parse_args()
    folder = root / "build/preview"
    library = None
    if args.examples:
        folder = folder / "examples"
        # No local game paths or store artwork in public screenshots.
        ids = (
            1091500,
            2483190,
            1174180,
            1551360,
            1293830,
            730,
            632360,
            367520,
            292030,
            1245620,
            2050650,
            646570,
            2868840,
            814380,
            2358720,
            1237970,
        )
        samples = [
            dict(store="steam", id=str(i), name=str(i), path=folder / str(i), executables=[])
            for i in ids
        ]
        library = Library(folder / "runtime", root=folder, scanner=lambda: samples)
    app = create_app(root, folder / "runtime", hardware=False, library=library)

    @app.get("/cover")
    def cover():
        markup = (root / "scripts/cover.html").read_text(encoding="utf-8")
        return HTMLResponse(markup.replace("__NONCE__", app.state.token))

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=26763, access_log=False))
    app.state.server = server
    server.run()
