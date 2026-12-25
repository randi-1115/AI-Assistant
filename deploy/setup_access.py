"""Generate the Caddyfile basic-auth gate and local ACCESS.txt.

Run again to rotate the password:
    python deploy/setup_access.py
    python deploy/setup_access.py --password "some-fixed-password"
"""

from __future__ import annotations

import argparse
import secrets
import string
import subprocess
import sys
from pathlib import Path

DEPLOY = Path(__file__).resolve().parent
ROOT = DEPLOY.parent
CADDY = DEPLOY / "bin" / "caddy.exe"

CADDYFILE = """\
{{
    admin off
    auto_https off
}}

:8080 {{
    # Match any Host (the Cloudflare tunnel hostname changes), but only listen
    # on loopback so the LAN cannot reach it directly.
    bind 127.0.0.1

    basic_auth {{
        {username} {password_hash}
    }}

    @api path /api/* /health
    handle @api {{
        reverse_proxy 127.0.0.1:8000 {{
            # -1 means flush every write immediately; required for token-by-token SSE.
            flush_interval -1
            transport http {{
                dial_timeout 10s
                response_header_timeout 180s
            }}
        }}
    }}

    handle {{
        root * {dist}
        try_files {{path}} /index.html
        file_server
    }}

    log {{
        output file {log_path} {{
            roll_size 10mb
            roll_keep 5
        }}
    }}
}}
"""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--username", default="trial")
    parser.add_argument("--password", default=None)
    args = parser.parse_args()

    if not CADDY.exists():
        sys.exit(f"Caddy not found: {CADDY}")

    password = args.password or "".join(
        secrets.choice(string.ascii_letters + string.digits) for _ in range(16)
    )

    result = subprocess.run(
        [str(CADDY), "hash-password", "--plaintext", password],
        check=True,
        capture_output=True,
        text=True,
    )
    password_hash = result.stdout.strip()
    if not password_hash.startswith("$2"):
        sys.exit(f"Unexpected caddy hash output: {password_hash!r}")

    (DEPLOY / "logs").mkdir(parents=True, exist_ok=True)

    caddyfile = CADDYFILE.format(
        username=args.username,
        password_hash=password_hash,
        dist=(ROOT / "frontend" / "dist").as_posix(),
        log_path=(DEPLOY / "logs" / "caddy-access.log").as_posix(),
    )
    (DEPLOY / "Caddyfile").write_text(caddyfile, encoding="utf-8")
    (DEPLOY / "ACCESS.txt").write_text(
        "Trial access (shared account)\n"
        "=============================\n"
        "URL: see deploy/logs/cloudflared.log or start_trial.sh output\n"
        f"Username: {args.username}\n"
        f"Password: {password}\n\n"
        "Warning: all testers share one account (same dev user), so they can\n"
        "see the same conversation list. Only share with people you trust.\n",
        encoding="utf-8",
    )

    print(f"Wrote {DEPLOY / 'Caddyfile'}")
    print(f"Wrote {DEPLOY / 'ACCESS.txt'}")
    print(f"username={args.username}")
    print(f"password={password}")


if __name__ == "__main__":
    main()
