"""Installable owner app (F-053): a web app manifest, a small service worker and icons, so the owner screen can be added to a phone's home screen and shows a clear
offline page instead of a browser error.

Deliberately NOT done: caching signed-in pages for offline reading. Owner pages hold receivables and buyers' details; a service worker cache on a shared or lost
phone would keep them after sign-out. The worker caches only the static offline page and icons and never an authenticated response. Push notifications and
voice notes are not built.
"""
from __future__ import annotations

import base64
import hashlib
import json
import struct
import zlib
from typing import Dict

from .theme import COLORS

THEME = COLORS["brand"][0]
VERSION = "2"
SHELL = ["/app/offline", "/app/icon-192.png", "/app/icon-512.png"]

MANIFEST = {"name": "DueClock", "short_name": "DueClock", "description": "Collect what you are owed, on time.", "start_url": "/app?source=pwa", "scope": "/app", "display": "standalone", "orientation": "portrait",
            "background_color": COLORS["bg"][0], "theme_color": THEME, "lang": "en",
            "icons": [{"src": "/app/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"}, {"src": "/app/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
                      {"src": "/app/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}]}

REGISTER_JS = """if('serviceWorker' in navigator){window.addEventListener('load',function(){navigator.serviceWorker.register('/app/sw.js',{scope:'/app'}).catch(function(){});});}
(function(){
var KEY='dc-form';
function fields(f){return Array.prototype.filter.call(f.elements,function(x){return x.name&&['hidden','password','file','submit','button'].indexOf(x.type)<0;});}
addEventListener('submit',function(e){var f=e.target;if(f.method!=='post')return;if(f.getAttribute('aria-busy')){e.preventDefault();return;}f.setAttribute('aria-busy','true');setTimeout(function(){f.removeAttribute('aria-busy');},8000);
try{sessionStorage.setItem(KEY,JSON.stringify({p:location.pathname,a:f.getAttribute('action'),v:fields(f).map(function(x){return [x.name,x.value,x.checked];})}));}catch(err){}});
addEventListener('DOMContentLoaded',function(){var s=null;try{s=JSON.parse(sessionStorage.getItem(KEY));sessionStorage.removeItem(KEY);}catch(err){}
var box=document.querySelector('.flash.err[role=alert]');if(!box)return;var f=document.querySelector('[aria-invalid=true][autofocus]');if(f){f.focus();}else{box.tabIndex=-1;box.focus();}if(!s||s.p!==location.pathname)return;
Array.prototype.forEach.call(document.forms,function(f){if(f.getAttribute('action')!==s.a)return;var list=fields(f);s.v.forEach(function(p,i){var x=list[i];if(!x||x.name!==p[0])return;if(x.type==='checkbox'||x.type==='radio')x.checked=p[2];else x.value=p[1];});});});
addEventListener('DOMContentLoaded',function(){var m=document.querySelector('meta[name=dc-idle]'),n=m?Number(m.content):0,x=document.getElementById('main');if(n<=2||!x)return;
setTimeout(function(){var d=document.createElement('div');d.className='flash err';d.setAttribute('role','alert');d.textContent='You will be signed out in 2 minutes. ';var a=document.createElement('a');a.href='/app';a.target='_blank';a.rel='noopener';a.textContent='Stay signed in (opens a new tab)';a.addEventListener('click',function(){d.remove();});d.appendChild(a);x.insertBefore(d,x.firstChild);d.scrollIntoView();},(n-2)*60000);});
})();
"""

SW_JS = f"""// DueClock service worker v{VERSION}: offline page and icons only. Signed-in pages are never cached.
const CACHE = 'dueclock-shell-v{VERSION}';
const SHELL = {json.dumps(SHELL)};
self.addEventListener('install', function(e) {{ e.waitUntil(caches.open(CACHE).then(function(c) {{ return c.addAll(SHELL); }}).then(function() {{ return self.skipWaiting(); }})); }});
self.addEventListener('activate', function(e) {{ e.waitUntil(caches.keys().then(function(ks) {{ return Promise.all(ks.filter(function(k) {{ return k !== CACHE; }}).map(function(k) {{ return caches.delete(k); }})); }}).then(function() {{ return self.clients.claim(); }})); }});
self.addEventListener('fetch', function(e) {{
  var r = e.request;
  if (r.method !== 'GET') return;
  var u = new URL(r.url);
  if (u.origin !== self.location.origin) return;
  if (SHELL.indexOf(u.pathname) >= 0) {{ e.respondWith(caches.match(r).then(function(h) {{ return h || fetch(r); }})); return; }}
  if (r.mode === 'navigate' && u.pathname.indexOf('/app') === 0) {{ e.respondWith(fetch(r).catch(function() {{ return caches.match('/app/offline'); }})); }}
}});
"""

OFFLINE_HTML = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="icon" href="/app/icon-192.png"><title>Offline - DueClock</title>'
                '<style>:root{color-scheme:light dark}body{font:100%/1.5 system-ui,sans-serif;margin:0}main{max-width:32rem;margin:0 auto;padding:1rem}.skip{position:absolute;left:-999px}.skip:focus{left:8px;top:8px}</style></head>'
                '<body><a href="#m" class="skip">Skip to the content</a><main id="m"><h1>You are offline</h1><p>DueClock shows your invoices only when you are connected, so that nothing about your buyers stays on this phone. '
                'Reconnect and <a href="/app">try again</a>.</p></main></body></html>')


def _chunk(kind: bytes, data: bytes) -> bytes:
    c = struct.pack(">I", len(data)) + kind + data
    return c + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def icon_png(size: int) -> bytes:
    """A plain app icon drawn in code: a rounded square in the brand blue with a white clock face (ring and two hands). No image files to ship or review."""
    bg, fg = (11, 58, 111), (255, 255, 255)
    cx = cy = size / 2
    r_out, r_in = size * 0.34, size * 0.27
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            dx, dy = x + 0.5 - cx, y + 0.5 - cy
            d2 = dx * dx + dy * dy
            ring = r_in * r_in <= d2 <= r_out * r_out
            hand_v = abs(dx) <= size * 0.018 and -r_in * 0.8 <= dy <= 0
            hand_h = abs(dy) <= size * 0.018 and 0 <= dx <= r_in * 0.6
            row += bytes(fg if (ring or hand_v or hand_h) else bg)
        rows.append(bytes(row))
    raw = zlib.compress(b"".join(rows), 9)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)) + _chunk(b"IDAT", raw) + _chunk(b"IEND", b"")


def _offline_csp() -> str:
    style = OFFLINE_HTML.split("<style>", 1)[1].split("</style>", 1)[0]
    digest = base64.b64encode(hashlib.sha256(style.encode()).digest()).decode()
    return f"default-src 'none'; style-src 'sha256-{digest}'; img-src 'self'; base-uri 'none'; frame-ancestors 'none'"


def assets() -> Dict[str, tuple]:
    """path -> (bytes or str, content type, extra headers)"""
    return {"/app/manifest.webmanifest": (json.dumps(MANIFEST), "application/manifest+json", {}), "/app/pwa.js": (REGISTER_JS, "application/javascript", {}),
            "/app/sw.js": (SW_JS, "application/javascript", {"Service-Worker-Allowed": "/app", "Cache-Control": "no-cache"}), "/app/offline": (OFFLINE_HTML, "text/html; charset=utf-8", {"Content-Security-Policy": _offline_csp()}),
            "/app/icon-192.png": (icon_png(192), "image/png", {}), "/app/icon-512.png": (icon_png(512), "image/png", {})}
