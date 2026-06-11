/* ROOM/BOARD kiosk — login-free wall for companion devices (Raspberry Pi) */
const TOKEN = window.KIOSK_TOKEN;
const $ = s => document.querySelector(s);

const fmt = m => {
  let h = Math.floor(m / 60), mm = m % 60, ap = h >= 12 ? 'pm' : 'am';
  let h12 = ((h + 11) % 12) + 1;
  return h12 + (mm ? ':' + String(mm).padStart(2, '0') : '') + ap;
};
const hash = s => { let h = 0; for (const c of String(s)) h = (h * 31 + c.charCodeAt(0)) | 0; return Math.abs(h); };
const esc = s => { const d = document.createElement('div'); d.textContent = s || ''; return d.innerHTML; };

function tickClock() {
  const d = new Date();
  $('#k-clock').textContent = d.getHours().toString().padStart(2, '0') + ':' + d.getMinutes().toString().padStart(2, '0');
}
setInterval(tickClock, 5000); tickClock();

async function load() {
  let data;
  try {
    const res = await fetch(`/kiosk/${TOKEN}/data`, { cache: 'no-store' });
    if (!res.ok) throw new Error(res.status);
    data = await res.json();
  } catch (e) { return; /* keep last good render; page reloads hourly anyway */ }

  $('#k-date').textContent = data.date_label;
  const cols = $('#k-cols');
  cols.innerHTML = '';
  data.rooms.forEach(room => {
    const col = document.createElement('div');
    col.className = 'kcol-full';
    const notes = room.bookings.map(b => {
      const live = b.start_min <= data.now_min && data.now_min < b.end_min;
      const h = hash(b.id);
      const qr = b.qr_url ? `<img class="qr" src="${b.qr_url}" alt="contact QR">` : '';
      const sig = b.name ? '— ' + esc(b.name) : '';
      return `<div class="knote-full ${live ? 'live' : ''}" style="--nc:${b.color};--tilt:${((h % 40) / 10 - 2).toFixed(1)}deg">
        <span class="when">${fmt(b.start_min)} — ${fmt(b.end_min)}${live ? ' · NOW' : ''}</span>
        <div class="title">${esc(b.title)}</div>
        <div class="co">${esc(b.company || '—')}${b.department ? ' · ' + esc(b.department) : ''}</div>
        <div class="who"><span>${sig}</span>${qr}</div>
      </div>`;
    }).join('');
    col.innerHTML = `
      <div class="kcol-head">
        <div class="krname">${esc(room.name)}</div>
        <div class="krsub">⌂ ${room.capacity} seats${room.subtitle ? ' · ' + esc(room.subtitle) : ''}</div>
        ${room.direction ? `<div class="krdir">${esc(room.direction)}</div>` : ''}
      </div>
      <div class="kcol-notes">${notes || '<div class="kempty">free all day — come grab it ✎</div>'}</div>`;
    cols.appendChild(col);
  });
}

load();
setInterval(load, 30000);          // poll every 30s
setTimeout(() => location.reload(), 60 * 60 * 1000);  // hard reload hourly
