---
name: namioto-nicokara
description: Time karaoke lyrics against a recording or revise a saved .nto in Namioto.
---

# Time karaoke lyrics in Namioto

Start with a recording and [lyrics with readings](../../docs/lyrics.md#write-krc),
or open an existing `.nto` with its audio.

1. **Check the material.** Verify wording, readings, phrase breaks and voice
   ownership against the recording. Confirm the audio origin, tempo and grid
   phase. Use a verified score for the matching recording when available.
   [Project preparation](references/timing-from-audio.md#from-recording-to-saved-project)
2. **Prepare evidence.** Use the aligned vocal for GAME and, for Japanese
   vocals, whole-track RomajiASR. Compare the raw and grid-quantized GAME notes
   in the editor's spectrum. Read each phrase's evidence by time window or by
   lyric line with existing NOTE positions. [Measure and preview](references/timing-analysis.md#measure-and-preview)
3. **Time and map the lyrics.** Use RomajiASR token starts as candidates for
   readings and entrances. Decide NOTE ownership and boundaries from the
   recording, GAME, the beat and local signal evidence. Place NOTE starts and
   ends on the confirmed eighth-note grid by default. Use finer timing for audible details.
   Review long vowels, closures and transitions in context. Use MMS or Yohane
   only for disputed clips. Preview NOTE and KRC changes together.
   [Phrase checks](references/timing-analysis.md#resolve-an-uncertain-phrase) ·
   [Overlapping voices](references/backing-vocals.md)
4. **Save and reopen.** Run the [timing audit](references/timing-from-audio.md#check-the-saved-project)
   on the saved `.nto`. Review starts and ends separately, then check same-voice
   gaps inside each line against the recording. Check mapping, entrances and voice
   channels. Keep the recording available and record any requested channel or timing offset.

Share a NOTE when equal divisions fit the sung entries. Reserve `.0` for passing
sounds that need no separate timing. Give a written sound [an explicit interval
inside a timed phrase](references/timing-analysis.md#place-a-sound-in-an-internal-pause)
when it needs its own timing. Read [sung words](references/sung-words.md) for
unusual readings, including 義訓.
