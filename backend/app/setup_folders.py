"""
One-off setup script: ensures every distinct speaker in the Sheet's speaker
column has a subfolder under the Drive parent folder, named from the
settings' drive_subfolder_pattern (default "{speaker}").

Uploads create a missing folder on their own, so this is optional. It just
makes the folders visible in Drive before anyone records.

Run from the backend/ directory with the venv activated and env vars set:
    python -m app.setup_folders
"""
from __future__ import annotations

import logging
from pathlib import Path

from dotenv import load_dotenv

# settings_repo reads DATABASE_URL from os.environ.
load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)

from . import drive_repo, settings_repo, sheets_repo  # noqa: E402

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("app.setup_folders")


def main() -> None:
    settings = settings_repo.get_settings()
    users = sheets_repo.list_distinct_users()
    logger.info("Found %d distinct speaker(s) in the sheet: %s", len(users), users)

    for user in users:
        folder_id, created = drive_repo.get_or_create_speaker_folder(settings, user)
        if created:
            logger.info("Created folder for %r (id=%s)", user, folder_id)
        else:
            logger.info("Folder already exists for %r (id=%s)", user, folder_id)

    logger.info("Done.")


if __name__ == "__main__":
    main()
