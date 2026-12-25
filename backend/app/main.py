from __future__ import annotations

import logging
import tempfile
import uuid
from pathlib import Path

from dotenv import load_dotenv

# db.py (DATABASE_URL) and auth.py (SESSION_SECRET) read os.environ directly,
# so put backend/.env there for local runs. Real env vars win. In Docker there
# is no .env file and this does nothing.
load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import audio_convert, auth_routes, drive_repo, settings_repo, sheets_repo
from .audio_convert import AudioConversionError
from .auth import require_user
from .config import get_settings
from .drive_repo import DriveNotConfiguredError, DrivePatternError
from .google_clients import GoogleApiRetryExhausted
from .models import User
from .sheets_repo import SheetSchemaError, UtteranceNotFoundError

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("app.main")

app = FastAPI(title="ASR Recording Collector")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Must be registered before the SPA catch-all route at the bottom of this file.
app.include_router(auth_routes.router)


class UtteranceOut(BaseModel):
    utterance_id: str
    user: str
    utterance_text: str
    status: str
    drive_file_link: str
    is_recorded: bool


def _to_out(u: sheets_repo.Utterance) -> UtteranceOut:
    return UtteranceOut(
        utterance_id=u.utterance_id,
        user=u.user,
        utterance_text=u.utterance_text,
        status=u.status,
        drive_file_link=u.drive_file_link,
        is_recorded=u.is_recorded,
    )


@app.get("/api/me/utterances")
def get_my_utterances(current: User = Depends(require_user)) -> list[UtteranceOut]:
    """The logged-in speaker's rows. An empty list means nothing is assigned yet."""
    try:
        utterances = sheets_repo.list_utterances_for_user(current.speaker)
    except SheetSchemaError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except GoogleApiRetryExhausted as exc:
        raise HTTPException(status_code=503, detail=f"Google Sheets unavailable: {exc}") from exc

    return [_to_out(u) for u in utterances]


@app.post("/api/utterances/{utterance_id}/recording")
async def upload_recording(
    utterance_id: str, file: UploadFile = File(...), current: User = Depends(require_user)
) -> UtteranceOut:
    settings = get_settings()
    app_settings = settings_repo.get_settings()
    user = current.speaker

    try:
        utterance = sheets_repo.find_utterance(utterance_id)
    except UtteranceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except GoogleApiRetryExhausted as exc:
        raise HTTPException(status_code=503, detail=f"Google Sheets unavailable: {exc}") from exc

    if utterance.user != user:
        raise HTTPException(
            status_code=403,
            detail=f"Utterance '{utterance_id}' does not belong to user '{user}'",
        )

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        input_suffix = Path(file.filename or "recording.webm").suffix or ".webm"
        input_path = tmp_path / f"input{input_suffix}"
        # Today's fixed output; read from the settings row from task 18 on.
        output_format, sample_rate, channels = "flac", "preserve", "mono"
        # A temp name only (the Drive name comes from the settings' patterns),
        # but ffmpeg picks the container from its extension.
        extension = audio_convert.FORMATS[output_format].extension
        output_path = tmp_path / f"{uuid.uuid4().hex}.{extension}"

        size = 0
        with open(input_path, "wb") as f:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > settings.max_upload_bytes:
                    raise HTTPException(status_code=413, detail="Upload too large")
                f.write(chunk)

        if size == 0:
            raise HTTPException(status_code=400, detail="Uploaded file is empty")

        try:
            # The result's actual rate/duration is logged to `recordings` from task 18.
            converted = audio_convert.convert(
                str(input_path), str(output_path), format=output_format, sample_rate=sample_rate, channels=channels
            )
        except AudioConversionError as exc:
            logger.exception("Audio conversion failed for utterance %s", utterance_id)
            raise HTTPException(status_code=500, detail=f"Audio conversion failed: {exc}") from exc

        try:
            _file_id, link = drive_repo.upload_recording(
                app_settings,
                user,
                utterance_id,
                str(output_path),
                extension=converted.extension,
                content_type=converted.content_type,
            )
        except (DriveNotConfiguredError, DrivePatternError) as exc:
            logger.error("Drive storage misconfigured for utterance %s: %s", utterance_id, exc)
            raise HTTPException(
                status_code=500,
                detail=f"Recording storage is misconfigured: {exc} Nothing was saved.",
            ) from exc
        except GoogleApiRetryExhausted as exc:
            logger.exception("Drive upload failed for utterance %s", utterance_id)
            raise HTTPException(
                status_code=503,
                detail="Failed to upload recording to Google Drive after several retries. "
                "Nothing was saved — please try again.",
            ) from exc

    try:
        updated = sheets_repo.mark_recorded(utterance_id, link)
    except GoogleApiRetryExhausted as exc:
        logger.exception("Sheet update failed for utterance %s after Drive upload succeeded", utterance_id)
        raise HTTPException(
            status_code=503,
            detail=(
                "Recording was uploaded to Drive, but updating the tracking sheet failed "
                "after several retries. Please retry so the sheet reflects the correct status."
            ),
        ) from exc

    return _to_out(updated)


# --- Static frontend (built by Vite into ../frontend/dist, copied into the image) ---
FRONTEND_DIST = Path(__file__).resolve().parent.parent / "static"
if FRONTEND_DIST.exists():
    FRONTEND_ROOT = FRONTEND_DIST.resolve()
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}")
    def spa_catch_all(full_path: str):
        name = full_path.strip("/")
        if name:
            # The file as named (favicon.svg, ...), then an extra Vite page
            # (/login -> login.html). Only ever serve files inside FRONTEND_DIST.
            for candidate in (FRONTEND_DIST / name, FRONTEND_DIST / f"{name}.html"):
                resolved = candidate.resolve()
                if resolved.is_relative_to(FRONTEND_ROOT) and resolved.is_file():
                    return FileResponse(resolved)
        return FileResponse(FRONTEND_DIST / "index.html")
