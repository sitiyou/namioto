# SPDX-License-Identifier: AGPL-3.0-only
"""What a remote caller may ask the editor to do: `WindowBridge` registers the methods of the
interface onto an `IpcServer`'s dispatcher and drives the `MainWindow` behind them.

This is the remote control's whole vocabulary. A method validates its parameters, does one thing to
the window, and answers with what the interface now holds, so a client never has to guess. Note
edits use integer ticks relative to the editor's beat grid. Audio and analysis windows use
absolute seconds.

The bridge also pushes events: any change to the notes, the channels, the tempo or the lyrics is
broadcast as a fresh `state`, a play, pause or stop as `transport`, and a status-bar message as
`message`, so a watcher can follow along without polling.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import math
import sys
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any
from uuid import uuid4

from PySide6.QtCore import Slot

from namioto import __version__, ipc, midi, project, subtitle
from namioto.analysis import devices
from namioto.channels import CHANNEL_COUNT, Channel, free_channel
from namioto.channels import set_field as channel_set_field
from namioto.ipc import IpcError
from namioto.karaoke import KrcError
from namioto.ui.loading import LoadingThread
from namioto.ui.roll import PITCH_MAX, PITCH_MIN

ANALYSIS_DEVICE_PARAM = "auto (default), cpu or gpu"


def _required(params: dict, name: str) -> Any:
    if name not in params:
        raise IpcError("bad_params", f"{name} is required")
    return params[name]


def _text(params: dict, name: str, *, required: bool = True, default: str | None = None) -> str:
    value = _string(params, name, required=required, default=default)
    if not value:
        raise IpcError("bad_params", f"{name} must be a non-empty string")
    return value


def _string(params: dict, name: str, *, required: bool = True, default: str | None = None) -> str:
    if name not in params:
        if required:
            raise IpcError("bad_params", f"{name} is required")
        return default if default is not None else ""
    value = params[name]
    if not isinstance(value, str):
        raise IpcError("bad_params", f"{name} must be a string")
    return value


def _number(
    params: dict,
    name: str,
    *,
    required: bool = True,
    default: float | None = None,
    low: float | None = None,
    high: float | None = None,
) -> float:
    if name not in params:
        if required:
            raise IpcError("bad_params", f"{name} is required")
        return float(default) if default is not None else 0.0
    value = params[name]
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise IpcError("bad_params", f"{name} must be a finite number")
    number = float(value)
    if low is not None and number < low:
        raise IpcError("bad_params", f"{name} must be at least {low:g}")
    if high is not None and number > high:
        raise IpcError("bad_params", f"{name} must be at most {high:g}")
    return number


def _whole(
    params: dict,
    name: str,
    *,
    required: bool = True,
    default: int | None = None,
    low: int | None = None,
    high: int | None = None,
) -> int:
    value = _number(params, name, required=required, default=default, low=low, high=high)
    if value != int(value):
        raise IpcError("bad_params", f"{name} must be a whole number")
    return int(value)


def _flag(params: dict, name: str, default: bool = False) -> bool:
    value = params.get(name, default)
    if not isinstance(value, bool):
        raise IpcError("bad_params", f"{name} must be true or false")
    return value


def _tick(params: dict, name: str) -> int:
    value = _required(params, name)
    if type(value) is not int or abs(value) >= 2**53:
        raise IpcError("bad_params", f"{name} must be a safe integer tick")
    if value % ipc.NOTE_STEP_TICKS:
        raise IpcError("bad_params", f"{name} must be a multiple of {ipc.NOTE_STEP_TICKS} ticks")
    return value


def _note_fields(entry: Any, allowed: set[str]) -> None:
    if not isinstance(entry, dict):
        raise IpcError("bad_params", "every note must be an object")
    unknown = entry.keys() - allowed
    if unknown:
        raise IpcError("bad_params", f"Unknown note fields: {', '.join(sorted(unknown))}")


def _analysis_device(params: dict) -> str:
    device = _text(params, "device", required=False, default=devices.DEFAULT_RUN)
    if device not in devices.RUN_CHOICES:
        raise IpcError("bad_params", "device must be auto, cpu or gpu")
    return device


class AudioAnalysis(LoadingThread):
    """Run an audio analysis off the editor event loop and deliver its result on completion."""

    def __init__(self, audio: str, analyze: Callable[[Path], dict]):
        super().__init__(audio)
        self.analyze = analyze
        self.result: dict | IpcError = IpcError("failed", "Audio analysis finished without a result")
        self.reply: Callable[[dict | IpcError], None] | None = None
        self.failed.connect(self._set_error)
        self.finished.connect(self._deliver)

    def load(self) -> None:
        self.result = self.analyze(self.path)

    @Slot(str)
    def _set_error(self, error: str) -> None:
        self.result = IpcError("failed", error)

    @Slot()
    def _deliver(self) -> None:
        reply, self.reply = self.reply, None
        if reply is not None:
            reply(self.result)


class WindowBridge:
    """The remote methods over one `MainWindow`, and the events its changes raise."""

    def __init__(self, window, server):
        self.window = window
        self.server = server
        self.dispatcher = server.dispatcher
        self._connections: list[tuple] = []
        self._tempo_worker = None
        self._tempo_job = {}
        self._game_process = None
        self._alignment_worker = None
        self._clip_worker = None
        self._recognition_worker = None
        self._analysis_jobs = {}
        self._group_changes = False
        self._subtitle_revision = 0
        self._register()
        self._watch()

    # --- the vocabulary ---------------------------------------------------

    def _register(self) -> None:
        add = self.dispatcher.register
        add("ping", self.ping, summary="Check that the editor is listening")
        add("version", self.version, summary="The editor's and the protocol's versions")
        add("commands", self.commands, summary="Every method this editor offers")
        add("state.get", self.get_state, summary="The whole state of the open session")

        add("transport.play", self.play, summary="Start playing from the playhead")
        add("transport.pause", self.pause, summary="Pause, keeping the playhead")
        add("transport.toggle", self.toggle, summary="Play when paused, pause when playing")
        add("transport.stop", self.stop, summary="Stop and rewind to the start")
        add("transport.play_from_start", self.play_from_start, summary="Rewind, then play")
        add(
            "transport.seek",
            self.seek,
            summary="Move the playhead to seconds, a beat, or a fraction of the audio",
            params={"seconds?": "position in seconds", "beat?": "position in beats", "fraction?": "0 to 1"},
        )
        add("transport.position", self.position, summary="Where the transport is right now")
        add("transport.set_bpm", self.set_bpm, summary="Set the tempo of the beat grid", params={"bpm": "20 to 300"})
        add(
            "transport.set_speed",
            self.set_speed,
            summary="Set the playback speed, pitch unchanged",
            params={"speed": "0.10 to 2.00"},
        )
        add(
            "transport.set_grid_offset",
            self.set_grid_offset,
            summary="Slide the drawn grid by milliseconds",
            params={"ms": "-500 to 500"},
        )

        add("document.notes", self.notes, summary="Every note in grid-relative ticks")
        add(
            "document.add_notes",
            self.add_notes,
            summary="Add notes to the roll",
            params={"notes": "[{pitch, start_tick, end_tick, channel?}]"},
        )
        add(
            "document.remove_notes",
            self.remove_notes,
            summary="Remove the notes that match these specs",
            params={"notes": "[{pitch, start_tick, channel?, end_tick?}] or [{id}]"},
        )
        add("document.clear_notes", self.clear_notes, summary="Remove every note")
        add(
            "document.replace_notes",
            self.replace_notes,
            summary="Replace every note, and the channels when given",
            params={"notes": "[{pitch, start_tick, end_tick, channel?}]", "channels?": "the channel list"},
        )
        add(
            "document.quantize",
            self.quantize,
            summary="Snap the notes onto the grid",
            params={"cell?": "grid cell in beats, the current snap when omitted"},
        )
        add(
            "document.import_midi",
            self.import_midi,
            summary="Replace the notes with a MIDI file",
            params={"path": "the .mid file", "force?": "discard unsaved changes"},
        )

        add("channels.list", self.channels, summary="Every MIDI channel")
        add(
            "channels.add",
            self.add_channel,
            summary="Add a channel on the first free number, or the one named",
            params={"channel?": "0 to 15", "program?": "0 to 127", "name?": "a label", "volume?": "0 to 127"},
        )
        add(
            "channels.set",
            self.set_channel,
            summary="Change one channel's fields",
            params={
                "channel": "0 to 15",
                "name?": "a label",
                "color?": "#rrggbb",
                "program?": "0 to 127",
                "volume?": "0 to 127",
                "mute?": "a switch",
                "visible?": "a switch",
                "lock?": "a switch",
            },
        )
        add(
            "channels.remove",
            self.remove_channel,
            summary="Drop a channel and the notes on it",
            params={"channel": "0 to 15"},
        )
        add(
            "channels.activate",
            self.activate_channel,
            summary="Make a channel the one notes are drawn into",
            params={"channel": "0 to 15"},
        )

        add(
            "view.set_zoom",
            self.set_zoom,
            summary="Set the horizontal and vertical zoom",
            params={"x?": "pixels per beat", "y?": "pixels per row"},
        )
        add("view.set_snap", self.set_snap, summary="Set the snap grid", params={"beats": "one of the snap cells"})
        add(
            "view.set_division",
            self.set_division,
            summary="Divide the time axis by beats or by seconds",
            params={"division": "beats or seconds"},
        )
        add(
            "spectrum.frames",
            self.spectrum_frames,
            summary="Read consecutive note-band amplitudes from the loaded spectrum",
            params={"start": "audio time in seconds", "count?": "up to 256 frames, default 1"},
        )
        add(
            "spectrum.set",
            self.set_spectrum,
            summary="Set the spectrum's display values",
            params={"gain?": "10 to 600", "contrast?": "0.2 to 4.0"},
        )
        add(
            "mix.set_volume",
            self.set_volume,
            summary="Set one layer's volume",
            params={"layer": "audio or midi", "volume": "0 to 100"},
        )

        add("project.open", self.open_project, summary="Open a .nto project", params={"path": "the file"})
        add(
            "project.save",
            self.save_project,
            summary="Write the open project, to `path` when given",
            params={"path?": "where to write it"},
        )
        add(
            "project.export_midi",
            self.export_midi,
            summary="Write the notes out as MIDI",
            params={"path": "the .mid file"},
        )
        add(
            "project.export_krc",
            self.export_krc,
            summary="Write the lyrics out as a .krc",
            params={"path": "the .krc file"},
        )
        add(
            "project.export_lyrics",
            self.export_lyrics,
            summary="Export line-timed ASS from the current lyric mapping",
            params={
                "path": "the .ass file",
                "save_krc?": "KRC export path",
                "save_midi?": "MIDI export path",
            },
        )
        add(
            "project.export_source",
            self.export_source,
            summary="Snapshot the current KRC, base64 MIDI and ASS settings without writing files",
        )
        add(
            "audio.open",
            self.open_audio,
            summary="Start an untitled document from an audio file",
            params={
                "path": "the audio file",
                "analysis?": "channels, t_num, fft_points, a4",
                "force?": "discard unsaved changes",
            },
        )
        add(
            "analysis.detect_bpm",
            self.detect_bpm,
            summary="Estimate tempo from the loaded audio",
            params={"algorithm?": "wavetone (default), librosa or tempocnn"},
        )
        add(
            "analysis.bpm_result",
            self.bpm_result,
            summary="Poll for tempo estimates and candidate scores",
            params={"job": "ID returned by analysis.detect_bpm"},
        )
        add(
            "analysis.transcription_grid",
            self.transcription_grid,
            summary="Preview GAME notes on the beat grid with boundary review cues",
            params={
                "job": "completed GAME job ID",
                "cells": "subdivisions per quarter note: 1, 2, 4, 8, 16 or 32",
                "estimate_phase?": "estimate offset from note attacks instead of using the editor offset",
            },
        )
        add(
            "analysis.transcribe",
            self.start_transcription,
            summary="Measure melody notes from the current vocal using GAME",
            params={
                "size?": "small, medium or large",
                "language?": "universal, en, ja, yue or zh",
                "device?": ANALYSIS_DEVICE_PARAM,
            },
        )
        add(
            "analysis.transcription",
            self.transcription_result,
            summary="Read the current GAME job's status and unquantized notes",
            params={"job": "ID returned by analysis.transcribe"},
        )
        add(
            "analysis.recognize",
            self.start_recognition,
            summary="Recognize Japanese sung sounds across the current vocal using RomajiASR",
            params={"device?": ANALYSIS_DEVICE_PARAM, "model_dir?": "local RomajiASR model directory"},
        )
        add(
            "analysis.recognition",
            self.recognition_result,
            summary="Poll the whole-vocal RomajiASR job",
            params={"job": "ID returned by analysis.recognize"},
        )
        add(
            "analysis.align",
            self.start_alignment,
            summary="Measure sound onsets from the current vocal and KRC in the background",
            params={
                "model?": "mms or yohane",
                "channel?": "lyric channel, default 0",
                "device?": ANALYSIS_DEVICE_PARAM,
            },
        )
        add(
            "analysis.alignment",
            self.alignment_result,
            summary="Read a measurement job's status, times in seconds, scores and onset bounds",
            params={"job": "ID returned by analysis.align"},
        )
        add(
            "analysis.clip",
            self.analyze_clip,
            summary="Run a model over a selected audio clip",
            params={
                "model": "game, mms, yohane or romajiasr",
                "audio?": "audio file, defaults to the editor's loaded audio",
                "start?": "window start in file seconds, default 0",
                "end?": "window end in file seconds",
                "audio_origin?": "recording time at file time zero",
                "device?": ANALYSIS_DEVICE_PARAM,
                "model_dir?": "local model directory",
                "candidates?": "list of KRC readings for MMS or Yohane",
                "size?": "GAME model size: small, medium or large",
                "language?": "GAME language code, such as ja",
            },
        )
        add(
            "analysis.phrase",
            self.phrase,
            summary="Read evidence for an audio window or one voice on a display line",
            params={
                "line?": "zero-based display line; omit to inspect just a start/end window",
                "channel?": "MIDI channel (default 0)",
                "context?": "neighboring sounds on each side (default 1)",
                "cells?": "cells per beat (default 2)",
                "estimate_phase?": "use the GAME-estimated offset (default true); false uses the editor offset",
                "start?": "audio window start in seconds",
                "end?": "window end in seconds",
                "signal_summary?": "include compact boundary and gap audio evidence (default true)",
                "spectrum?": "include pitch bands",
                "rms?": "include per-channel linear RMS",
            },
        )
        add(
            "document.apply_phrase",
            self.apply_phrase,
            summary="Preview or commit the KRC and notes for a phrase",
            params={
                "line": "zero-based display line",
                "channel?": "MIDI channel",
                "revision": "from analysis.phrase",
                "notes": "ordered {pitch, start_tick, end_tick, id?} notes or {id} to keep a note",
                "mapping?": "ordered {sounds, slots} groups for the current KRC",
                "krc?": "replacement KRC for one display line, including its mapping; use in place of mapping",
                "preview?": "true by default, false commits one undo step",
            },
        )
        add("lyrics.get", self.get_lyrics, summary="The open project's lyrics text")
        add(
            "lyrics.set",
            self.set_lyrics,
            summary="Replace the lyrics text and re-map the sounds",
            params={"text": "a .krc document"},
        )
        add("undo", self.undo, summary="Undo the last edit")
        add("redo", self.redo, summary="Redo the last undone edit")

    def _watch(self) -> None:
        window = self.window
        for signal in (
            window.view.notes_changed,
            window.view.channels_changed,
            window.transport.bpm.valueChanged,
            window.view.lyrics_changed,
            window.subtitle_changed,
        ):
            signal.connect(self._changed)
            self._connections.append((signal, self._changed))
        status = window.statusBar().messageChanged
        status.connect(self._message)
        self._connections.append((status, self._message))
        window.transport_changed.connect(self._transport_changed)
        self._connections.append((window.transport_changed, self._transport_changed))

    def close(self) -> None:
        """Take the bridge's signal connections off, so a stopped server is not kept alive by them."""
        if self._game_process is not None:
            self._game_process.kill()
            self._game_process.waitForFinished()
        if self._tempo_worker is not None:
            self._tempo_worker.wait()
        if self._alignment_worker is not None:
            self._alignment_worker.wait()
        if self._clip_worker is not None:
            self._clip_worker.wait()
        if self._recognition_worker is not None:
            self._recognition_worker.wait()
        for signal, slot in self._connections:
            with contextlib.suppress(TypeError):
                signal.disconnect(slot)
        self._connections.clear()

    # --- events -----------------------------------------------------------

    @contextlib.contextmanager
    def group_changes(self):
        self._group_changes = True
        try:
            yield
        finally:
            self._group_changes = False
            self._changed()

    def _changed(self, *_args) -> None:
        if self._group_changes:
            return
        self._subtitle_revision += 1
        self.server.broadcast("state", self.get_state({}))

    def _transport_changed(self, _playing: bool) -> None:
        self.server.broadcast("transport", self._transport())

    def _message(self, text: str) -> None:
        if text:
            self.server.broadcast("message", {"text": text})

    def refresh(self) -> None:
        """Push the current state to every listener, after a change the signals do not carry."""
        self._changed()

    # --- the methods ------------------------------------------------------

    def ping(self, _params: dict) -> dict:
        return {"pong": True}

    def version(self, _params: dict) -> dict:
        return {"app": ipc.APP, "version": __version__, "protocol": ipc.PROTOCOL}

    def commands(self, _params: dict) -> dict:
        return {"methods": self.dispatcher.describe()}

    def get_state(self, _params: dict) -> dict:
        window = self.window
        view = window.view
        return {
            "app": ipc.APP,
            "protocol": ipc.PROTOCOL,
            "version": __version__,
            "project": {
                "path": str(window.project_path) if window.project_path is not None else None,
                "name": window.project_path.name if window.project_path is not None else None,
                "dirty": bool(window.project_dirty),
            },
            "audio": {
                "path": window.audio_path,
                "loaded": window.song.is_loaded,
            },
            "transport": self._transport(),
            "subtitle": {
                "revision": self._subtitle_revision,
                "pending": bool(view.lyric_mapping_pending),
            },
            "document": {
                "notes": len(view.notes()),
                "active_channel": view.active_channel,
                "channels": [self._channel(channel) for channel in view.channels],
            },
            "view": {
                "zoom": [round(view.zoom[0], 4), round(view.zoom[1], 4)],
                "offset_ms": round(view.offset * 1000.0, 3),
                "snap": view.snap,
                "division": view.division,
                "edit_mode": bool(view.edit_mode),
            },
            "mix": {
                "audio_volume": window.mix.audio_volume.value(),
                "midi_volume": window.mix.midi_volume.value(),
                "gain": view.gain,
                "contrast": view.contrast,
            },
        }

    # --- transport --------------------------------------------------------

    def _transport(self) -> dict:
        window = self.window
        return {
            "playing": bool(window._is_playing()),
            "position": round(window._position(), 6),
            "duration": round(window._duration(), 6),
            "bpm": round(window.view.bpm, 4),
            "speed": round(window.transport.speed.value(), 4),
        }

    def play(self, _params: dict) -> dict:
        self.window._play()
        return self._transport()

    def pause(self, _params: dict) -> dict:
        self.window._pause()
        return self._transport()

    def toggle(self, _params: dict) -> dict:
        self.window._toggle_play()
        return self._transport()

    def stop(self, _params: dict) -> dict:
        self.window._stop()
        return self._transport()

    def play_from_start(self, _params: dict) -> dict:
        self.window._play_from_start()
        return self._transport()

    def position(self, _params: dict) -> dict:
        return self._transport()

    def seek(self, params: dict) -> dict:
        window = self.window
        view = window.view
        choices = [name for name in ("seconds", "beat", "fraction") if name in params]
        if len(choices) != 1:
            raise IpcError("bad_params", "give exactly one of seconds, beat or fraction")
        name = choices[0]
        if name == "seconds":
            seconds = _number(params, "seconds", low=0.0)
        elif name == "beat":
            seconds = view.to_seconds(_number(params, "beat", low=0.0))
        else:
            seconds = _number(params, "fraction", low=0.0, high=1.0) * window._duration()
        window._seek(min(seconds, window._duration()))
        return self._transport()

    def set_bpm(self, params: dict) -> dict:
        self.window.transport.bpm.setValue(_number(params, "bpm", low=20.0, high=300.0))
        return self._transport()

    def set_speed(self, params: dict) -> dict:
        self.window.transport.speed.set_value(_number(params, "speed", low=0.1, high=2.0))
        return self._transport()

    def set_grid_offset(self, params: dict) -> dict:
        self.window.transport.grid_offset.setValue(round(_number(params, "ms", low=-500.0, high=500.0)))
        return self.get_state({})

    # --- the document -----------------------------------------------------

    def _channel(self, channel: Channel) -> dict:
        return {
            "channel": channel.channel,
            "name": channel.name,
            "color": channel.color,
            "program": channel.program,
            "volume": channel.volume,
            "mute": channel.mute,
            "visible": channel.visible,
            "lock": channel.lock,
        }

    def note_grid(self) -> dict:
        view = self.window.view
        return {
            "bpm": view.bpm,
            "editor_offset_ms": round(view.offset * 1000),
            "ticks_per_beat": ipc.TICKS_PER_BEAT,
            "note_step_ticks": ipc.NOTE_STEP_TICKS,
        }

    def note_tick(self, beat: float) -> int:
        return round((beat - self.window.view.offset_beats) * ipc.TICKS_PER_BEAT)

    def wire_note(self, pitch: int, start: float, end: float, ident: int) -> dict:
        return {
            "id": ident,
            "pitch": pitch,
            "start_tick": self.note_tick(start),
            "end_tick": self.note_tick(end),
        }

    def note_spec(self, entry: Any, *, phrase: bool = False) -> tuple[int, int, int, int | None]:
        fields = {"pitch", "start_tick", "end_tick", "channel"}
        _note_fields(entry, fields | {"id"} if phrase else fields)
        pitch = _whole(entry, "pitch", low=PITCH_MIN, high=PITCH_MAX)
        start = _tick(entry, "start_tick")
        end = _tick(entry, "end_tick")
        if end <= start:
            raise IpcError("bad_params", "end_tick must be greater than start_tick")
        channel = None
        if entry.get("channel") is not None:
            channel = _whole(entry, "channel", low=0, high=CHANNEL_COUNT - 1)
        return pitch, start, end, channel

    def note_range(self, start: int, end: int) -> tuple[float, float]:
        beat = self.window.view.offset_beats + start / ipc.TICKS_PER_BEAT
        if beat < -1e-12:
            raise IpcError("bad_params", "Note starts before audio time zero")
        return max(beat, 0.0), (end - start) / ipc.TICKS_PER_BEAT

    def notes(self, _params: dict) -> dict:
        ordered = sorted(self.window.view.notes(), key=lambda item: (item.start, item.pitch))
        return {
            "grid": self.note_grid(),
            "notes": [
                {**self.wire_note(item.pitch, item.start, item.end, item.id), "channel": item.channel}
                for item in ordered
            ],
        }

    def add_notes(self, params: dict) -> dict:
        entries = _required(params, "notes")
        if not isinstance(entries, list) or not entries:
            raise IpcError("bad_params", "notes must be a non-empty list")
        view = self.window.view
        kept = [(item.pitch, item.start, item.duration, item.channel, item.id) for item in view.notes()]
        arriving = []
        for entry in entries:
            pitch, start, end, channel = self.note_spec(entry)
            beat, duration = self.note_range(start, end)
            arriving.append((pitch, beat, duration, view.active_channel if channel is None else channel))
        view.set_notes(kept + arriving)
        return {"added": len(arriving), "notes": len(view.notes())}

    def remove_notes(self, params: dict) -> dict:
        entries = _required(params, "notes")
        if not isinstance(entries, list) or not entries:
            raise IpcError("bad_params", "notes must be a non-empty list")
        view = self.window.view
        remaining = list(view.notes())
        removed = 0
        for entry in entries:
            if isinstance(entry, dict) and entry.keys() == {"id"}:
                ident = _whole(entry, "id", low=1)
                matches = [item for item in remaining if item.id == ident]
            else:
                _note_fields(entry, {"pitch", "start_tick", "end_tick", "channel"})
                pitch = _whole(entry, "pitch", low=PITCH_MIN, high=PITCH_MAX)
                start = _tick(entry, "start_tick")
                end = _tick(entry, "end_tick") if "end_tick" in entry else None
                if end is not None and end <= start:
                    raise IpcError("bad_params", "end_tick must be greater than start_tick")
                channel = _whole(entry, "channel", low=0, high=CHANNEL_COUNT - 1) if "channel" in entry else None
                matches = [
                    item
                    for item in remaining
                    if item.pitch == pitch
                    and (channel is None or item.channel == channel)
                    and self.note_tick(item.start) == start
                    and (end is None or self.note_tick(item.end) == end)
                ]
            if len(matches) > 1:
                raise IpcError("conflict", "Note selector matches multiple notes")
            if matches:
                remaining.remove(matches[0])
                removed += 1
        if removed:
            view.set_notes([(item.pitch, item.start, item.duration, item.channel, item.id) for item in remaining])
        return {"removed": removed, "notes": len(remaining)}

    def clear_notes(self, _params: dict) -> dict:
        self.window.view.clear_notes()
        return {"notes": 0}

    def replace_notes(self, params: dict) -> dict:
        entries = _required(params, "notes")
        if not isinstance(entries, list):
            raise IpcError("bad_params", "notes must be a list")
        view = self.window.view
        arriving = []
        for entry in entries:
            pitch, start, end, channel = self.note_spec(entry)
            beat, duration = self.note_range(start, end)
            arriving.append((pitch, beat, duration, channel or 0))
        channels = params.get("channels")
        if channels is None:
            view.set_notes(arriving)
        else:
            if not isinstance(channels, list):
                raise IpcError("bad_params", "channels must be a list")
            view.replace([self._channel_from(entry) for entry in channels], arriving, "Replace notes")
        return {"notes": len(view.notes())}

    def _channel_from(self, entry: Any) -> Channel:
        if not isinstance(entry, dict):
            raise IpcError("bad_params", "every channel must be an object")
        number = _whole(entry, "channel", low=0, high=CHANNEL_COUNT - 1)
        base = next(
            (channel for channel in self.window.view.channels if channel.channel == number),
            Channel(channel=number),
        )
        fields: dict[str, Any] = {}
        if "name" in entry:
            fields["name"] = _string(entry, "name")
        if "color" in entry:
            fields["color"] = _string(entry, "color")
        if "program" in entry:
            fields["program"] = _whole(entry, "program", low=0, high=127)
        if "volume" in entry:
            fields["volume"] = _whole(entry, "volume", low=0, high=127)
        for name in ("mute", "visible", "lock"):
            if name in entry:
                fields[name] = _flag(entry, name)
        return channel_set_field(base, **fields)

    def quantize(self, params: dict) -> dict:
        cell = params.get("cell")
        if cell is not None:
            index = self.window.edit.snap.findData(_number(params, "cell", low=0.0))
            if index < 0:
                raise IpcError("bad_params", f"{cell!r} is not one of the editor's snap cells")
            self.window.edit.snap.setCurrentIndex(index)
        applied = bool(self.window.view.quantize_notes())
        return {"quantized": applied}

    def import_midi(self, params: dict) -> dict:
        path = _text(params, "path")
        self._require_clean(params)
        if not midi.looks_like_midi(path):
            raise IpcError("bad_params", f"{path!r} is not a MIDI file")
        if self.window.project_path is None:
            raise IpcError("no_project", "open a project before importing a MIDI file")
        try:
            imported = midi.read(path, wavetone=self.window.settings.midi.wavetone)
        except (OSError, EOFError, ValueError) as error:
            raise IpcError("failed", f"the MIDI file could not be read: {error}") from error
        self.window.apply_midi(imported)
        return {"notes": len(self.window.view.notes())}

    # --- channels ---------------------------------------------------------

    def channels(self, _params: dict) -> dict:
        return {"channels": [self._channel(channel) for channel in self.window.view.channels]}

    def add_channel(self, params: dict) -> dict:
        view = self.window.view
        number = params.get("channel")
        if number is None:
            number = free_channel(view.channels)
            if number is None:
                raise IpcError("full", "all sixteen channels are in use")
        else:
            number = _whole(params, "channel", low=0, high=CHANNEL_COUNT - 1)
            if any(channel.channel == number for channel in view.channels):
                raise IpcError("conflict", f"channel {number} is already in use")
        entry: dict = {"channel": number}
        for name in ("name", "color", "program", "volume"):
            if name in params:
                entry[name] = params[name]
        view.set_channels([*view.channels, self._channel_from(entry)])
        return self._channel(next(channel for channel in view.channels if channel.channel == number))

    def set_channel(self, params: dict) -> dict:
        view = self.window.view
        number = _whole(params, "channel", low=0, high=CHANNEL_COUNT - 1)
        if not any(channel.channel == number for channel in view.channels):
            raise IpcError("not_found", f"there is no channel {number}")
        entry = {key: value for key, value in params.items() if key != "channel"}
        view.set_channel_field(number, **self._channel_fields(entry))
        return self._channel(next(channel for channel in view.channels if channel.channel == number))

    def _channel_fields(self, entry: dict) -> dict:
        fields: dict[str, Any] = {}
        if "name" in entry:
            fields["name"] = _string(entry, "name")
        if "color" in entry:
            fields["color"] = _string(entry, "color")
        if "program" in entry:
            fields["program"] = _whole(entry, "program", low=0, high=127)
        if "volume" in entry:
            fields["volume"] = _whole(entry, "volume", low=0, high=127)
        for name in ("mute", "visible", "lock"):
            if name in entry:
                fields[name] = _flag(entry, name)
        if not fields:
            raise IpcError("bad_params", "give at least one field to change")
        return fields

    def remove_channel(self, params: dict) -> dict:
        number = _whole(params, "channel", low=0, high=CHANNEL_COUNT - 1)
        if not self.window.view.remove_channel(number):
            raise IpcError("conflict", "the last channel cannot be removed")
        return {"channels": [self._channel(channel) for channel in self.window.view.channels]}

    def activate_channel(self, params: dict) -> dict:
        number = _whole(params, "channel", low=0, high=CHANNEL_COUNT - 1)
        if not any(channel.channel == number for channel in self.window.view.channels):
            raise IpcError("not_found", f"there is no channel {number}")
        self.window.view.set_active_channel(number)
        return {"active_channel": self.window.view.active_channel}

    # --- the view, the mix and the project --------------------------------

    def set_zoom(self, params: dict) -> dict:
        view = self.window.view
        x = _number(params, "x", required=False, default=view.zoom[0], low=12.0, high=900.0)
        y = _number(params, "y", required=False, default=view.zoom[1], low=8.0, high=64.0)
        view.set_zoom(x, y)
        return {"zoom": [round(view.zoom[0], 4), round(view.zoom[1], 4)]}

    def set_snap(self, params: dict) -> dict:
        value = _number(params, "beats", low=0.0)
        index = self.window.edit.snap.findData(value)
        if index < 0:
            raise IpcError("bad_params", f"{value:g} is not one of the editor's snap cells")
        self.window.edit.snap.setCurrentIndex(index)
        return {"snap": self.window.view.snap}

    def set_division(self, params: dict) -> dict:
        value = _text(params, "division")
        if value not in project.DIVISIONS:
            raise IpcError("bad_params", f"division must be one of {', '.join(project.DIVISIONS)}")
        self.window.transport.division.setChecked(value == "beats")
        return {"division": self.window.view.division}

    def set_spectrum(self, params: dict) -> dict:
        window = self.window
        if "gain" in params:
            window.mix.gain.set_value(_number(params, "gain", low=10.0, high=600.0))
        if "contrast" in params:
            window.mix.contrast.set_value(_number(params, "contrast", low=0.2, high=4.0))
        return {"gain": window.view.gain, "contrast": window.view.contrast}

    def set_volume(self, params: dict) -> dict:
        layer = _text(params, "layer")
        if layer not in ("audio", "midi"):
            raise IpcError("bad_params", "layer must be audio or midi")
        volume = _number(params, "volume", low=0.0, high=100.0)
        slider = self.window.mix.audio_volume if layer == "audio" else self.window.mix.midi_volume
        slider.set_value(volume)
        return {"layer": layer, "volume": slider.value()}

    def open_project(self, params: dict) -> dict:
        path = _text(params, "path")
        self._require_clean(params)
        if not project.looks_like_project(path):
            raise IpcError("bad_params", f"{path!r} is not a .nto project")
        if not self.window.load_project(path):
            raise IpcError("failed", f"the project {path!r} could not be opened")
        return self.get_state({})

    def save_project(self, params: dict) -> dict:
        window = self.window
        path = params.get("path")
        if path is None:
            if window.project_path is None:
                raise IpcError("bad_params", "this document has no file yet; give a path")
            target = window.project_path
        else:
            target = _text(params, "path")
            if not project.looks_like_project(target):
                target = f"{target}{project.SUFFIX}"
        if not window.save_project(target):
            raise IpcError("failed", f"the project could not be written to {target}")
        return self.get_state({})

    def export_midi(self, params: dict) -> dict:
        path = _text(params, "path")
        if not midi.looks_like_midi(path):
            path = f"{path}{midi.SUFFIXES[0]}"
        if not self.window.export_midi(path):
            raise IpcError("failed", f"the MIDI file could not be written to {path}")
        return {"path": path}

    def export_krc(self, params: dict) -> dict:
        path = _text(params, "path")
        if not self.window.export_krc(path):
            raise IpcError("failed", "the lyrics could not be written")
        return {"path": path}

    def export_lyrics(self, params: dict) -> dict:
        path = Path(_text(params, "path"))
        if params.get("format", "ass") != "ass" or any(key in params for key in ("fps", "template", "parameters")):
            raise IpcError("bad_params", "subtitle export only supports plain ASS")
        try:
            path = subtitle.export_path(path)
        except ValueError as error:
            raise IpcError("failed", str(error)) from error
        paths = {name: _text(params, name) for name in ("save_krc", "save_midi") if name in params}
        if not self.window.export_lyrics(path, **paths):
            raise IpcError("failed", self.window.statusBar().currentMessage())
        return {"path": str(path), **paths}

    def export_source(self, _params: dict) -> dict:
        try:
            krc, data = self.window.export_source()
        except (KrcError, ValueError, OSError) as error:
            raise IpcError("failed", str(error)) from error
        return {
            "project": str(self.window.project_path.resolve()) if self.window.project_path else None,
            "krc": krc,
            "midi": base64.b64encode(data).decode("ascii"),
            "settings": vars(self.window._export_settings()).copy(),
            "project_colors": list(self.window.view.lyric_colors),
            "wavetone": self.window.settings.midi.wavetone,
            "revision": self._subtitle_revision,
        }

    def open_audio(self, params: dict) -> dict:
        path = _text(params, "path")
        self._require_clean(params)
        if project.looks_like_project(path):
            return self.open_project(params)
        if midi.looks_like_midi(path):
            return self.import_midi(params)
        analysis = params.get("analysis") or {}
        if not isinstance(analysis, dict):
            raise IpcError("bad_params", "analysis must be an object")
        self.window.reset_document(analysis)
        self.window.load_audio(path)
        return self.get_state({})

    def spectrum_frames(self, params: dict) -> dict:
        from namioto.analysis.spectrum import MIDI_OFFSET

        start = _number(params, "start", low=0)
        count = _whole(params, "count", required=False, default=1, low=1, high=256)
        image = self.window.view.spectrum
        if image is None:
            raise IpcError("not_ready", "The spectrum is not loaded")
        spectrum = image.spectrum
        first = spectrum.frames if start >= spectrum.duration else spectrum.frame_at(start)
        return {
            "start": spectrum.time_at(first),
            "step": spectrum.frame_ms / 1000,
            "first_pitch": MIDI_OFFSET,
            "frames": spectrum.table[first : first + count].tolist(),
        }

    def detect_bpm(self, params: dict) -> dict:
        from dataclasses import asdict

        from namioto.analysis import bpm
        from namioto.ui.bpm_dialog import BpmAnalysisLoader

        if not self.window.audio_path:
            raise IpcError("missing_input", "Load audio first")
        algorithm = _text(params, "algorithm", required=False, default=bpm.DEFAULT)
        if algorithm not in bpm.ALGORITHMS:
            raise IpcError("bad_params", "Unknown BPM algorithm")
        if self._tempo_worker is not None and self._tempo_worker.isRunning():
            raise IpcError("busy", "BPM analysis is running")
        path = str(self.window.audio_path)
        worker = BpmAnalysisLoader(path, algorithm)
        job = {"job": uuid4().hex, "status": "running", "algorithm": algorithm, "audio": path}

        def loaded(_algorithm, estimate, error):
            if error:
                job.update(status="failed", error=error)
            else:
                job.update(status="complete", **asdict(estimate))

        worker.loaded.connect(loaded)
        worker.failed.connect(lambda error: job.update(status="failed", error=error))
        self._tempo_job = job
        self._tempo_worker = worker
        worker.start()
        return dict(job)

    def bpm_result(self, params: dict) -> dict:
        if _text(params, "job") != self._tempo_job.get("job"):
            raise IpcError("unknown_job", "No matching BPM job")
        return dict(self._tempo_job)

    def transcription_grid(self, params: dict) -> dict:
        from namioto.analysis import game

        job = self.transcription_result(params)
        if job["status"] != "complete":
            raise IpcError("not_ready", "A completed transcription is required")
        cells = _whole(params, "cells")
        if cells not in (1, 2, 4, 8, 16, 32):
            raise IpcError("bad_params", "Unsupported subdivisions per quarter note")
        bpm = self.window.transport.bpm.value()
        raw = [(n["onset"], n["offset"], n["pitch"]) for n in job["notes"]]
        notes, unit, phase, review = game.editor_grid_review(
            raw, bpm, cells, self.window.transport.grid_offset.value() / 1000, _flag(params, "estimate_phase")
        )
        return {
            "job": job["job"],
            "bpm": bpm,
            "cells": cells,
            "cell_seconds": unit,
            "offset_ms": round(phase * 1000),
            "notes": [{"onset": a, "offset": b, "pitch": pitch} for a, b, pitch in notes],
            "quantization": review,
        }

    def _remember_job(self, job):
        job["audio_stamp"] = self.audio_stamp()
        self._analysis_jobs[job["job"]] = job
        if len(self._analysis_jobs) > 32:
            del self._analysis_jobs[next(iter(self._analysis_jobs))]

    def audio_stamp(self):
        path = self.window.audio_path
        if path:
            try:
                stat = Path(path).stat()
            except OSError:
                return None
            return (stat.st_size, stat.st_mtime_ns)
        return None

    def audio_jobs(self):
        audio, stamp = self.window.audio_path, self.audio_stamp()
        return (
            job
            for job in reversed(self._analysis_jobs.values())
            if job.get("audio") == audio and job["audio_stamp"] == stamp
        )

    @staticmethod
    def alignment_key(text, channel):
        from namioto.lyricmap.channels import split

        part = split(text).get(channel)
        rows = (
            []
            if part is None
            else [
                [(ref.line, ref.index, sound.base, sound.reading) for ref, sound in zip(refs, line.sounds, strict=True)]
                for refs, line in zip(part.refs, part.lines, strict=True)
            ]
        )
        return hashlib.sha256(json.dumps(rows).encode()).hexdigest()

    def _phrase(self, params, *, line_required=True):
        from namioto.ui.ipc_phrase import Phrase

        return Phrase(
            self.window,
            _whole(params, "line", low=0) if line_required or "line" in params else None,
            _whole(params, "channel", low=0, high=15, required=False, default=0),
        )

    def phrase(self, params):
        try:
            return self._phrase(params, line_required=False).inspect(
                self, params, _whole(params, "context", low=0, high=32, required=False, default=1)
            )
        except KrcError as error:
            raise IpcError("bad_params", str(error)) from error

    def apply_phrase(self, params):
        try:
            return self._phrase(params).apply(self, params)
        except KrcError as error:
            raise IpcError("bad_params", str(error)) from error

    def start_transcription(self, params: dict) -> dict:
        from PySide6.QtCore import QProcess

        from namioto.analysis.transcription import GAME_SIZES, LANGUAGE_CODES

        if self._game_process is not None and self._game_process.state() != QProcess.ProcessState.NotRunning:
            raise IpcError("busy", "Transcription is running")
        if not self.window.audio_path:
            raise IpcError("missing_input", "Load a vocal first")
        size = _text(params, "size", required=False, default="small")
        language = _string(params, "language", required=False, default="universal")
        device = _analysis_device(params)
        if size not in GAME_SIZES or (language != "universal" and language not in LANGUAGE_CODES):
            raise IpcError("bad_params", "Unknown GAME size or language")
        job = {"job": uuid4().hex, "status": "running", "audio": self.window.audio_path, "kind": "game"}
        process = QProcess()
        arguments = [
            "-m",
            "namioto.analysis.game",
            self.window.audio_path,
            "--json",
            "--size",
            size,
            "--device",
            device,
        ]
        if language and language != "universal":
            arguments.extend(["--language", language])

        def finished(code, _status):
            if code:
                error = bytes(process.readAllStandardError()).decode(errors="replace")
                job.update(status="failed", error=error[-2000:] or process.errorString())
                return
            try:
                notes = json.loads(bytes(process.readAllStandardOutput()))["notes"]
            except (KeyError, ValueError) as error:
                job.update(status="failed", error=str(error))
                return
            job.update(status="complete", notes=notes)

        process.finished.connect(finished)
        process.errorOccurred.connect(lambda _error: job.update(status="failed", error=process.errorString()))
        if self._game_process is not None:
            self._game_process.deleteLater()
        self._game_process = process
        self._remember_job(job)
        process.start(sys.executable, arguments)
        return dict(job)

    def transcription_result(self, params: dict) -> dict:
        key = _text(params, "job")
        job = self._analysis_jobs.get(key, {})
        if job.get("kind") != "game":
            raise IpcError("unknown_job", "No matching transcription job")
        return dict(job)

    def start_recognition(self, params: dict) -> dict:
        from namioto.analysis.romajiasr import recognize_song

        audio = self.window.audio_path
        if not audio:
            raise IpcError("missing_input", "Load a vocal first")
        provider = devices.resolve(_analysis_device(params))
        directory = Path(_text(params, "model_dir")).resolve() if "model_dir" in params else None
        options = {"provider": provider, "directory": directory}
        for job in self.audio_jobs():
            if job.get("kind") == "romajiasr" and job["options"] == options and job["status"] != "failed":
                return self._recognition_status(job)
        if self._recognition_worker is not None:
            raise IpcError("busy", "RomajiASR recognition is running")

        job = {"job": uuid4().hex, "status": "running", "audio": audio, "kind": "romajiasr", "options": options}
        worker = AudioAnalysis(audio, partial(recognize_song, **options))

        def complete(result):
            self._recognition_worker = None
            if isinstance(result, IpcError):
                job.update(status="failed", error=result.message)
            else:
                job.update(status="complete", **result)

        worker.reply = complete
        self._remember_job(job)
        self._recognition_worker = worker
        worker.start()
        return self._recognition_status(job)

    @staticmethod
    def _recognition_status(job):
        result = {key: job[key] for key in ("job", "status", "audio", "duration", "error") if key in job}
        if "tokens" in job:
            result["token_count"] = len(job["tokens"])
        return result

    def recognition_result(self, params: dict) -> dict:
        job = self._analysis_jobs.get(_text(params, "job"), {})
        if job.get("kind") != "romajiasr":
            raise IpcError("unknown_job", "No matching RomajiASR job")
        return self._recognition_status(job)

    def start_alignment(self, params: dict) -> dict:
        from namioto.analysis import align
        from namioto.ui.align_dialog import Aligner

        if self._alignment_worker is not None and self._alignment_worker.isRunning():
            raise IpcError("busy", "Alignment is running")
        if not self.window.audio_path or not self.window.lyrics_text.strip():
            raise IpcError("missing_input", "Load a vocal and lyrics first")
        model = _text(params, "model", required=False, default=align.DEFAULT_MODEL)
        if model not in align.MODELS:
            raise IpcError("bad_params", "Unknown alignment model")
        channel = _whole(params, "channel", required=False, default=0, low=0, high=15)
        provider = devices.resolve(_analysis_device(params))
        worker = Aligner(self.window.audio_path, self.window.lyrics_text, model, provider=provider, channel=channel)
        job = {"job": uuid4().hex, "status": "running", "model": model, "channel": channel}

        job.update(audio=self.window.audio_path, lyrics_key=self.alignment_key(self.window.lyrics_text, channel))

        def aligned(result):
            times, _, _, _, scores, bounds = result
            job.update(status="complete", times=times, scores=scores, onset_bounds=bounds)

        worker.aligned.connect(aligned)
        worker.failed.connect(lambda error: job.update(status="failed", error=error))
        self._remember_job(job)
        self._alignment_worker = worker
        worker.start()
        return dict(job)

    def alignment_result(self, params: dict) -> dict:
        key = _text(params, "job")
        job = self._analysis_jobs.get(key, {})
        if "model" not in job:
            raise IpcError("unknown_job", "No matching alignment job")
        return dict(job)

    def analyze_clip(self, params: dict) -> ipc.DeferredReply:
        from namioto.analysis.clip import MODELS, analyze_clip

        if self._clip_worker is not None:
            raise IpcError("busy", "Clip analysis is running")
        model = _text(params, "model")
        if model not in MODELS:
            raise IpcError("bad_params", "Unknown clip model")
        candidates = params.get("candidates", [])
        if not isinstance(candidates, list) or any(not isinstance(text, str) for text in candidates):
            raise IpcError("bad_params", "candidates must be a list of KRC strings")
        if model in ("mms", "yohane") and not candidates:
            raise IpcError("bad_params", "Supply one or more KRC candidates for the clip")
        if model in ("game", "romajiasr") and candidates:
            raise IpcError("bad_params", "KRC candidates are only used by MMS and Yohane")
        audio = _string(params, "audio", required=False, default=self.window.audio_path)
        if not audio:
            raise IpcError("missing_input", "Load a vocal or provide an audio file")
        device = _analysis_device(params)
        start = _number(params, "start", required=False, low=0)
        end = _number(params, "end") if "end" in params else None
        if end is not None and end <= start:
            raise IpcError("bad_params", "end must be greater than start")
        clip_options = {
            "model": model,
            "candidates": candidates,
            "start": start,
            "end": end,
            "audio_origin": _number(params, "audio_origin", required=False),
            "device": device,
            "model_dir": _text(params, "model_dir") if "model_dir" in params else None,
        }
        if "size" in params:
            clip_options["game_size"] = _text(params, "size")
        if "language" in params:
            clip_options["game_language"] = _string(params, "language")
        worker = AudioAnalysis(audio, partial(analyze_clip, **clip_options))

        def start(reply: Callable[[dict | IpcError], None]) -> None:
            def complete(result: dict | IpcError) -> None:
                self._clip_worker = None
                reply(result)

            self._clip_worker = worker
            worker.reply = complete
            worker.start()

        return ipc.DeferredReply(start)

    def get_lyrics(self, _params: dict) -> dict:
        window = self.window
        return {
            "text": window.lyrics_text,
            "lines": len(window.view.lyric_lines),
        }

    def set_lyrics(self, params: dict) -> dict:
        text = params.get("text")
        if not isinstance(text, str):
            raise IpcError("bad_params", "text must be a string")
        window = self.window
        if not window._on_lyrics_saved(text):
            raise IpcError("failed", window.statusBar().currentMessage())
        return {"lines": len(window.view.lyric_lines)}

    def undo(self, _params: dict) -> dict:
        self.window.view.undo()
        return {"notes": len(self.window.view.notes())}

    def redo(self, _params: dict) -> dict:
        self.window.view.redo()
        return {"notes": len(self.window.view.notes())}

    def _require_clean(self, params: dict) -> None:
        if self.window.project_dirty and not _flag(params, "force", False):
            raise IpcError("dirty", "the open project has unsaved changes; pass force=true to discard them")
