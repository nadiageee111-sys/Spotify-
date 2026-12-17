#!/usr/bin/env python3
"""
Tunebox (music player) + Search & Download tool, combined in one file. Built on yt-dlp.

Setup:
    pip install -U yt-dlp
    Install ffmpeg (needed for best quality video and MP3 audio)

Run:
    python tunebox.py          web app, opens in your browser
    python tunebox.py --cli    the original terminal downloader
"""
import os
import shutil
import sys
import json
import re
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
from urllib.request import urlopen

try:
    import yt_dlp
except ImportError:
    sys.exit("yt-dlp is not installed. Run:  pip install -U yt-dlp")

OUT_DIR = os.path.join(os.getcwd(), "downloads")
HAS_FFMPEG = shutil.which("ffmpeg") is not None


# ---------- helpers ----------
def is_url(text):
    return text.lower().startswith(("http://", "https://", "www."))


def fmt_duration(sec):
    if not sec:
        return "--:--"
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def ask_choice(title, options, default=1):
    print(f"\n{title}")
    for i, label in enumerate(options, 1):
        print(f"  {i}. {label}")
    while True:
        raw = input(f"Choose 1-{len(options)} [{default}]: ").strip()
        if raw == "":
            return default - 1
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            return int(raw) - 1
        print("Invalid choice, try again.")


def progress(d):
    if d["status"] == "downloading":
        done = d.get("downloaded_bytes", 0)
        total = d.get("total_bytes") or d.get("total_bytes_estimate")
        pct = f"{done / total * 100:5.1f}%" if total else "  ..."
        speed = d.get("speed")
        speed_s = f"{speed / 1048576:.2f} MB/s" if speed else "-"
        eta = d.get("eta")
        eta_s = f"{eta}s" if eta is not None else "-"
        print(f"\r  {pct} | {speed_s} | ETA {eta_s}      ", end="", flush=True)
    elif d["status"] == "finished":
        print("\n  Download finished, processing...")


# ---------- internet lookups ----------
def search(query, n=10):
    opts = {"quiet": True, "no_warnings": True, "extract_flat": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"ytsearch{n}:{query}", download=False)
    return [e for e in (info.get("entries") or []) if e]


def get_info(url):
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    if info.get("entries"):
        info = next(e for e in info["entries"] if e)
    return info


def available_heights(info):
    heights = {
        f["height"]
        for f in info.get("formats", [])
        if f.get("height") and f.get("vcodec") not in (None, "none")
    }
    return sorted(heights, reverse=True)


# ---------- download ----------
def download(url, kind, quality):
    os.makedirs(OUT_DIR, exist_ok=True)
    opts = {
        "outtmpl": os.path.join(OUT_DIR, "%(title).120B [%(id)s].%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "progress_hooks": [progress],
    }

    if kind == "video":
        if HAS_FFMPEG:
            if quality == "best":
                opts["format"] = "bv*[ext=mp4]+ba[ext=m4a]/bv*+ba/b"
            else:
                h = quality
                opts["format"] = (
                    f"bv*[height<={h}][ext=mp4]+ba[ext=m4a]/"
                    f"bv*[height<={h}]+ba/b[height<={h}]"
                )
            opts["merge_output_format"] = "mp4"
        else:
            # Without ffmpeg only pre-merged files are possible (usually up to 720p)
            opts["format"] = "b" if quality == "best" else f"b[height<={quality}]/b"
    else:
        opts["format"] = "bestaudio/best"
        if HAS_FFMPEG and quality != "original":
            opts["postprocessors"] = [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": quality,
                }
            ]

    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([url])


# ---------- main flow ----------
def pick_result(results):
    print("\nResults:")
    for i, e in enumerate(results, 1):
        title = e.get("title") or "Unknown title"
        who = e.get("channel") or e.get("uploader") or "Unknown"
        print(f"  {i:2}. {title}\n      {who} | {fmt_duration(e.get('duration'))}")
    while True:
        raw = input("\nPick a number (0 = new search): ").strip()
        if raw == "0":
            return None
        if raw.isdigit() and 1 <= int(raw) <= len(results):
            e = results[int(raw) - 1]
            return e.get("url") or e.get("webpage_url")
        print("Invalid number.")


def run_once():
    q = input("\nType a name or paste a URL (q = quit): ").strip()
    if not q:
        return True
    if q.lower() in ("q", "quit", "exit"):
        return False

    if is_url(q):
        url = q if q.lower().startswith("http") else "https://" + q
    else:
        print("Searching the internet...")
        results = search(q)
        if not results:
            print("No results found.")
            return True
        url = pick_result(results)
        if not url:
            return True

    print("Checking the link...")
    info = get_info(url)
    print(f"\nFound: {info.get('title')}  [{fmt_duration(info.get('duration'))}]")

    kind = "video" if ask_choice("What do you want?", ["Video", "Audio"]) == 0 else "audio"

    if kind == "video":
        heights = available_heights(info)
        labels = ["Best available"] + [f"{h}p" for h in heights]
        values = ["best"] + [str(h) for h in heights]
        quality = values[ask_choice("Video quality:", labels)]
    else:
        labels = ["MP3 320 kbps", "MP3 192 kbps", "MP3 128 kbps", "Original (no conversion)"]
        values = ["320", "192", "128", "original"]
        quality = values[ask_choice("Audio quality:", labels, default=2)]

    print("\nDownloading...")
    download(url, kind, quality)
    print(f"Done. Saved in: {OUT_DIR}")
    return True


def main():
    print("=== Search & Download Tool ===")
    if not HAS_FFMPEG:
        print("Note: ffmpeg not found. Video quality will be limited and MP3")
        print("conversion is unavailable. Install ffmpeg for full features.")
    while True:
        try:
            if not run_once():
                break
        except KeyboardInterrupt:
            print("\nCancelled.")
            break
        except yt_dlp.utils.DownloadError as err:
            print(f"\nError: {err}")
        except Exception as err:  # keep the tool running on unexpected errors
            print(f"\nUnexpected error: {err}")


# ---------- Tunebox page (served by the web app) ----------
HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Tunebox</title>
<style>
:root{--bg:#0f0f12;--card:#1b1b22;--fg:#f4f4f6;--mut:#a0a0ad;--acc:#2bd46b;color-scheme:dark}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.35 system-ui,-apple-system,Segoe UI,sans-serif}
button{font:inherit;color:inherit;background:none;border:0;cursor:pointer;padding:0}
button:focus-visible,input:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
#view{padding:16px 16px 200px;max-width:680px;margin:0 auto}
h1{font-size:1.6rem;margin:8px 0 14px}
h2{font-size:1rem;margin:20px 0 6px}
input[type=text]{width:100%;padding:13px 16px;border-radius:999px;border:0;background:var(--card);color:var(--fg);font:inherit}
.chips{display:flex;gap:8px;margin:12px 0;overflow-x:auto}
.chip{padding:8px 14px;border-radius:999px;background:var(--card);white-space:nowrap}
.chip.on{background:var(--acc);color:#07110a;font-weight:600}
.row{display:flex;align-items:center;gap:12px;padding:6px 0}
.row img,.ph{width:48px;height:48px;border-radius:6px;background:var(--card);flex:none;object-fit:cover}
.meta{flex:1;min-width:0;text-align:left}
.meta b,.meta span{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.meta span,.m{color:var(--mut);font-size:.85rem}
.ic{width:40px;height:40px;font-size:1.3rem;color:var(--mut);flex:none}
.ic.on{color:var(--acc)}
#mini{position:fixed;left:8px;right:8px;bottom:calc(56px + env(safe-area-inset-bottom,0px));background:#2a2a35;border-radius:10px;padding:8px;display:flex;align-items:center;gap:10px}
#mini[hidden],#full[hidden],#sheet[hidden],#toast[hidden]{display:none}
nav{position:fixed;left:0;right:0;bottom:0;display:flex;background:var(--bg);border-top:1px solid #23232c;padding-bottom:env(safe-area-inset-bottom,0px)}
nav button{flex:1;padding:17px 0;color:var(--mut)}
nav button.on{color:var(--fg);font-weight:600}
#full{position:fixed;inset:0;z-index:4;background:linear-gradient(#25402f,var(--bg) 60%);overflow:auto;padding:calc(16px + env(safe-area-inset-top,0px)) 20px 24px}
#fart{display:block;width:100%;max-width:340px;aspect-ratio:1;object-fit:cover;border-radius:10px;margin:16px auto;background:var(--card)}
#ft{font-size:1.2rem}
#seek{width:100%;accent-color:var(--acc)}
.ctl{display:flex;justify-content:space-between;align-items:center;margin:10px 0}
.ctl button{padding:10px;color:var(--mut)}
.ctl button.on{color:var(--acc)}
#fpp{width:62px;height:62px;border-radius:50%;background:var(--fg);color:#000;font-size:1.4rem;padding:0}
.qi{display:block;width:100%;text-align:left;padding:8px 0;color:var(--mut)}
.qi.on{color:var(--acc)}
#sheet{position:fixed;inset:0;z-index:5;background:#000a;display:flex;align-items:flex-end}
.box{background:var(--card);width:100%;border-radius:14px 14px 0 0;padding:16px 16px calc(16px + env(safe-area-inset-bottom,0px));max-height:70%;overflow:auto}
.box button{display:block;width:100%;text-align:left;padding:14px 4px}
#toast{position:fixed;top:calc(12px + env(safe-area-inset-top,0px));left:50%;transform:translateX(-50%);background:var(--fg);color:#000;padding:8px 16px;border-radius:999px;z-index:9}
#login{position:fixed;inset:0;z-index:20;background:linear-gradient(#1f3a2a,var(--bg) 70%);display:flex;flex-direction:column;justify-content:center;gap:10px;padding:24px;max-width:680px;margin:0 auto}
#login[hidden]{display:none}
.go{padding:13px;border-radius:999px;background:var(--acc);color:#07110a;font-weight:600}
</style>
</head>
<body>
<div id="login"><h1>Tunebox</h1><p class="m">Enter your ID to open your playlists and pick up where you left off.</p><input type="text" id="uid" placeholder="Your ID, e.g. ali_2026" autocomplete="off" autocapitalize="none" maxlength="32"><p class="m" id="err"></p><button class="go" id="ok">Continue</button></div>
<div id="view"></div>
<div id="toast" hidden></div>
<div id="mini" hidden>
  <img id="mi" class="ph" alt="">
  <div class="meta"><b id="mt"></b><span id="ma"></span></div>
  <button class="ic" id="mpp" aria-label="Play or pause">▶</button>
</div>
<nav><button data-t="search">Search</button><button data-t="lib">Library</button></nav>

<div id="full" hidden>
  <button id="fx" class="chip">Close</button>
  <img id="fart" alt="">
  <div class="row"><div class="meta"><b id="ft"></b><span id="fa"></span></div><button class="ic" id="lk" aria-label="Like">♡</button></div>
  <input type="range" id="seek" min="0" max="1000" value="0" aria-label="Seek">
  <div class="row m" style="justify-content:space-between"><span id="cur">0:00</span><span id="dur">0:00</span></div>
  <div class="ctl">
    <button id="sf" aria-label="Shuffle">🔀</button><button id="pv" aria-label="Previous">⏮</button>
    <button id="fpp" aria-label="Play or pause">▶</button>
    <button id="nx" aria-label="Next">⏭</button><button id="rp" aria-label="Repeat">🔁</button>
  </div>
  <div class="ctl">
    <button id="bk">-15s</button><button id="sp">1x</button><button id="ad">+ Playlist</button><button id="dl">Download</button><button id="ff">+15s</button>
  </div>
  <h2>Queue</h2><div id="fq"></div>
</div>
<div id="sheet" hidden><div class="box" id="box"></div></div>
<audio id="a" preload="none"></audio>

<script>
const $ = s => document.querySelector(s), a = $('#a');
const fresh = () => ({ liked: [], lists: {}, recent: [], q: '', track: null, pos: 0, prog: {} });
let S = fresh(), uid = '', lastSave = 0, live = false;
function snap() {
  const t = Q[i]; if (!t || !live) return;
  S.pos = a.ended ? 0 : (a.currentTime || 0); S.track = t; S.prog[t.id] = S.pos;
  const k = Object.keys(S.prog); if (k.length > 300) delete S.prog[k[0]];
}
async function save(force = true) {
  if (!uid) return;
  snap();
  const n = Date.now(); if (!force && n - lastSave < 5000) return; lastSave = n;
  const body = JSON.stringify(S);
  try { await fetch('/api/progress?uid=' + uid, { method: 'POST', body, keepalive: body.length < 60000 }); } catch (e) {}
}
let Q = [], i = -1, rep = 0, shuf = false, src = 'itunes', tab = 'search', openList = null;
let results = [], status = 'Search for songs, albums or audiobooks.', query = '', si = 0;
const SP = [1, 1.25, 1.5, 2, 0.75];
const E = (t, c, x) => { const e = document.createElement(t); if (c) e.className = c; if (x != null) e.textContent = x; return e; };
const fmt = s => isFinite(s) ? Math.floor(s / 60) + ':' + String(Math.floor(s % 60)).padStart(2, '0') : '0:00';
const join = v => [].concat(v || '').join(', ');
function toast(x) { const t = $('#toast'); t.textContent = x; t.hidden = false; clearTimeout(toast.h); toast.h = setTimeout(() => t.hidden = true, 2500); }

/* ---------- views ---------- */
function view() {
  if (tab === 'lib') openList ? listView() : libView(); else searchView();
  document.querySelectorAll('nav button').forEach(b => b.classList.toggle('on', b.dataset.t === tab));
}
document.querySelectorAll('nav button').forEach(b => b.onclick = () => { tab = b.dataset.t; openList = null; view(); });

function row(t, L, k, rm) {
  const r = E('div', 'row');
  let im; if (t.art) { im = E('img'); im.src = t.art; im.alt = ''; } else im = E('div', 'ph');
  const m = E('button', 'meta'); m.append(E('b', '', t.title), E('span', '', t.artist)); m.onclick = () => playList(L, k);
  const b = E('button', 'ic', rm ? '×' : '+'); b.setAttribute('aria-label', rm ? 'Remove' : 'Add to playlist');
  b.onclick = () => { if (rm) { L.splice(k, 1); save(); view(); } else sheet(t); };
  r.append(im, m, b); return r;
}

function searchView() {
  const v = $('#view'); v.replaceChildren(E('h1', '', 'Search'));
  const q = E('input'); q.type = 'text'; q.placeholder = 'What do you want to listen to?'; q.value = query; q.enterkeyhint = 'search';
  q.onkeydown = e => { if (e.key === 'Enter') { query = q.value.trim(); go(); } };
  v.append(q);
  const ch = E('div', 'chips');
  [['itunes', 'Popular songs'], ['ia', 'Free full music'], ['book', 'Audiobooks'], ['yt', 'YouTube']].forEach(([k, n]) => {
    const c = E('button', 'chip' + (src === k ? ' on' : ''), n);
    c.onclick = () => { src = k; results = []; query ? go() : view(); };
    ch.append(c);
  });
  v.append(ch);
  if (!results.length) v.append(E('p', 'm', status));
  results.forEach((r, k) => v.append(src === 'ia' || src === 'book' ? itemRow(r) : row(r, results, k)));
}

function itemRow(d) {
  const r = E('div', 'row'), im = E('img'); im.src = 'https://archive.org/services/img/' + d.identifier; im.alt = '';
  const m = E('button', 'meta'); m.append(E('b', '', join(d.title)), E('span', '', join(d.creator) || 'Unknown artist'));
  m.onclick = () => loadItem(d.identifier, join(d.creator));
  r.append(im, m); return r;
}

async function go() {
  if (!query) return;
  S.q = query; save(); status = 'Searching...'; results = []; view();
  try {
    if (src === 'yt') {
      const d = await (await fetch('/api/search?q=' + encodeURIComponent(query))).json();
      if (d.error) throw 0;
      results = d.map(x => ({ id: 'y' + x.id, title: x.title, artist: x.artist, art: 'https://i.ytimg.com/vi/' + x.id + '/mqdefault.jpg', url: '/api/stream?id=' + x.id, dl: true, yt: x.id }));
    } else if (src === 'itunes') {
      const d = await (await fetch('https://itunes.apple.com/search?media=music&entity=song&limit=30&term=' + encodeURIComponent(query))).json();
      results = d.results.filter(x => x.previewUrl).map(x => ({
        id: 'i' + x.trackId, title: x.trackName, artist: x.artistName,
        art: (x.artworkUrl100 || '').replace('100x100', '300x300'), url: x.previewUrl, dl: false
      }));
    } else {
      const p = new URLSearchParams({ q: '(' + query + ') AND mediatype:audio' + (src === 'book' ? ' AND collection:librivoxaudio' : ''), rows: 25, output: 'json' });
      ['identifier', 'title', 'creator'].forEach(f => p.append('fl[]', f));
      p.append('sort[]', 'downloads desc');
      results = (await (await fetch('https://archive.org/advancedsearch.php?' + p)).json()).response.docs;
    }
    status = 'No results. Try other words.';
  } catch (e) { status = 'Search failed. Check your connection and try again.'; }
  view();
}

async function loadItem(id, artist) {
  try {
    toast('Loading...');
    const d = await (await fetch('https://archive.org/metadata/' + id)).json();
    let fl = [];
    for (const f of ['VBR MP3', '128Kbps MP3', '64Kbps MP3', 'MP3', 'Ogg Vorbis']) {
      fl = (d.files || []).filter(x => x.format === f); if (fl.length) break;
    }
    if (!fl.length) return toast('No playable audio here');
    fl.sort((x, y) => x.name.localeCompare(y.name, undefined, { numeric: true }));
    const by = join((d.metadata || {}).creator) || artist;
    playList(fl.map(f => ({
      id: id + '/' + f.name, title: f.title || f.name.replace(/^.*\//, '').replace(/\.[^.]+$/, ''), artist: by,
      art: 'https://archive.org/services/img/' + id, dl: true, file: f.name.replace(/^.*\//, ''),
      url: 'https://archive.org/download/' + id + '/' + f.name.split('/').map(encodeURIComponent).join('/')
    })), 0);
  } catch (e) { toast('Could not load this item'); }
}

function libView() {
  const v = $('#view'); v.replaceChildren(E('h1', '', 'Your Library'));
  const who = E('div', 'chips'), sw = E('button', 'chip', 'ID: ' + uid + '  (switch)'); sw.onclick = logout; who.append(sw); v.append(who);
  const mk = (label, n, key) => {
    const r = E('div', 'row'), m = E('button', 'meta');
    m.append(E('b', '', label), E('span', '', n + ' songs')); m.onclick = () => { openList = key; view(); };
    r.append(E('div', 'ph'), m); v.append(r);
  };
  mk('Liked Songs', S.liked.length, '*liked');
  mk('Recently Played', S.recent.length, '*recent');
  Object.keys(S.lists).forEach(n => mk(n, S.lists[n].length, n));
  const b = E('button', 'chip', '+ New playlist'); b.onclick = newList; v.append(b);
}
// Android WebView ignores prompt()/confirm(), so the page draws its own
function ask(title, input) {
  return new Promise(res => {
    const s = $('#sheet'), b = $('#box'), f = E('input'); b.replaceChildren(E('b', '', title));
    if (input) { f.type = 'text'; b.append(f); }
    [['OK', () => input ? f.value.trim() : true], ['Cancel', () => null]].forEach(([n, val]) => {
      const x = E('button', '', n); x.onclick = () => { s.hidden = true; res(val()); }; b.append(x);
    });
    s.hidden = false;
  });
}
async function newList() {
  const n = await ask('Playlist name', true);
  if (!n || S.lists[n]) return null;
  S.lists[n] = []; save(); view(); return n;
}
const curList = () => openList === '*liked' ? S.liked : openList === '*recent' ? S.recent : (S.lists[openList] || []);
function listView() {
  const v = $('#view'), L = curList();
  const bk = E('button', 'chip', 'Back'); bk.onclick = () => { openList = null; view(); };
  v.replaceChildren(bk, E('h1', '', openList === '*liked' ? 'Liked Songs' : openList === '*recent' ? 'Recently Played' : openList));
  const c = E('div', 'chips');
  const pl = E('button', 'chip on', 'Play'); pl.onclick = () => playList(L, 0);
  const sh = E('button', 'chip', 'Shuffle'); sh.onclick = () => { shuf = true; playList(L, Math.floor(Math.random() * L.length)); };
  c.append(pl, sh);
  if (openList[0] !== '*') {
    const d = E('button', 'chip', 'Delete');
    d.onclick = async () => { if (await ask('Delete this playlist?')) { delete S.lists[openList]; openList = null; save(); view(); } };
    c.append(d);
  }
  v.append(c);
  if (!L.length) v.append(E('p', 'm', 'Nothing here yet. Use the + button on a song to add it.'));
  L.forEach((t, k) => v.append(row(t, L, k, true)));
}

function sheet(t) {
  const s = $('#sheet'), b = $('#box'); b.replaceChildren(E('b', '', 'Add to playlist'));
  const add = n => { const L = S.lists[n]; if (!L.some(x => x.id === t.id)) L.push(t); save(); s.hidden = true; toast('Added to ' + n); };
  Object.keys(S.lists).forEach(n => { const x = E('button', '', n); x.onclick = () => add(n); b.append(x); });
  const nw = E('button', '', '+ New playlist'); nw.onclick = async () => { const n = await newList(); if (n) add(n); };
  b.append(nw); s.hidden = false;
}
$('#sheet').onclick = e => { if (e.target.id === 'sheet') e.target.hidden = true; };

/* ---------- player ---------- */
const liked = t => S.liked.some(x => x.id === t.id);
function playList(L, k) { if (!L.length) return; Q = L.slice(); play(k); }
function play(k, go = true) {
  snap(); live = false; i = k; const t = Q[i];
  a.src = t.url; a.loop = rep === 2; a.playbackRate = SP[si];
  const p = S.prog[t.id] || 0; a.onloadedmetadata = () => { if (p > 5 && p < a.duration - 2) a.currentTime = p; a.onloadedmetadata = null; };
  if (go) { a.play().catch(() => {}); recent(t); }
  save(); ui();
  if ('mediaSession' in navigator) {
    navigator.mediaSession.metadata = new MediaMetadata({ title: t.title, artist: t.artist, artwork: t.art ? [{ src: t.art }] : [] });
    navigator.mediaSession.setActionHandler('nexttrack', next);
    navigator.mediaSession.setActionHandler('previoustrack', prev);
  }
}
function ui() {
  const t = Q[i]; if (!t) return;
  $('#mini').hidden = false;
  $('#mt').textContent = $('#ft').textContent = t.title;
  $('#ma').textContent = $('#fa').textContent = t.artist;
  ['#mi', '#fart'].forEach(s => { $(s).src = t.art || ''; $(s).style.visibility = t.art ? 'visible' : 'hidden'; });
  $('#lk').textContent = liked(t) ? '♥' : '♡'; $('#lk').classList.toggle('on', liked(t));
  $('#dl').hidden = !t.dl;
  const q = $('#fq'); q.replaceChildren();
  Q.forEach((x, k) => { const b = E('button', 'qi' + (k === i ? ' on' : ''), x.title); b.onclick = () => play(k); q.append(b); });
}
function next() {
  if (!Q.length) return;
  if (shuf && Q.length > 1) { let k; do k = Math.floor(Math.random() * Q.length); while (k === i); play(k); }
  else if (i < Q.length - 1) play(i + 1);
  else if (rep === 1) play(0);
}
function prev() { if (a.currentTime > 3 || i < 1) a.currentTime = 0; else play(i - 1); }
const toggle = () => { if (a.src) a.paused ? a.play() : a.pause(); };

$('#mpp').onclick = e => { e.stopPropagation(); toggle(); };
$('#fpp').onclick = toggle;
$('#mini').onclick = () => $('#full').hidden = false;
$('#fx').onclick = () => $('#full').hidden = true;
$('#nx').onclick = next; $('#pv').onclick = prev;
$('#bk').onclick = () => a.currentTime = Math.max(0, a.currentTime - 15);
$('#ff').onclick = () => a.currentTime = Math.min(a.duration || 0, a.currentTime + 15);
$('#sf').onclick = () => { shuf = !shuf; $('#sf').classList.toggle('on', shuf); };
$('#rp').onclick = () => {
  rep = (rep + 1) % 3; a.loop = rep === 2;
  $('#rp').textContent = rep === 2 ? '🔂' : '🔁'; $('#rp').classList.toggle('on', rep > 0);
};
$('#sp').onclick = () => { si = (si + 1) % SP.length; a.playbackRate = SP[si]; $('#sp').textContent = SP[si] + 'x'; };
$('#lk').onclick = () => {
  const t = Q[i]; if (!t) return;
  liked(t) ? S.liked = S.liked.filter(x => x.id !== t.id) : S.liked.push(t);
  save(); ui(); if (tab === 'lib') view();
};
$('#ad').onclick = () => { if (Q[i]) sheet(Q[i]); };
$('#seek').oninput = e => { if (a.duration) a.currentTime = a.duration * e.target.value / 1000; };
a.onplay = () => { live = true; $('#mpp').textContent = $('#fpp').textContent = '⏸'; };
a.onpause = () => { $('#mpp').textContent = $('#fpp').textContent = '▶'; save(); };
a.onended = () => { save(); next(); };
a.ontimeupdate = () => {
  $('#cur').textContent = fmt(a.currentTime); $('#dur').textContent = fmt(a.duration);
  if (a.duration) $('#seek').value = a.currentTime / a.duration * 1000;
  save(false);
};
$('#dl').onclick = async () => {
  const t = Q[i]; if (!t || !t.dl) return;
  if (t.yt) return ytMenu(t);
  toast('Downloading...');
  try {
    const d = await (await fetch('/api/save?url=' + encodeURIComponent(t.url) + '&name=' + encodeURIComponent(t.file))).json();
    toast(d.error ? 'Download failed' : 'Saved in ' + d.folder);
  } catch (e) { toast('Download failed'); }
};

function ytMenu(t) {
  const s = $('#sheet'), b = $('#box'); b.replaceChildren(E('b', '', 'Download'));
  [['audio', '320', 'MP3 320 kbps'], ['audio', '192', 'MP3 192 kbps'], ['audio', '128', 'MP3 128 kbps'], ['audio', 'original', 'Audio, original quality'],
   ['video', 'best', 'Video, best quality'], ['video', '720', 'Video 720p'], ['video', '480', 'Video 480p']].forEach(([k, q, n]) => {
    const x = E('button', '', n);
    x.onclick = async () => {
      s.hidden = true; toast('Downloading...');
      try {
        const d = await (await fetch('/api/download?id=' + t.yt + '&kind=' + k + '&q=' + q)).json();
        toast(d.error ? 'Download failed' : 'Saved in ' + d.folder);
      } catch (e) { toast('Download failed'); }
    };
    b.append(x);
  });
  s.hidden = false;
}

/* ---------- ID + saved progress ---------- */
function recent(t) { S.recent = [t].concat((S.recent || []).filter(x => x.id !== t.id)).slice(0, 30); }
async function login(id) {
  id = id.trim().toLowerCase();
  if (!/^[a-z0-9_-]{3,32}$/.test(id)) { $('#err').textContent = 'Use 3 to 32 letters, numbers, _ or -.'; return; }
  try {
    const d = await (await fetch('/api/progress?uid=' + id)).json();
    if (d.error) throw 0;
    S = Object.assign(fresh(), d);
  } catch (e) { $('#err').textContent = 'Could not reach the server. Run tunebox.py first.'; return; }
  uid = id; $('#err').textContent = ''; $('#login').hidden = true;
  try { localStorage.tbid = id; } catch (e) {}
  query = S.q || ''; results = []; tab = 'search'; openList = null; view();
  if (S.track) { Q = [S.track]; play(0, false); }
  if (query) go();
}
function logout() {
  save(); const old = uid; uid = ''; a.pause(); a.removeAttribute('src'); a.load();
  Q = []; i = -1; live = false; S = fresh(); results = []; query = ''; openList = null;
  $('#mini').hidden = true; $('#full').hidden = true; $('#login').hidden = false; $('#uid').value = old;
  try { localStorage.removeItem('tbid'); } catch (e) {}
}
$('#ok').onclick = () => login($('#uid').value);
$('#uid').onkeydown = e => { if (e.key === 'Enter') login(e.target.value); };
document.addEventListener('visibilitychange', () => { if (document.hidden) save(); });
addEventListener('pagehide', () => save());
try { const id = localStorage.tbid; if (id) { $('#uid').value = id; login(id); } } catch (e) {}

view();
</script>
</body>
</html>
"""


# ---------- web app: Tunebox UI served locally, powered by the functions above ----------
ID_RE = re.compile(r"^[\w-]{11}$")
VIDEO_Q = {"best", "1080", "720", "480", "360"}
AUDIO_Q = {"320", "192", "128", "original"}
STREAM_CACHE = {}  # video id -> (direct audio url, expiry time)
UID_RE = re.compile(r"^[a-z0-9_-]{3,32}$")
DATA_DIR = os.path.join(os.getcwd(), "data")  # saved progress, one file per ID


def stream_url(vid):
    hit = STREAM_CACHE.get(vid)
    if hit and hit[1] > time.time():
        return hit[0]
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True,
            "format": "bestaudio[ext=m4a]/bestaudio/best"}
    with yt_dlp.YoutubeDL(opts) as ydl:
        url = ydl.extract_info("https://www.youtube.com/watch?v=" + vid, download=False)["url"]
    STREAM_CACHE[vid] = (url, time.time() + 1800)
    return url


def web_search(q):
    if is_url(q):
        info = get_info(q if q.lower().startswith("http") else "https://" + q)
        entries = [info] if info.get("extractor_key") == "Youtube" else []
    else:
        entries = search(q, 20)
    return [
        {"id": e["id"], "title": e.get("title") or "Unknown title",
         "artist": e.get("channel") or e.get("uploader") or "YouTube"}
        for e in entries if ID_RE.match(str(e.get("id", "")))
    ]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, body, ctype="application/json", headers=None):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        # Only this page itself may use the local server (blocks other websites)
        return self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost") \
            and self.headers.get("Sec-Fetch-Site") in (None, "same-origin", "none")

    def do_POST(self):
        u = urlparse(self.path)
        uid = parse_qs(u.query).get("uid", [""])[0]
        try:
            if not self.allowed() or u.path != "/api/progress" or not UID_RE.match(uid):
                return self.reply(403, {"error": "forbidden"})
            n = int(self.headers.get("Content-Length", 0))
            if n > 2000000:
                return self.reply(413, {"error": "too large"})
            data = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(data, dict):
                return self.reply(400, {"error": "bad data"})
            os.makedirs(DATA_DIR, exist_ok=True)
            path = os.path.join(DATA_DIR, uid + ".json")
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(data, f)
            os.replace(path + ".tmp", path)
            self.reply(200, {"ok": True})
        except Exception as err:
            self.reply(500, {"error": str(err)})

    def do_GET(self):
        if not self.allowed():
            return self.reply(403, {"error": "forbidden"})
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path == "/":
                return self.reply(200, HTML.encode(), "text/html; charset=utf-8")
            if u.path == "/api/search":
                return self.reply(200, web_search(q.get("q", "").strip()))
            if u.path == "/api/progress":
                uid = q.get("uid", "")
                if not UID_RE.match(uid):
                    return self.reply(400, {"error": "bad id"})
                path = os.path.join(DATA_DIR, uid + ".json")
                if not os.path.exists(path):
                    return self.reply(200, {})
                with open(path, encoding="utf-8") as f:
                    return self.reply(200, json.load(f))
            if u.path == "/api/save":
                url = q.get("url", "")
                name = re.sub(r'[\\/:*?"<>|]', "_", q.get("name", ""))[-80:]
                if not url.startswith("https://archive.org/download/") or not name:
                    return self.reply(400, {"error": "bad request"})
                os.makedirs(OUT_DIR, exist_ok=True)
                with urlopen(url, timeout=60) as r, open(os.path.join(OUT_DIR, name), "wb") as f:
                    shutil.copyfileobj(r, f)
                return self.reply(200, {"folder": OUT_DIR})
            vid = q.get("id", "")
            if u.path in ("/api/stream", "/api/download") and not ID_RE.match(vid):
                return self.reply(400, {"error": "bad id"})
            if u.path == "/api/stream":
                return self.reply(302, b"", headers={"Location": stream_url(vid)})
            if u.path == "/api/download":
                kind, quality = q.get("kind"), q.get("q")
                if kind not in ("audio", "video") or quality not in (AUDIO_Q if kind == "audio" else VIDEO_Q):
                    return self.reply(400, {"error": "bad options"})
                download("https://www.youtube.com/watch?v=" + vid, kind, quality)
                return self.reply(200, {"folder": OUT_DIR})
            self.reply(404, {"error": "not found"})
        except Exception as err:
            self.reply(500, {"error": str(err)})


def serve(port):
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}"
    print(f"Tunebox is running at {url}  (Ctrl+C to stop)")
    print(f"Downloads are saved in: {OUT_DIR}")
    print(f"Saved progress is in: {DATA_DIR}")
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    if "--cli" in sys.argv:
        main()
    else:
        serve(int(os.environ.get("PORT", 8000)))
