# SPDX-License-Identifier: AGPL-3.0-only
"""Phrase evidence in audio seconds and validated single-undo edits in grid ticks."""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache

from namioto import i18n
from namioto.ipc import NOTE_STEP_TICKS, IpcError
from namioto.karaoke.canonical import rebuild
from namioto.karaoke.model import Chapter, Lyrics
from namioto.karaoke.operations import NoteRun, SoundRef
from namioto.karaoke.parser import parse
from namioto.karaoke.writer import dumps
from namioto.lyricmap import faithful
from namioto.lyricmap.channels import split
from namioto.lyricmap.notes import TimedNote, resolve
from namioto.ui.ipc_commands import _flag, _number, _text, _whole


def ownership(part, notes):
    resolved = resolve(notes, include_branches=False)
    _, ids = faithful.lay_out(part.text, resolved.stream)
    return (
        {ref: row[i] for refs, row in zip(part.refs, ids, strict=True) for i, ref in enumerate(refs)},
        {note.id for note in resolved.filtered},
    )


def wire(bridge, note):
    view = bridge.window.view
    return bridge.wire_note(note.pitch, view.to_beats(note.start), view.to_beats(note.end), note.id)


@lru_cache(maxsize=8)
def _krc_lines(text):
    lines = (line for chapter in parse(text).chapters for line in chapter.lines)
    return tuple(dumps(Lyrics([Chapter([line])]), dotted=True) for line in lines)


def _groups(runs):
    return [{"sounds": [ref.index for ref in run.sounds], "slots": run.slots} for run in runs]


def _voice_content(part):
    sounds = tuple(
        tuple((sound.base, sound.reading, sound.color_channel) for sound in row.sounds) for row in part.lines
    )
    return tuple(refs[0].line for refs in part.refs), part.text, sounds


_SECONDS_FIELDS = {
    "start",
    "end",
    "duration",
    "time",
    "cell_seconds",
    "raw",
    "snapped",
    "finer_grid",
    "harmonic_drop",
    "peak_at",
}


def review_times(value, field=""):
    """Format phrase evidence on the wire, keeping model jobs and edit inputs at full precision."""
    if isinstance(value, dict):
        return {key: review_times(item, key) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [review_times(item, field) for item in value]
    if isinstance(value, float):
        if field.endswith("_ms"):
            return round(value)
        if field in _SECONDS_FIELDS:
            return round(value, 3)
    return value


class Phrase:
    def __init__(self, window, line, channel):
        self.window = window
        self.text = window.lyrics_text
        self.line = line
        self.channel = channel
        self.notes = [TimedNote(*row) for row in window._target_notes(channel)]
        self.runs = []
        if line is None:
            return
        self.parts = split(self.text)
        self.part = self.parts.get(channel)
        if self.part is None:
            raise IpcError("bad_params", "No lyrics on this channel")
        self.all_refs = [ref for row in self.part.refs for ref in row]
        self.refs = [ref for ref in self.all_refs if ref.line == line]
        if not self.refs:
            raise IpcError("bad_params", "No sounds for this channel on this display line")
        self.ids, self.filtered = ownership(self.part, self.notes)
        self.owned = {i for ref in self.refs for i in self.ids[ref]}
        self.layout = faithful.structure(self.text)
        self.krc = _krc_lines(self.text)[line]
        self.runs = [run for run in self.layout.runs if run.sounds[0] in self.refs]
        first = self.all_refs.index(self.refs[0])
        neighborhood = self.all_refs[max(first - 1, 0) : first + len(self.refs) + 1]
        nearby_ids = {i for ref in neighborhood for i in self.ids[ref]}
        version = [
            window.audio_path,
            str(window.project_path),
            self.krc,
            line,
            channel,
            [(r.line, r.index, self.layout.lines[r.line].sounds[r.index].reading, self.ids[r]) for r in neighborhood],
            [n for n in self.notes if n.id in nearby_ids],
            window.view.bpm,
            window.view.offset,
        ]
        self.revision = hashlib.sha256(json.dumps(version).encode()).hexdigest()

    def mapping(self):
        return _groups(self.runs)

    def inspect(self, bridge, params, context):
        jobs = [job for job in bridge.audio_jobs() if job["status"] == "complete"]
        if self.line is None:
            start = _number(params, "start", low=0)
            end = _number(params, "end", low=start)
            if end <= start:
                raise IpcError("bad_params", "end must be greater than start")
            notes = [note for note in self.notes if note.start < end and note.end > start]
            result = {"notes": [wire(bridge, note) for note in notes]}
        else:
            first = self.all_refs.index(self.refs[0])
            refs = self.all_refs[max(0, first - context) : first + len(self.refs) + context]
            ids = {i for ref in refs for i in self.ids[ref]}
            notes = [note for note in self.notes if note.id in ids]
            left = right = 0.0
            if notes:
                beat = self.window.view.seconds_per_beat
                left = max(0.0, min(n.start for n in notes) - beat)
                last_end = max(n.end for n in notes)
                right = last_end + beat
                if self.window.song.is_loaded:
                    right = max(last_end, min(right, self.window.song.duration))
            start = _number(params, "start", low=0, required=False, default=left)
            end = _number(params, "end", low=start, required=False, default=max(start, right))
            result = {
                "line": self.line,
                "revision": self.revision,
                "text": self.layout.lines[self.line].text,
                "krc": self.krc,
                "sounds": [self._sound(ref) for ref in refs],
                "mapping": self.mapping(),
                "notes": [wire(bridge, n) for n in notes if n.id in self.owned],
                "context_notes": [wire(bridge, n) for n in notes if n.id not in self.owned],
            }
        cells = _whole(params, "cells", required=False, default=2)
        if cells not in (1, 2, 4, 8, 16, 32):
            raise IpcError("bad_params", "Unsupported subdivisions per quarter note")
        estimate_phase = _flag(params, "estimate_phase", default=True)
        include_summary = _flag(params, "signal_summary", default=True)
        bpm = self.window.view.bpm
        game = next((job for job in jobs if job.get("kind") == "game"), None)
        recognition = next((job for job in jobs if job.get("kind") == "romajiasr"), None)
        result.update(
            channel=self.channel,
            audio=self.window.audio_path,
            time_unit="seconds",
            start=start,
            end=end,
            missing=[],
            grid={
                **bridge.note_grid(),
                "cells": cells,
                "cell_seconds": 60 / bpm / cells,
            },
        )
        if recognition is None:
            result["missing"].append("romajiasr")
        else:
            result["romajiasr_job"] = recognition["job"]
            result["romajiasr"] = [
                {"text": token["text"], "time": token["time"]}
                for token in recognition["tokens"]
                if start <= token["time"] < end
            ]
        quantization = []
        if game:
            grid = bridge.transcription_grid({"job": game["job"], "cells": cells, "estimate_phase": estimate_phase})

            quantization = [
                row
                for row in grid["quantization"]
                if (row["onset"]["raw"] < end and row["offset"]["raw"] > start)
                or (
                    row["quantized_index"] is not None
                    and row["onset"]["snapped"] < end
                    and row["offset"]["snapped"] > start
                )
            ]
            if not estimate_phase:
                for row in quantization:
                    for boundary in (row["onset"], row["offset"]):
                        for key in ("snapped", "finer_grid"):
                            tick = bridge.note_tick(self.window.view.to_beats(boundary[key]))
                            if tick % NOTE_STEP_TICKS == 0:
                                boundary[f"{key}_tick"] = tick
            result["game"] = {
                "job": game["job"],
                "offset_ms": grid["offset_ms"],
                "quantization": quantization,
            }
            if estimate_phase:
                result["grid"]["estimated_offset_ms"] = grid["offset_ms"]
        else:
            result["missing"].append("game")
        if include_summary:
            self._add_signal_summary(result, quantization, notes, start, end)
        result = review_times(result)
        # Sampled arrays carry exact frame spacing and continuation positions for paging.
        if _flag(params, "spectrum"):
            image = self.window.view.spectrum
            if image is None:
                result["missing"].append("spectrum")
            else:
                spectrum = image.spectrum
                from namioto.analysis.spectrum import MIDI_OFFSET

                a = min(spectrum.frames, spectrum.frame_at(start)) if start < spectrum.duration else spectrum.frames
                b = min(spectrum.frames, spectrum.frame_at(end) + 1) if end < spectrum.duration else spectrum.frames
                stop = min(b, a + 256)
                result["spectrum"] = {
                    "start": spectrum.time_at(a),
                    "step": spectrum.frame_ms / 1000,
                    "first_pitch": MIDI_OFFSET,
                    "frames": spectrum.table[a:stop].tolist(),
                    "next_start": spectrum.time_at(stop) if stop < b else None,
                }
        if _flag(params, "rms"):
            result["rms"] = rms_window(self.window.audio_path, start, end)
            if result["rms"] is None:
                result["missing"].append("rms")
        return result

    def _sound(self, ref):
        sound = self.layout.lines[ref.line].sounds[ref.index]
        return {
            "line": ref.line,
            "index": ref.index,
            "base": sound.base,
            "reading": sound.reading,
            "note_ids": self.ids[ref],
        }

    def _add_signal_summary(self, result, quantization, notes, start, end):
        from namioto.analysis.phrase_signal import summarize

        if quantization:
            identity = [{"raw_index": row["raw_index"], "pitch": row["pitch"]} for row in quantization]
            ranges = [
                tuple((row["onset"][kind], row["offset"][kind], row["pitch"]) for kind in ("raw", "snapped"))
                for row in quantization
            ]
        else:
            notes = [note for note in notes if note.start < end and note.end > start]
            identity = [{"note_id": note.id, "pitch": note.pitch} for note in notes]
            ranges = [((note.start, note.end, note.pitch),) * 2 for note in notes]
        gaps = self._unmapped_gaps(start, end)
        if not ranges and not gaps:
            return
        path = self.window.audio_path
        image = self.window.view.spectrum
        summary = (
            summarize(
                path,
                ranges,
                self.window.project_settings.analysis.a4,
                spectrum=image.spectrum if image is not None else None,
                unmapped_gaps=[(gap["start"], gap["end"]) for gap in gaps],
            )
            if path
            else None
        )
        if summary is None:
            result["missing"].append("signal_summary")
            return
        for row, key in zip(summary["notes"], identity, strict=True):
            row.update(key)
        for row, gap in zip(summary.get("unmapped_gaps", ()), gaps, strict=True):
            row.update(gap)
        result["signal_summary"] = summary

    def _unmapped_gaps(self, start, end):
        """Name explicit zero-slot sounds between mapped notes on the requested line."""
        dropped = {ref for run in self.runs if run.slots == 0 for ref in run.sounds}
        if not dropped:
            return []
        by_id = {note.id: note for note in self.notes}
        gaps, pending = [], []
        previous = None
        for ref in self.refs:
            ids = self.ids[ref]
            if ids:
                following = by_id[ids[0]]
                if pending and previous is not None:
                    low, high = max(start, previous.end), min(end, following.start)
                    if low < high:
                        gaps.append({"sounds": list(pending), "start": low, "end": high})
                previous = by_id[ids[-1]]
                pending.clear()
            elif ref in dropped:
                pending.append(ref.index)
            else:
                previous = None
                pending.clear()
        return gaps

    def _replace_krc(self, krc):
        replacement = parse(krc)
        lines = [line for chapter in replacement.chapters for line in chapter.lines]
        if len(lines) != 1:
            raise IpcError("bad_params", "Supply KRC for exactly one display line")
        document = parse(self.text)
        at = self.line
        for chapter in document.chapters:
            if at < len(chapter.lines):
                chapter.lines[at] = lines[0]
                break
            at -= len(chapter.lines)
        text = dumps(document, dotted=True)
        parts = split(text)
        if parts.keys() != self.parts.keys() or any(
            _voice_content(part) != _voice_content(parts[channel])
            for channel, part in self.parts.items()
            if channel != self.channel
        ):
            raise IpcError("bad_params", "KRC edit changes another lyric channel")
        part = parts[self.channel]
        refs = {ref for row in part.refs for ref in row if ref.line == self.line}
        if not refs:
            raise IpcError("bad_params", "No sounds for the selected channel on the replacement line")
        runs = [run for run in faithful.structure(text).runs if run.sounds[0] in refs]
        return text, part, refs, _groups(runs)

    def _remap(self, groups):
        if not isinstance(groups, list):
            raise IpcError("bad_params", "Supply mapping or one KRC display line")
        runs = []
        for group in groups:
            if not isinstance(group, dict) or not isinstance(group.get("sounds"), list):
                raise IpcError("bad_params", "Each group needs sound indices and slots")
            refs = tuple(SoundRef(self.line, _whole({"i": i}, "i", low=0)) for i in group["sounds"])
            runs.append(NoteRun(refs, _whole(group, "slots", low=0)))
        if [r for run in runs for r in run.sounds] != self.refs:
            raise IpcError("bad_params", "Cover the phrase sounds in order")
        if runs == self.runs:
            return self.text, self.part
        plan = [r for r in self.layout.runs if r not in self.runs] + runs
        text = rebuild(self.text, plan, line_indices=[self.line])
        return text, split(text)[self.channel]

    def apply(self, bridge, params):
        if _text(params, "revision") != self.revision:
            raise IpcError("conflict", "Phrase source changed; read it again")
        view = self.window.view
        if view.gesture_active or view._locked(self.channel):
            raise IpcError("busy", "Finish the gesture or unlock the channel first")
        preview = _flag(params, "preview", True)
        entries = params.get("notes")
        if not isinstance(entries, list):
            raise IpcError("bad_params", "Supply a notes array")
        if "krc" in params:
            if "mapping" in params:
                raise IpcError("bad_params", "Supply one of krc or mapping")
            text, part, refs, groups = self._replace_krc(_text(params, "krc"))
        else:
            groups = params.get("mapping")
            text, part = self._remap(groups)
            refs = self.refs
        if sum(group["slots"] for group in groups) != len(entries):
            raise IpcError("bad_params", "Supply one note per slot")
        arriving = []
        roll_notes = []
        original = {n.id: n for n in view.notes() if n.id in self.owned}
        next_id = view.document.next_id
        previous_end_tick = None
        for entry in entries:
            if not isinstance(entry, dict):
                raise IpcError("bad_params", "every note must be an object")
            if "id" in entry:
                key = _whole(entry, "id", low=1)
                if key not in original:
                    raise IpcError("bad_params", "Note ID belongs outside this phrase")
            else:
                key = next_id
                next_id += 1
            if entry.keys() == {"id"}:
                note = original[key]
                pitch, beat_start, beat_duration = note.pitch, note.start, note.duration
                previous_end_tick = None
            else:
                pitch, start_tick, end_tick, channel = bridge.note_spec(entry, phrase=True)
                if channel not in (None, self.channel):
                    raise IpcError("bad_params", "Note channel differs from phrase channel")
                if previous_end_tick is not None and start_tick < previous_end_tick:
                    raise IpcError("bad_params", "Phrase notes overlap or are out of order")
                beat_start, beat_duration = bridge.note_range(start_tick, end_tick)
                previous_end_tick = end_tick
            roll_notes.append((pitch, beat_start, beat_duration, self.channel, key))
            arriving.append(
                TimedNote(view.to_seconds(beat_start), view.to_seconds(beat_start + beat_duration), pitch, key)
            )
        keys = [n.id for n in arriving]
        if len(set(keys)) != len(keys) or arriving != sorted(arriving):
            raise IpcError("bad_params", "Notes must be ordered with unique IDs")
        kept = [n for n in self.notes if n.id not in self.owned]
        ids, filtered = ownership(part, kept + arriving)
        outside = [ref for ref in self.all_refs if ref.line != self.line]
        if (
            filtered != self.filtered
            or {i for r in refs for i in ids[r]} != set(keys)
            or any(ids[r] != self.ids[r] for r in outside)
        ):
            raise IpcError("bad_params", "Edit overlaps another note or changes ownership outside the phrase")
        following = next((r for r in outside if r.line > self.line), None)
        old = [n for n in self.notes if n.id in self.owned]
        if not preview and (old != arriving or text != self.text):
            carry = [(n.pitch, n.start, n.duration, n.channel, n.id) for n in view.notes() if n.id not in self.owned]
            with bridge.group_changes(), view.lyric_edit(i18n.tr("Edit lyrics")):
                if not self.window._on_lyrics_saved(text):
                    raise IpcError("failed", "Could not apply the mapping")
                view.set_notes(carry + roll_notes)
        return {
            "preview": preview,
            "grid": bridge.note_grid(),
            "before": {"notes": [wire(bridge, n) for n in old], "mapping": self.mapping(), "krc": self.krc},
            "after": {
                "notes": [wire(bridge, n) for n in arriving],
                "mapping": groups,
                "krc": _krc_lines(text)[self.line],
            },
            "next_sound": None
            if following is None
            else {
                "line": following.line,
                "index": following.index,
                "before": self.ids[following],
                "after": ids[following],
            },
        }


def rms_window(path, start, end):
    """20 ms RMS per source channel, up to 256 windows per page."""
    import numpy as np
    import soundfile as sf

    if not path:
        return None
    try:
        with sf.SoundFile(path) as audio:
            rate = audio.samplerate
            step = max(1, round(rate * 0.020))
            a = min(len(audio), round(start * rate))
            b = min(len(audio), round(end * rate))
            audio.seek(a)
            samples = audio.read(min(256 * step, b - a), always_2d=True)
    except OSError, sf.LibsndfileError:
        return None
    values = [np.sqrt(np.mean(samples[i : i + step] ** 2, axis=0)).tolist() for i in range(0, len(samples), step)]
    return {
        "start": a / rate,
        "step": step / rate,
        "linear_rms": values,
        "next_start": (a + len(samples)) / rate if a + len(samples) < b else None,
    }
