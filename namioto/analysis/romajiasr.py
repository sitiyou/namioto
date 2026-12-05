# SPDX-License-Identifier: AGPL-3.0-only
"""Read Japanese sung sounds with the official RomajiASR v1.0.0 ONNX graph."""

from __future__ import annotations

import json
from dataclasses import replace
from itertools import groupby
from pathlib import Path

from namioto.analysis import devices, model_store
from namioto.analysis.audio_window import AudioWindow

SAMPLE_RATE = 16_000
FRAME_SAMPLES = 320
FRAME_SECONDS = FRAME_SAMPLES / SAMPLE_RATE
FIRST_FRAME_CENTER = 200 / SAMPLE_RATE
# HuBERT attention grows quadratically with the window. Keep single-pass jobs on short passages.
MAX_SECONDS = 30
CONTEXT_SECONDS = 2


def recognize(audio: str | Path, window: AudioWindow, provider: str, directory: Path | None = None) -> dict:
    """Return the CTC token sequence and approximate token positions on the recording clock."""
    limit = window.start + MAX_SECONDS + FRAME_SECONDS
    selected = window if window.end is not None and window.end <= limit else replace(window, end=limit)
    waveform = selected.load(audio, SAMPLE_RATE)
    if waveform.size > MAX_SECONDS * SAMPLE_RATE:
        raise ValueError(f"select at most {MAX_SECONDS} seconds for RomajiASR")
    if waveform.size < 400:
        raise ValueError("RomajiASR needs at least 25 ms of audio")

    session, labels, blank = _model(provider, directory)
    tokens = _decode(_predict(session, waveform), labels, blank, window.onset)
    return {
        "transcription": " ".join(token["text"] for token in tokens),
        "frame_seconds": FRAME_SECONDS,
        "tokens": tokens,
    }


def recognize_song(audio: str | Path, provider: str, directory: Path | None = None) -> dict:
    """Join the central frames of overlapping windows and decode once on the audio clock."""
    waveform = AudioWindow().load(audio, SAMPLE_RATE)
    if waveform.size < 400:
        raise ValueError("RomajiASR needs at least 25 ms of audio")

    session, labels, blank = _model(provider, directory)
    context = CONTEXT_SECONDS * SAMPLE_RATE
    core_size = MAX_SECONDS * SAMPLE_RATE - 2 * context
    frames = []
    for start in range(0, waveform.size, core_size):
        end = min(start + core_size, waveform.size)
        left = max(0, start - context)
        right = min(end + context, waveform.size)
        chunk = _predict(session, waveform[left:right])
        frames.extend(chunk[(start - left) // FRAME_SAMPLES : (end - left + FRAME_SAMPLES - 1) // FRAME_SAMPLES])

    return {"duration": waveform.size / SAMPLE_RATE, "tokens": _decode(frames, labels, blank, 0.0)}


def _model(provider, directory):
    if error := devices.validate():
        raise RuntimeError(error)
    directory = model_store.resolve("romajiasr", directory)
    vocab = json.loads((directory / "phoneme_vocab.json").read_text(encoding="utf-8"))
    labels = {number: text for text, number in vocab.items()}
    return model_store.session(directory / "model.onnx", provider), labels, vocab["<blank>"]


def _predict(session, waveform):
    try:
        (pred_ids,) = session.run(["pred_ids"], {"input_values": waveform[None, :]})
    except Exception as error:
        raise RuntimeError(f"RomajiASR inference failed: {error}") from error
    return pred_ids[0].tolist()


def _decode(pred_ids, labels, blank, onset):
    tokens = []
    frame = 0
    for number, repeated in groupby(pred_ids):
        end = frame + sum(1 for _ in repeated)
        if number != blank:
            tokens.append(
                {
                    "text": labels.get(number, "<unk>"),
                    "time": round(onset + FIRST_FRAME_CENTER + frame * FRAME_SECONDS, 6),
                    "start_frame": frame,
                    "end_frame": end,
                }
            )
        frame = end
    return tokens
