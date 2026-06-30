/* ROOM/BOARD — board interactions, adapted from the room-board.html prototype */
const CFG = JSON.parse(document.getElementById('cfg').textContent);
const ROOM = CFG.room;
const DAY_START = ROOM.open_min, DAY_END = ROOM.close_min;
const SLOT = ROOM.slot_minutes || 30;
const COLW = 124, PXMIN = COLW / 60;
document.documentElement.style.setProperty('--colw', COLW + 'px');

const NOTE_COLORS = ['#FFD60A', '#FF9AA8', '#9FE8B8', '#9BCBFF'];
const $ = s => document.querySelector(s);
const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;

const fmt = m => {
  let h = Math.floor(m / 60), mm = m % 60, ap = h >= 12 ? 'pm' : 'am';
  let h12 = ((h + 11) % 12) + 1;
  return h12 + (mm ? ':' + String(mm).padStart(2, '0') : '') + ap;
};
const hash = s => { let h = 0; for (const c of String(s)) h = (h * 31 + c.charCodeAt(0)) | 0; return Math.abs(h); };
const nowMin = () => { const d = new Date(); return d.getHours() * 60 + d.getMinutes(); };

let bookings = [];
let draggingOrResizing = false;

async function api(method, url, body) {
  const res = await fetch(url, {
    method,
    headers: { 'Content-Type': 'application/json', 'X-CSRF': CFG.csrf },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || ('error ' + res.status));
  return data;
}

async function refresh(animate) {
  const data = await api('GET', `/api/room/${ROOM.id}/bookings?date=${CFG.date}`);
  bookings = data.bookings;
  renderTrack(animate);
}

/* ---------------- ruler + track ---------------- */
function renderRuler() {
  const r = $('#ruler'); r.innerHTML = '';
  for (let h = Math.floor(DAY_START / 60); h < Math.ceil(DAY_END / 60); h++) {
    const ap = h >= 12 ? 'pm' : 'am', h12 = ((h + 11) % 12) + 1;
    r.insertAdjacentHTML('beforeend', `<div class="hour"><b>${h12}</b><i>${ap}</i></div>`);
  }
}

function renderTrack(animateWrite) {
  const t = $('#track'); t.innerHTML = '';
  t.style.width = (DAY_END - DAY_START) * PXMIN + 'px';
  if (CFG.is_today) {
    const n = nowMin();
    if (n >= DAY_START && n <= DAY_END) {
      t.insertAdjacentHTML('beforeend',
        `<div class="now" style="left:${(n - DAY_START) * PXMIN}px"><span class="flag">NOW ${fmt(n)}</span></div>`);
    }
  }
  let count = 0;
  bookings.forEach(b => {
    const el = makeNote(b);
    t.appendChild(el);
    const titleEl = el.querySelector('.title'), whoEl = el.querySelector('.who .sig');
    const sigPrefix = b.parent_id ? '- ' : '— ';
    const sig = b.name ? sigPrefix + b.name : '';
    if (animateWrite && !reduced) {
      const delay = 300 * count++;
      setTimeout(() => {
        writeInto(titleEl, b.title, 34);
        if (sig) writeInto(whoEl, sig, 34, b.title.length * 34 + 120);
      }, delay);
    } else {
      titleEl.textContent = b.title;
      whoEl.textContent = sig;
    }
  });
  $('#b-meta').innerHTML = `${ROOM.capacity} SEATS · ${bookings.length} PIN${bookings.length === 1 ? '' : 'S'}<br>OPEN ${fmt(DAY_START).toUpperCase()} — ${fmt(DAY_END).toUpperCase()}`;
}

function makeNote(b) {
  const el = document.createElement('div');
  el.className = 'note';
  const w = Math.max((b.end_min - b.start_min) * PXMIN - 14, 86);
  const h = hash(b.id);
  el.style.left = (b.start_min - DAY_START) * PXMIN + 7 + 'px';
  el.style.width = w + 'px';
  el.style.top = 26 + (h % 62) + 'px';
  el.style.setProperty('--nc', b.color);
  el.style.setProperty('--tilt', ((h % 50) / 10 - 2.5).toFixed(1) + 'deg');
  el.style.setProperty('--tapetilt', ((h % 70) / 10 - 3.5).toFixed(1) + 'deg');

  if (b.parent_id) {
    el.classList.add('slot-note');
  } else if (bookings.some(other => other.parent_id === b.id)) {
    el.classList.add('parent-note');
  }

  const qr = b.qr_url ? `<img class="qr" src="${b.qr_url}" alt="contact QR" title="scan to call">` : '';
  const coVal = (b.company || b.department) ? `${esc(b.company || '')}${b.department ? ' · ' + esc(b.department) : ''}` : '';
  const coHtml = coVal ? `<div class="co">${coVal}</div>` : (b.parent_id ? '' : '<div class="co">—</div>');
  el.innerHTML = `
    <span class="when">${fmt(b.start_min)} — ${fmt(b.end_min)}</span>
    <div class="title"></div>
    ${coHtml}
    <div class="who"><span class="sig"></span>${qr}</div>`;
  el.addEventListener('click', e => e.stopPropagation());
  if (b.can_remove) {
    el.insertAdjacentHTML('beforeend', `<button class="rip" aria-label="Peel this note off" title="peel it off">✕</button>`);
    el.querySelector('.rip').addEventListener('click', async () => {
      if (!confirm('Peel this note off the board?')) return;
      el.classList.add('peel');
      try { await api('DELETE', `/api/bookings/${b.id}`); } catch (e) { el.classList.remove('peel'); return alert(e.message); }
      setTimeout(() => refresh(false), reduced ? 0 : 520);
    });
    const hasSlots = bookings.some(other => other.parent_id === b.id);
    const isMajor = (b.end_min - b.start_min) >= 180;
    const isLockedMajor = isMajor && hasSlots;

    if (!b.parent_id && !isLockedMajor) {
      el.insertAdjacentHTML('beforeend', `<div class="resize-handle" title="Drag to resize"></div>`);
      el.querySelector('.resize-handle').addEventListener('mousedown', (e) => {
        if (e.button !== 0) return; // Only left click
        e.preventDefault();
        e.stopPropagation();
        startResizing(e, el, b);
      });
    }
    let lastMouseDown = 0;
    el.addEventListener('mousedown', (e) => {
      if (e.button !== 0 || isLockedMajor) return; // Only left click and not locked major
      const now = Date.now();
      if (now - lastMouseDown < 500) {
        e.preventDefault();
        e.stopPropagation();
        startDragging(e, el, b);
      }
      lastMouseDown = now;
    });
  } else if (!b.mine && !b.parent_id) {
    if (!b.is_live && !b.is_over) {
      el.insertAdjacentHTML('beforeend', `<button class="ask" aria-label="Ask to reschedule" title="ask to reschedule">↺</button>`);
      el.querySelector('.ask').addEventListener('click', () => openResched(b));
    }
    if (!b.is_over) {
      const b_dur = b.end_min - b.start_min;
      const min_dur_hours = ROOM.min_booking_hours || 3.0;
      if (b_dur >= min_dur_hours * 60) {
        const slots = bookings.filter(other => other.parent_id === b.id);
        const booked_dur = slots.reduce((sum, s) => sum + (s.end_min - s.start_min), 0);
        let max_limit = 60;
        if (b_dur >= 240) max_limit = 90;

        if (booked_dur < max_limit) {
          el.insertAdjacentHTML('beforeend', `<button class="ask-slot" aria-label="Request slot" title="request slot">⧉</button>`);
          el.querySelector('.ask-slot').addEventListener('click', (e) => {
            e.stopPropagation();
            startSelectingSlot(b);
          });
        }
      }
    }
  }
  return el;
}

function esc(s) { const d = document.createElement('div'); d.textContent = s || ''; return d.innerHTML; }

function writeInto(el, text, speed = 40, baseDelay = 0) {
  el.innerHTML = '';
  [...text].forEach((ch, i) => {
    const s = document.createElement('span');
    s.className = 'ch'; s.textContent = ch;
    s.style.animationDelay = (baseDelay + i * speed) / 1000 + 's';
    s.style.transform = `rotate(${((hash(ch + i + text) % 40) / 10 - 2)}deg)`;
    el.appendChild(s);
  });
}

const DURS = (() => {
  const arr = [SLOT];
  const maxMin = (ROOM.max_booking_hours || 4) * 60;
  const step = Math.max(30, SLOT);
  for (let m = step; m <= maxMin; m += step) {
    if (m % SLOT === 0) {
      arr.push(m);
    }
  }
  return arr.filter((v, i, a) => a.indexOf(v) === i).sort((a, b) => a - b);
})();

/* ---------------- slot request selection ---------------- */
let slotParentBooking = null;
let isSlotRequestMode = false;

function startSelectingSlot(b) {
  slotParentBooking = b;
  $('#board-hint').innerHTML = `⧉ <b>Select start time</b> for your slot within <b>"${esc(b.title)}"</b> on the timeline. <button class="btn small" style="margin-left: 10px; padding: 2px 8px;" onclick="cancelSelectingSlot()">Cancel</button>`;
  document.querySelectorAll('.note').forEach(n => n.classList.remove('highlight-parent'));
  const noteStickers = document.querySelectorAll('.note');
  noteStickers.forEach(n => {
    const whenText = n.querySelector('.when').textContent;
    if (whenText.startsWith(fmt(b.start_min)) && whenText.endsWith(fmt(b.end_min))) {
      n.classList.add('highlight-parent');
    }
  });
}

function cancelSelectingSlot() {
  slotParentBooking = null;
  document.querySelectorAll('.note').forEach(n => n.classList.remove('highlight-parent'));
  $('#board-hint').innerHTML = `✎ <b>click anywhere on the timeline</b> to grab a slot — your note gets written on the spot.`;
}

window.cancelSelectingSlot = cancelSelectingSlot;

$('#track').addEventListener('click', e => {
  if (draggingOrResizing) return;
  const rect = $('#track').getBoundingClientRect();
  let m = DAY_START + (e.clientX - rect.left) / PXMIN;
  m = Math.round(m / SLOT) * SLOT;
  m = Math.min(Math.max(m, DAY_START), DAY_END - SLOT);

  if (slotParentBooking) {
    const parent_dur = slotParentBooking.end_min - slotParentBooking.start_min;
    let max_dur = 60;
    if (parent_dur >= 240) max_dur = 90;

    const slots = bookings.filter(other => other.parent_id === slotParentBooking.id);
    const booked_dur = slots.reduce((sum, s) => sum + (s.end_min - s.start_min), 0);
    const remaining_limit = max_dur - booked_dur;

    const remaining_dur = slotParentBooking.end_min - m;
    const initial_dur = Math.min(remaining_limit, remaining_dur);

    if (m < slotParentBooking.start_min || m + SLOT > slotParentBooking.end_min) {
      alert(`The slot must start at or after ${fmt(slotParentBooking.start_min)} and end before ${fmt(slotParentBooking.end_min)}.`);
      return;
    }

    if (initial_dur < SLOT) {
      alert("No remaining slot duration space available in this meeting.");
      return;
    }

    isSlotRequestMode = true;
    sel = { start: m, dur: initial_dur, color: NOTE_COLORS[hash('c' + m) % 4] };
  } else {
    isSlotRequestMode = false;
    const minMin = (ROOM.min_booking_hours || 0.5) * 60;
    const maxMin = (ROOM.max_booking_hours || 2) * 60;
    const defaultDur = Math.max(minMin, Math.min(60, maxMin));
    sel = { start: m, dur: Math.min(defaultDur, DAY_END - m), color: NOTE_COLORS[hash('c' + m) % 4] };
  }

  drawGhost(); openComposer();
});

function drawGhost() {
  document.querySelectorAll('.ghost').forEach(g => g.remove());
  if (!sel) return;
  $('#track').insertAdjacentHTML('beforeend',
    `<div class="ghost" style="left:${(sel.start - DAY_START) * PXMIN}px;width:${sel.dur * PXMIN}px"></div>`);
  $('#c-time').textContent = `${fmt(sel.start)} — ${fmt(sel.start + sel.dur)} · ${CFG.date}`;
}

function openComposer() {
  const c = $('#composer');
  c.style.setProperty('--cc', sel.color);
  if (isSlotRequestMode) {
    const parent_dur = slotParentBooking.end_min - slotParentBooking.start_min;
    let max_dur = 60;
    if (parent_dur >= 240) max_dur = 90;

    const remaining_dur = slotParentBooking.end_min - sel.start;
    const limit_dur = Math.min(max_dur, remaining_dur);

    const allowedDurs = DURS.filter(d => d <= limit_dur);
    $('#durs').innerHTML = allowedDurs.map(d => {
      const label = d < 60 ? d + 'm' : (d / 60) + 'h';
      const btn = `<button data-d="${d}" class="${d === sel.dur ? 'sel' : ''}">${label}</button>`;
      if (d === 120) {
        return btn + '<div class="break"></div>';
      }
      return btn;
    }).join('');
    $('#durs').querySelectorAll('button').forEach(b => b.addEventListener('click', () => {
      sel.dur = +b.dataset.d; drawGhost();
      $('#durs').querySelectorAll('button').forEach(x => x.classList.toggle('sel', x === b));
    }));
    $('#pin-btn').textContent = '⧉ Request slot booking';
  } else {
    $('#durs').innerHTML = DURS.map(d => {
      const btn = `<button data-d="${d}" class="${d === sel.dur ? 'sel' : ''}" ${sel.start + d > DAY_END ? 'disabled' : ''}>${d < 60 ? d + 'm' : (d / 60) + 'h'}</button>`;
      if (d === 120) {
        return btn + '<div class="break"></div>';
      }
      return btn;
    }).join('');
    $('#durs').querySelectorAll('button').forEach(b => b.addEventListener('click', () => {
      sel.dur = +b.dataset.d; drawGhost();
      $('#durs').querySelectorAll('button').forEach(x => x.classList.toggle('sel', x === b));
    }));
    $('#pin-btn').textContent = '📌 Pin it to the board';
  }

  $('#swatches').innerHTML = NOTE_COLORS.map(cl =>
    `<button data-c="${cl}" class="${cl === sel.color ? 'sel' : ''}" style="background:${cl}" aria-label="note color"></button>`).join('');
  $('#swatches').querySelectorAll('button').forEach(b => b.addEventListener('click', () => {
    sel.color = b.dataset.c; c.style.setProperty('--cc', sel.color);
    $('#swatches').querySelectorAll('button').forEach(x => x.classList.toggle('sel', x === b));
  }));
  $('#c-err').textContent = '';
  if (!c.classList.contains('on')) {
    $('#in-title').value = ''; $('#hf-title')._render();
    c.classList.add('on'); $('#backdrop').classList.add('on');
    setTimeout(() => $('#in-title').focus(), 420);
  }
}

function closeComposer() {
  $('#composer').classList.remove('on'); $('#resched').classList.remove('on'); $('#backdrop').classList.remove('on');
  document.querySelectorAll('.ghost').forEach(g => g.remove());
  sel = null;
  if (isSlotRequestMode) {
    isSlotRequestMode = false;
    cancelSelectingSlot();
  }
}
$('#c-close').addEventListener('click', closeComposer);
$('#backdrop').addEventListener('click', closeComposer);
addEventListener('keydown', e => { if (e.key === 'Escape') closeComposer(); });

/* live handwriting mirror */
function bindHand(fieldId, inputId, placeholder) {
  const field = document.getElementById(fieldId);
  const input = document.getElementById(inputId);
  const mirror = field.querySelector('.mirror');
  const pen = field.querySelector('.pen');
  let prev = '';
  function render() {
    const v = input.value;
    if (v.length > prev.length && v.startsWith(prev)) {
      const caret = mirror.querySelector('.caret'); if (caret) caret.remove();
      const ph = mirror.querySelector('.ph'); if (ph) ph.remove();
      for (let i = prev.length; i < v.length; i++) {
        const s = document.createElement('span'); s.className = 'ch'; s.textContent = v[i];
        s.style.transform = `rotate(${((hash(v[i] + i) % 40) / 10 - 2)}deg)`;
        mirror.appendChild(s);
      }
    } else {
      mirror.innerHTML = v ? [...v].map((ch, i) => `<span class="ch" style="animation:none;transform:rotate(${((hash(ch + i) % 40) / 10 - 2)}deg)">${ch.replace('<', '&lt;')}</span>`).join('') : '';
    }
    if (!v) mirror.innerHTML = `<span class="ph">${placeholder}</span>`;
    if (v && document.activeElement === input) {
      const c = document.createElement('span'); c.className = 'caret'; mirror.appendChild(c);
    }
    requestAnimationFrame(() => {
      const last = mirror.querySelector('.ch:last-of-type');
      const fr = field.getBoundingClientRect();
      if (last) { const r = last.getBoundingClientRect(); pen.style.left = (r.right - fr.left + 3) + 'px'; pen.style.top = (r.top - fr.top - 6) + 'px'; }
      else { pen.style.left = '4px'; pen.style.top = '2px'; }
    });
    prev = v;
  }
  input.addEventListener('input', render);
  input.addEventListener('focus', render);
  input.addEventListener('blur', () => { const c = mirror.querySelector('.caret'); if (c) c.remove(); });
  field.addEventListener('click', () => input.focus());
  field._render = render;
  render();
}
bindHand('hf-title', 'in-title', 'What’s it for?');

function flunk(msg, which) {
  $(which === 'r' ? '#r-err' : '#c-err').textContent = msg;
  const c = $(which === 'r' ? '#resched' : '#composer');
  c.classList.remove('shake'); void c.offsetWidth; c.classList.add('shake');
}

$('#pin-btn').addEventListener('click', async () => {
  if (!sel) return;
  const title = $('#in-title').value.trim();
  if (!title) { flunk('write something on the note first ✎'); $('#in-title').focus(); return; }
  try {
    if (isSlotRequestMode) {
      await api('POST', `/api/bookings/${slotParentBooking.id}/slot-request`, {
        start_min: sel.start, end_min: sel.start + sel.dur,
        title,
        show_name: $('#p-name').checked,
        show_contact: !!($('#p-contact') && $('#p-contact').checked),
      });
      cancelSelectingSlot();
      closeComposer();
      const f = document.createElement('div');
      f.className = 'flashes'; f.innerHTML = '<div class="flash">request sent — they’ll see it on their notes page ✎</div>';
      document.querySelector('header.bar').after(f);
      setTimeout(() => f.remove(), 5000);
      await refresh(false);
      return;
    } else {
      await api('POST', `/api/room/${ROOM.id}/bookings`, {
        date: CFG.date, start_min: sel.start, end_min: sel.start + sel.dur,
        title, color: sel.color,
        show_name: $('#p-name').checked,
        show_contact: !!($('#p-contact') && $('#p-contact').checked),
      });
    }
  } catch (e) { return flunk(e.message); }
  const pinned = { start: sel.start, end: sel.start + sel.dur, title };
  closeComposer();
  await refresh(false);
  if (!reduced) {
    const note = [...$('#track').querySelectorAll('.note')].find(n =>
      n.querySelector('.when').textContent === `${fmt(pinned.start)} — ${fmt(pinned.end)}`);
    if (note) {
      note.classList.add('slap');
      const t = note.querySelector('.title'); t.textContent = '';
      writeInto(t, pinned.title, 36, 320);
    }
  }
});
$('#in-title').addEventListener('keydown', e => { if (e.key === 'Enter') $('#pin-btn').click(); });

/* ---------------- reschedule dialog ---------------- */
let reschedTarget = null;

function timeOptions(selectEl, from, to) {
  let html = '';
  for (let m = from; m <= to; m += SLOT) html += `<option value="${m}">${fmt(m)}</option>`;
  selectEl.innerHTML = html;
}

function openResched(b) {
  reschedTarget = b;
  $('#r-whose').textContent = `their note · ${fmt(b.start_min)} — ${fmt(b.end_min)}`;
  $('#r-date').value = CFG.date;
  timeOptions($('#r-start'), DAY_START, DAY_END - SLOT);
  timeOptions($('#r-end'), DAY_START + SLOT, DAY_END);
  $('#r-start').value = b.start_min; $('#r-end').value = b.end_min;
  $('#r-msg').value = ''; $('#r-err').textContent = '';
  const qrWrap = $('#r-qr-wrap');
  if (b.qr_url) { $('#r-qr').src = b.qr_url; qrWrap.style.display = 'block'; }
  else qrWrap.style.display = 'none';
  $('#resched').classList.add('on'); $('#backdrop').classList.add('on');
}
$('#r-close').addEventListener('click', closeComposer);
$('#r-send').addEventListener('click', async () => {
  if (!reschedTarget) return;
  const start = +$('#r-start').value, end = +$('#r-end').value;
  if (end <= start) return flunk('it has to end after it starts', 'r');
  try {
    await api('POST', `/api/bookings/${reschedTarget.id}/reschedule-request`, {
      proposed_date: $('#r-date').value, start_min: start, end_min: end,
      message: $('#r-msg').value.trim(),
    });
  } catch (e) { return flunk(e.message, 'r'); }
  closeComposer();
  const f = document.createElement('div');
  f.className = 'flashes'; f.innerHTML = '<div class="flash">request sent — they’ll see it on their notes page ✎</div>';
  document.querySelector('header.bar').after(f);
  setTimeout(() => f.remove(), 5000);
});

/* ---------------- drag and drop timeline bookings ---------------- */
let dragNote = null;
function startDragging(e, el, b) {
  e.preventDefault();
  window.getSelection().removeAllRanges();
  draggingOrResizing = true;
  dragNote = { el, b };
  el.classList.add('dragging');
  const rect = el.getBoundingClientRect();
  const trackRect = $('#track').getBoundingClientRect();
  const clickOffset = e.clientX - rect.left;
  const dur = b.end_min - b.start_min;
  let currentMin = b.start_min;

  function onMouseMove(me) {
    me.preventDefault();
    window.getSelection().removeAllRanges();
    const newLeft = me.clientX - trackRect.left - clickOffset;
    let m = DAY_START + newLeft / PXMIN;
    m = Math.round(m / SLOT) * SLOT;

    if (b.parent_id) {
      m = Math.max(b.parent_start, Math.min(b.parent_end - dur, m));
    } else {
      m = Math.max(DAY_START, Math.min(DAY_END - dur, m));
    }

    currentMin = m;
    el.style.left = (m - DAY_START) * PXMIN + 7 + 'px';
    const whenEl = el.querySelector('.when');
    if (whenEl) {
      whenEl.textContent = `${fmt(m)} — ${fmt(m + dur)}`;
    }
  }

  async function onMouseUp() {
    window.removeEventListener('mousemove', onMouseMove);
    window.removeEventListener('mouseup', onMouseUp);
    dragNote = null;

    if (currentMin === b.start_min) {
      el.classList.remove('dragging');
      setTimeout(() => { draggingOrResizing = false; }, 50);
      refresh(false);
      return;
    }

    try {
      await api('PUT', `/api/bookings/${b.id}`, {
        start_min: currentMin,
        end_min: currentMin + dur
      });
    } catch (err) {
      alert(err.message);
    }
    el.classList.remove('dragging');
    setTimeout(() => { draggingOrResizing = false; }, 50);
    refresh(false);
  }

  window.addEventListener('mousemove', onMouseMove);
  window.addEventListener('mouseup', onMouseUp);
}

function startResizing(e, el, b) {
  draggingOrResizing = true;
  el.classList.add('resizing');
  const trackRect = $('#track').getBoundingClientRect();
  const startMin = b.start_min;
  const originalEndMin = b.end_min;
  let currentEndMin = b.end_min;

  const maxDur = (ROOM.max_booking_hours || 4) * 60;

  function onMouseMove(me) {
    me.preventDefault();
    window.getSelection().removeAllRanges();
    const relativeX = me.clientX - trackRect.left;
    let m = DAY_START + relativeX / PXMIN;
    m = Math.round(m / SLOT) * SLOT;
    m = Math.max(startMin + SLOT, Math.min(DAY_END, startMin + maxDur, m));

    currentEndMin = m;
    const w = Math.max((m - startMin) * PXMIN - 14, 86);
    el.style.width = w + 'px';

    const whenEl = el.querySelector('.when');
    if (whenEl) {
      whenEl.textContent = `${fmt(startMin)} — ${fmt(m)}`;
    }
  }

  async function onMouseUp() {
    window.removeEventListener('mousemove', onMouseMove);
    window.removeEventListener('mouseup', onMouseUp);

    if (currentEndMin === originalEndMin) {
      el.classList.remove('resizing');
      setTimeout(() => { draggingOrResizing = false; }, 50);
      refresh(false);
      return;
    }

    try {
      await api('PUT', `/api/bookings/${b.id}`, {
        start_min: startMin,
        end_min: currentEndMin
      });
    } catch (err) {
      alert(err.message);
    }
    el.classList.remove('resizing');
    setTimeout(() => { draggingOrResizing = false; }, 50);
    refresh(false);
  }

  window.addEventListener('mousemove', onMouseMove);
  window.addEventListener('mouseup', onMouseUp);
}

/* ---------------- go ---------------- */
renderRuler();
refresh(true).then(() => {
  if (CFG.is_today) {
    const n = nowMin();
    if (n > DAY_START + 60) $('#board-scroll').scrollLeft = (n - DAY_START - 60) * PXMIN;
  }
});
setInterval(() => { if (!sel && !$('#resched').classList.contains('on')) refresh(false); }, 60000);
