# SPDX-License-Identifier: AGPL-3.0-only
"""Karaoke: the `.krc` lyric model, and what reads, writes and times it.

`model.py` holds the tree (`Word`/`Ruby`/`Line`/`Chapter`/`Lyrics`), `parser.parse` reads a `.krc`
into it, `writer.dumps` writes an edited tree back out, `transforms` holds the optional passes over
one, `sounds.py` reads a lyric as its natural Sounds, `canonical.py` rebuilds a `.krc` from a
mapping, `operations.py` holds the mapping's operations, and `ass` writes the subtitle those Sounds
time. The whole package is Qt-free; the names it re-exports are its public surface.
"""

from importlib import import_module
from typing import TYPE_CHECKING

from namioto.karaoke.export_settings import ExportSettings
from namioto.karaoke.model import Chapter, Group, KrcError, Line, Lyrics, Ruby, Unit, Word
from namioto.karaoke.operations import Drop, Match, Merge, Operation, SoundRef
from namioto.karaoke.sounds import Container, Sound, SoundLine, natural_sounds, natural_tokens, split_tokens
from namioto.karaoke.transforms import flatten_ruby, merge_words

if TYPE_CHECKING:
    from namioto.karaoke.ass import generate_ass
    from namioto.karaoke.canonical import rebuild
    from namioto.karaoke.parser import parse
    from namioto.karaoke.writer import dumps


def __getattr__(name):
    # Reading sound data or inspecting the package does not require a KRC parser.
    modules = {"generate_ass": "ass", "rebuild": "canonical", "parse": "parser", "dumps": "writer"}
    if name not in modules:
        raise AttributeError(name)
    value = getattr(import_module(f".{modules[name]}", __name__), name)
    globals()[name] = value
    return value


def __dir__():
    return sorted(set(globals()) | set(__all__))


__all__ = [
    "ExportSettings",
    "Chapter",
    "Container",
    "Drop",
    "Group",
    "KrcError",
    "Line",
    "Lyrics",
    "Match",
    "Merge",
    "Operation",
    "Ruby",
    "Sound",
    "SoundLine",
    "SoundRef",
    "Unit",
    "Word",
    "dumps",
    "flatten_ruby",
    "generate_ass",
    "merge_words",
    "natural_sounds",
    "natural_tokens",
    "parse",
    "rebuild",
    "split_tokens",
]
