"""
Google Drive storage for recordings (PLAN.md §3.5).

Where a recording goes comes from the settings row:

    <drive_parent_folder_id>/<drive_subfolder_pattern>/<drive_filename_pattern>.<ext>

The defaults, "{speaker}" and "{utterance_id}", give today's layout:
one folder per speaker, one file per utterance. The extension and mimetype
come from the converted file (audio_convert.ConversionResult), so they always
match the output format.
"""
from __future__ import annotations

import logging
import string

from googleapiclient.http import MediaFileUpload

from .google_clients import get_drive_service, with_retry
from .settings_repo import AppSettings

logger = logging.getLogger("app.drive_repo")

FOLDER_MIME_TYPE = "application/vnd.google-apps.folder"

# Placeholders each pattern may use. The subfolder is per speaker, so it can't
# depend on the utterance (setup_folders pre-creates folders from speakers alone).
SUBFOLDER_FIELDS = frozenset({"speaker"})
FILENAME_FIELDS = frozenset({"speaker", "utterance_id"})


class DrivePatternError(ValueError):
    """A subfolder/filename pattern is invalid, or renders to an empty name."""


class DriveNotConfiguredError(RuntimeError):
    """The settings row has no Drive parent folder."""


def validate_pattern(pattern: str, allowed: frozenset[str]) -> None:
    """
    Raise DrivePatternError unless `pattern` only uses plain {field}
    placeholders from `allowed`. Literal braces are written {{ and }}.

    No attribute/index access ({speaker.__class__}, {speaker[0]}), no
    conversions or format specs: patterns are typed by an admin, and plain
    substitution is all they need.
    """
    if not pattern or not pattern.strip():
        raise DrivePatternError("The pattern is empty.")
    try:
        parsed = list(string.Formatter().parse(pattern))
    except ValueError as exc:
        raise DrivePatternError(f"Invalid pattern {pattern!r}: {exc}") from exc

    allowed_list = ", ".join("{" + f + "}" for f in sorted(allowed))
    for _literal, field, spec, conversion in parsed:
        if field is None:
            continue
        if field not in allowed:
            raise DrivePatternError(
                f"Unknown placeholder {{{field}}} in pattern {pattern!r}. Allowed: {allowed_list}."
            )
        if spec or conversion:
            raise DrivePatternError(
                f"Placeholder {{{field}}} in pattern {pattern!r} can't have a format spec or conversion."
            )


def render_pattern(pattern: str, allowed: frozenset[str], **values: str) -> str:
    """Validate `pattern`, fill it in, and return the stripped result."""
    validate_pattern(pattern, allowed)
    name = pattern.format(**{k: v for k, v in values.items() if k in allowed}).strip()
    if not name:
        raise DrivePatternError(f"Pattern {pattern!r} gives an empty name for {values!r}.")
    return name


def subfolder_name(settings: AppSettings, speaker: str) -> str:
    return render_pattern(settings.drive_subfolder_pattern, SUBFOLDER_FIELDS, speaker=speaker)


def file_name(settings: AppSettings, speaker: str, utterance_id: str, extension: str) -> str:
    stem = render_pattern(
        settings.drive_filename_pattern,
        FILENAME_FIELDS,
        speaker=speaker,
        utterance_id=utterance_id,
    )
    return f"{stem}.{extension}"


def _parent_folder_id(settings: AppSettings) -> str:
    if not settings.drive_parent_folder_id:
        raise DriveNotConfiguredError(
            "No Google Drive folder is set for recordings. An admin needs to set it in the settings."
        )
    return settings.drive_parent_folder_id


def _escape_for_query(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


def find_subfolder_id(parent_id: str, name: str) -> str | None:
    service = get_drive_service()
    query = (
        f"'{_escape_for_query(parent_id)}' in parents "
        f"and mimeType = '{FOLDER_MIME_TYPE}' "
        f"and name = '{_escape_for_query(name)}' "
        "and trashed = false"
    )

    def call():
        return (
            service.files()
            .list(q=query, fields="files(id, name)", spaces="drive")
            .execute()
        )

    result = with_retry(call, description=f"drive.files.list(find folder {name})")
    files = result.get("files", [])
    return files[0]["id"] if files else None


def create_subfolder(parent_id: str, name: str) -> str:
    service = get_drive_service()

    def call():
        metadata = {"name": name, "mimeType": FOLDER_MIME_TYPE, "parents": [parent_id]}
        return service.files().create(body=metadata, fields="id").execute()

    result = with_retry(call, description=f"drive.files.create(folder {name})")
    return result["id"]


def get_or_create_speaker_folder(settings: AppSettings, speaker: str) -> tuple[str, bool]:
    """The speaker's subfolder id, and whether it had to be created."""
    parent_id = _parent_folder_id(settings)
    name = subfolder_name(settings, speaker)
    folder_id = find_subfolder_id(parent_id, name)
    if folder_id:
        return folder_id, False
    logger.info("Creating Drive subfolder %r for speaker %r", name, speaker)
    return create_subfolder(parent_id, name), True


def find_existing_file_id(folder_id: str, filename: str) -> str | None:
    service = get_drive_service()
    query = (
        f"'{_escape_for_query(folder_id)}' in parents "
        f"and name = '{_escape_for_query(filename)}' and trashed = false"
    )

    def call():
        return (
            service.files()
            .list(q=query, fields="files(id, name)", spaces="drive")
            .execute()
        )

    result = with_retry(call, description=f"drive.files.list(find file {filename})")
    files = result.get("files", [])
    return files[0]["id"] if files else None


def upload_recording(
    settings: AppSettings,
    speaker: str,
    utterance_id: str,
    local_path: str,
    *,
    extension: str,
    content_type: str,
) -> tuple[str, str]:
    """
    Upload local_path into the speaker's subfolder, named from the settings'
    patterns plus `extension`. If a file with that name already exists
    (re-recording), overwrite its content in place (same file id) rather than
    creating a duplicate. Returns (file_id, shareable_link).

    Raises DriveNotConfiguredError / DrivePatternError before touching Drive
    if the settings can't produce a location.
    """
    filename = file_name(settings, speaker, utterance_id, extension)
    folder_id, _created = get_or_create_speaker_folder(settings, speaker)
    service = get_drive_service()

    existing_file_id = find_existing_file_id(folder_id, filename)

    media = MediaFileUpload(local_path, mimetype=content_type, resumable=False)
    try:
        if existing_file_id:
            def call():
                return (
                    service.files()
                    .update(fileId=existing_file_id, media_body=media, fields="id, webViewLink")
                    .execute()
                )

            result = with_retry(call, description=f"drive.files.update({filename})")
            file_id = existing_file_id
        else:
            def call():
                metadata = {"name": filename, "parents": [folder_id]}
                return (
                    service.files()
                    .create(body=metadata, media_body=media, fields="id, webViewLink")
                    .execute()
                )

            result = with_retry(call, description=f"drive.files.create({filename})")
            file_id = result["id"]
    finally:
        # MediaFileUpload keeps its own file handle open (it may need to re-read
        # on retry); close it explicitly so Windows can delete the temp dir after.
        media._fd.close()

    _ensure_anyone_with_link_can_view(file_id)
    link = result.get("webViewLink") or f"https://drive.google.com/file/d/{file_id}/view"
    return file_id, link


def _ensure_anyone_with_link_can_view(file_id: str) -> None:
    service = get_drive_service()

    def call():
        permission = {"type": "anyone", "role": "reader"}
        return (
            service.permissions()
            .create(fileId=file_id, body=permission, fields="id")
            .execute()
        )

    with_retry(call, description=f"drive.permissions.create({file_id})")
