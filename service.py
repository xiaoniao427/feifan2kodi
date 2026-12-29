"""Playback watchdog: remembers how far each feifan m3u8 got, so the plugin can
offer 续播 / 已看 marks in its own listings.

Why a service at all: the plugin process ends the moment endOfDirectory returns,
so nothing of ours is alive while the user watches. A xbmc.service extension
lives as long as Kodi and can watch the player.

Kodi does save its own bookmark per URL (ApplicationPlayerCallback::
OnPlayerCloseFile), but it only attaches bookmarks to library items — never to
plugin list items (CVideoFileItemListModifier::CanModify is IsVideoDb-only), so
the player shows no 续播 prompt for our entries without this.

ponytail: one polling loop, no threading. Ceiling: a 1s poll means a crash can
lose up to a second of position — irrelevant for a resume point.
"""
import os
import sys

import xbmc

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import default as plugin  # noqa: E402  (path set above)


def main():
    # same idiom as the official YouTube addon: poll while playing and remember
    # the last position, because getTime() is dead once playback stops.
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
            playing = (player.getPlayingFile() or "").split("|", 1)[0]
            if not plugin.is_ours(playing):
                url = ""
                continue
            p, t = player.getTime(), player.getTotalTime()
            if t > 0 and p > 0:
                url, pos, total = playing, p, t
        except Exception:
            continue  # player can vanish mid-call when playback stops

    if url:
        plugin.record_progress(url, pos, total)


if __name__ == "__main__":
    main()