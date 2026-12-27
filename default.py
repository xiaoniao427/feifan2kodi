import re
import sys
import json
import urllib.request
import urllib.parse
from urllib.parse import urlparse

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin

API = "https://www.ffzy.tv/api.php/provide/vod/"
ADDON = xbmcaddon.Addon()
HANDLE = int(sys.argv[1])
BASE = "plugin://%s/" % ADDON.getAddonInfo("id")
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept-Encoding": "identity"}


def api(**params):
    params.setdefault("ac", "detail")
    url = API + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def add(name, url, thumb="", folder=True):
    item = xbmcgui.ListItem(label=name)
    if thumb:
        item.setArt({"thumb": thumb})
    # Kodi needs absolute plugin:// paths; a bare "?action=.." fails to resolve
    if url.startswith("?"):
        url = BASE + url
    xbmcplugin.addDirectoryItem(HANDLE, url, item, folder)


def root():
    classes = api(ac="list").get("class", [])
    parents = [c for c in classes if not c.get("type_pid")]
    pids = {c["type_id"] for c in parents}
    if pids:
        for c in parents:
            add(c["type_name"], "?action=sub&pid=%s" % c["type_id"])
    else:
        # ponytail: flat list — every class carries its own tid
        for c in classes:
            add(c["type_name"], "?action=list&tid=%s" % c["type_id"])
    add("搜索", "?action=search")


def subcats(pid):
    for c in api(ac="list").get("class", []):
        if c.get("type_pid") == int(pid):
            add(c["type_name"], "?action=list&tid=%s" % c["type_id"])
    xbmcplugin.endOfDirectory(HANDLE)


def listing(tid, page):
    data = api(ac="detail", t=tid, pg=page)
    for v in data.get("list", []):
        label = "%s  %s" % (v.get("vod_name", ""), v.get("vod_remarks", ""))
        add(label.strip(), "?action=play&ids=%s" % v.get("vod_id", ""),
            v.get("vod_pic", ""))
    if int(data.get("page", 1)) < int(data.get("pagecount", 1)):
        add("下一页", "?action=list&tid=%s&page=%d" % (tid, int(page) + 1))
    xbmcplugin.endOfDirectory(HANDLE)


def search():
    kb = xbmc.Keyboard("", "搜索影视")
    kb.doModal()
    if not kb.isConfirmed() or not kb.getText().strip():
        return
    data = api(ac="detail", wd=kb.getText().strip())
    for v in data.get("list", []):
        add(v.get("vod_name", ""), "?action=play&ids=%s" % v.get("vod_id", ""),
            v.get("vod_pic", ""))
    xbmcplugin.endOfDirectory(HANDLE)


def episodes_of(vod):
    # vod_play_url: "ep$link#ep$link$$$<second line>"
    for line in (vod.get("vod_play_url") or "").split("$$$"):
        eps = []
        for part in line.split("#"):
            if "$" not in part:
                continue
            name, url = part.split("$", 1)
            if url:
                eps.append((name, url))
        if eps:
            return eps
    return []


def resolve_share(share_url):
    """share page -> m3u8 direct link. ponytail: single regex, no hls.js."""
    if ".m3u8" in share_url:
        return share_url
    req = urllib.request.Request(share_url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as r:
        html = r.read().decode("utf-8", "ignore")
    m = re.search(r'const\s+url\s*=\s*"([^"]+)"', html)
    if not m:
        return None
    path = m.group(1)
    if path.startswith("http"):
        return path
    return "https://" + urlparse(share_url).netloc + path


def play(ids):
    items = api(ids=ids).get("list") or []
    if not items:
        return xbmcplugin.endOfDirectory(HANDLE)
    vod = items[0]
    eps = episodes_of(vod)
    if not eps:
        return xbmcplugin.endOfDirectory(HANDLE)
    pic = vod.get("vod_pic", "")
    if len(eps) == 1:
        return play_url(eps[0][0], eps[0][1], pic)
    for name, url in eps:
        q = urllib.parse.urlencode({"action": "ep", "u": url, "n": name, "p": pic})
        # folder=True is required: with folder=False Kodi calls us with handle=-1
        # (PlayMedia path) and setResolvedUrl becomes a no-op -> nothing plays
        add(name, "?" + q, pic)
    xbmcplugin.endOfDirectory(HANDLE)


def play_url(name, url, pic):
    if HANDLE < 0:
        # Kodi invoked us via PlayMedia; we cannot resolve a directory this way.
        # ponytail: caller must use folder=True so a real handle is handed over.
        xbmc.log("feifan: play_url with handle=%s, cannot resolve" % HANDLE, xbmc.LOGERROR)
        return
    m3u8 = resolve_share(url)
    if not m3u8:
        return xbmcplugin.endOfDirectory(HANDLE)
    item = xbmcgui.ListItem(label=name, path=m3u8)
    item.setArt({"thumb": pic})
    xbmcplugin.setResolvedUrl(HANDLE, True, item)


if __name__ == "__main__":
    args = dict(urllib.parse.parse_qsl(sys.argv[2].lstrip("?")))
    action = args.get("action")
    if action == "sub":
        subcats(args.get("pid", "0"))
    elif action == "list":
        listing(args.get("tid", "1"), args.get("page", "1"))
    elif action == "search":
        search()
    elif action == "play":
        play(args.get("ids", ""))
    elif action == "ep":
        play_url(args.get("n", ""), args.get("u", ""), args.get("p", ""))
    else:
        root()
        xbmcplugin.endOfDirectory(HANDLE)