# Check sung words with RomajiASR

Start with the RomajiASR tokens in `analysis.phrase`. It proposes romanized
sounds such as `shi` and `cl` for `っ`. Compare them with the printed lyrics,
the isolated vocal and repeated passages before editing a reading.

## Transcribe a passage

Select a window around the full phrase on the isolated vocal first. Shorten the window to inspect a specific response if needed. Use the token times to locate the sounds for playback. On an already cut clip, give `--audio-origin` to retain the recording clock.

```sh
namioto-cli clip vocal.wav --model romajiasr --start 22.3 --end 25.5
```

The model downloads on first use and uses Namioto's ONNX Runtime. See [CLI output and IPC usage](../../../docs/cli.md#recognize-japanese-sung-sounds).

## Check lyric readings

1. Review the reading when the performed word differs from the printed ruby or a token sequence looks shifted around it. Check that the token sequence belongs to this phrase and voice.
2. Compare the proposed sounds with the printed ruby if available, the phrase context and another performance of the line if the song repeats it. Check likely omissions and substitutions by listening across the whole phrase.
3. Preserve the printed lyric and write the reading supported by the performance. If the lyric displays 宇宙 and the singer sings そら as a meaning-based reading (義訓), use `宇宙[そら]`. Send the revised line in `document.apply_phrase` with its NOTE assignments. Check the changed phrase and its neighbors in the preview. Keep uncertain readings for review.

If reading candidates remain difficult to distinguish, use [clip analysis](../../../docs/cli.md#inspect-an-audio-clip) with MMS or Yohane on the same vocal passage. Keep the surrounding words identical and compare the proposed spans with the recording.

## Identify a backing response

Compare the recognized sounds from the full phrase and from the short response. Use a backing-vocal stem if available and cross-check against the original phrase or the stereo difference. If the model suggests `go` for a response to 「グー」, compare its vowel and duration with the lead to check for an echo. Listen for which voice sang the response and when. [Backing vocal checks](backing-vocals.md)
