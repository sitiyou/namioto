# Phrase evidence and timing decisions

## Measure and preview

1. Estimate BPM on the mix or accompaniment with `analysis.detect_bpm algorithm=wavetone`. Poll `analysis.bpm_result job=ID` and check the beat across the recording before setting the BPM.
2. With the aligned vocal open, run `analysis.transcribe language=ja` for Japanese GAME notes and `analysis.recognize` for Japanese RomajiASR tokens. Poll `analysis.transcription` and `analysis.recognition` with their respective job IDs. The editor reuses the recognition for the same audio when KRC changes.
3. Use `analysis.transcription_grid job=ID cells=2 estimate_phase=true` for a proposed offset. Confirm it against the beat, then set it with `transport.set_grid_offset ms=VALUE`. Review with `estimate_phase=false` to use the confirmed grid.

Use `analysis.phrase start=START end=END estimate_phase=false` before NOTE positions exist. Add `line=INDEX channel=CHANNEL` to see the KRC, Sounds, and current NOTE ownership for a line. A positioned line's default window includes one beat around its notes and nearby Sounds. Extend the window when you need to hear a longer release or the next entrance. RomajiASR tokens are listed in audio order. Match them to the lyrics using the surrounding phrase, especially on repeats or when a reading appears to be missing.

Compare `game.quantization` raw and snapped boundaries. Check added or lost rhythm around dropped notes, pushed starts and closed gaps. Use `signal_summary` for the local harmonics and RMS at NOTE boundaries. `harmonic_drop` helps locate a release and `pitch_change_before` helps confirm a pitch step. Request `spectrum=true` or `rms=true` for the disputed window if the summary or listening leaves it ambiguous. [IPC payloads](../../../docs/cli.md#review-and-edit-one-phrase)

## Resolve an uncertain phrase

- **Entrances and handoffs.** Find the preceding phrase's last clear sound and this phrase's first attack. Watch for a missed pickup or a match to the wrong repeat. If the NOTE assignments suddenly shift, check for an extra or missing NOTE at the first displacement, then verify the next Sound still owns its NOTE.
- **Long vowels and adjacent equal vowels.** For `いい`, `ろう` and `ー`, compare the recording, harmonic continuity, the beat and repeated phrases. A fresh attack, voicing break or stable pitch step can justify a split. Several Sounds can share a sustained NOTE when the equal divisions fit the sung entries. One Sound may carry several genuine pitch steps. Use the model boundaries as candidates and check short tokens before turning them into NOTE splits.
- **Releases and breaths.** Compare GAME note-offs, the pitch harmonics, short-window RMS, the next attack and the actual rest. Slides, vibrato and bleed can create short false NOTEs. If multiple placements fit the recording, use a matching score and the accompaniment rhythm to keep the notation clear.

Listen to the vocal and mix when available. Inspect the short passage with its neighboring sounds, slowed if needed. For a disputed reading or onset, call `analysis.clip` with `model=mms` or `model=yohane`, the same audio window, and `candidates` containing the KRC reading or alternatives. Use the returned times as candidates. [Clip arguments](../../../docs/cli.md#inspect-an-audio-clip) · [Reading edits](sung-words.md#check-lyric-readings)

## Place a sound in an internal pause

For `っ` or a weak consonant, listen across both neighboring sounds. Look for where the preceding sound closes, where the following sound attacks, and how much of the gap is occupied by closure, friction or breath. Compare the spectrum, RMS, beat and another occurrence of the phrase. `cl` and model NOTE or alignment boundaries are clues for this check. In `signal_summary.unmapped_gaps`, the high-band peak and median can help locate friction.

Give an independently timed `っ` one NOTE (`.1`). Use `.0` when it passes without its own slot. Give a weak sound that audibly occupies part of a pause an interval and preserve the remaining rest. A closure may span the whole gap. Check the neighboring release and attack before applying the edit.
