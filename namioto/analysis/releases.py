# SPDX-License-Identifier: AGPL-3.0-only
"""Unquantized vocal-release evidence from GAME and the recording's RMS envelope.

The short GAME-chain gap follows Lazulite Studio's end extension. The RMS
threshold is the one used by Namioto's FA-Kara-based line-tail detector.
"""

from bisect import bisect_right
from dataclasses import dataclass

import numpy as np

# GAME emits frame times as floats. Compare chain gaps at IPC's millisecond precision.
GAME_CHAIN_GAP_MS = 40
RMS_WINDOW_SECONDS = 0.020


@dataclass(frozen=True)
class ReleaseEvidence:
    game_chains: list[tuple[float, float]]
    vocal_runs: list[tuple[float, float]]

    @classmethod
    def from_measurements(cls, game_notes, rms_windows):
        chains = []
        for start, end in sorted((row["onset"], row["offset"]) for row in game_notes):
            if chains and round((start - chains[-1][1]) * 1000) <= GAME_CHAIN_GAP_MS:
                begin, previous_end = chains[-1]
                chains[-1] = (begin, max(previous_end, end))
            else:
                chains.append((start, end))

        levels = [level for _, _, level in rms_windows]
        threshold = float(np.percentile(levels, 90)) * 0.1 if levels else 0.0
        runs = []
        since = None
        for start, _, level in rms_windows:
            if level > threshold:
                if since is None:
                    since = start
            elif since is not None:
                runs.append((since, start))
                since = None
        if since is not None:
            runs.append((since, rms_windows[-1][1]))
        return cls(chains, runs)

    def candidates(self, raw_end: float, limit: float) -> tuple[float | None, float | None, float | None]:
        """Return GAME and RMS ends plus an RMS resumption time when separated by quiet."""
        game_end = _bounded_end(self.game_chains, raw_end, limit)
        rms_end = _bounded_end(self.vocal_runs, raw_end, limit)
        if rms_end is not None or limit <= raw_end:
            return game_end, rms_end, None
        index = bisect_right(self.vocal_runs, raw_end, key=lambda span: span[0])
        if index < len(self.vocal_runs):
            resume, end = self.vocal_runs[index]
            if resume < limit:
                return game_end, min(end, limit), resume
        return game_end, None, None


def _bounded_end(ranges, at, limit):
    index = bisect_right(ranges, at, key=lambda span: span[0]) - 1
    if index >= 0 and at <= ranges[index][1]:
        return min(limit, ranges[index][1])
    return None
