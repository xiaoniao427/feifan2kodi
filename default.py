import os
import re
import sys
import json
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs

API = "https://www.ffzy.tv/api.php/provide/vod/"
ADDON = xbmcaddon.Addon()
# service.py imports this module, where argv has no handle — guard instead of crashing
HANDLE = int(sys.argv[1]) if len(sys.argv) > 1 else -1
BASE = "plugin://%s/" % ADDON.getAddonInfo("id")
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept-Encoding": "identity"}
PROFILE = xbmcvfs.translatePath(ADDON.getAddonInfo("profile"))
PROGRESS_FILE = os.path.join(PROFILE, "progress.json")
os.makedirs(PROFILE, exist_ok=True)

# parent categories, verified live against ac=list (电影片=1, 连续剧=2)
LIB_NODES = [("电影", 1), ("电视剧", 2)]

PLAYED_RATIO = 0.95   # past this the url counts as 已看 rather than 续播
MIN_RESUME = 60       # under a minute in, there is nothing worth resuming


def load_progress():
    """Load progress as url -> [position, total]."""
    try:
        with open(PROGRESS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def save_progress(prog):
    tmp = PROGRESS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(prog, f)
    os.replace(tmp, PROGRESS_FILE)


def flag(key, default=False):
    """Read a boolean setting without dying on a missing/stale settings.xml.

    Kodi raises TypeError("Invalid setting type") from getSettingBool when the
    add-on ships no settings.xml — that killed the whole plugin entry."""
    try:
        return ADDON.getSettingBool(key)
    except Exception:
        return default

def tracking():
    return flag("track_progress", True)


def record_progress(url, pos, total):
    """Called by service.py when a playback stops. Entry: [position, total]."""
    if not tracking() or not url or pos <= 0:
        return
    prog = load_progress()
    prog[url] = [round(pos, 1), round(total, 1)]
    save_progress(prog)


def watched(ent):
    return ent[1] > 0 and ent[0] >= ent[1] * PLAYED_RATIO


def is_ours(url):
    """Only feifan's direct m3u8 links are worth remembering."""
    return is_direct_url(url)


def progress_label(title, ent):
    """List label carrying this url's own progress, or the bare title."""
    if watched(ent):
        return "[COLOR FF888888]✓ 已看[/COLOR] " + title
    if ent[0] >= MIN_RESUME:
        return "[COLOR FFFFCC66]续[/COLOR] %s (%d分钟)" % (title, int(ent[0] // 60))
    return title


def api(**params):
    params.setdefault("ac", "detail")
    url = API + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def add(name, url, thumb="", folder=True, resume=0, total=0):
    item = xbmcgui.ListItem(label=name)
    if thumb:
        item.setArt({"thumb": thumb})
    # seed Kodi's resume point from the plugin's own progress file. Kodi 19+
    # needs the video info tag (setProperty("ResumeTime") is music-only/legacy).
    if resume > 0:
        tag = item.getVideoInfoTag()
        tag.setResumePoint(resume, total if total > 0 else 0)
    # Kodi needs absolute plugin:// paths; a bare "?action=.." fails to resolve
    if url.startswith("?"):
        url = BASE + url
    xbmcplugin.addDirectoryItem(HANDLE, url, item, folder)


def root():
    classes = api(ac="list").get("class", [])
    parents = [c for c in classes if not c.get("type_pid")]
    if parents:
        for c in parents:
            add(c["type_name"], "?action=sub&pid=%s" % c["type_id"])
    else:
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
    """Return the first line containing only direct m3u8 links."""
    for episodes in play_lines(vod):
        if all(is_direct_url(url) for _, url in episodes):
            return episodes
    return []


def play_lines(vod):
    """Parse vod_play_url, whose lines and episodes use $$$, #, and $."""
    for line in (vod.get("vod_play_url") or "").split("$$$"):
        eps = []
        for part in line.split("#"):
            if "$" not in part:
                continue
            name, url = part.split("$", 1)
            eps.append((name, url))
        if eps:
            yield eps


def episodes_of(vod):
    for line in play_lines(vod):
        episodes = [(name, url) for name, url in line if url]
        if episodes:
            return episodes
    return []


def is_direct_url(url):
    return url.startswith("http") and ".m3u8" in url


def resolve_share(share_url):
    """Resolve a share page to its m3u8 URL."""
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
    return "https://" + urllib.parse.urlparse(share_url).netloc + path


def emit(eps, pic):
    """Hand media URLs to Kodi as playable files."""
    prog = load_progress() if tracking() else {}
    for name, url in eps:
        ent = prog.get(url)
        item = xbmcgui.ListItem(label=progress_label(name, ent) if ent else name,
                                path=url)
        item.setArt({"thumb": pic})
        if ent and not watched(ent) and ent[0] >= MIN_RESUME:
            item.getVideoInfoTag().setResumePoint(ent[0], ent[1])
        xbmcplugin.addDirectoryItem(HANDLE, url, item, False)
    xbmcplugin.endOfDirectory(HANDLE)


def play(ids):
    xbmc.log("feifan: play ids=%s handle=%s" % (ids, HANDLE), xbmc.LOGINFO)
    items = api(ids=ids).get("list") or []
    if not items:
        return xbmcplugin.endOfDirectory(HANDLE)
    vod = items[0]
    pic = vod.get("vod_pic", "")
    direct = direct_line(vod)
    if direct:
        return emit(direct, pic)
    eps = episodes_of(vod)
    if not eps:
        return xbmcplugin.endOfDirectory(HANDLE)
    if len(eps) == 1:
        name, url = eps[0]
        return emit([(name, resolve_share(url) or url)], pic)
    for name, url in eps:
        q = urllib.parse.urlencode({"action": "ep", "u": url, "n": name, "p": pic})
        add(name, "?" + q, pic)
    xbmcplugin.endOfDirectory(HANDLE)


def install_nodes():
    """Mount 电影/电视剧 into Kodi's native video partitions.

    Writes folder-type nodes into special://profile/library/video/; Kodi's
    CLibraryDirectory resolves each <path> via CDirectory::GetDirectory(),
    and plugin:// paths work there directly.

    Copy Kodi's default nodes on first use so its native video entries remain
    available alongside the plugin's nodes."""
    target = xbmcvfs.translatePath("special://profile/library/video")
    if not xbmcvfs.exists(target):
        xbmcvfs.mkdirs(target)
        src = xbmcvfs.translatePath("special://xbmc/system/library/video")
        copy_tree(src, target)
    for name, tid in LIB_NODES:
        root_el = ET.Element("node", {"type": "folder", "order": "200"})
        ET.SubElement(root_el, "label").text = name
        ET.SubElement(root_el, "icon").text = (
            "DefaultMovies.png" if tid == 1 else "DefaultTVShows.png")
        ET.SubElement(root_el, "path").text = BASE + "?action=sub&pid=%s" % tid
        ET.ElementTree(root_el).write(
            os.path.join(target, "feifan_%s.xml" % tid), encoding="UTF-8")
    xbmc.log("feifan: library nodes installed to %s" % target, xbmc.LOGINFO)


def copy_tree(src, dst):
    """Recursive copy of Kodi's default nodes (mirrors the official editor)."""
    dirs, files = xbmcvfs.listdir(src)
    for f in files:
        xbmcvfs.copy(os.path.join(src, f), os.path.join(dst, f))
    for d in dirs:
        xbmcvfs.mkdirs(os.path.join(dst, d))
        copy_tree(os.path.join(src, d), os.path.join(dst, d))


def sync_nodes():
    """Write our library nodes when the setting is on, remove them when off.

    Called on plugin entry: the setting page can't notify us, so we reconcile
    here. Node changes only take effect after a Kodi restart (nodes are read at
    startup), which the setting help text states."""
    target = xbmcvfs.translatePath("special://profile/library/video")
    ours = [os.path.join(target, "feifan_%s.xml" % tid) for _, tid in LIB_NODES]
    if not flag("library_nodes"):
        for p in ours:
            if xbmcvfs.exists(p):
                xbmcvfs.delete(p)
        return
    install_nodes()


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
        # single episode: scrape the share page (if needed) then emit as a file
        url = args.get("u", "")
        emit([(args.get("n", ""), url if ".m3u8" in url else resolve_share(url) or url)],
             args.get("p", ""))
    else:
        sync_nodes()
        root()
        xbmcplugin.endOfDirectory(HANDLE)