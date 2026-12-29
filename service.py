"""Track playback progress so plugin listings can show resume and watched marks."""
import os
import sys

import xbmc

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import default as plugin  # noqa: E402  (path set above)


def main():
    player = xbmc.Player()
    monitor = xbmc.Monitor()
    url = ""
    pos = 0.0
    total = 0.0

    while not monitor.abortRequested():
        monitor.waitForAbort(1)
        try:
            if not player.isPlaying():
                if url:
                    plugin.record_progress(url, pos, total)
                    url = ""
                continue
            playing = player.getPlayingFile().split("|", 1)[0]
            if not plugin.is_ours(playing):
                url = ""
                continue
            p, t = player.getTime(), player.getTotalTime()
            if t > 0 and p > 0:
                url, pos, total = playing, p, t
        except RuntimeError:
            continue

    if url:
        plugin.record_progress(url, pos, total)


if __name__ == "__main__":
    main()