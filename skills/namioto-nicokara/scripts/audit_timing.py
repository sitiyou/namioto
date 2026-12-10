# SPDX-License-Identifier: AGPL-3.0-only
"""Audit saved NOTE structure, grid placement, and reasons for finer notation."""

import argparse
import json
import sys
from collections import Counter, defaultdict
from itertools import pairwise
from pathlib import Path

from namioto import project
from namioto.lyricmap import faithful
from namioto.lyricmap.channels import split
from namioto.lyricmap.notes import TimedNote, resolve

# The project stores note times to 0.1 ms and grid phase to whole milliseconds.
TOLERANCE = 0.001
GRIDS = {"eighth": 2, "sixteenth": 4, "thirty_second": 8}


def grid_at(time, beat, phase):
    for name, cells in GRIDS.items():
        step = beat / cells
        position = time - phase
        if abs(position - round(position / step) * step) <= TOLERANCE:
            return name
    return "outside_32nd"


def audit_voice(source, channel, part, game, reasons):
    beat = 60 / source.settings.tempo.bpm
    phase = source.settings.editor.grid_offset_ms / 1000
    notes = [
        TimedNote(note.start, note.start + note.duration, note.pitch, index)
        for index, note in enumerate(source.notes)
        if note.channel == channel
    ]
    stream = resolve(notes, include_branches=False).stream
    _, owners = faithful.lay_out(part.text, stream)
    labels = defaultdict(list)
    line_for = {}
    for refs, row, line in zip(part.refs, owners, part.lines, strict=True):
        for ref, ids, sound in zip(refs, row, line.sounds, strict=True):
            for index in ids:
                line_for[index] = ref.line + 1
                labels[index].append(sound.reading)

    counts = {side: Counter(dict.fromkeys((*GRIDS, "outside_32nd"), 0)) for side in ("start", "end")}
    exceptions = []
    notation_exceptions = []
    for note in notes:
        start_grid = grid_at(note.start, beat, phase)
        end_grid = grid_at(note.end, beat, phase)
        for side, time, grid in (
            ("start", note.start, start_grid), ("end", note.end, end_grid)
        ):
            counts[side][grid] += 1
            if grid != "eighth":
                exceptions.append(
                    {
                        "line": line_for.get(note.id),
                        "reading": "".join(labels[note.id]),
                        "side": side,
                        "seconds": round(time, 4),
                        "grid": grid,
                    }
                )
        duration_grid = grid_at(note.end - note.start, beat, 0)
        if start_grid != "eighth" or duration_grid != "eighth":
            key = f"{channel}/{note.start:.4f}/{note.end:.4f}/{note.pitch}"
            notation_exceptions.append(
                {
                    "key": key,
                    "line": line_for.get(note.id),
                    "reading": "".join(labels[note.id]),
                    "start": round(note.start, 4),
                    "end": round(note.end, 4),
                    "pitch": note.pitch,
                    "start_grid": start_grid,
                    "duration_grid": duration_grid,
                    "reason": reasons.get(key, "").strip() or None,
                }
            )

    gaps = []
    for left, right in pairwise(stream):
        duration = right.start - left.end
        line = line_for.get(left.id)
        if duration <= TOLERANCE or line is None or line != line_for.get(right.id):
            continue
        gap = {
            "line": line,
            "from": "".join(labels[left.id]),
            "to": "".join(labels[right.id]),
            "start": round(left.end, 4),
            "end": round(right.start, 4),
            "beats": round(duration / beat, 3),
        }
        if game is not None:
            gap["game_note_spans_gap"] = any(start <= left.end and end >= right.start for start, end in game)
        gaps.append(gap)
    gaps.sort(key=lambda gap: (gap.get("game_note_spans_gap", False), gap["beats"]), reverse=True)
    return {
        "channel": channel,
        "grid_counts": counts,
        "within_line_gaps": gaps,
        "grid_exceptions": exceptions,
        "notation_exceptions": notation_exceptions,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--game", type=Path, help="raw GAME transcription JSON for the selected voice")
    parser.add_argument("--channel", type=int, help="lyric channel number (default: all)")
    parser.add_argument("--reasons", type=Path, help="JSON object of exception keys and their reasons")
    args = parser.parse_args()
    try:
        source = project.load(args.project)
        parts = split(source.lyrics.text) if source.lyrics else {}
        if not parts:
            parser.error("the project has no lyric channels")
        if args.channel is not None:
            if args.channel not in parts:
                parser.error(f"no lyrics on channel {args.channel}")
            parts = {args.channel: parts[args.channel]}
        game = None
        if args.game:
            if len(parts) != 1:
                parser.error("select the GAME vocal's channel with --channel")
            rows = json.loads(args.game.read_text(encoding="utf-8"))["notes"]
            game = [(float(row["onset"]), float(row["offset"])) for row in rows]
        reasons = {}
        if args.reasons is not None:
            reasons = json.loads(args.reasons.read_text(encoding="utf-8"))
            if not isinstance(reasons, dict) or any(not isinstance(reason, str) for reason in reasons.values()):
                parser.error("reasons must be a JSON object with string values")
        report = {
            "bpm": source.settings.tempo.bpm,
            "grid_offset_ms": source.settings.editor.grid_offset_ms,
            "voices": [audit_voice(source, ch, part, game, reasons) for ch, part in parts.items()],
        }
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.reasons is not None:
        missing = [
            row["key"]
            for voice in report["voices"]
            for row in voice["notation_exceptions"]
            if row["reason"] is None
        ]
        if missing:
            print("Missing notation reasons for " + ", ".join(missing), file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
