# Namioto

Namioto is an open-source, WaveTone-style editor for transcribing audio into MIDI notes.
View a pitch spectrum behind a piano roll, listen to the recording, and draw or adjust
notes against what you hear and see.

![Namioto editor](docs/screenshot.png)

## What you can do

- Transcribe by hand with a pitch spectrum, slowed-down playback and a snap grid.
- Import MIDI and edit up to 16 channels with separate instruments, colours and mute controls.
- Extract singing-voice notes with [GAME](https://github.com/openvpi/GAME).
- Add lyrics and readings, adjust their note mapping, and export line-timed ASS subtitles.
- Save lyrics and notes together in an editable `.nto` project.
- Run analysis and exports from the command line, or control a running editor remotely.

## Install and launch

Download the Linux AppImage or Windows ZIP from [GitHub Releases](https://github.com/sitiyou/namioto/releases).
For an editable source install, follow the [native prerequisites](docs/development.md#source-setup)
and run from the checkout:

```sh
uv sync --locked --extra cpu
uv run --no-sync namioto
```

Pass the path to a recording or a saved `.nto` to open it at launch. If you want
MIDI note playback, add the [MIDI dependency and an external synthesiser](docs/development.md#source-setup).
[Analysis devices and models](docs/cli.md#devices-and-models)

## Your first transcription

1. Click **Open** (`Ctrl+O`) and choose an audio file. Choose where to save its `.nto`
   project and accept the analysis options to start.
2. Wait for the spectrum to appear. Adjust **Gain** and **Contrast** to make the pitches
   easier to see.
3. Press `Space` to play or pause. Lower **Speed** to listen more slowly without changing
   pitch. If a tempo suggestion appears, accept it or enter the BPM yourself.
4. Select the **Pen** tool to enter edit mode. Drag across an empty area to draw a note;
   drag a note to move it, or its edge to resize it. Set **Snap** to the note length you need.
5. Save with `Ctrl+S`. Use **Export → Export MIDI…** when you want to use the notes elsewhere.

Keep the referenced recording available when moving your project. Changing BPM
moves the beat grid while the notes keep their audio times.

## Guides

| Guide | What it covers |
| --- | --- |
| [Using the editor](docs/usage.md) | Projects, spectrum, editing shortcuts, playback, channels and settings |
| [Lyrics and karaoke](docs/lyrics.md) | KRC import, readings, alignment, mapping and karaoke export |
| [Time lyrics against a recording](skills/namioto-nicokara/references/timing-from-audio.md) | Use GAME and an eighth-note grid to build or revise a project. [Agent skill](skills/namioto-nicokara/SKILL.md) |
| [Import matched MIDI and KRC](skills/namioto-nicokara/references/import-midi-krc.md) | Bring existing notes and lyric mapping into a project |
| [Command-line tools](docs/cli.md) | Analysis, subtitle export, watch mode and remote control |
| [Development](docs/development.md) | Source setup, tests, packaging and model conversion |

## License

Namioto is licensed under **GNU AGPL v3.0**. See [LICENSE](LICENSE) and [NOTICE](NOTICE)
for licensing and third-party attributions.

Downloaded analysis models have separate licenses, including **non-commercial** restrictions.
They are not bundled with the program. Check [NOTICE](NOTICE) before using model-assisted
results commercially.
