# SPDX-License-Identifier: AGPL-3.0-only
"""Validated lyric timings shared between project readers and renderers."""

from dataclasses import dataclass, field

from namioto.karaoke.sounds import SoundLine


@dataclass(frozen=True)
class TimedLyrics:
    """Lyric lines and their per-sound spans, in absolute song seconds.

    Each entry in spans matches the sound at the same position in its line.
    Dropped sounds have no span. The line keeps the text, readings, chapter and channels.
    """

    lines: tuple[SoundLine, ...]
    spans: tuple[tuple[tuple[float, float] | None, ...], ...]
    bpm: float
    channel_colors: dict[int, str] = field(default_factory=dict)
