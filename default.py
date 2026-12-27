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


def direct_line(vod):
    """Pick the line whose links are already .m3u8 (the ffm3u8 source).
    ponytail: prefers direct links so Kodi plays them natively — no
    setResolvedUrl, no share-page scraping, no folder/dir ambiguity."""
    lines = (vod.get("vod_play_url") or "").split("$$$")
    for line in lines:
        eps = [tuple(p.split("$", 1)) for p in line.split("#") if "$" in p]
        if eps and all(u.startswith("http") and ".m3u8" in u for _, u in eps):
            return eps
    return []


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
    pic = vod.get("vod_pic", "")
    direct = direct_line(vod)
    if direct:
        # links are real .m3u8 — hand them straight to Kodi, no resolve step.
        # ponytail: the dir-vs-file confusion only exists because we used to
        # resolve share pages; with direct links Kodi plays the item itself.
        if len(direct) == 1:
            return resolve_item(direct[0][0], direct[0][1], pic)
        for name, url in direct:
            item = xbmcgui.ListItem(label=name, path=url)
            item.setArt({"thumb": pic})
            xbmcplugin.addDirectoryItem(HANDLE, url, item, False)
        return xbmcplugin.endOfDirectory(HANDLE)
    # fallback: share-page links, must be scraped before playback
    eps = episodes_of(vod)
    if not eps:
        return xbmcplugin.endOfDirectory(HANDLE)
    if len(eps) == 1:
        return play_url(eps[0][0], eps[0][1], pic)
    for name, url in eps:
        q = urllib.parse.urlencode({"action": "ep", "u": url, "n": name, "p": pic})
        add(name, "?" + q, pic)
    xbmcplugin.endOfDirectory(HANDLE)


def resolve_item(name, url, pic):
    """Play a single link via setResolvedUrl (needs a real directory handle)."""
    if HANDLE < 0:
        # ponytail: Kodi called us through PlayMedia; nothing we can resolve.
        xbmc.log("feifan: play with handle=%s, cannot resolve" % HANDLE, xbmc.LOGERROR)
        return
    item = xbmcgui.ListItem(label=name, path=url)
    item.setArt({"thumb": pic})
    xbmcplugin.setResolvedUrl(HANDLE, True, item)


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
        # direct link -> Kodi plays it; share page -> scrape first
        if ".m3u8" in args.get("u", ""):
            resolve_item(args.get("n", ""), args["u"], args.get("p", ""))
        else:
            play_url(args.get("n", ""), args.get("u", ""), args.get("p", ""))
    else:
        root()
        xbmcplugin.endOfDirectory(HANDLE)