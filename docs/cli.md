# Command-line tools

[README](../README.md) · [Editor guide](usage.md) · [Lyrics](lyrics.md)

`namioto-cli` runs headless tasks. `namioto-ctl` controls a running editor.
The examples use a configured checkout. [Source setup](development.md#source-setup)

```bash
uv run namioto-cli --help
uv run namioto-cli spectrum --help
```

Use each command's `--help` for its complete options.

## Spectrum and tempo

```bash
uv run namioto-cli spectrum song.mp3
uv run namioto-cli spectrum song.mp3 --bench
uv run namioto-cli spectrum song.mp3 --threshold 1.2
uv run namioto-cli wavetone song.mp3
uv run namioto-cli tempo song.mp3
uv run namioto-cli tempo song.mp3 --local
uv run namioto-cli tempo song.mp3 --json
uv run namioto-cli tempocnn song.mp3
```

Spectrum analyses 84 bands (C1–B7); `--bench` adds timings and `--threshold` adds detected
note spans. The default spectrum rate is 100 frames/s for WaveTone and 40 frames/s for
noteDigger. Use `--t-num` to choose a different rate. WaveTone's volume-envelope estimator
is the editor default for BPM. `tempo` uses a librosa beat tracker and least-squares fit. Local
estimates use 12-second windows, 6 seconds
apart. JSON output includes beats. TempoCNN works best on full mixes rather than stems.

## Extract singing-voice notes

```bash
uv run namioto-cli game song.wav --language zh
uv run namioto-cli game song.wav --size medium
uv run namioto-cli game song.wav --device gpu
uv run namioto-cli game song.wav --quantize 4 --tempo 93 --midi out.mid
uv run namioto-cli game
```

GAME downloads a model on first use; running without audio only fetches the model.

| Size | Download |
| --- | --- |
| small | 46 MB |
| medium | 180 MB |
| large | 362 MB |

Models are cached under the platform's data directory (`~/.local/share/namioto/models/game/<size>`
on Linux). `--model DIR` or `$NAMIOTO_GAME_MODEL` selects an existing directory instead.
`--quantize` snaps the inferred pitches and timing to a beat grid before MIDI export.

In the editor, the wand opens GAME options. **Target** selects a new or active channel,
with confirmation before overwriting notes. A completed run inserts its notes automatically.
Options and results are remembered; identical requests can reuse cached notes.

![GAME transcription setup in the editor](transcription.png)

## Devices and models

The initial `uv sync --extra cpu` installs ONNX Runtime for CPU analysis. Alternatively:

```bash
uv sync --extra cuda
# Or:
uv sync --extra webgpu
```

CUDA uses the `onnxruntime-gpu` package and its matching CUDA and cuDNN libraries.
WebGPU uses `onnxruntime` with a provider plugin. Select a single backend per environment.
The editor's
Settings → Devices chooses the GPU backend, with **Automatic** selecting the first available
backend. For analysis, the default device is `auto` in the editor, CLI and IPC. Both `auto`
and `gpu` use the configured GPU backend when available and fall back to CPU. Select `cpu`
to force CPU. The GAME and alignment dialogs remember your last choice.

Models are downloaded separately from this project's `models` release or their upstream releases.
They are not included in builds. Configure a GitHub mirror or proxy in Settings → Network
if needed. Models have separate licenses, including non-commercial restrictions; see
[NOTICE](../NOTICE).

## Align a vocal

```bash
uv run namioto-cli align vocal.wav lines.json --out aligned.json
```

Input must be an isolated vocal and a JSON list of `{start, end, tokens}` windows. Tokens
are romanised kana, one per sound. Windows must already be approximately correct: the
aligner refines them, rather than finding lines throughout a song.

Output gives each token's onset, end and probability; unplaced tokens remain untimed.
Treat ends cautiously: an end is the next onset, so a final token may extend into a rest.
Diagnostics on stderr include `empty`, `nonmonotonic` and `collapsed`; review those windows
before trusting them.

The default model is Meta's MMS; `yohane` is a karaoke fine-tune. `--dir` or
`$NAMIOTO_ALIGN_MODEL` selects a converted model. See [development](development.md#model-conversion)
for conversion tools.

## Inspect an audio clip

`namioto-cli clip` runs independently of the editor and saved project. For a
small passage, give the window in seconds within the input file. To compare
readings with MMS or Yohane, pass the KRC for that passage. Use the same
surrounding words in each candidate and change only the reading in question.
Keep any explicit Latin sound divisions in the passage so the returned token
rows match the project's Sounds.

```sh
uv run namioto-cli clip vocal.wav --start 42.1 --end 44.6 --model mms \
  --candidate '宇宙[う,ちゅう]をこえて' --candidate '宇宙[そら]をこえて'
```

Both candidates use the same acoustic model output. A greater
`ctc_log_probability` indicates a better fit to that clip under the chosen
model. Read it alongside the candidate sounds' placement and onset bounds.
Compare scores within the same model and audio window. The score measures
acoustic fit and can favor the wrong reading. A missing score is returned as
`null`. Token ends are alignment evidence for the text.

You can also analyze a processed vocal or a clip already cut from the recording.
If file time zero corresponds to 42.1 seconds in the recording, pass that as
`--audio-origin` so GAME's raw note times line up with the original recording.
The same parameter applies to MMS and Yohane. Use audio whose time scale
matches the original recording.

```sh
uv run namioto-cli clip processed-voice.wav --model game --audio-origin 42.1
```

Scripts can call `namioto.analysis.clip.analyze_clip()` with the same inputs.
Results are returned as data without updating project notes or lyric mapping.

### Run clip analysis over IPC

`analysis.clip` accepts the same models and file-relative `start` and `end` as the CLI.
Pass `audio` as a file path on the editor's machine, or omit it to use the loaded audio.
Use `audio_origin` for a prepared excerpt. The returned notes or sound times use recording seconds.

```bash
uv run namioto-ctl analysis.clip model=game start=42.1 end=44.6
uv run namioto-ctl analysis.clip model=mms start=42.1 end=44.6 \
  candidates='["宇宙[う,ちゅう]をこえて", "宇宙[そら]をこえて"]'
```

The request returns the CLI JSON once background analysis completes. Allow extra time with
`namioto-ctl --timeout SECONDS` when a model needs to download. GAME accepts `size` and
`language`. MMS and Yohane require at least one KRC string in `candidates`. All models
accept `device` and `model_dir`. Clip analysis is read-only. Use the
[remote project analysis methods](#remote-control) for a full track.

### Recognize Japanese sung sounds

```bash
uv run namioto-cli clip vocal.wav --model romajiasr --start 22.3 --end 25.5
uv run namioto-cli clip excerpt.wav --model romajiasr --audio-origin 22.3 --device gpu
```

Use an isolated vocal and select up to 30 seconds per call. RomajiASR proposes sounds from
the audio alone. The result contains `transcription` (space-separated tokens), `frame_seconds`
(0.02), and `tokens` with `text`, `time`, `start_frame`, and exclusive `end_frame`. Frames are
relative to the selected window. `time` is the first predicted frame's center in recording
seconds. Use these positions for playback and check precise sound boundaries with forced alignment.

The first call downloads the [RomajiASR v1.0.0 ONNX archive](https://github.com/Xiantaidu/RomajiASR/releases/tag/v1.0.0)
(168 MiB) under Namioto's `models/romajiasr` data directory. To reuse an extracted archive, pass
`--dir` or set `NAMIOTO_ROMAJIASR_MODEL` to the directory with `model.onnx` and `phoneme_vocab.json`.

```bash
uv run namioto-ctl --timeout 120 analysis.clip model=romajiasr audio=/path/to/vocal.wav start=22.3 end=25.5
```

For a whole vocal in the editor, start `analysis.recognize` and poll
`analysis.recognition job=ID` for its status. The job joins overlapping windows on
the recording clock. `analysis.phrase` reads its tokens by time window. A new
`analysis.recognize` call reuses a running or completed result for the same audio
and model options. Editing KRC does not require another recognition pass.

## Export ASS

ASS export writes one event per timed lyric line using a single default style.
Share the saved `.nto` to hand off the editable timing, including individual
readings, note times, chapters and tracks. The
[project reader](../namioto/karaoke/song_input.py) validates the saved KRC against
the project notes at their stored precision.

```bash
uv run namioto-cli export --project song.nto --out song.ass
uv run namioto-cli export --krc song.krc --midi song.mid --no-wavetone --out song.ass
uv run namioto-cli export --session --out song.ass --watch
uv run namioto-cli export --session --out song.ass --save-krc song.krc --save-midi song.mid
```

The offset is read from `--offset-ms`, then `NAMIOTO_ASS_OFFSET_MS`, then the
running editor in session mode, with a default of zero. A positive offset
delays the subtitle.

Session mode snapshots the current mapping and writes the files on the CLI
machine. The optional `--save-krc` and `--save-midi` flags also save the exchange
files. KRC/MIDI file mode removes WaveTone's leading MIDI bar by default.
Pass `--no-wavetone` for ordinary MIDI. Session mode follows the editor's
compatibility setting.

`--watch` builds immediately and rebuilds after changes settle. Invalid inputs
leave the last successful output intact. A disconnected session exits. Stop
watching with `Ctrl+C`.

## Remote control

Local remote control starts by default. `--no-ipc` disables it for one run; `--ipc` explicitly
enables it. The old Remote settings value is ignored.
Multiple editors may run at once; clients automatically select the first surviving instance
in startup order. Use `--list` to see instance IDs and `--instance ID` to select another editor.
For an agent-owned headless editor, start a separate process with the offscreen Qt platform
and omit the desktop's Qt theme and style overrides. On Linux, run:

```bash
env -u QT_QPA_PLATFORMTHEME -u QT_STYLE_OVERRIDE QT_QPA_PLATFORM=offscreen uv run namioto --ipc
```

If you already have the interpreter that runs Namioto, use `python -m namioto --ipc`
in place of `uv run namioto --ipc`. Use `state.get` on the selected instance to confirm
the project.

```bash
uv run namioto-ctl status
uv run namioto-ctl --list
uv run namioto-ctl --instance INSTANCE_ID status
uv run namioto-ctl play
uv run namioto-ctl seek 12.5
uv run namioto-ctl bpm 132
uv run namioto-ctl notes
uv run namioto-ctl document.add_notes notes='[{"pitch":60,"start_tick":480,"end_tick":960}]'
uv run namioto-ctl project.save path=song.nto
uv run namioto-ctl audio.open path=song.mp3 analysis='{"channels":"both"}'
uv run namioto-ctl project.export_lyrics path=song.ass
uv run namioto-ctl methods
uv run namioto-ctl --watch toggle
```

Parameters use `NAME=VALUE` with JSON types preserved. A short alias can take a single
positional value. `seek` also accepts `beat=8` or `fraction=0.5`. Calls that would discard
unsaved notes fail with `dirty` unless passed `force=true`.

`project.export_lyrics` writes on the editor's machine and accepts `save_krc=PATH` and
`save_midi=PATH`. Session export commands accept `--instance` and `--timeout` like ctl.

### NOTE coordinates

IPC protocol 2 uses integer `start_tick` and `end_tick` for NOTE edits. One quarter
note spans 480 ticks. Supplied NOTE coordinates must be multiples of 120 ticks,
one sixteenth note. Tick zero is the editor's grid offset. A tick's position in the
recording is `editor_offset_ms / 1000 + tick / ticks_per_beat * 60 / bpm`.
Negative ticks can start a pickup at or after audio time zero. The end must be
later than the start. Adjacent notes can share an exact tick boundary.

`document.notes` returns note IDs and tick positions plus the current `grid`
(`bpm`, `editor_offset_ms`, `ticks_per_beat` and `note_step_ticks`). The editor
reports the nearest tick for existing positions, including positions outside
the editing grid. `document.add_notes` and
`document.replace_notes` take pitch and both endpoints, with an optional channel.
`document.remove_notes` selects by pitch and start tick, with an optional end tick
and channel to resolve ambiguous matches, or by ID alone for any existing NOTE.
NOTE fields from the seconds-based
protocol are invalid. Audio seek, evidence windows and saved `.nto` times use
absolute seconds.

### Local transport and discovery

Endpoint names and discovery files are managed automatically and cannot be customized.
Unix systems use a separate domain socket per instance, with mode 0600 in a 0700 directory.
Windows uses a separate named pipe per instance, restricted to the user running the editor.
No TCP port is opened, and no token is needed.

Discovery records live under the app's runtime directory in `ipc/`, alongside Unix sockets.
With `XDG_RUNTIME_DIR` set, this is `$XDG_RUNTIME_DIR/namioto/ipc/`; otherwise the app's
platform-specific configuration directory is used. Normal exit removes the instance's endpoint
and record; discovery removes stale records and Unix sockets left by exited processes.
Clients do not need to know these paths. An absent editor or unknown instance ID produces an error.

### Protocol

Messages are JSON objects, one per line:

```json
{"id":1,"method":"transport.play"}
{"id":1,"ok":true,"result":{}}
{"id":1,"ok":false,"error":{"code":"dirty","message":"Unsaved changes"}}
{"event":"state","data":{}}
```

These illustrate request, success, error and pushed-event shapes. Watchers receive events
without polling. Python integrations can use `namioto.ipc.Client` with a resolved endpoint.
Query `commands` for the running editor's methods and parameters.

```python
from namioto import ipc

with ipc.Client(ipc.resolve_endpoint("INSTANCE_ID")) as client:
    methods = client.request("commands")
```

### Measure a vocal over IPC

Load the separated voice and set the project KRC. Start a measurement with
`namioto-ctl analysis.align model=yohane channel=0`, then poll
`namioto-ctl analysis.alignment job=ID` on the same instance. The editor keeps the latest
32 GAME, RomajiASR and lyric-alignment jobs in memory, keyed by job ID, until remote control stops.
Each alignment records its audio path, file stamp, channel and lyric signature. A completed
job returns one row per lyric line on the selected channel, with start/end pairs in seconds,
scores and onset uncertainty bounds per Sound. A failed job includes the error.

`analysis.align` measures the active KRC as written and leaves its note mapping intact.
Explicit suffixes can mark boundaries inside Latin words. For example, `(hel).1(lo).0`
returns spans for `hel` and `lo`, including the part marked `.0`. The editor's
[**Rebuild mapping**](lyrics.md#align-against-a-vocal) strips those marks first and
measures `hello` as one Sound before assigning it to MIDI notes. Both paths align
the same five letters in this example.

### Inspect the spectrum, melody and tempo

For the underlying piano-roll data, `namioto-ctl spectrum.frames start=16.25 count=24`
returns up to 256 consecutive frames. Rows begin at the returned audio time, are spaced by
`step` seconds and start at MIDI `first_pitch`. Gain, contrast and visual latency do not
affect these amplitudes.

For melody evidence, start `analysis.transcribe size=large language=ja` on the current
vocal. Poll `analysis.transcription job=ID` for GAME's raw note list (onset and offset in
seconds, fractional MIDI pitch). Both analysis commands leave the project's notes untouched.
`analysis.align`, `analysis.transcribe` and `analysis.clip` accept `device=auto` (default),
`device=cpu` and `device=gpu`. See [Devices and models](#devices-and-models).

Run `analysis.detect_bpm algorithm=wavetone` on the mix or accompaniment and poll
`analysis.bpm_result job=ID`. The result includes the BPM, WaveTone's ranked
(BPM, score) candidates and distribution, or the window agreement and residual
available from the other backends. To compare algorithms, save each result before
starting another job with `librosa` or `tempocnn`. Select a tempo explicitly with
`transport.set_bpm bpm=VALUE` in the project where the notes will be edited.

After a GAME job completes, call `analysis.transcription_grid job=ID cells=2 estimate_phase=true`
to preview eighth-note quantization at the editor's current BPM. The result contains
snapped starts and ends in seconds and the proposed grid offset in milliseconds.
Set a chosen offset with `transport.set_grid_offset ms=VALUE` and preview the same
job without `estimate_phase` to use the editor's offset. The preview leaves the
document's notes alone, and the raw result remains available through
`analysis.transcription`. [Grid fit check](../skills/namioto-nicokara/references/timing-from-audio.md#check-the-eighth-note-grid)

The preview's `quantization` rows link each GAME `raw_index` to a
`quantized_index` in the full job, with a null index for a dropped note.
Each onset and offset includes the raw and snapped seconds, the signed
`shift_ms`, distance to the nearest grid midpoint in milliseconds, and
`finer_grid`, the nearest point on a grid with half the cell length.
`review` marks boundaries within one eighth of a cell from the midpoint
and boundaries involved in dropped notes, pushed onsets or closed gaps.
Use these as review cues. They measure quantization geometry and collisions.

### Review and edit one phrase

After preparing GAME and, for Japanese vocals, RomajiASR, call `analysis.phrase
start=22.0 end=25.5` to inspect an audio window. This works before notes or lyrics
exist. Add `line=0 channel=0` to include the display line's KRC, revision, NOTE
IDs and mapping. The line index counts displayed KRC lines from zero across
chapters. When the line already has notes, omit the explicit window to use its
notes and nearby Sounds with one beat of audio on either side to check entrances
and releases. An explicit `start` or `end` sets that edge directly. `context`
defaults to one Sound on either side in the same voice. Context note IDs resolve
through `context_notes`. NOTE endpoints use ticks. Audio evidence in seconds is
rounded to the nearest millisecond. Fields ending in `_ms` use whole milliseconds.

The result uses the latest completed GAME and RomajiASR jobs for the recording.
`romajiasr_job` identifies the job behind the independent `{text, time}`
candidates in `romajiasr`. Use `analysis.clip` when MMS or Yohane evidence is useful for a specific
passage. Each `game.quantization` row gives the pitch and the raw and snapped
onset and offset for one note. A null `quantized_index` identifies a dropped
note. Request the full lists with `analysis.transcription` and
`analysis.transcription_grid`.
The default GAME grid has two cells per beat (eighth notes) and uses the
estimated phase. Pass `estimate_phase=false` to review the confirmed editor
grid and get `snapped_tick` and `finer_grid_tick` where those candidates are on
the supported editing grid. `game.offset_ms` reports the offset used. Missing evidence is listed
in `missing`. For a line with no mapped notes, supply `start` and `end` in
seconds to select its audio interval.

By default, `signal_summary` measures local harmonic levels at each note pitch
and short-window RMS from the loaded recording. Rows identify the full GAME
`raw_index` or, when no GAME notes are in the window, the mapped `note_id`.
`before`, `between` and `after` give median levels in dBFS around each raw
and snapped boundary in chronological order, with 60 ms of surrounding
audio on each side. A null level means the window had no measurement.
`offset.harmonic_drop` estimates where the pitch-band level stayed at least
12 dB below the preceding median for two consecutive frames. `gap_before`
summarizes the audio between separated notes using the preceding pitch.
Pass `signal_summary=false` to skip these measurements.

When the editor has a note spectrum, `pitch_change_before` compares the two
expected MIDI pitch bands at a close handoff. `before_db` and `after_db` are
the second band's level relative to the first, measured over up to 60 ms on
either side of the handoff. Positive values favor the second band. `note_spectrum` identifies
the backend and its frame spacing. Compare the two levels for evidence of a
pitch change and use local audio to judge its timing.

`unmapped_gaps` identifies explicit zero-slot sounds between mapped notes on
the requested line. For each gap, `high_band` gives the peak time, peak level
and median level in the 2.5–8 kHz band, measured with windows inside the gap.
It is null if no full window or frequency band is available. Use it to
localize possible weak consonants and check the passage in context.

Request `spectrum=true` for the editor's note bands or `rms=true` for 20 ms
linear RMS values per source audio channel. These optional arrays have at most
256 frames each. For a longer interval, request the next page using that
array's `next_start` and the same end time. Sampled arrays retain the exact
start, frame spacing and continuation time for this purpose.

To review a mapping change, pass the line's `revision`, its ordered `notes` and
either its `mapping` or its replacement display-line `krc` to `document.apply_phrase`.
Use `krc` to change a reading or edit local lyrics, including their NOTE counts
and groups. `analysis.phrase` returns editable KRC for the whole display line,
including any other voices on that line. Preserve their text, readings, and
NOTE assignments in the replacement. The default is a read-only preview
showing both versions and the next sound's note ownership. With a connected
Python IPC client, for example, split a sustained vowel on a one-sound,
one-note first line after confirming the second pitch and its grid position.
This example uses a note already on the grid with room for a split.

```python
row = client.request("analysis.phrase", {"line": 0, "context": 0})
note, = row["notes"]
sound, = row["sounds"]
step = row["grid"]["note_step_ticks"]
split_tick = ((note["start_tick"] + note["end_tick"] + step) // (2 * step)) * step
edit = {
    "line": 0,
    "revision": row["revision"],
    "notes": [
        {**note, "end_tick": split_tick},
        {"start_tick": split_tick, "end_tick": note["end_tick"], "pitch": note["pitch"] + 2},
    ],
    "mapping": [{"sounds": [sound["index"]], "slots": 2}],
}
preview = client.request("document.apply_phrase", edit)
# After reviewing the preview, submit the original request with preview disabled.
client.request("document.apply_phrase", {**edit, "preview": False})
```

Keep the ID when revising an existing note and omit it for a new note.
Use an object containing just `id` to retain that note's exact existing timing
and pitch. In a full edit object, the supplied ticks set both boundaries.
Groups cover the selected voice's sound indices in order. A group with zero
slots consumes no note, multiple sounds with one slot share a note, and one
sound with multiple slots consumes consecutive notes. An edit that changes
another line's note ownership is rejected. A changed BPM or grid offset also
invalidates the revision. A stale revision returns
`conflict`; read the phrase again before revising it. A committed edit of both
notes and mapping takes one editor undo step.
