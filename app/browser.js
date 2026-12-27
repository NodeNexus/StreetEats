// Stands in for the server of StreetEats. Links and forms go to the program itself, which runs in python.js.
// Every answer is a complete page. It is loaded in a second frame behind the first one, so nothing flickers.
const note = document.querySelector('#note');
let frame = document.querySelector('iframe');
let path = '/', worker = null, asked = null, again = null, ready = false;

function say(text, retry) {
  note.hidden = !text;
  note.className = text && !retry && !ready ? 'busy' : '';
  note.textContent = text;
  if (retry) note.append(Object.assign(document.createElement('button'), { textContent: 'Try again', onclick: retry }));
}

/** Loads Python and the program. It happens once, at the first sign that somebody wants to use it. */
function wake() {
  if (worker) return;
  worker = new Worker('python.js', { type: 'module' });
  worker.onmessage = ({ data }) => {
    if (data.ready) ready = true;
    else if (data.percent) note.style.setProperty('--done', `${data.percent}%`);
    else if (data.failed) stop(data.failed);
    else asked?.done(data);
  };
  worker.onerror = (event) => stop(event.message);
}
function stop(reason) {
  console.warn('StreetEats could not be loaded:', reason);
  worker?.terminate();
  worker = null;
  ready = false;
  asked?.fail(new Error(reason));
}

async function go(request, record = true) {
  if (asked) return;
  again = () => go(request, record);
  const waiting = [setTimeout(() => say(ready ? 'One moment …' : 'The program starts in your browser. This takes a few seconds, but only the first time.'), 350),
    setTimeout(() => { if (!ready) say('Still loading. It is about 7 MB, and the connection seems to be slow.'); }, 15_000)];
  try {
    const answer = await new Promise((done, fail) => {
      asked = { done, fail };
      wake();
      worker.postMessage({ ...request, from: path });
    });
    await show(answer);
    const place = `#${answer.path}`;
    history[record && answer.path !== path ? 'pushState' : 'replaceState'](null, '', place);
    path = answer.path;
    say('');
  } catch {
    say('The program could not be loaded. Please check the connection.', () => { say(''); again(); });
    frame.contentWindow.dispatchEvent(new Event('pageshow')); // the form may be sent once more
  } finally {
    waiting.forEach(clearTimeout);
    asked = null;
  }
}

function show({ html, item }) {
  const next = Object.assign(document.createElement('iframe'), { className: 'next', title: 'StreetEats', srcdoc: html });
  return new Promise((done) => {
    next.addEventListener('load', () => {
      const focused = document.activeElement === frame;
      listen(next);
      if (item) next.contentWindow.location.replace(`about:srcdoc#${item}`);
      next.className = '';
      frame.remove();
      frame = next;
      if (focused) next.contentWindow.focus();
      done();
    }, { once: true });
    frame.after(next);
  });
}

/** Everything that would leave the page goes to the program instead. */
function listen(shown) {
  const page = shown.contentDocument;
  document.title = page.title;
  page.addEventListener('click', (event) => {
    const link = event.target.closest('a[href]'), to = link?.getAttribute('href');
    if (!link || event.defaultPrevented || event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    if (to.startsWith('./#/')) {
      event.preventDefault();
      go({ method: 'GET', path: to.slice(3) });
    } else if (to.startsWith('#')) {
      event.preventDefault();
      const target = page.getElementById(to.slice(1));
      target.tabIndex = -1;
      target.focus();
    } else if (to.startsWith('http')) link.target = '_blank';
  });
  page.addEventListener('submit', (event) => {
    if (event.defaultPrevented) return;
    event.preventDefault();
    const form = event.target, button = event.submitter, to = form.getAttribute('action')?.slice(3) ?? path;
    const fields = [...new FormData(form)].map(([name, value]) => [name, String(value)]);
    if (button?.name) fields.push([button.name, button.value]);
    if (form.method === 'post') go({ method: 'POST', path: to, fields });
    else go({ method: 'GET', path: `${to.split('?')[0]}?${new URLSearchParams(fields)}` });
  });
  page.addEventListener('pointermove', (event) => { if (event.pointerType === 'mouse') wake(); }, { once: true });
}

const wanted = () => decodeURI(location.hash.slice(1)) || '/';
window.addEventListener('popstate', () => { if (wanted() !== path) go({ method: 'GET', path: wanted() }, false); });

if (frame.contentDocument?.readyState === 'complete' && frame.contentDocument.querySelector('main')) listen(frame);
else frame.addEventListener('load', () => listen(frame), { once: true });
if (wanted() !== '/') go({ method: 'GET', path: wanted() }, false);
else if (window === window.top) wake();
