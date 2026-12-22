#!/usr/bin/env python3
"""VIEW//TICKER backend: combined YouTube view counts for a set of channels, stdlib only.

  viewticker.py collect [--force]   take one sample (run by launchd every 15 min; --force also re-reads totals)
  viewticker.py status              JSON for the widget (all timeframes at once)
  viewticker.py add <channel-id>    add a channel to the config

No API key, no login. Two public sources per channel:
  * the channel page's lifetime view counter (exact, but YouTube only refreshes it every few hours)
  * the channel's RSS feed: exact live view counts of its 15 newest videos
Between counter refreshes the total moves with the RSS videos, so the 24 h graph is live.

Data lives in ~/Library/Application Support/STUDYTERM/viewticker/ (override with VIEWTICKER_DIR):
  channels.json   {"channels": [{"key": "main", "id": "UC..."}]}
  history.csv     one line per sample: epoch;key=views;key=views   (thinned: 15 min for 7 d, hourly for 90 d, then daily)
  state.json      counter anchors + channel names, subs, newest videos
No config yet → `status` returns generated DEMO data so the widget has something to show.
"""
import json, math, os, random, re, sys, time, urllib.request
from pathlib import Path

DIR = Path(os.environ.get("VIEWTICKER_DIR") or Path.home() / "Library/Application Support/STUDYTERM/viewticker")
CFG, HIST, STATE = DIR / "channels.json", DIR / "history.csv", DIR / "state.json"
PAUSE_FLAG = Path.home() / "Library/Application Support/STUDYTERM/netpause/PAUSED"  # NET//PAUSE: skip network work
ABOUT_EVERY = 3600  # s between channel-page reads (~280 KB each); RSS is read on every run
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
RANGES = {"1D": 86400, "1W": 7 * 86400, "1M": 30 * 86400, "3M": 90 * 86400, "ALL": None}
MAX_PTS = 120


def jload(p, d):
    try:
        return json.loads(p.read_text())
    except Exception:
        return d


def jsave(p, obj):
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))
    tmp.replace(p)


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9",
                                               "Cookie": "SOCS=CAI; CONSENT=YES+1", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            import gzip
            data = gzip.decompress(data)
    return data.decode("utf-8", "replace")


def num(s):
    s = (s or "").replace(",", "").strip()
    m = re.match(r"([\d.]+)\s*([KMB]?)", s)
    if not m:
        return 0
    return int(round(float(m.group(1)) * {"": 1, "K": 1e3, "M": 1e6, "B": 1e9}[m.group(2)]))


def read_about(cid):
    h = get(f"https://www.youtube.com/channel/{cid}/about")
    v = re.search(r'"viewCountText":"([\d,]+) views?"', h)
    if not v:
        if "No views" in h or '"viewCountText":"0 views"' in h:
            v0 = 0
        else:
            raise ValueError("view counter not found")
    else:
        v0 = int(v.group(1).replace(",", ""))
    s = re.search(r'"subscriberCountText":"([^"]*)"', h)
    n = re.search(r'"channelMetadataRenderer":\{"title":"((?:[^"\\]|\\.)*)"', h)
    vc = re.search(r'"videoCountText":"([\d,.KM]+) videos?"', h)
    name = json.loads('"' + n.group(1) + '"') if n else cid
    return {"views": v0, "subs": num(s.group(1)) if s else None, "videos": num(vc.group(1)) if vc else None, "name": name}


def read_rss(cid):
    x = get(f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}")
    out = []
    for e in x.split("<entry>")[1:]:
        vid = re.search(r"<yt:videoId>([^<]+)", e)
        t = re.search(r"<media:title>([^<]*)", e)
        v = re.search(r'<media:statistics views="(\d+)"', e)
        p = re.search(r"<published>([^<]+)", e)
        if vid and v:
            import html
            out.append({"id": vid.group(1), "title": html.unescape(t.group(1)) if t else "", "views": int(v.group(1)),
                        "published": p.group(1) if p else ""})
    return out


# ── history ──
def read_hist():
    rows = []
    if HIST.exists():
        for line in HIST.read_text().splitlines():
            parts = line.strip().split(";")
            if len(parts) < 2:
                continue
            try:
                rows.append((int(parts[0]), {k: int(v) for k, v in (p.split("=", 1) for p in parts[1:])}))
            except ValueError:
                continue
    return rows


def thin(rows, now):
    keep, seen = [], set()
    for ts, vals in reversed(rows):  # newest first: keep the newest point of each bucket
        age = now - ts
        b = None if age < 7 * 86400 else (("h", ts // 3600) if age < 90 * 86400 else ("d", ts // 86400))
        if b is not None:
            if b in seen:
                continue
            seen.add(b)
        keep.append((ts, vals))
    return list(reversed(keep))


def write_hist(rows):
    tmp = HIST.with_suffix(".tmp")
    tmp.write_text("".join(f"{ts};" + ";".join(f"{k}={v}" for k, v in vals.items()) + "\n" for ts, vals in rows))
    tmp.replace(HIST)


# ── collect ──
def collect(force=False):
    if PAUSE_FLAG.exists():
        return {"skipped": "net paused"}
    chans = jload(CFG, {}).get("channels", [])
    if not chans:
        return {"skipped": "no channels configured"}
    DIR.mkdir(parents=True, exist_ok=True)
    st = jload(STATE, {})
    now = int(time.time())
    rows = read_hist()
    prev = rows[-1][1] if rows else {}
    vals, errs = {}, []
    for c in chans:
        key, cid = c["key"], c["id"]
        s = st.setdefault(key, {})
        try:
            rss = read_rss(cid)
        except Exception as e:
            rss, s["rss_err"] = None, str(e)[:80]
        # An empty feed for a channel that had videos is a failed read, not "no videos" (YouTube's feed sometimes
        # answers 200 with no entries). Treat it like an error so it can't become an anchor.
        if rss is not None and not rss and s.get("recent"):
            rss, s["rss_err"] = None, "empty feed"
        rss_ok = rss is not None
        if rss_ok:
            s.pop("rss_err", None)
            s["recent"] = rss
        cur = {r["id"]: r["views"] for r in (rss or [])}
        pub = {r["id"]: r.get("published", "") for r in (rss or [])}
        if force or now - s.get("about_ts", 0) >= ABOUT_EVERY or "A" not in s:
            try:
                a = read_about(cid)
                s.update(about_ts=now, name=a["name"], subs=a["subs"], videos=a["videos"])
                s.pop("about_err", None)
                # new counter value → new anchor, but only together with a good feed read: an anchor without the
                # feed would count every feed video from 0 on the next sample (the 22 Dec +11K Leonida jump).
                if a["views"] != s.get("A_raw") and rss_ok:
                    s["A_raw"] = a["views"]
                    # never let the graph step down: the counter can lag the feed counts
                    s["A"] = max(a["views"], prev.get(key, 0))
                    s["base"] = dict(cur)
                    s["seen"] = dict(cur)
                    s["anchor_iso"] = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(now))
            except Exception as e:
                s["about_err"] = str(e)[:80]
                errs.append(f"{key}: {e}")
        if "A" not in s or not rss_ok:
            # no fresh reading: carry the last value, never invent views
            if key in prev:
                vals[key] = prev[key]
            if not rss_ok:
                errs.append(f"{key}: feed {s.get('rss_err')}")
            continue
        seen = s.setdefault("seen", {})
        base = s.get("base", {})
        anchor = s.get("anchor_iso", "")
        for vid, v in cur.items():
            # a video missing from the anchor only counts from 0 if it was published after the anchor
            if vid not in base and vid not in seen and anchor and pub.get(vid, "") and pub[vid] < anchor:
                base[vid] = v
            seen[vid] = max(v, seen.get(vid, 0))
        s["base"] = base
        live = s["A"] + sum(max(0, v - base.get(vid, 0)) for vid, v in seen.items())
        # keep 'seen' small: only videos still in the feed or part of the current anchor
        s["seen"] = {k: v for k, v in seen.items() if k in cur or k in base}
        s["base"] = {k: v for k, v in base.items() if k in s["seen"] or k in cur}
        live = max(live, prev.get(key, 0))
        # last guard: one 15-min sample can't add more than the channel's whole feed has, or 25% of its total
        jump = live - prev.get(key, live)
        if key in prev and jump > max(2000, 0.25 * prev[key]):
            errs.append(f"{key}: jump of {jump} held back, re-anchoring")
            s["A"], s["base"], s["seen"] = prev[key], dict(cur), dict(cur)
            s["anchor_iso"] = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(now))
            live = prev[key]
        vals[key] = live
    st["_last"] = now
    jsave(STATE, st)
    if vals:
        rows.append((now, vals))
        write_hist(thin(rows, now))
    return {"ok": True, "ts": now, "total": sum(vals.values()), "errors": errs}


# ── status ──
def series(rows, span, now):
    if not rows:
        return []
    if span is None:
        sel = rows
    else:
        start = now - span
        before = [r for r in rows if r[0] <= start]
        sel = ([before[-1]] if before else []) + [r for r in rows if r[0] > start]
    if len(sel) > MAX_PTS:  # even thinning, always keep first and last
        step = (len(sel) - 1) / (MAX_PTS - 1)
        sel = [sel[round(i * step)] for i in range(MAX_PTS)]
    return sel


def demo_rows(now):
    random.seed(7)
    keys = {"alpha": 18000, "bravo": 6400, "charlie": 2300, "delta": 900}
    rows, t, vals = [], now - 120 * 86400, dict(keys)
    rate = {"alpha": 300, "bravo": 140, "charlie": 60, "delta": 25}
    while t <= now:
        step = 900 if now - t < 7 * 86400 else 3600 if now - t < 90 * 86400 else 86400
        for k in vals:
            hour = time.localtime(t).tm_hour
            day = 0.6 + 0.8 * max(0, math.sin((hour - 6) / 24 * 2 * math.pi))
            burst = 6 if random.random() < 0.004 else 1
            vals[k] += int(rate[k] * step / 86400 * day * burst * random.uniform(0.3, 1.7) * (1 + (t - now + 120 * 86400) / (120 * 86400)))
        rows.append((t, dict(vals)))
        t += step
    names = {"alpha": "Alpha Shorts", "bravo": "Bravo Longform", "charlie": "Charlie Clips", "delta": "Delta Ambient"}
    st = {k: {"name": names[k], "subs": vals[k] // 180, "videos": 20 + i * 7,
              "recent": [{"title": f"Sample video #{j + 1}", "views": random.randint(40, 2400), "id": "", "published": ""} for j in range(3)]}
          for i, k in enumerate(keys)}
    st["_last"] = now
    return rows, st


def status():
    now = int(time.time())
    chans = jload(CFG, {}).get("channels", [])
    demo = not chans
    if demo:
        rows, st = demo_rows(now)
        keys = [k for k in st if not k.startswith("_")]
    else:
        rows, st = read_hist(), jload(STATE, {})
        keys = [c["key"] for c in chans]
    out = {"demo": demo, "now": now, "last": st.get("_last"), "keys": keys, "ranges": {}, "channels": []}
    # a channel added later has no value in older samples: use its first known value there, so adding one
    # doesn't show up as a jump in the combined chart
    first = {}
    for _, vals in rows:
        for k, v in vals.items():
            first.setdefault(k, v)
    for label, span in RANGES.items():
        sel = series(rows, span, now)
        out["ranges"][label] = {"t": [r[0] for r in sel], "v": {k: [r[1].get(k, first.get(k, 0)) for r in sel] for k in keys}}
    last = rows[-1][1] if rows else {}
    for k in keys:
        s = st.get(k, {})
        rec = sorted(s.get("recent", []), key=lambda r: r.get("published", ""), reverse=True)[:15]
        top = sorted(rec, key=lambda r: -r["views"])[:3]
        out["channels"].append({"key": k, "name": s.get("name", k), "total": last.get(k, 0), "subs": s.get("subs"),
                                "videos": s.get("videos"), "top": [{"title": r["title"], "views": r["views"]} for r in top],
                                "err": s.get("about_err") or s.get("rss_err")})
    return out


def add(cid):
    if not re.fullmatch(r"UC[\w-]{22}", cid):
        sys.exit("need a channel id like UCxxxxxxxxxxxxxxxxxxxxxx (Studio → Settings → Channel → Advanced, or the channel URL)")
    DIR.mkdir(parents=True, exist_ok=True)
    cfg = jload(CFG, {"channels": []})
    if any(c["id"] == cid for c in cfg["channels"]):
        return print("already there")
    a = read_about(cid)
    key = re.sub(r"[^a-z0-9]", "", a["name"].lower())[:12] or cid[-6:].lower()
    while any(c["key"] == key for c in cfg["channels"]):
        key += "x"
    cfg["channels"].append({"key": key, "id": cid})
    jsave(CFG, cfg)
    print(f"added {a['name']} as '{key}' ({a['views']:,} views)")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "collect":
        print(json.dumps(collect("--force" in sys.argv)))
    elif cmd == "status":
        print(json.dumps(status(), ensure_ascii=False, separators=(",", ":")))
    elif cmd == "add" and len(sys.argv) > 2:
        add(sys.argv[2])
    else:
        sys.exit(__doc__)
