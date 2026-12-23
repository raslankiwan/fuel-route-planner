"""Vercel build step: create the tables and load the stations into DATABASE_URL.

Runs once per deployment, after dependencies are installed. `load_stations --if-empty`
leaves an already-loaded database untouched, so redeploys are fast.
"""

import os
import sys


def main() -> int:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django
    from django.core.management import call_command

    django.setup()
    if not os.environ.get("DATABASE_URL"):
        print(
            "DATABASE_URL is not set: add a Postgres database (e.g. Neon) in the Vercel "
            "project's Storage tab, then redeploy.",
            file=sys.stderr,
        )
        return 1
    call_command("migrate", interactive=False)
    call_command("load_stations", if_empty=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
