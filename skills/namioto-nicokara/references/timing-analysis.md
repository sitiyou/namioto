# Phrase evidence and timing decisions

## Review one phrase

1. Read the next row from the review queue. Request `analysis.phrase line=INDEX
   channel=CHANNEL estimate_phase=false` with the confirmed editor grid.
   Use the queue's `start` and `end` for an unresolved line, or extend the window
   to include the preceding release and the next entrance. For a flagged
   Sound, use [focused evidence](#inspect-a-flagged-sound).
2. Listen across that window at normal speed. Confirm ownership and place the
   attacks against the beat first. Compare the current mapping with the vocal
   spectrum and GAME candidates where useful. Try an eighth-note placement
   before keeping a finer start or duration.
3. Apply needed changes with [the phrase preview](timing-from-audio.md#edit-through-ipc).
   Check the next sound's ownership in the preview, then commit and move to the
   next line. Record any line whose evidence leaves a timing unresolved.

Use `signal_summary` for the local harmonics and RMS at NOTE boundaries.
`harmonic_drop` helps locate a release and `pitch_change_before` helps confirm
a pitch step. Request `spectrum=true` or `rms=true` for ambiguity that remains
after listening. RomajiASR tokens are listed in audio order. Use neighboring
sounds to check their lyric ownership. [IPC payloads](../../../docs/cli.md#review-and-edit-one-phrase)

## Review release candidates

Draft tail extension starts from the raw GAME note-off. GAME detections
separated by at most 40 ms are treated as a chain. The other candidate comes
from runs of consecutive 20 ms RMS windows above one tenth of the recording's
90th-percentile RMS. When the run continues through the raw note-off, it can
support a short extension beyond the GAME chain or corroborate an extension
within it. Extension is also limited by the next known entrance, recording
end and next NOTE boundary. If the energy falls below the threshold and
returns later, `rms_resume` names the later onset and blocks automatic
extension across that gap.

In `tails`, compare `raw_end`, `game_end`, `rms_end`, `rms_resume` and
`next_onset` in recording seconds. Use `source` and the two end ticks to see
what the draft actually used. An `rms_end` paired with `rms_resume` describes
the later energy run. Check for a new attack in that run.

For a `tail_disagreement` or a short gap in the finished roll, use the
local harmonic energy, RMS and following attack to compare the earlier
and later eighth-note boundaries. Give priority to preserving the heard
break when rounding a sentence ending. If the draft blocks extension after
an energy gap, check in normal playback whether that gap remains perceptible
before extending. Compare both neighboring grid positions using the sung
vowel's release. A later CTC endpoint or nearest-grid result alone is
insufficient evidence for a longer display. A trace of the previous pitch
or renewed energy near the next consonant can survive after the main vowel
has faded. Listen through the following attack at normal speed.
If the phrase sounds continuous, use the next attack as its boundary. If the
phrase audibly breaks, preserve the break using the coarsest timing that retains
the phrasing. A fade, a brief fluctuation in voicing or an ordinary consonant
closure can fit inside the preceding NOTE's display duration.

## Inspect a flagged Sound

Run this from the skill directory with the editor's Python environment. Keep
the saved draft and its report together, and open the draft or its revision
against the same aligned recording.

```sh
python scripts/review_point.py draft-review.json LINE SOUND --instance INSTANCE_ID
```

Both indices are zero-based. Take `LINE` from the report's `line` and
`SOUND` from the flagged row's `indices`.

- A disputed release brings back the original draft endpoint, the current
  and following NOTE positions, and the eighth-note choices around the GAME
  chain end. `note_band` gives the current NOTE pitch's spectrum level
  relative to its peak in the review window.
  Compare the resulting gap for each choice with the local RMS and
  `phrase.signal_summary`.
- A disputed entrance or ownership match brings back local GAME and RomajiASR
  candidates around the attack. For an unmapped consonant, the window spans
  the adjacent mapped sounds and includes high-band evidence when available.

The helper calls `analysis.phrase` with a focused window and `rms=true`.
`rms_dbfs` shows the louder channel in each 20 ms window. Add `--spectrum`
when the pitch band or a weak consonant needs closer inspection. If a long
window is paged, continue with `analysis.phrase` using the returned
`rms_next_start` and the same end time. Use normal-speed listening to
decide whether the measured dip is a meaningful break.

## Resolve an uncertain phrase

- **Entrances and handoffs.** Find the preceding phrase's last clear sound and this phrase's first attack. Watch for a missed pickup or a match to the wrong repeat. If the NOTE assignments suddenly shift, check for an extra or missing NOTE at the first displacement, then verify the next Sound still owns its NOTE.
- **Long vowels and adjacent equal vowels.** For `いい`, `ろう` and `ー`, compare the recording, harmonic continuity, the beat and repeated phrases. A fresh attack, voicing break or stable pitch step can justify a split. Several Sounds can share a sustained NOTE when the equal divisions fit the sung entries. One Sound may carry several genuine pitch steps. Use the model boundaries as candidates and check short tokens before turning them into NOTE splits.
- **Releases and breaths.** Preserve an audible break such as the separation
  between clauses. Favor a continuous display across a short gap that sounds
  like part of delivery. Consider the putative break in the complete line.

Listen to the vocal and mix when available. Inspect the short passage with its neighboring sounds, slowed if needed. For a disputed reading or onset, call `analysis.clip` with `model=mms` or `model=yohane`, the same audio window, and `candidates` containing the KRC reading or alternatives. Use the returned times as candidates. [Clip arguments](../../../docs/cli.md#inspect-an-audio-clip) · [Reading edits](sung-words.md#check-lyric-readings)

## Place a sound in an internal pause

Map ordinary `っ` and `ッ` closures to `.0`. For a connected `なっ→て`,
carry the `な` NOTE to the `て` attack and keep `っ.0`. Preserve a separate
rest if the listening check identifies a break that matters to the phrase.
For an uncertain closure, RomajiASR's `cl`, alignment spans and the high-band
levels in `signal_summary.unmapped_gaps` help locate it.
