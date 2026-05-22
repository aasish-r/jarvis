#!/usr/bin/env python3
"""Get a valid JWT token for the test user. Reads creds from .env.test.local."""

import argparse
import os
import sys
from pathlib import Path

import httpx


def load_test_env():
    env_file = Path(__file__).resolve().parents[2] / ".env.test.local"
    if not env_file.exists():
        print(f"ERROR: {env_file} not found", file=sys.stderr)
        sys.exit(1)
    env = {}
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, _, value = line.partition("=")
        env[key.strip()] = value.strip().strip('"').strip("'")
    return env


def get_token(base_url: str) -> str:
    env = load_test_env()
    email = env.get("JARVIS_TEST_EMAIL")
    password = env.get("JARVIS_TEST_PASSWORD")
    if not email or not password:
        print(
            "ERROR: JARVIS_TEST_EMAIL or JARVIS_TEST_PASSWORD not set", file=sys.stderr
        )
        sys.exit(1)

    resp = httpx.post(
        f"{base_url}/api/auth/login",
        json={"email": email, "password": password},
    )
    if resp.status_code == 200:
        return resp.json()["token"]
    elif resp.status_code == 401:
        # Try registering
        name = env.get("JARVIS_TEST_NAME", "Test User")
        resp = httpx.post(
            f"{base_url}/api/auth/register",
            json={"email": email, "password": password, "name": name},
        )
        if resp.status_code in (200, 201):
            return resp.json()["token"]
    print(f"ERROR: Auth failed ({resp.status_code}): {resp.text}", file=sys.stderr)
    sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="Get JWT for test user")
    parser.add_argument(
        "--base-url",
        default=os.environ.get("VALIDATE_BASE_URL", "http://localhost:8000"),
        help="Base URL (default: http://localhost:8000)",
    )
    parser.add_argument("--prod", action="store_true", help="Use production URL")
    args = parser.parse_args()

    base_url = "https://jarvis-assist.help" if args.prod else args.base_url
    token = get_token(base_url)
    print(token)


if __name__ == "__main__":
    main()
