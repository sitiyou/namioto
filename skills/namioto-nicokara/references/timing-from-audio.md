# Time lyrics against a recording

Use the confirmed recording as the clock. For GAME, use a vocal stem aligned to that recording. Confirm the match at the beginning, middle and end.

## Build the initial draft

1. Measure BPM on the original mix or matching accompaniment and
   [choose the beat and offset](#check-the-eighth-note-grid).
   Start a [dedicated headless Namioto editor](../../../docs/cli.md#remote-control),
   open the aligned vocal with `audio.open`, and set the tempo and offset with
   `transport.set_bpm` and `transport.set_grid_offset`.
2. Use `lyrics.set` to load [checked KRC](../../../docs/lyrics.md#write-krc).
   Keep words and ruby groups together. Break lines at clauses, breaths or
   responses, and start a chapter at an extended instrumental break.
3. Run the [draft command](../SKILL.md#time-karaoke-lyrics-in-namioto). The
   script reads GAME, RomajiASR and vocal RMS through IPC, writes the draft,
   and reports [release candidates](timing-analysis.md#review-release-candidates)
   alongside other review items. The report's `line` is the zero-based display
   line. Use `--game-job` and `--recognition-job` to reuse jobs for the same open audio.

For an existing `.nto`, start from its referenced audio and grid and use
[phrase review](timing-analysis.md#review-one-phrase). When it references the mix,
measure new evidence on the aligned vocal in a separate editor and read both on
the same recording clock. For material outside the Japanese vocal draft workflow,
prepare the first pass against the recording and spectrum.

## Check the eighth-note grid

Compare WaveTone candidates from the mix or accompaniment with those from
the aligned vocal. To reproduce the editor's ranking, analyze the audio
loaded in that editor. Keep each estimate paired with its source.

At normal playback speed, count along at the estimated BPM, half that rate
and twice that rate. Listen for recurring strong beats, bass and drum accents,
and where repeated phrases begin. Check how each pulse groups ordinary short
syllables and sustained notes. The same onsets can fit as eighths at one
tempo and quarters at twice that tempo. Choose the pulse that best preserves
the audible accents and gives a readable rhythm. When candidates disagree,
record which musical cues guided the choice.

After choosing the pulse, test nearby whole-number tempos first. For each
candidate, align the grid to the same early downbeat and keep that offset
fixed while checking corresponding beats in the middle and near the end.
A consistent lead or lag calls for an offset adjustment. If the gap grows
steadily at the nearby integer tempos, try the intervening half-BPM value.
For a 109.39 BPM estimate, check 109 and 110 before trying 109.5.
If none fits, revisit the beat count and report any unresolved drift.
Never copy finer decimals from the detector into the project.

Keep a steady grid through small vocal timing deviations when the accompaniment
holds its pulse. Compare a quick phrase, a held note and a repeated refrain
to check that the grid preserves their rhythm.

Use the [sixteenth-note guidance](../SKILL.md#sixteenth-note-timing) to judge
finer boundaries in the context of neighboring attacks, pitch changes and
rests. If an audible event needs a finer boundary on the confirmed beat,
estimate it from the recording and record why the eighth-note placement fails.

## Edit through IPC

Confirm the target project and instance with `state.get`. For a new agent-owned session, use `audio.open` for the aligned vocal and supply a path to `project.save`. Use `project.open` for an existing `.nto`. Enter the initial reviewed lyrics with `lyrics.set`.

For an empty roll, locate an audio window using `analysis.phrase start=START end=END` in seconds, then include the relevant `line` and `channel` to get Sounds and a revision. Use the same line command on existing timed phrases. Submit the reviewed NOTES and `mapping` to `document.apply_phrase`. To change the lyrics or a reading, send the revised display-line `krc` in place of `mapping`. NOTE endpoints use integer `start_tick` and `end_tick` that are multiples of 120, the sixteenth-note division of the 480-tick beat. Tick zero is the editor's grid offset. Use `{id}` to keep an existing NOTE exactly. Review the preview and neighboring ownership, then submit the same edit with `preview=false`. [NOTE coordinates](../../../docs/cli.md#note-coordinates) · [Phrase example](../../../docs/cli.md#review-and-edit-one-phrase)

For existing drafts, `document.quantize cell=0.5` snaps NOTE starts and ends to the current eighth-note grid. It acts on selected notes, or the entire roll when there is no selection. Use it before applying deliberate timing exceptions. Read back `document.notes` to check for collisions that kept a note from moving.

## Check the saved project

Save with `project.save` and reopen the saved `.nto` with `project.open`. In `state.get`,
verify that `audio.path` resolves to the intended playback source and
`subtitle.pending` is false. Check the BPM, grid offset, KRC line breaks,
readings and chapter entrances.

Run the read-only [timing audit](../scripts/audit_timing.py) from the skill directory with the Python interpreter that has Namioto installed.

```sh
python scripts/audit_timing.py song.nto > timing.json
```

The JSON counts NOTE starts and ends by their coarsest matching grid (eighth,
sixteenth, thirty-second, or outside all three), with 1 ms of rounding tolerance.
`notation_exceptions` lists every NOTE that requires a reason for its start,
its duration, or both. Durations are measured independently of the grid phase.
Review `within_line_gaps` with the neighboring attacks at normal speed. Keep
perceptible breaks, including breaks between clauses on the same display line.
An audit with no grid exceptions confirms the notation fits the grid. Listen
against the aligned vocal to verify each Sound's attack and release, including
pickups and long vowels that could otherwise extend into silence. Use the phrase
review to inspect any Sound whose NOTE is early, late, or assigned to its neighbor.

Create `timing-reasons.json` as an object mapping exception `key` values to
plain-language reasons, or use `{}` if there are no exceptions. For each row,
say which attack, pitch change or audible break requires the timing and how
the eighth-note placement would change it. Use the final saved NOTE timings
and validate coverage before handoff.

```sh
python scripts/audit_timing.py song.nto --reasons timing-reasons.json > timing.json
```

The command reports missing reasons and exits nonzero. Show all retained
exceptions with their lyric, time and reason in the handoff or a linked table.

If you have raw GAME results from the aligned vocal, add `--game vocal-game.json` (the object with the `notes` list from `analysis.transcription`). For multiple lyric channels, select the matching voice with `--channel N`. This puts gaps spanned by a single detected pitch first. Check those intervals against the recording for a sustained vowel, a reattack or a real breath. The report supplies review candidates and leaves the saved timings intact.

- **KRC mapping.** Compare the requested slots with NOTE ownership using
  `analysis.phrase` and `document.notes`. Intentional `.0` Sounds have empty
  `note_ids`. Check the divisions within shared NOTEs, the following sound's
  ownership, and any unmatched NOTEs at chapter gaps or the end.
  [Phrase review checks](timing-analysis.md#resolve-an-uncertain-phrase)
- **Repeated phrases.** Compare differing releases against the recording.
- **Phrase transitions.** Check the first entrance, places where the song resumes after a break, revised line breaks and overlapping voices. With a preview available, watch the timing at normal speed and check whether rapid wipes, stalls or late line changes reflect the phrase. Listen when audio can be reviewed.

Record any remaining uncertain timing, chosen harmony channels or explicit delivery offset with the project. For a requested pitch lane, identify the reviewed melody channel or prepare a [separate melody](pitch-visualization.md).
