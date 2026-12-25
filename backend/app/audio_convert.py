"""
Audio conversion with ffmpeg (PLAN.md §3.4).

ffmpeg on the server is the source of truth for the output: whatever the
browser recorded (webm/opus, mp4/aac, ...), the saved file always has exactly
the configured format, channel count and sample rate.

After converting, ffprobe reads the output back, so callers get the sample
rate, channels and duration that were actually produced, not just what was
asked for. These go into the `recordings` table.
"""
from __future__ import annotations

import json
import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .config import get_settings

logger = logging.getLogger("app.audio_convert")


@dataclass(frozen=True)
class OutputFormat:
    extension: str
    content_type: str
    codec_args: tuple[str, ...]


FORMATS: dict[str, OutputFormat] = {
    "flac": OutputFormat("flac", "audio/flac", ("-c:a", "flac")),
    "wav": OutputFormat("wav", "audio/wav", ("-c:a", "pcm_s16le")),
    "mp3": OutputFormat("mp3", "audio/mpeg", ("-c:a", "libmp3lame", "-b:a", "192k")),
}
CHANNELS = {"mono": "1", "stereo": "2"}
PRESERVE = "preserve"


class AudioConversionError(Exception):
    pass


@dataclass(frozen=True)
class ConversionResult:
    sample_rate: int
    channels: int
    duration_seconds: float | None
    extension: str
    content_type: str


def _validate(format: str, sample_rate: str, channels: str) -> None:
    if format not in FORMATS:
        raise ValueError(f"Unsupported output format {format!r}; expected one of {sorted(FORMATS)}")
    if channels not in CHANNELS:
        raise ValueError(f"Unsupported channels {channels!r}; expected one of {sorted(CHANNELS)}")
    if sample_rate != PRESERVE and not (sample_rate.isdigit() and 8000 <= int(sample_rate) <= 192000):
        raise ValueError(f"Unsupported sample rate {sample_rate!r}; expected {PRESERVE!r} or 8000-192000")


def ffmpeg_args(format: str, sample_rate: str, channels: str) -> list[str]:
    """The ffmpeg output options for these settings (without input/output paths)."""
    _validate(format, sample_rate, channels)
    args = ["-ac", CHANNELS[channels]]
    if sample_rate != PRESERVE:  # "preserve": no -ar, so ffmpeg keeps the input rate
        args += ["-ar", sample_rate]
    args += FORMATS[format].codec_args
    return args


def _ffprobe_binary() -> str:
    """ffprobe sits next to ffmpeg; derive it from the configured ffmpeg path."""
    ffmpeg = Path(get_settings().ffmpeg_binary)
    return str(ffmpeg.with_name(ffmpeg.name.replace("ffmpeg", "ffprobe")))


def _probe(path: str) -> tuple[int, int, float | None]:
    cmd = [
        _ffprobe_binary(), "-v", "error", "-select_streams", "a:0",
        "-show_entries", "stream=sample_rate,channels:format=duration", "-of", "json", path,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise AudioConversionError(f"ffprobe failed with exit code {proc.returncode}: {proc.stderr[-2000:]}")
    try:
        info = json.loads(proc.stdout)
        stream = info["streams"][0]
        duration = info.get("format", {}).get("duration")
        return int(stream["sample_rate"]), int(stream["channels"]), float(duration) if duration else None
    except (KeyError, IndexError, ValueError, TypeError) as exc:
        raise AudioConversionError(f"ffprobe returned no audio stream info for {path}") from exc


def convert(input_path: str, output_path: str, *, format: str, sample_rate: str, channels: str) -> ConversionResult:
    """Convert `input_path` to `output_path` with the given output settings.

    format: "flac" | "wav" | "mp3"; sample_rate: "preserve" or e.g. "16000";
    channels: "mono" | "stereo". Raises ValueError for unsupported settings and
    AudioConversionError if ffmpeg or ffprobe fails.
    """
    cmd = [get_settings().ffmpeg_binary, "-y", "-i", input_path, *ffmpeg_args(format, sample_rate, channels), output_path]

    logger.info("Running ffmpeg: %s", " ".join(cmd))
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        logger.error("ffmpeg failed (code %d): %s", proc.returncode, proc.stderr)
        raise AudioConversionError(
            f"ffmpeg conversion failed with exit code {proc.returncode}: {proc.stderr[-2000:]}"
        )

    rate, n_channels, duration = _probe(output_path)
    fmt = FORMATS[format]
    return ConversionResult(rate, n_channels, duration, fmt.extension, fmt.content_type)
