import os
import re
import sys
import json
import time
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from urllib.parse import urlparse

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
try:
    os.makedirs(PROFILE, exist_ok=True)  # ponytail: /storage may not exist on first run
except Exception:
    pass

# parent categories, verified live against ac=list (电影片=1, 连续剧=2)
LIB_NODES = [("电影", 1), ("电视剧", 2)]

PLAYED_RATIO = 0.95   # past this the url counts as 已看 rather than 续播
MIN_RESUME = 60       # under a minute in, there is nothing worth resuming


def load_progress():
    """url -> [position, total], one flat JSON file.

    ponytail: plain JSON + atomic replace beats sqlite at this scale. Ceiling:
    every vod shares one file, fine for a personal addon (hundreds of entries)."""
    try:
        with open(PROGRESS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_progress(prog):
    tmp = PROGRESS_FILE + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(prog, f)
        os.replace(tmp, PROGRESS_FILE)
    except Exception as e:
        xbmc.log("feifan: save_progress failed: %s" % e, xbmc.LOGERROR)


def tracking():
    return ADDON.getSettingBool("track_progress")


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
    return url.startswith("http") and ".m3u8" in url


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


def emit(eps, pic):
    """Hand real media URLs to Kodi as plain files. ponytail: folder=False plus
    a non-plugin:// URL means Kodi plays the item itself. setResolvedUrl is NOT
    used on purpose — it is silently ignored inside a GetDirectory callback,
    which is exactly what made episodes look like directories (bug3)."""
    prog = load_progress() if tracking() else {}
    for name, url in eps:
        ent = prog.get(url)
        item = xbmcgui.ListItem(label=progress_label(name, ent) if ent else name,
                                path=url)
        item.setArt({"thumb": pic})
        # Seed Kodi's own resume point from our record so 继续 works in the
        # player; service.py re-writes our file on stop. Kodi 19+ needs the
        # video info tag (setProperty("ResumeTime") is music-only/legacy).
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
    xbmc.log("feifan: direct_line=%d share_eps=%d"
             % (len(direct), len(episodes_of(vod))), xbmc.LOGINFO)
    if direct:
        # real .m3u8 links — Kodi plays them natively, no scraping needed
        return emit(direct, pic)
    # fallback: share-page links must be scraped before playback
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

    CRITICAL (xbmc/filesystem/LibraryDirectory.cpp GetNode()): Kodi only falls
    back to special://xbmc/system/library/ when the profile dir does NOT exist.
    So on first run the system nodes must be copied in first, otherwise creating
    the dir hides the native 电影/电视剧/文件 entries. Same copy the official
    Library Node Editor does. ponytail: nodes are flat XML files in one dir,
    sorted by the `order` attribute — we append after the system ones."""
    target = xbmcvfs.translatePath("special://profile/library/video")
    if not xbmcvfs.exists(target):
        xbmcvfs.mkdirs(target)
        src = xbmcvfs.translatePath("special://xbmc/system/library/video")
        try:
            copy_tree(src, target)
        except Exception as e:
            xbmc.log("feifan: copy system nodes failed: %s" % e, xbmc.LOGERROR)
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
    if not ADDON.getSettingBool("library_nodes"):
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