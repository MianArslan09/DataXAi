"""Volume 4.9 Gate 4: first activation of a row-conversion version (design D19).

Run once per database, before the version is first used there. The check is
read-only against the database: it counts stored transformation attempts and
completion proofs that already use the version name. If both counts are zero
and --activate is given, it writes the activation record into ETL_ACTIVATION_DIR
(outside the repository). Later runs never repeat this check; the shared ETL
service verifies the record instead (design D23).

Select the database with the usual POSTGRES_* environment and confirm it with
--expected-db/--expected-host/--expected-port. Usage, from the repository root:

    python -m scripts.check_version_unused --expected-db NAME --expected-host HOST
        --expected-port PORT [--version interpretation-v2] [--activate]

Exit codes: 0 activated or unused, 1 the name is already used, 2 refused.
"""

import argparse
import json
import sys

from scripts.verify_staging_real_data import _repo  # noqa: F401  (initializes Django)

# isort: split
from etl.exceptions import ETLError
from etl.transformation_attempts import _database_identity, activate_version, version_usage

DEFAULT_VERSION = "interpretation-v2"


def main(argv=None, out=None) -> int:
    out = out or sys.stdout
    parser = argparse.ArgumentParser(description="First activation of a row-conversion version.")
    parser.add_argument("--version", default=DEFAULT_VERSION)
    parser.add_argument("--expected-db", required=True)
    parser.add_argument("--expected-host", required=True)
    parser.add_argument("--expected-port", type=int, required=True)
    parser.add_argument(
        "--activate",
        action="store_true",
        help="write the activation record if the name is unused (otherwise only report)",
    )
    args = parser.parse_args(argv)

    try:
        identity = _database_identity()
    except Exception as exc:  # noqa: BLE001 - report the failure class only
        print(f"REFUSED: cannot read the database identity ({type(exc).__name__}).", file=out)
        return 2
    expected = {
        "database": args.expected_db,
        "host": args.expected_host,
        "port": args.expected_port,
    }
    if identity != expected:
        print(
            "REFUSED: the connected database does not match --expected-db/host/port "
            f"(connected to {identity['database']} on {identity['host']}:{identity['port']}).",
            file=out,
        )
        return 2

    try:
        usage = version_usage(transformation_version=args.version)
    except ETLError as exc:
        print(f"REFUSED: {exc.message}", file=out)
        return 2
    print(
        f"Version {args.version!r} in {identity['database']}: "
        f"{usage['attempts']} stored attempts, {usage['proofs']} completion proofs.",
        file=out,
    )
    if not args.activate:
        print("UNUSED" if usage == {"attempts": 0, "proofs": 0} else "ALREADY USED", file=out)
        return 0 if usage == {"attempts": 0, "proofs": 0} else 1

    try:
        record = activate_version(transformation_version=args.version)
    except ETLError as exc:
        print(f"NOT ACTIVATED: {exc.message}", file=out)
        return 1 if usage != {"attempts": 0, "proofs": 0} else 2
    state = "ALREADY ACTIVATED" if record["already_activated"] else "ACTIVATED"
    shown = {k: v for k, v in record.items() if k != "already_activated"}
    print(f"{state}: {json.dumps(shown, sort_keys=True)}", file=out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
