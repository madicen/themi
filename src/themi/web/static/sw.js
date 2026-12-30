// AP8a: the website's service worker. It keeps no page and nobody's data on the phone. When
// Themi can't be reached it says so, in place of the browser's own error. The wall has its own
// worker (/wall), and this one leaves the wall alone.
"use strict";
var AWAY = '<!doctype html><html lang="en"><meta charset="utf-8">' +
  '<meta name="viewport" content="width=device-width, initial-scale=1"><title>Themi</title>' +
  "<style>body{font:1.1rem/1.5 system-ui,sans-serif;margin:20vh auto;max-width:22rem;padding:0 1.5rem;" +
  "text-align:center;color:#22302e;background:#fff}a{display:inline-block;margin-top:1rem;padding:.7rem 1.4rem;" +
  "border-radius:8px;background:#3d6f6a;color:#fff;text-decoration:none}" +
  "@media(prefers-color-scheme:dark){body{color:#e8ece6;background:#111317}}</style>" +
  "<h1>Can't reach Themi</h1><p>Check your connection, or try again in a minute.</p>" +
  '<a href="">Try again</a></html>';

self.addEventListener("install", function () { self.skipWaiting(); });
self.addEventListener("activate", function (event) { event.waitUntil(self.clients.claim()); });

self.addEventListener("fetch", function (event) {
  var request = event.request;
  if (request.method !== "GET" || request.mode !== "navigate") return;
  if (/^\/wall(\/|$)/.test(new URL(request.url).pathname)) return;
  event.respondWith(fetch(request).catch(function () {
    return new Response(AWAY, { status: 503, headers: { "Content-Type": "text/html; charset=utf-8" } });
  }));
});
