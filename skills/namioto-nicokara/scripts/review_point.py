# SPDX-License-Identifier: AGPL-3.0-only
"""Read focused phrase evidence for one Sound in a timing draft report."""

import argparse
import json
import math
from pathlib import Path

from namioto import ipc, project


def seconds(tick, grid):
    return grid["editor_offset_ms"] / 1000 + tick * 60 / (grid["bpm"] * grid["ticks_per_beat"])


def release_grid(anchor, lower, upper, grid):
    eighth = 30 / grid["bpm"]
    phase = grid["editor_offset_ms"] / 1000
    position = (anchor - phase) / eighth
    return [
        {
            "end": round(end, 3),
            "gap_to_next_ms": round((upper - end) * 1000) if upper is not None else None,
        }
        for cell in sorted({math.floor(position + 1e-9), math.ceil(position - 1e-9)})
        if (end := phase + cell * eighth) > lower + 1e-6 and (upper is None or end <= upper + 1e-6)
    ]


def pitch_band(spectrum, pitch):
    if spectrum is None or not spectrum["frames"]:
        return None
    band = pitch - spectrum["first_pitch"]
    if not 0 <= band < len(spectrum["frames"][0]):
        return None
    levels = [row[band] for row in spectrum["frames"]]
    peak = max(levels)
    return {
        "pitch": pitch,
        "samples": [
            {
                "time": round(spectrum["start"] + i * spectrum["step"], 3),
                "relative_db": round(20 * math.log10(level / peak), 1) if level > 0 else None,
            }
            for i, level in enumerate(levels)
        ],
    }


def inspect_point(client, report, line, index, *, spectrum=False):
    row = next((row for row in report["lines"] if row["line"] == line), None)
    if row is None:
        raise ValueError("display line is missing from the draft report")
    draft_path = Path(report["project"])
    audio = project.resolve_audio(draft_path, project.load(draft_path).audio)
    state = client.request("state.get")
    if not state["audio"]["loaded"] or audio != Path(state["audio"]["path"]).resolve():
        raise ValueError("open the draft's aligned recording in the selected editor")

    query = {"line": line, "channel": report["channel"], "estimate_phase": False, "context": 4}
    phrase = client.request("analysis.phrase", {**query, "signal_summary": False})
    if phrase["text"] != row["text"]:
        raise ValueError("the selected lyric line differs from the draft report")
    sounds = phrase["sounds"]
    order = next((i for i, sound in enumerate(sounds) if (sound["line"], sound["index"]) == (line, index)), None)
    if order is None:
        raise ValueError("sound index is missing from this line and channel")
    by_id = {note["id"]: note for note in phrase["notes"] + phrase["context_notes"]}
    owned = [by_id[note_id] for note_id in sounds[order]["note_ids"]]
    grid = phrase["grid"]
    eighth = 30 / grid["bpm"]
    previous = next((by_id[s["note_ids"][-1]] for s in reversed(sounds[:order]) if s["note_ids"]), None)
    following = next(
        (
            by_id[note_id]
            for s in sounds[order + 1 :]
            for note_id in s["note_ids"]
            if note_id not in sounds[order]["note_ids"]
        ),
        None,
    )
    current_start = seconds(owned[0]["start_tick"], grid) if owned else None
    current_end = seconds(owned[-1]["end_tick"], grid) if owned else None
    next_start = seconds(following["start_tick"], grid) if following else None
    reasons = [entry["reason"] for entry in row["attention"] if index in entry["indices"]]
    tail = next((tail for tail in row["tails"] if tail["sound"] == index), None)
    draft_end = seconds(tail["end_tick"], report["grid"]) if tail else None
    comparison = []
    pitch = None

    if tail is not None and ("tail_disagreement" in reasons or not reasons):
        kind = "release"
        anchor = tail["game_end"] if tail["game_end"] is not None else tail["raw_end"]
        last_note_start = seconds(owned[-1]["start_tick"], grid) if owned else 0
        pitch = owned[-1]["pitch"] if owned else None
        comparison = release_grid(anchor, last_note_start, next_start, grid)
        # Keep the window around the end of the chain when a pitch change split the draft NOTE.
        times = [anchor, *(choice["end"] for choice in comparison)]
        times.extend(
            t
            for t in (draft_end, current_end, tail["rms_resume"], next_start)
            if t is not None and abs(t - anchor) <= 4 * eighth
        )
    elif owned:
        kind = "onset"
        times = [current_start]
    else:
        kind = "gap" if "consonant_closure" in reasons else "onset"
        times = [
            seconds(previous["end_tick"], grid) if previous else row["start"],
            next_start if next_start is not None else row["end"],
        ]

    start = max(0, min(times) - eighth)
    end = min(state["transport"]["duration"], max(times) + eighth)
    evidence = client.request(
        "analysis.phrase",
        {**query, "start": start, "end": end, "rms": True, "spectrum": spectrum or pitch is not None},
    )
    bands = evidence.get("spectrum") if spectrum else evidence.pop("spectrum", None)
    rms = evidence.pop("rms")
    levels = []
    if rms is not None:
        for i, channels in enumerate(rms["linear_rms"]):
            level = max(channels)
            levels.append(
                {
                    "time": round(rms["start"] + i * rms["step"], 3),
                    "dbfs": round(20 * math.log10(level), 1) if level > 0 else None,
                }
            )
    return {
        "sound": sounds[order],
        "kind": kind,
        "reasons": reasons,
        "draft_tail": tail,
        "draft_note_end": round(draft_end, 3) if draft_end is not None else None,
        "current_note_end": round(current_end, 3) if current_end is not None else None,
        "following_note_start": round(next_start, 3) if next_start is not None else None,
        "eighth_endpoints": comparison,
        "rms_dbfs": levels,
        "note_band": pitch_band(bands, pitch) if pitch is not None else None,
        "rms_next_start": rms["next_start"] if rms is not None else None,
        "phrase": evidence,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="draft-review.json from draft_timing.py")
    parser.add_argument("line", type=int, help="zero-based display line")
    parser.add_argument("sound", type=int, help="zero-based Sound index in that line")
    parser.add_argument("--instance", required=True, help="editor with the aligned recording open")
    parser.add_argument("--spectrum", action="store_true", help="also include the sampled note spectrum")
    args = parser.parse_args()
    try:
        report = json.loads(args.report.read_text(encoding="utf-8"))
        with ipc.Client(ipc.resolve_endpoint(args.instance), keep_events=False) as client:
            result = inspect_point(client, report, args.line, args.sound, spectrum=args.spectrum)
    except (ipc.IpcError, OSError, TypeError, ValueError, KeyError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
