// One lasting connection for all open pages of a browser. A browser allows six connections to one address: with one for each page the seventh page would never load.
// This runs as a shared worker. It passes on what the server says, word for word, and keeps nothing but the newest picture for a page that comes later.
const pages = new Set(); let source = null, newest = null, heard = 0;
const tell = (kind, data) => { for (const p of pages) p.postMessage({ kind, data }); };
function connect() {
  source?.close(); heard = Date.now(); source = new EventSource('/live');
  source.addEventListener('picture', e => { heard = Date.now(); newest = e.data; tell('picture', e.data); });
  source.addEventListener('alive', e => { heard = Date.now(); tell('alive', e.data); });
  // The browser tries again by itself, but it gives up for good after an answer that is no stream. An old picture is not handed out as the newest meanwhile.
  const mine = source; source.onerror = () => { newest = null; tell('lost'); if (mine.readyState === EventSource.CLOSED) setTimeout(() => { if (source === mine) connect(); }, 2000); };
}
onconnect = e => {
  const p = e.ports[0]; pages.add(p); if (newest) p.postMessage({ kind: 'picture', data: newest });
  p.onmessage = m => { if (m.data === 'bye') { pages.delete(p); if (!pages.size) { source?.close(); source = newest = null; } } else if (!source || Date.now() - heard > 14_000) connect(); };   // several pages can ask at the same moment
  if (!source) connect();
};
