# SPDX-License-Identifier: AGPL-3.0-only
"""Create a Japanese timing draft in Namioto and print a per-line review queue."""

import argparse
import json
import math
import sys
import time
from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path

from namioto import ipc
from namioto.analysis.releases import RMS_WINDOW_SECONDS, ReleaseEvidence
from namioto.document import PITCH_MAX, PITCH_MIN
from namioto.karaoke.sounds import natural_sounds

SPELLINGS = {
    "ha": "wa",
    "he": "e",
    "wo": "o",
    "si": "shi",
    "ti": "chi",
    "tu": "tsu",
    "zi": "ji",
    "di": "ji",
    "du": "zu",
    "hu": "fu",
    "t": "cl",
    "k": "cl",
    "'": "cl",
}
CLOSURE_READINGS = ("っ", "ッ")


def match_tokens(expected, heard):
    """Match ordered pronunciations, allowing insertions and omissions on both sides."""
    left = [SPELLINGS.get(token, token) for token in expected]
    right = [SPELLINGS.get(token, token) for token in heard]
    # Scores need two rows; keep one byte per decision to recover the matched indices.
    width = len(heard) + 1
    previous = [0] * width
    trace = []
    for i, token in enumerate(expected):
        row = [0] * width
        decisions = bytearray(width)
        for j, candidate in enumerate(heard, 1):
            best = previous[j]
            if row[j - 1] > best:
                best = row[j - 1]
                decisions[j] = 1
            if left[i] == right[j - 1]:
                score = previous[j - 1] + (10 if token == candidate else 8)
                if i > 0 and j > 1 and left[i - 1] == right[j - 2]:
                    score += 1
                if i + 1 < len(left) and j < len(right) and left[i + 1] == right[j]:
                    score += 1
                if score > best:
                    best = score
                    decisions[j] = 2
            row[j] = best
        trace.append(decisions)
        previous = row
    matches = {}
    i, j = len(expected), len(heard)
    while i and j:
        decision = trace[i - 1][j]
        if decision == 2:
            matches[i - 1] = j - 1
        i -= decision != 1
        j -= decision != 0
    return sorted(matches.items())


@dataclass(frozen=True)
class Grid:
    bpm: float
    offset: float
    ticks_per_beat: int
    step: int

    @property
    def seconds_per_tick(self):
        return 60 / (self.bpm * self.ticks_per_beat)

    def tick(self, seconds, cell_count=1):
        step = self.step * cell_count
        return round((seconds - self.offset) / (self.seconds_per_tick * step)) * step

    def seconds(self, tick):
        return self.offset + tick * self.seconds_per_tick


@dataclass(frozen=True)
class GameSegment:
    start: int
    end: int
    pitch: int
    raw_end: float


def lyric_token(sound):
    return "cl" if sound.reading in CLOSURE_READINGS else sound.token.lower()


def draft_lines(lines, recognized, raw_game, quantization, releases, grid, duration, channel):
    sounds = [sound for line in lines for sound in line.sounds if sound.channel == channel]
    heard = [token["text"].lower() for token in recognized]
    onsets = sorted(note["onset"] for note in raw_game)
    cell_seconds = grid.step * grid.seconds_per_tick
    first_tick = math.ceil(-grid.offset / cell_seconds - 1e-9) * grid.step
    last_tick = math.floor((duration - grid.offset) / cell_seconds + 1e-9) * grid.step
    closures = {i for i, sound in enumerate(sounds) if sound.reading in CLOSURE_READINGS}
    review = dict.fromkeys(closures, "consonant_closure")
    anchors = []
    recognized_onsets = {}
    for i, j in match_tokens([lyric_token(sound) for sound in sounds], heard):
        if i in closures:
            continue
        at = recognized[j]["time"]
        recognized_onsets[i] = at
        near = bisect_left(onsets, at)
        onset = min(onsets[max(0, near - 1) : near + 1], key=lambda t: abs(t - at), default=at)
        if abs(onset - at) <= cell_seconds / 2:
            at = onset
        tick = max(first_tick, grid.tick(at))
        if tick < last_tick:
            anchors.append((tick, i, at))
        else:
            review[i] = "no_grid_cell"

    # Keep each detected onset in order. Sounds in the same cell can share a NOTE within a line.
    grouped = [list(items) for _, items in groupby(anchors, key=lambda entry: entry[0])]
    segments = [
        GameSegment(
            grid.tick(row["onset"]["snapped"]),
            grid.tick(row["offset"]["snapped"]),
            round(row["pitch"]),
            row["offset"]["raw"],
        )
        for row in quantization
        if row["quantized_index"] is not None
    ]
    ends = [segment.end for segment in segments]
    starts = []
    previous = first_tick - grid.step
    for index, entries in enumerate(grouped):
        fine, _, at = entries[0]
        following = grouped[index + 1][0][0] if index + 1 < len(grouped) else last_tick
        eighth = grid.tick(at, 2)
        use_eighth = (
            previous < eighth < following
            and eighth >= first_tick
            and abs(grid.seconds(eighth) - at) <= cell_seconds / 2
        )
        previous = eighth if use_eighth else fine
        starts.append(previous)

    groups = {}
    tail_candidates = {}
    for index, (entries, start) in enumerate(zip(grouped, starts, strict=True)):
        _, first, _ = entries[0]
        following = starts[index + 1] if index + 1 < len(starts) else last_tick
        next_sound = grouped[index + 1][0][1] if index + 1 < len(grouped) else len(sounds)
        members = [first]
        for _, other, _ in entries[1:]:
            sound, preceding = sounds[other], sounds[members[-1]]
            if sound.line == preceding.line and sound.index == preceding.index + 1:
                members.append(other)
            else:
                review[other] = "shared_grid_cell_across_gap"
        unmatched_between = any(i not in closures for i in range(members[-1] + 1, next_sound))
        single_note = len(members) > 1 or unmatched_between
        notes, last_segment = note_spans(segments, ends, start, following, single_note, grid.step)
        if notes:
            groups[first] = members, notes
            next_onset = recognized_onsets.get(next_sound)
            limit = min(following, segments[last_segment + 1].start) if last_segment + 1 < len(segments) else following
            tail_candidates[first] = review_release(
                notes[-1], segments[last_segment].raw_end, releases, next_onset, duration, limit,
                grid, cell_seconds, allow_extension=not unmatched_between,
            )
            if len(members) > 1:
                review[first] = "shared_grid_cell"
        else:
            for member in members:
                review[member] = "no_matching_game_note"

    plans = {}
    index = 0
    while index < len(sounds):
        sound = sounds[index]
        line = plans.setdefault(
            sound.line,
            {"line": sound.line, "text": lines[sound.line].text, "mapping": [], "notes": [],
             "attention": [], "tails": []},
        )
        members, notes = groups.get(index, ([index], []))
        line["mapping"].append({"sounds": [sounds[j].index for j in members], "slots": len(notes)})
        line["notes"].extend(notes)
        if index in review or not notes:
            line["attention"].append(
                {
                    "sounds": [sounds[j].reading for j in members],
                    "indices": [sounds[j].index for j in members],
                    "reason": review.get(index, "unmatched_pronunciation"),
                }
            )
        if index in tail_candidates:
            tail, uncertain = tail_candidates[index]
            line["tails"].append({"sound": sounds[members[-1]].index, **tail})
            if uncertain:
                line["attention"].append(
                    {"sounds": [sounds[members[-1]].reading], "indices": [sounds[members[-1]].index],
                     "reason": "tail_disagreement"}
                )
        index = members[-1] + 1

    times = defaultdict(list)
    for _, index, at in anchors:
        times[sounds[index].line].append(at)
    previous_end = 0.0
    following_start = duration
    for line in reversed(list(plans.values())):
        points = times[line["line"]]
        notes = line["notes"]
        if notes:
            points.extend((grid.seconds(notes[0]["start_tick"]), grid.seconds(notes[-1]["end_tick"])))
        line["end"] = min(duration, max(points) + 60 / grid.bpm) if points else following_start
        if points:
            following_start = min(points)
    for line in plans.values():
        points = times[line["line"]]
        line["start"] = max(0, min(points) - 60 / grid.bpm) if points else min(previous_end, line["end"])
        if line["start"] == line["end"]:
            line["start"] = max(0, line["end"] - 60 / grid.bpm)
        if points:
            previous_end = max(points)
    return list(plans.values())


def note_spans(segments, ends, start, limit, single_note, step):
    """Follow the first voiced run, clipping it at the next known lyric onset."""
    notes = []
    edge = start
    last_segment = None
    for i in range(bisect_right(ends, start), len(segments)):
        segment = segments[i]
        if segment.start >= limit or segment.start > edge + (0 if notes else step):
            break
        if not PITCH_MIN <= segment.pitch <= PITCH_MAX:
            break
        end = min(segment.end, limit)
        if notes and segment.pitch == notes[-1]["pitch"]:
            notes[-1]["end_tick"] = end
        else:
            notes.append({"pitch": segment.pitch, "start_tick": edge, "end_tick": end})
        edge = end
        last_segment = i
        if edge >= limit or single_note:
            break
    return notes, last_segment


def review_release(note, raw_end, evidence, next_onset, duration, limit, grid, cell_seconds, *, allow_extension):
    upper = min(next_onset, duration) if next_onset is not None else duration
    game_end, rms_end, rms_resume = evidence.candidates(raw_end, upper)
    base_end_tick = note["end_tick"]
    source = "raw_game"
    candidate = None
    if allow_extension and rms_resume is None and rms_end is not None and rms_end > raw_end:
        supported_end = max(raw_end, game_end) if game_end is not None else raw_end
        if supported_end < rms_end <= supported_end + cell_seconds:
            candidate, proposal = rms_end, "rms"
        elif supported_end > raw_end:
            candidate, proposal = min(supported_end, rms_end), "game_and_rms"
    if candidate is not None:
        eighth = grid.tick(candidate, 2)
        tick = eighth if abs(grid.seconds(eighth) - candidate) <= cell_seconds / 2 else grid.tick(candidate)
        tick = min(tick, limit)
        if tick > base_end_tick:
            note["end_tick"] = tick
            source = proposal

    # Keep the acoustic alternatives even when the grid or a following NOTE blocks extension.
    has_extension = any(end is not None and end > raw_end for end in (game_end, rms_end))
    uncertain = has_extension and (
        rms_resume is not None or rms_end is None or game_end is None or abs(game_end - rms_end) > RMS_WINDOW_SECONDS
    )
    return {
        "raw_end": round(raw_end, 3),
        "game_end": round(game_end, 3) if game_end is not None else None,
        "rms_end": round(rms_end, 3) if rms_end is not None else None,
        "rms_resume": round(rms_resume, 3) if rms_resume is not None else None,
        "next_onset": round(next_onset, 3) if next_onset is not None else None,
        "base_end_tick": base_end_tick,
        "end_tick": note["end_tick"],
        "source": source,
    }, uncertain


def wait_job(client, method, job, audio, deadline):
    while True:
        result = client.request(method, {"job": job})
        if result["audio"] != audio:
            raise ValueError(f"{method} job belongs to a different audio file")
        if result["status"] == "complete":
            return result
        if result["status"] == "failed":
            raise ValueError(f"{method}: {result['error']}")
        if time.monotonic() >= deadline:
            raise ValueError(f"{method} is still running after the wait limit")
        time.sleep(0.5)


def read_phrase_evidence(client, audio, duration, recognition_job):
    recognized, windows = [], []
    # Five-second windows fit in one normal RMS page without carrying the full song in one reply.
    for start in range(0, math.ceil(duration), 5):
        end = min(start + 5, duration)
        cursor = start
        while cursor is not None:
            evidence = client.request(
                "analysis.phrase",
                {"start": cursor, "end": end, "rms": True, "signal_summary": False, "estimate_phase": False},
            )
            if evidence["audio"] != audio or evidence.get("romajiasr_job") != recognition_job:
                raise ValueError("phrase evidence does not belong to the selected vocal and RomajiASR job")
            rms = evidence["rms"]
            if rms is None or not rms["linear_rms"]:
                raise ValueError("could not measure RMS on the open vocal")
            if cursor == start:
                recognized.extend(evidence["romajiasr"])
            for i, levels in enumerate(rms["linear_rms"]):
                begin = rms["start"] + i * rms["step"]
                finish = min(end, rms["start"] + (i + 1) * rms["step"])
                windows.append((begin, finish, max(levels)))
            cursor = rms["next_start"]
    return recognized, windows


def create_draft(client, args):
    state = client.request("state.get")
    if state["protocol"] != ipc.PROTOCOL:
        raise ValueError("the editor and the script need the same tick-based IPC version")
    if not state["audio"]["loaded"]:
        raise ValueError("open the aligned vocal in the editor")
    audio = state["audio"]["path"]
    duration = state["transport"]["duration"]
    text = client.request("lyrics.get")["text"]
    lines = natural_sounds(text)
    if not any(sound.channel == args.channel for line in lines for sound in line.sounds):
        raise ValueError("load the reviewed KRC on the target channel")
    document = client.request("document.notes")
    if any(note["channel"] == args.channel for note in document["notes"]):
        raise ValueError("the target channel already has NOTEs; use phrase review to edit it")

    review_grid = document["grid"]
    grid = Grid(
        review_grid["bpm"],
        review_grid["editor_offset_ms"] / 1000,
        review_grid["ticks_per_beat"],
        review_grid["note_step_ticks"],
    )
    print("Collecting GAME and RomajiASR evidence from the editor", file=sys.stderr)
    game_job = (
        args.game_job
        or client.request("analysis.transcribe", {"language": "ja", "size": args.size, "device": args.device})["job"]
    )
    recognition_job = args.recognition_job or client.request("analysis.recognize", {"device": args.device})["job"]
    deadline = time.monotonic() + args.timeout
    game = wait_job(client, "analysis.transcription", game_job, audio, deadline)
    recognition = wait_job(client, "analysis.recognition", recognition_job, audio, deadline)
    snapped = client.request("analysis.transcription_grid", {"job": game_job, "cells": 4, "estimate_phase": False})
    recognized, rms = read_phrase_evidence(client, audio, duration, recognition_job)
    if len(recognized) != recognition["token_count"]:
        raise ValueError("could not read all of the selected RomajiASR tokens")
    releases = ReleaseEvidence.from_measurements(game["notes"], rms)
    plans = draft_lines(
        lines, recognized, game["notes"], snapped["quantization"], releases, grid, duration, args.channel,
    )
    if not any(line["notes"] for line in plans):
        raise ValueError("the lyric readings, RomajiASR and GAME produced no matching NOTEs")

    current = client.request("state.get")
    if (
        current["audio"]["path"] != audio
        or current["project"]["path"] != state["project"]["path"]
        or client.request("lyrics.get")["text"] != text
        or client.request("document.notes") != document
    ):
        raise ValueError("the project changed while the draft was prepared")
    print(f"Applying draft for {len(plans)} lines in the editor", file=sys.stderr)
    for line in plans:
        target = {"line": line["line"], "channel": args.channel}
        phrase = client.request("analysis.phrase", {**target, "context": 0, "signal_summary": False})
        edit = {**target, "revision": phrase["revision"], "notes": line["notes"], "mapping": line["mapping"]}
        try:
            client.request("document.apply_phrase", edit)
            client.request("document.apply_phrase", {**edit, "preview": False})
        except ipc.IpcError as error:
            raise ValueError(f"line {line['line'] + 1}: {error.message}") from error
    deadline = time.monotonic() + 60
    while client.request("state.get")["subtitle"]["pending"]:
        if time.monotonic() >= deadline:
            raise ValueError("lyric mapping did not finish before saving")
        time.sleep(0.1)
    if args.output.exists():
        raise ValueError(f"draft destination already exists: {args.output}")
    saved = client.request("project.save", {"path": str(args.output)}, timeout=60)

    return {
        "project": saved["project"]["path"],
        "channel": args.channel,
        "grid": review_grid,
        "game_job": game_job,
        "recognition_job": recognition_job,
        "lines": [
            {
                "line": line["line"],
                "text": line["text"],
                "start": round(line["start"], 3),
                "end": round(line["end"], 3),
                "notes": len(line["notes"]),
                "attention": line["attention"],
                "tails": line["tails"],
            }
            for line in plans
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new .nto path for the draft")
    parser.add_argument("--instance", required=True, help="Namioto editor with aligned vocal, confirmed grid and KRC")
    parser.add_argument("--channel", type=int, default=0, help="initial lead channel (default 0)")
    parser.add_argument("--size", choices=("small", "medium", "large"), default="small", help="GAME model size")
    parser.add_argument("--device", choices=("auto", "cpu", "gpu"), default="auto", help="model execution device")
    parser.add_argument("--game-job", help="reuse a GAME job for this audio")
    parser.add_argument("--recognition-job", help="reuse a RomajiASR job for this audio")
    parser.add_argument("--timeout", type=float, default=900, help="seconds to wait for model jobs")
    args = parser.parse_args()
    args.output = args.output.expanduser().resolve()
    if args.output.suffix != ".nto" or args.output.exists():
        parser.error("provide a new .nto output path")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout must be positive and finite")
    try:
        with ipc.Client(ipc.resolve_endpoint(args.instance), keep_events=False) as client:
            report = create_draft(client, args)
    except (ipc.IpcError, OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
