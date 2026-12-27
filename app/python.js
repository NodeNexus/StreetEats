// Runs StreetEats itself: its Python code, Flask and SQLite, in a worker, so that the page stays quick meanwhile.
const PLACES = ['https://cdn.jsdelivr.net/npm/pyodide@314.0.8/', 'https://unpkg.com/pyodide@314.0.8/'];
const PROGRAM = 'program-242a43581e.tar.xz', MIRROR = 'https://cdn.jsdelivr.net/gh/NodeNexus/StreetEats@gh-pages/app/';
const BYTES = 14193794; // of everything that is loaded, unpacked

const START = `
import hashlib, re, sys
from urllib.parse import urlsplit

sys.path.insert(0, "/program")
# The Python of the browser has no scrypt. Accounts exist only in this window, so a plain hash is enough here.
hashlib.scrypt = lambda password, *, salt, n, r, p, maxmem=0, dklen=64: hashlib.blake2b(salt + password, digest_size=dklen).digest()

from werkzeug.datastructures import MultiDict
from streeteats import create_app

visitor = create_app("/market", made_up=True).test_client()

def for_the_browser(page):
    """Pictures and styles are files next to this page. Links stay readable, so they also work in a new tab."""
    page = re.sub(r'((?:href|src)=")/static/', r"\\1static/", page)
    return re.sub(r'((?:href|action)=")/(?!/)', r"\\1./#/", page)

def answer(method, path, fields, came_from):
    page = visitor.open(path, method=method, data=MultiDict(fields.to_py()) if fields else None, follow_redirects=True,
                        headers={"Referer": "http://localhost" + came_from, "Sec-Fetch-Site": "same-origin"})
    item = urlsplit(page.history[-1].location).fragment if page.history else ""
    return [page.request.full_path.rstrip("?"), item, for_the_browser(page.text)]

answer
`;

// Tells the page how much has arrived. Python loads its own files with the same function.
const load = self.fetch.bind(self);
let arrived = 0, told = 0;
self.fetch = async (...request) => {
  const response = await load(...request);
  const count = new TransformStream({ transform(piece, out) {
    arrived += piece.byteLength;
    const percent = Math.min(99, Math.floor(100 * arrived / BYTES));
    if (percent > told) postMessage({ percent: told = percent });
    out.enqueue(piece);
  } });
  return new Response(response.body?.pipeThrough(count), response);
};

/** Asks for the same file at several addresses, each one a little later than the one before. The first answer counts. */
async function first(urls, pause) {
  const over = new AbortController();
  try {
    return await Promise.any(urls.map(async (url, i) => {
      await new Promise((done) => setTimeout(done, i * pause));
      const response = await fetch(url, { signal: over.signal });
      if (!response.ok) throw new Error(`${url}: ${response.status}`);
      return { url, content: await response.arrayBuffer() };
    }));
  } finally {
    over.abort();
  }
}

/** Both places have the same Python. The one that is quicker with the first file gets the job, the other one steps in if it fails. */
async function anyPython() {
  const from = async (indexURL) => (await import(`${indexURL}pyodide.mjs`)).loadPyodide({ indexURL });
  const { url } = await first(PLACES.map((place) => `${place}pyodide.asm.mjs`), 0);
  return from(PLACES.find((place) => url.startsWith(place))).catch(() => from(PLACES.find((place) => !url.startsWith(place))));
}

async function start() {
  const [python, { content: program }] = await Promise.all([anyPython(), first([PROGRAM, MIRROR + PROGRAM], 2000)]);
  python.unpackArchive(program, 'xztar', { extractDir: '/program' });
  const answer = python.runPython(START);
  postMessage({ ready: true });
  return answer;
}

const program = start();
program.catch((error) => postMessage({ failed: String(error) }));
onmessage = async ({ data: { method, path, fields, from } }) => {
  const answer = await program;
  try {
    const found = answer(method, path, fields, from);
    const [place, item, html] = found.toJs();
    found.destroy();
    postMessage({ path: place, item, html });
  } catch (error) {
    postMessage({ failed: String(error) });
  }
};
