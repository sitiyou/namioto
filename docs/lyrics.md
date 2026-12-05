# Lyrics and karaoke

[README](../README.md) · [Editor guide](usage.md) · [CLI](cli.md)

## Add project lyrics

Open the lyrics window with the text-box button beside the GAME wand. The **Project lyrics
(.krc)** box is the authoritative text stored in the project.

1. Use **Import .krc…**, or paste KRC text into the project lyrics box.
2. Review the text and save it to the project.
3. Save the `.nto` to keep the lyrics with your notes.

For plain lyrics, expand the plain-text panel and paste text or use **Load text…** for
`.txt`, `.md` or `.lrc`. Then choose either:

- **Copy prompt**: paste the prompt into a model of your choice, then paste its answer into
  the project lyrics box.
- **Convert with the API**: configure an OpenAI-compatible API base (through `/v1`), key and
  model in Settings → Lyrics. The conversion streams output and validates the result before
  applying it. Invalid results are retried; an unsuccessful conversion leaves lyrics unchanged.

Conversion adds kana readings to kanji. Plain text is an input to conversion, not a replacement
for the project's KRC. The API key is stored in plain text in the settings file.

![Project lyrics editor with KRC and readings](lyrics-editor.png)

## Write KRC

Write the lyric text in UTF-8. Add kana readings in square brackets after the
kanji. Use commas when the reading maps to individual characters, as in
`季節[き,せつ]` and `日々[ひ,び]`. Give a word a single reading when it cannot
be split character by character, as in `明日[あした]`. Keep kana already in
the lyric outside the brackets, as in `移[うつ]ろい`.

```text
季節[き,せつ]は移[うつ]ろい
---
明日[あした]をえがく
```

Each lyric line becomes a display line. Use `---` on its own line to start a
new chapter. Keep the lyric wording and check readings against the performance.
Write the initial text and readings first, then [map them to notes](#map-lyrics-to-notes).

Keep ordinary ASCII punctuation in display text, as in `One, two`, `screen-door`
and `Wait...`. Commas inside ruby brackets separate readings. A dot followed by
a digit or `+` marks a KRC suffix. Use `．` for a visible dot in that position,
as in `3．14`. Write visible parentheses as `（Yeah!）`. ASCII parentheses group
lyric units, as in `(lawn).2`. For projects shared with v0.1.1, use display forms such as `，`, `‐`
and `．` for literal commas, hyphens and periods.

Paste the result into **Project lyrics (.krc)**, import it as a `.krc` file,
or send the text with `lyrics.set` over IPC. To revise one display line and its NOTE
assignments together, use [`document.apply_phrase` with `krc`](cli.md#review-and-edit-one-phrase).
For assisted conversion, use
[Copy prompt or Convert with the API](#add-project-lyrics). The app's
[`DEFAULT_PROMPT`](../namioto/lyrics.py) contains the full reading rules and
more examples.

## Edit externally

**Open in external editor** opens a temporary UTF-8 `.krc` copy with the configured editor,
or the platform default. External saves are validated and reloaded without reopening the
project or running alignment. Broken external text remains available to fix, but the lyrics
window will not save invalid KRC into the project.

Temporary copies are removed when the document closes. Existing `.krc` files beside the
project are not modified; import them explicitly if needed.

## Map lyrics to notes

The editor and export read the KRC mapping. Each channel consumes its own notes in
order according to the `.N` counts, parentheses and `.+` continuations. In `(かな).1`,
`か` and `な` each get half of one note. In `か.0な`, `か` takes no note.
Inserting or deleting a note can shift the mapping of later lyrics. Use
**Rebuild mapping** to recalculate it from the vocal.

The lyrics strip uses separate channel lanes above the roll. Green blocks sit on mapped
notes; red marks doubtful mapping; grey labels with no block consume no notes. Unmatched
labels have dashed outlines in the lower row.

| Gesture | Effect |
| --- | --- |
| Drag a boundary | Redistribute NOTE slots between adjacent units, preserving their total |
| Shift-drag left half | Exchange slots with the immediate left neighbour |
| Shift-drag right half | Change the unit's count without changing the next unit's count |
| Drag a Sound into an adjacent group | Join it while retaining the receiving group's NOTE count |
| Pull an edge Sound out of a group | Split it into an independent one-NOTE unit |
| Drag to the lower row | Drop a Sound to zero NOTE slots |
| Drag a zero-count label to upper empty space | Restore one NOTE slot |
| Right-click → Lyric channel | Change channel ownership |
| Escape | Cancel the gesture |

To split an edge Sound, release after crossing its group's boundary. To merge it elsewhere,
continue into the middle half of the receiving unit. Sound order never changes. Each gesture
changes the KRC in one undo step.

If notes run out, the display uses those available and preserves requested counts for later.
Incomplete mappings can be saved and edited, but cannot be exported as subtitles.

![Lyrics strip and mapped MIDI notes](lyrics-mapping.png)

## Align against a vocal

Use a separated singing voice for alignment. With lyrics, notes and audio loaded,
open the alignment dialog with the clock button. **Rebuild mapping** runs three steps
for the selected channel:

1. Remove the old NOTE counts (`.N`), continuations (`.+`) and mapping groups
   (parentheses) before deriving the Sounds. Keep the lyric text and its ruby readings.
   For example, `(かな).1` and `か.0な` both yield the two Sounds `か` and `な`.
   An English word such as `(hel).1(lo).0` becomes a single Sound, `hello`.
2. Measure where the Sounds fall in the vocal. MMS and Yohane both align individual
   romanized characters and then combine their times into spans for the Sounds from step 1.
3. Assign the measured Sounds to the existing MIDI notes and write a new KRC mapping.

The new mapping is one undo step. Save the project to keep the mapping and its timing
evidence. On lines shared with another channel, the editor may simplify that channel's
KRC syntax while preserving its note assignments. Use the raw timing overlay to inspect
the measurements and review low-confidence results. The editor remembers the model,
device and chunking settings and caches the model's pass over the audio.

![Alignment setup for the selected channel](alignment.png)

To measure the current KRC's Sound divisions without rebuilding the mapping, use
[`analysis.align` over IPC](cli.md#measure-a-vocal-over-ipc).
For explicit token windows, use [headless alignment](cli.md#align-a-vocal).

## Assign lyric channels

Use `@N{lyrics}` for MIDI channel `N` (0–15). Unwrapped lyrics use channel 0. The number is
the MIDI channel, not a track's position in the file.

```text
@0{あいう} @1{えお}
@1{
かき
くけ
}
```

Wrappers can span lines but cannot nest. Newlines still start new subtitle display lines;
inline wrappers keep text on the same line. Ruby, groups, NOTE counts, comments and chapter
breaks keep their meaning. A Sound or a shared-NOTE group must belong to one channel.
Different channels can sing simultaneously.

## Export lyrics and subtitles

Use **Export → Export lyrics (.krc)…** for mapped KRC, or **Export ASS…** for
line-timed subtitles. Set a subtitle offset if the destination uses a different
time origin. The ASS uses one default style and one event per timed lyric line.
It shows the main lyric text from the first timed sound through the last.

Save the `.nto` to keep the editable mapping, individual sound times, readings,
chapters, tempo and vocal channels. See [CLI export](cli.md#export-ass) for
exporting a saved project, matched files or the running editor.
