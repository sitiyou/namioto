# SPDX-License-Identifier: AGPL-3.0-only
"""Read lyrics and exact note timings from a saved project or matched KRC and MIDI."""

from collections.abc import Sequence
from pathlib import Path

from namioto import project
from namioto.karaoke.operations import SoundRef
from namioto.karaoke.timed_lyrics import TimedLyrics
from namioto.lyric_colors import DEFAULT_COLORS
from namioto.lyricmap import faithful
from namioto.lyricmap.channels import split
from namioto.lyricmap.faithful import Span
from namioto.lyricmap.notes import TimedNote, resolve
from namioto.lyricmap.verify import faithful_gate


def build_song(krc: str, data: bytes, *, wavetone: bool = False) -> TimedLyrics:
    from namioto import midi

    imported = midi.read_bytes(data, wavetone=wavetone)
    if imported.dropped or imported.left_out:
        raise ValueError("the MIDI contains incomplete notes or unsupported channels")
    return _build_note_song(krc, imported.notes, imported.bpm)


def load_project_input(path: str | Path) -> TimedLyrics:
    """Read saved lyrics and note times without opening the project's audio."""
    source = project.load(path)
    if source.lyrics is None:
        raise ValueError("the project has no lyrics")
    colors = {
        channel: getattr(source.settings.lyric_colors, f"channel_{channel}").lstrip("#").upper()
        for channel in range(len(DEFAULT_COLORS))
    }
    return _build_note_song(source.lyrics.text, source.notes, source.settings.tempo.bpm, colors=colors)


def _build_note_song(
    krc: str, notes: Sequence[project.Note], bpm: float, *, colors: dict[int, str] | None = None
) -> TimedLyrics:
    lines = faithful.structure(krc).lines
    if not lines or not any(line.sounds for line in lines):
        raise ValueError("the lyrics have no sounds")
    owners = {sound.channel for line in lines for sound in line.sounds}
    if len(owners) == 1 and -1 not in owners:
        # This voice already has original sound indices and literal NOTE groups.
        channel = next(iter(owners))
        rows = _channel_spans(channel, krc, notes)
        return TimedLyrics(lines, tuple(map(tuple, rows)), bpm, colors or {})
    spans = [[None] * len(line.sounds) for line in lines]
    for channel, part in split(krc).items():
        rows = _channel_spans(channel, part.text, notes)
        for refs, row in zip(part.refs, rows, strict=True):
            for ref, span in zip(refs, row, strict=True):
                spans[ref.line][ref.index] = span
    return TimedLyrics(lines, tuple(tuple(row) for row in spans), bpm, colors or {})


def _channel_spans(channel: int, text: str, notes: Sequence[project.Note]) -> list[list[Span]]:
    resolved_notes = resolve(
        (
            TimedNote(note.start, note.start + note.duration, note.pitch, index)
            for index, note in enumerate(notes)
            if note.channel == channel
        ),
        include_branches=False,
    )
    rows = faithful.read(text, resolved_notes.stream)
    dropped = tuple(
        SoundRef(line, index)
        for line, groups in enumerate(faithful.structure(text).groups)
        for slots, indices in groups if slots == 0
        for index in indices
    )
    gate = faithful_gate(
        rows,
        resolved_notes.stream,
        filtered=resolved_notes.filtered,
        subtitle=True,
        dropped=dropped,
    )
    if not gate.open():
        raise ValueError(f"channel {channel}: " + "; ".join(problem.message for problem in gate.problems))
    return rows
