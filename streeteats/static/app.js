// Everything works without this file. It adds the numbers in the chart, the sum while ordering and a few conveniences.
'use strict';

// two quick taps must not send a form twice
for (const form of document.querySelectorAll('form[method=post]')) {
  form.addEventListener('submit', (event) => {
    if (form.dataset.sent) event.preventDefault();
    form.dataset.sent = '1';
  });
}
window.addEventListener('pageshow', () => document.querySelectorAll('[data-sent]').forEach((form) => delete form.dataset.sent));

// choosing with a finger or the mouse is enough; with the keyboard people press the button, because every arrow key changes the choice
for (const select of document.querySelectorAll('select[data-submit]')) {
  let pointer = false;
  select.addEventListener('pointerdown', () => { pointer = true; });
  select.addEventListener('keydown', () => { pointer = false; });
  select.addEventListener('change', () => { if (pointer) select.form.requestSubmit(); });
}

const rupees = (value) => value.toLocaleString('en-IN', { style: 'currency', currency: 'INR', minimumFractionDigits: Number.isInteger(value) ? 0 : 2, maximumFractionDigits: 2 });

for (const form of document.querySelectorAll('form[data-order]')) {
  const total = form.querySelector('.total');
  const add = () => {
    const paise = [...form.querySelectorAll('[data-price]')].reduce((sum, field) => sum + (parseFloat(field.value.replace(',', '.')) || 0) * Number(field.dataset.price) * 100, 0);
    const goods = Math.round(paise) / 100;
    const missing = Math.round((Number(form.dataset.smallest) - goods) * 100) / 100;
    total.hidden = !goods;
    total.textContent = `${rupees(Math.round((goods + Number(form.dataset.fee)) * 100) / 100)} with delivery${missing > 0 ? `, ${rupees(missing)} more for the smallest order` : ''}`;
  };
  form.addEventListener('input', add);
  add();
}

for (const chart of document.querySelectorAll('.chart')) {
  const svg = chart.querySelector('svg');
  const tip = chart.querySelector('.tip');
  const cursor = svg.querySelector('.cursor');
  const points = JSON.parse(svg.dataset.points);
  if (!points.length) continue;
  let at = points.length - 1;

  const show = (index) => {
    at = Math.max(0, Math.min(points.length - 1, index));
    const point = points[at];
    const scale = svg.clientWidth / svg.viewBox.baseVal.width;
    cursor.setAttribute('visibility', 'visible');
    cursor.querySelector('line').setAttribute('x1', point.x);
    cursor.querySelector('line').setAttribute('x2', point.x);
    cursor.querySelector('circle').setAttribute('cx', point.x);
    cursor.querySelector('circle').setAttribute('cy', point.y);
    const day = document.createElement('b');
    day.textContent = `${point.day}: ${point.usual}`;
    tip.replaceChildren(day, point.range, ...(point.paid ? [document.createElement('br'), `you paid ${point.paid}`] : []));
    tip.hidden = false;
    const left = point.x * scale;
    tip.style.left = `${left + 14 + tip.offsetWidth > chart.clientWidth ? Math.max(0, left - 14 - tip.offsetWidth) : left + 14}px`;
  };
  const hide = () => { tip.hidden = true; cursor.setAttribute('visibility', 'hidden'); };

  const nearest = (event) => {
    const x = (event.clientX - svg.getBoundingClientRect().left) * svg.viewBox.baseVal.width / svg.clientWidth;
    show(points.reduce((best, point, index) => (Math.abs(point.x - x) < Math.abs(points[best].x - x) ? index : best), 0));
  };
  svg.addEventListener('pointermove', nearest);
  svg.addEventListener('pointerdown', nearest);
  svg.addEventListener('pointerleave', (event) => { if (event.pointerType === 'mouse') hide(); }); // after a tap it stays until the next one
  svg.addEventListener('blur', hide);
  svg.addEventListener('keydown', (event) => {
    const step = { ArrowLeft: -1, ArrowRight: 1, Home: -points.length, End: points.length }[event.key];
    if (event.key === 'Escape') hide();
    if (!step) return;
    event.preventDefault();
    show(tip.hidden ? at : at + step);
  });
}
