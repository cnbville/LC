// Minimal service worker so the app can be installed on a phone home screen.
// It caches the shell only; lessons always need the server.
const SHELL = "polyglot-shell-v18";
const FILES = ["/", "/static/app.css", "/static/vendor/showtime.css", "/static/fonts/archivo.css", "/static/app.js", "/static/story.js", "/static/grammar.js", "/static/path.js", "/static/course.js", "/static/finish.js", "/static/week.js", "/static/read.js", "/static/write.js", "/static/manifest.webmanifest", "/static/icon.svg"];
self.addEventListener("install", (e) => e.waitUntil(caches.open(SHELL).then((c) => c.addAll(FILES))));
self.addEventListener("activate", (e) =>
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== SHELL).map((k) => caches.delete(k)))))
);
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (url.pathname.startsWith("/api/")) return; // never cache lessons
  e.respondWith(fetch(e.request).catch(() => caches.match(e.request)));
});
