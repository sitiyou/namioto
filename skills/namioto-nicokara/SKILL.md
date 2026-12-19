---
name: namioto-nicokara
description: Time karaoke lyrics against a recording or revise a saved .nto in Namioto.
---

# Time karaoke lyrics in Namioto

**For a new Japanese main vocal, run the initial matching script once, then review
every lyric line yourself before handoff.** For an existing `.nto`, start with
phrase review on its audio.

**Choose the beat by ear whenever setting or revising the tempo.** At any BPM,
compare the estimate with its half-time and double-time alternatives against
the accompaniment and vocal phrasing. Treat detector values as estimates.
Try whole-number BPM first. Use half-BPM steps only when the accompaniment
drifts against the integer grid. [Check the beat and offset](references/timing-from-audio.md#check-the-eighth-note-grid)

1. **Draft.** Open the aligned separated vocal in Namioto. Set the confirmed tempo
   and grid, and load the checked KRC. [Editor setup](references/timing-from-audio.md#build-the-initial-draft)
   Run from this skill directory with the editor's Python environment.

   ```sh
   python scripts/draft_timing.py --instance INSTANCE_ID /path/to/song-draft.nto > /path/to/draft-review.json
   ```

   The draft prefers eighth-note placement when it can keep nearby attacks distinct.
   It can retain provisional sixteenth-note boundaries for the next step. Check
   `unmatched_pronunciation` alongside the aligned vocal before assigning a NOTE.

2. **Review from the first line to the last.** Read each line with
   `analysis.phrase`. Prioritize clear karaoke entrances and a clean eighth-note
   roll. Check lyric ownership and audible attacks against the recording and
   beat. Check the first sound after each line, especially at breaths, repeated
   phrases and returns from instrumental sections. Join artificial splits and
   carry tails to the next attack when the phrase sounds continuous.
   Keep ordinary consonant closures as [zero-slot Sounds (`.0`)](references/timing-analysis.md#place-a-sound-in-an-internal-pause).
   Check [sixteenth-note timing](#sixteenth-note-timing) across the phrase.
   Use [focused audio evidence](references/timing-analysis.md#inspect-a-flagged-sound)
   for flagged Sounds.
   Preview and commit each change to NOTEs and the KRC mapping together.
   [Review one phrase](references/timing-analysis.md#review-one-phrase)
3. **Save and reopen.** Deliver the new `.nto` with the aligned vocal it was timed
   on, unless the user requests another playback source. After reopening, check
   the linked audio and validate the [notation audit](references/timing-from-audio.md#check-the-saved-project).
   Show the user every retained finer onset and non-eighth-multiple NOTE duration
   with its time, lyric and reason. Report any timing still uncertain.
   [Saved project checks](references/timing-from-audio.md#check-the-saved-project)

Consult [sung words](references/sung-words.md) for uncertain readings and
[backing vocals](references/backing-vocals.md) for overlapping voices.

## Sixteenth-note timing

Use eighth-note starts and multiples of an eighth note for durations by
default. For each finer onset or other duration, document what is audible at
normal speed and why the eighth-note placement would misrepresent the phrase.
When many finer attacks are genuinely audible, recheck BPM and grid offset
against the accompaniment before keeping them.

Keep a gap when the recording has a perceptible break that matters to the
phrase. Carry a fading tail or a small performance gap through to the next
attack when the line sounds continuous. A model endpoint or a dip in energy
alone is insufficient evidence for a rest. Keep ordinary `っ.0` closures
without inserting an extra rest if the phrase has no audible break.
