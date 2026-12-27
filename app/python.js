// Runs StreetEats itself: its Python code, Flask and SQLite, in a worker, so that the page stays quick meanwhile.
const PLACES = ['https://cdn.jsdelivr.net/npm/pyodide@314.0.8/', 'https://unpkg.com/pyodide@314.0.8/'];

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

async function get(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${url}: ${response.status}`);
  return response.arrayBuffer();
}

/** Both places have the same Python. The one that is quicker with a small file gets the job, the other one steps in if it fails. */
async function anyPython() {
  const load = async (indexURL) => (await import(`${indexURL}pyodide.mjs`)).loadPyodide({ indexURL });
  const first = await Promise.any(PLACES.map((place) => get(`${place}pyodide-lock.json`).then(() => place)));
  return load(first).catch(() => load(PLACES.find((place) => place !== first)));
}

async function start() {
  const [python, program] = await Promise.all([anyPython(), get('program.tar.xz')]);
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
