"""Replace published secrets in a local .env file with new private ones.

Usage:  python -m scripts.set_private_secrets --env-file D:\\dataxai\\.env

- DJANGO_SECRET_KEY: replaced when missing, short or published. Everyone signs in again.
- POSTGRES_PASSWORD: replaced when missing or published. The PostgreSQL role is changed
  first, using the old password, and then the file. Data is not touched.

Private values that are already set are kept, so running it twice is safe. No secret is
ever printed.
"""

import argparse
import os
import secrets
import sys
from pathlib import Path

import psycopg
from decouple import Config, RepositoryEnv
from django.core.exceptions import ImproperlyConfigured
from psycopg import sql

from config.secret_checks import private_database_password, private_secret_key


def _is_private(check, value):
    try:
        check(value)
    except ImproperlyConfigured:
        return False
    return True


def _with_value(text, name, value):
    """`text` with exactly one active `name=` line set to `value`."""
    lines = text.splitlines()
    found = [i for i, line in enumerate(lines) if line.split("=", 1)[0].strip() == name]
    if len(found) > 1:
        raise SystemExit(f"{name} appears more than once in the file. Nothing was changed.")
    if found:
        lines[found[0]] = f"{name}={value}"
    else:
        lines.append(f"{name}={value}")
    return "\n".join(lines) + "\n"


def change_role_password(env, new_password):
    """Change the role's password on this computer's PostgreSQL. Only a hash is sent."""
    user = env("POSTGRES_USER", default="dataxai")
    with psycopg.connect(
        host="127.0.0.1",
        port=env("POSTGRES_PORT", default="5432"),
        dbname=env("POSTGRES_DB", default="dataxai"),
        user=user,
        password=env("POSTGRES_PASSWORD", default="") or "dataxai",
        connect_timeout=5,
    ) as connection:
        hashed = connection.pgconn.encrypt_password(
            new_password.encode(), user.encode(), b"scram-sha-256"
        ).decode()
        connection.execute(
            sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(user), sql.Literal(hashed))
        )


def main(argv=None, change_password=change_role_password):
    parser = argparse.ArgumentParser(description="Set private secrets in a local .env file.")
    parser.add_argument("--env-file", required=True, type=Path)
    path = parser.parse_args(argv).env_file
    if not path.is_file():
        raise SystemExit("The --env-file does not exist. Nothing was changed.")

    env = Config(RepositoryEnv(str(path)))
    # This script changes the file, so values must come from it and nowhere else.
    shadowed = [name for name in env.repository.data if name in os.environ]
    if shadowed:
        raise SystemExit(
            f"Unset these variables in this terminal first: {', '.join(sorted(shadowed))}. "
            "Nothing was changed."
        )

    text = path.read_text(encoding="utf-8")
    new_password = None
    if _is_private(private_secret_key, env("DJANGO_SECRET_KEY", default="")):
        print("DJANGO_SECRET_KEY: already private, kept.")
    else:
        text = _with_value(text, "DJANGO_SECRET_KEY", secrets.token_urlsafe(64))
        print("DJANGO_SECRET_KEY: new private key.")
    if _is_private(private_database_password, env("POSTGRES_PASSWORD", default="")):
        print("POSTGRES_PASSWORD: already private, kept.")
    else:
        new_password = secrets.token_urlsafe(32)
        text = _with_value(text, "POSTGRES_PASSWORD", new_password)
        print("POSTGRES_PASSWORD: new private password.")

    # The complete new file exists before the database changes, so the new password
    # cannot be lost between the two steps.
    pending = path.with_name(path.name + ".new")
    with open(pending, "x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    if new_password is not None:
        try:
            change_password(env, new_password)
        except psycopg.Error as error:
            pending.unlink()
            print(
                f"PostgreSQL refused the change ({type(error).__name__}). Nothing was changed.",
                file=sys.stderr,
            )
            return 1
    os.replace(pending, path)
    print("Done. Restart Django and recreate the containers to use the new values.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
