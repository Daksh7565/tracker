"""Start the backend the way Render runs it: update the database, then serve. From backend/:

    python -m app.serve

Render's free plan has no pre-deploy step, so the migrations run here, each time the service starts.
PORT comes from the environment (Render sets it), else 8765; HOST likewise, else 0.0.0.0.
"""

from __future__ import annotations

import os
import subprocess
import sys

import uvicorn


def main() -> None:
    # A separate process, so Alembic's logging setup doesn't replace the app's.
    if subprocess.call([sys.executable, "-m", "alembic", "upgrade", "head"]) != 0:
        sys.exit("The database update failed, so the backend is not starting.")
    # One process only: the live hub (the worker, the browsers, the running session) lives in memory.
    uvicorn.run(
        "app.main:create_app",
        factory=True,
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", "8765")),
    )


if __name__ == "__main__":
    main()
