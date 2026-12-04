# Time lyrics against a recording

Use the confirmed recording as the clock. For GAME, use a vocal stem aligned to that recording. Confirm the match at the beginning, middle and end.

## From recording to saved project

1. **Establish tempo and open the project.** For a new project, estimate BPM on the original mix or matching accompaniment and check it against the beat across the recording. Open the aligned vocal in Namioto, save the `.nto`, and set the confirmed BPM. With only the mix available, use it for manual timing. When revising an existing `.nto`, retain its referenced audio and start from its verified tempo and grid offset. If it references the mix and you need new GAME evidence, analyze the aligned vocal in a separate session and use those times in the project being revised.
2. **Prepare the project lyrics.** Write the project lyrics in KRC and check the readings against the recording. Break display lines at clause, breath or response boundaries. Keep words and ruby groups together, preserve punctuation, and use chapter breaks for extended instrumental sections. [KRC syntax and conversion](../../../docs/lyrics.md#write-krc)
3. **Transcribe with GAME and fit the eighth-note grid.** Keep the raw GAME result, then estimate the grid offset and compare the snapped notes against the recording. Use the [grid fit check](#check-the-eighth-note-grid) to decide which notes to keep and where a local correction is needed. If GAME is unavailable, draft notes by ear and with the spectrum, then apply the same grid fit check. [GAME and grid controls](timing-analysis.md#measure-and-preview)
4. **Review the notes and mapping together.** Check which notes each sound consumes through the first sound of the next phrase. With the aligned vocal loaded, use the editor's **Rebuild mapping** to regenerate the selected channel's NOTE assignments from its readings and the audio. This replaces existing `.N`, `.+` and mapping groups. To review an existing mapping before editing it, use IPC measurement. Check overlapping voices independently. [Rebuild mapping](../../../docs/lyrics.md#align-against-a-vocal) · [Phrase review](timing-analysis.md#resolve-an-uncertain-phrase) · [Backing vocals](backing-vocals.md)
5. **Save and verify the `.nto`.** Follow the [saved project checks](#check-the-saved-project).

## Check the eighth-note grid

Start from the estimated offset and compare attacks and releases in phrases near the beginning, middle and end. Check the grid against the beat in the mix or accompaniment — measuring low-frequency drum/kick transient phase across early, middle and late sections gives a drift-free reference when GAME's estimated phase leans consistently early or late by 10–20 ms. Check the global offset first when the snapped notes are consistently early or late. If the error grows through the song, recheck BPM before trying another offset. Check a quick phrase, a held note and a repeated refrain. A good fit preserves the phrasing, including distinct attacks and breathing gaps.

Compare the eighth-note version with any proposed finer version in the context of the phrase. GAME boundaries, CTC onsets, spectrum frames and listening can estimate different points within the same attack or release. If a vowel continues past the snapped release and both versions preserve the same note and breathing gap, keep the eighth-note version. Use neighboring attacks, the accompaniment and repeated phrases to decide whether a difference changes the rhythm.

If the eighth-note version loses a clear pickup, reattack, pitch step or meaningful rest, try the coarsest subdivision that preserves it. In fast songs with sustained sixteenth-note syllabic runs (where median raw note duration approaches or falls below an eighth-note cell and `cells=2` drops large numbers of genuine syllables), draft those rapid runs on the confirmed sixteenth-note grid (`cells=4`, aligned to the same beat offset) while keeping slower phrases on eighth-note boundaries. For a held note, check whether a grid choice changes how the note leads into the next attack or rest. After checking the tempo and offset, use an off-grid boundary for a clear event that still loses its shape on a regular subdivision. Estimate that boundary from the recording.

## Edit through IPC

Confirm the target project and instance with `state.get`. For a new agent-owned session, use `audio.open` for the recording and supply a path to `project.save`. Use `project.open` for an existing `.nto`. `lyrics.set` takes reviewed KRC. For local changes, read the target channel with `analysis.phrase`, preview with `document.apply_phrase`, then submit with preview disabled. [Session setup](../../../docs/cli.md#remote-control) · [Phrase example](../../../docs/cli.md#review-and-edit-one-phrase)

To initialize an empty roll from a checked GAME grid, set the BPM and grid offset, then send the reviewed note list with `document.replace_notes`. Each note takes `start`, `duration`, and an integer MIDI `pitch`, with optional `channel`. Convert the grid's end timestamp to a duration and keep all times in seconds. Put the reviewed lyrics in `lyrics.set` and use **Rebuild mapping** in the editor for each vocal channel that needs a new mapping. If you already have a reviewed NOTE mapping, load it with `lyrics.set` and use `analysis.align` to measure the current Sound divisions. Save when the mapping agrees with the notes, then reopen and verify the project. [IPC measurement](../../../docs/cli.md#measure-a-vocal-over-ipc)

For a draft entered in seconds, `document.quantize cell=0.5` snaps note starts and ends to the current eighth-note grid. It acts on selected notes, or the entire roll when there is no selection. Use it before applying deliberate timing exceptions. Read back `document.notes` to check for collisions that kept a note from moving.

## Check the saved project

Save with `Ctrl+S` or `project.save` and let the lyric mapping finish. Over IPC, check `subtitle.pending` in `state.get`. Reopen the saved `.nto` and verify the BPM, grid offset, KRC line breaks, readings and chapter entrances.

Run the read-only [timing audit](../scripts/audit_timing.py) from the skill directory with the Python interpreter that has Namioto installed.

```sh
python scripts/audit_timing.py song.nto > timing.json
```

The JSON counts NOTE starts and ends separately per lyric channel. Each boundary goes in the coarsest matching grid bucket (eighth, sixteenth, thirty-second, or outside all three), with 1 ms of rounding tolerance. Use `grid_exceptions` to locate individual boundaries by line, reading and project time. `within_line_gaps` lists spaces between adjacent mapped NOTEs on the same line and channel, longest first. A gap can land exactly on the grid.

If you have raw GAME results from the aligned vocal, add `--game vocal-game.json` (the object with the `notes` list from `analysis.transcription`). For multiple lyric channels, select the matching voice with `--channel N`. This puts gaps spanned by a single detected pitch first. Check those intervals against the recording for a sustained vowel, a reattack or a real breath. The report supplies review candidates and leaves the saved timings intact.

- **KRC mapping.** Compare NOTE coverage and requested slots on each vocal channel. `document.notes` includes the full note stream, and `analysis.phrase` gives the slot groups and owned note IDs for each line. Check unmatched notes at chapter gaps and the end. Check the sung entries against the equal divisions within shared NOTEs. Review zero slots and multi-NOTE sounds against the phrase's rhythm and the following sound's ownership. Check that sounds in an internal pause have an [explicit interval](timing-analysis.md#place-a-sound-in-an-internal-pause) and that their neighboring sounds still own the intended NOTEs. [Phrase review checks](timing-analysis.md#resolve-an-uncertain-phrase)
- **Timing and pitch.** Use the grid counts to find phrases worth listening to, such as a held vowel interrupted by several short gaps or a repeated phrase with different releases. A single sixteenth-note pickup and a dotted eighth are both ordinary rhythms. If the existing timing follows the vocal and the exact boundary is ambiguous, keep it. The audit is informational. Phrases can be delivered with entries still listed and without individual explanations.
- **Phrase transitions.** Check the first entrance, places where the song resumes after a break, revised line breaks and overlapping voices. With a preview available, watch the timing at normal speed and check whether rapid wipes, stalls or late line changes reflect the phrase. Listen when audio can be reviewed.

Record any remaining uncertain timing, chosen harmony channels or explicit delivery offset with the project. For a requested pitch lane, identify the reviewed melody channel or prepare a [separate melody](pitch-visualization.md).
