"""Run the API on the loopback interface only: ``python -m backend.app.api [--port 8000]``.

A container sets VN30_BIND_ALL=1 (it must listen on 0.0.0.0 inside its own network
namespace) and is published on the host as ``-p 127.0.0.1:8000:8000``.
"""

import argparse
import os

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m backend.app.api")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    host = "0.0.0.0" if os.environ.get("VN30_BIND_ALL") == "1" else "127.0.0.1"
    uvicorn.run("backend.app.api.main:app", host=host, port=args.port)


if __name__ == "__main__":
    main()
