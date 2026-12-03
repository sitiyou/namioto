---
name: namioto-nicokara
description: Time karaoke lyrics against a recording or revise a saved .nto in Namioto. Reuse matching MIDI and annotated lyrics when available.
---

# Time karaoke lyrics in Namioto

Start with a recording and [KRC lyrics and readings](../../docs/lyrics.md#write-krc),
or open an existing `.nto` with its audio. For matching MIDI and KRC with existing
timing, use [the interchange workflow](references/import-midi-krc.md).

1. **Check the material.** Verify wording, readings, phrase breaks and voice
   ownership against the recording. Confirm the audio origin, tempo and grid
   phase. Use a verified score for the matching recording when available.
   [Project preparation](references/timing-from-audio.md#from-recording-to-saved-project)
2. **Draft the notes.** Keep raw and grid-quantized GAME results. Place **both NOTE
   starts and ends** on the confirmed eighth-note grid by default (`cells=2`).
   Sixteenth notes (`cells=4`) are valid even for a single pickup or release.
   Choose finer or off-grid timing by listening to the whole phrase. Map the
   lyrics to the resulting notes.
   [Grid fit](references/timing-from-audio.md#check-the-eighth-note-grid)
3. **Review the mapping.** For Japanese vocals, compare MMS or Yohane onset
   estimates with playback, GAME notes and the local signal summary. A CTC token
   can end while its vowel is still sounding. Place releases and breathing gaps
   using the vocal, GAME note-offs and the following attack. For other
   languages, use listening, beat phase, pitch and the waveform for fine timing.
   Check model disagreements, rapid phrases and overlapping handoffs.
   [Phrase checks](references/timing-analysis.md#resolve-an-uncertain-phrase) ·
   [Overlapping voices](references/backing-vocals.md)
4. **Save and reopen.** Run the [timing audit](references/timing-from-audio.md#check-the-saved-project)
   on the saved `.nto`. Review starts and ends separately, then check same-voice
   gaps inside each line against the recording. Check mapping, entrances and voice
   channels. Keep the recording available and record any requested channel or timing offset.

Share a NOTE when equal divisions fit the sung entries. Reserve `.0` for passing
sounds that need no separate timing. Give a written sound [an explicit interval
inside a timed phrase](references/timing-analysis.md#place-a-sound-in-an-internal-pause)
when it needs its own timing. Use [RomajiASR](references/sung-words.md) to suggest
Japanese readings that are unclear by ear.
