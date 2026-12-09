'use strict';
/* Dutch practice app (Nederlands in gang). Offline, all book content encrypted. */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const view = $('#view');
const DAY = 86400000;
let META = null, KEY = null, C = null, P = null;

/* ------------------------------------------------------------------ storage */
const LS = {
  get(k, d) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { toast('Could not save progress'); } },
};
const defaults = () => ({ v: 1, cards: {}, gram: {}, drills: {}, days: {}, newDay: { d: '', n: 0 },
  settings: { chapter: 1, newPerDay: 10, autoplay: true, rate: 1, showEn: false, roleHint: true } });
function loadP() {
  const d = defaults();
  P = Object.assign(d, LS.get('nl.progress', {}));
  P.settings = Object.assign(defaults().settings, P.settings);
}
const saveP = () => LS.set('nl.progress', P);
const dayKey = (t = Date.now()) => { const d = new Date(t); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
const startOfDay = () => { const d = new Date(); d.setHours(0, 0, 0, 0); return d.getTime(); };
const bump = (n = 1) => { const k = dayKey(); P.days[k] = (P.days[k] || 0) + n; };

/* ------------------------------------------------------------------ crypto */
const hex2buf = (h) => new Uint8Array(h.match(/../g).map((x) => parseInt(x, 16)));
const b64enc = (b) => btoa(String.fromCharCode(...new Uint8Array(b)));
const b64dec = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
async function deriveBits(pw) {
  const base = await crypto.subtle.importKey('raw', new TextEncoder().encode(pw), 'PBKDF2', false, ['deriveBits']);
  return crypto.subtle.deriveBits({ name: 'PBKDF2', hash: 'SHA-256', salt: hex2buf(META.salt), iterations: META.iter }, base, 256);
}
async function useBits(bits) { KEY = await crypto.subtle.importKey('raw', bits, 'AES-GCM', false, ['decrypt']); }
async function decrypt(buf) { const u = new Uint8Array(buf); return crypto.subtle.decrypt({ name: 'AES-GCM', iv: u.slice(0, 12) }, KEY, u.slice(12)); }
async function fetchBin(path) { const r = await fetch(path); if (!r.ok) throw new Error('missing ' + path); return decrypt(await r.arrayBuffer()); }
async function loadContent() { C = JSON.parse(new TextDecoder().decode(await fetchBin(META.content))); }

/* ------------------------------------------------------------------ audio */
const player = new Audio();
const urls = new Map();
let playToken = 0;
async function audioUrl(aid) {
  if (urls.has(aid)) return urls.get(aid);
  const u = URL.createObjectURL(new Blob([await fetchBin(C.audio[aid])], { type: 'audio/mpeg' }));
  urls.set(aid, u);
  return u;
}
function stopAudio() { playToken++; try { player.pause(); } catch (e) { /* */ } if ('speechSynthesis' in window) speechSynthesis.cancel(); }
async function playUrl(u, rate, tok) {
  player.src = u; player.playbackRate = rate;
  await player.play();
  await new Promise((res) => { player.onended = res; player.onpause = res; });
  return tok === playToken;
}
async function playAid(aid, rate) {
  const tok = ++playToken;
  try { const u = await audioUrl(aid); if (tok !== playToken) return false; return await playUrl(u, rate || P.settings.rate, tok); }
  catch (e) { return false; }
}
let nlVoice = null;
function pickVoice() { const vs = speechSynthesis.getVoices(); nlVoice = vs.find((v) => /^nl[-_]NL/i.test(v.lang)) || vs.find((v) => /^nl/i.test(v.lang)) || null; }
if ('speechSynthesis' in window) { pickVoice(); speechSynthesis.onvoiceschanged = pickVoice; }
function speak(text) {
  const tok = ++playToken;
  return new Promise((res) => {
    if (!('speechSynthesis' in window)) return res(false);
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = 'nl-NL'; if (nlVoice) u.voice = nlVoice; u.rate = 0.9 * P.settings.rate;
    u.onend = () => res(tok === playToken); u.onerror = () => res(false);
    speechSynthesis.speak(u);
  });
}
function audioOf(sid) { const s = C.s[sid]; return s.a || (s.r && C.s[s.r].a) || null; }
function playS(sid) { const a = audioOf(sid); return a ? playAid(a) : speak(C.s[sid].nl); }

/* ------------------------------------------------------------------ recording */
let rec = null, recStream = null;
async function toggleRec(btn, sid) {
  if (rec) { rec.stop(); return; }
  if (!navigator.mediaDevices || !window.MediaRecorder) { toast('Recording is not supported here'); return; }
  stopAudio();
  try { recStream = await navigator.mediaDevices.getUserMedia({ audio: true }); } catch (e) { toast('No microphone access'); return; }
  const chunks = [];
  rec = new MediaRecorder(recStream);
  rec.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
  rec.onstop = async () => {
    recStream.getTracks().forEach((t) => t.stop());
    btn.classList.remove('rec');
    const type = rec.mimeType || 'audio/webm';
    rec = null;
    const tok = ++playToken;
    try { if (await playUrl(URL.createObjectURL(new Blob(chunks, { type })), 1, tok) && sid) { await sleep(350); if (tok === playToken) playS(sid); } } catch (e) { /* */ }
  };
  rec.start();
  btn.classList.add('rec');
  toast('Recording… tap again to stop');
}
function stopRec() {
  if (!rec) return;
  try { rec.onstop = () => recStream && recStream.getTracks().forEach((t) => t.stop()); rec.stop(); } catch (e) { /* */ }
  rec = null;
}

/* ------------------------------------------------------------------ ui helpers */
function toast(msg) { const t = $('#toast'); t.textContent = msg; t.hidden = false; clearTimeout(toast.t); toast.t = setTimeout(() => { t.hidden = true; }, 2600); }
function setTitle(t, back) { $('#title').textContent = t; $('#back').hidden = !back; $('#back').onclick = () => { location.hash = back; }; }
function nlHTML(sid, cls = '') {
  const s = C.s[sid];
  return `<span class="nl ${cls}">${s.t.map(([t, e]) => (e >= 0 ? `<span class="w" data-e="${e}">${esc(t)}</span>` : esc(t))).join('')}</span>`;
}
const playBtn = (sid, cls = '') => `<button class="play ${cls}" data-p="${sid}" aria-label="Play">▶</button>`;
const micBtn = (sid) => `<button class="mic" data-mic="${sid || ''}" aria-label="Record yourself">🎙</button>`;
const noteHTML = (sid) => (C.s[sid].note ? `<div class="note">💡 ${esc(C.s[sid].note)}</div>` : '');
const bar = (f) => `<div class="bar"><i style="width:${Math.round(Math.min(1, f) * 100)}%"></i></div>`;
const progressLine = (i, n) => `<div class="progress-line"><i style="width:${Math.round((i / Math.max(1, n)) * 100)}%"></i></div>`;
function showWord(i, el) {
  const x = C.lex[i];
  $$('.w.on').forEach((n) => n.classList.remove('on'));
  el.classList.add('on');
  const sh = $('#sheet');
  sh.innerHTML = `<div class="row"><div class="grow"><div class="word">${esc(x.d)}</div><div class="en">${esc(x.en)}</div>${x.lemma ? `<div class="small muted">from: ${esc(x.lemma)}</div>` : ''}</div><button class="play" id="wplay" aria-label="Play word">▶</button></div>`;
  sh.hidden = false;
  $('#wplay').onclick = () => (x.a ? playAid(x.a, 1) : speak(x.d.replace(/\(.*?\)/g, '').trim()));
  $('#wplay').click();
}
function hideSheet() { $('#sheet').hidden = true; $$('.w.on').forEach((n) => n.classList.remove('on')); }
document.addEventListener('click', (e) => {
  const w = e.target.closest('.w');
  if (w) { e.preventDefault(); showWord(+w.dataset.e, w); return; }
  if (!e.target.closest('#sheet')) hideSheet();
  const p = e.target.closest('[data-p]');
  if (p) { playS(p.dataset.p); return; }
  const m = e.target.closest('[data-mic]');
  if (m) toggleRec(m, m.dataset.mic);
});
const norm = (s) => String(s).toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[’`]/g, "'").replace(/[^a-z0-9' ]+/g, ' ').replace(/\s+/g, ' ').trim();
function shuffle(a) { a = a.slice(); for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; }
const chapterOf = (n) => C.chapters.find((c) => c.n === +n);
const firstWord = (s) => (s.match(/[\p{L}’'-]+/u) || [''])[0];

/* ------------------------------------------------------------------ scheduling */
const reviewIds = () => Object.keys(C.s).filter((id) => !C.s[id].r && !C.s[id].n);
const rid = (id) => C.s[id].r || id;
function chapterReviewIds(n) {
  const ch = chapterOf(n); const out = [];
  for (const id of [...ch.dialogue, ...ch.listening, ...ch.drills.flat()]) { const s = C.s[id]; if (s.n) continue; const r = rid(id); if (!out.includes(r)) out.push(r); }
  return out;
}
function dueIds(ch) {
  const now = Date.now();
  return reviewIds().filter((id) => P.cards[id] && P.cards[id].due <= now && (!ch || C.s[id].ch === +ch)).sort((a, b) => P.cards[a].due - P.cards[b].due);
}
function newOrder() {
  const nums = C.chapters.map((c) => c.n); const i = Math.max(0, nums.indexOf(+P.settings.chapter));
  const out = [];
  for (const n of nums.slice(i).concat(nums.slice(0, i))) for (const id of chapterReviewIds(n)) if (!P.cards[id] && !out.includes(id)) out.push(id);
  return out;
}
function newLeft() { if (P.newDay.d !== dayKey()) P.newDay = { d: dayKey(), n: 0 }; return Math.max(0, P.settings.newPerDay - P.newDay.n); }
const modeOf = (id) => ['listen', 'read', 'say'][(P.cards[id] ? P.cards[id].reps : 0) % 3];
function nextIvl(c, g) {
  const ivl = c ? c.ivl : 0, ease = c ? c.ease : 2.5;
  if (g === 1) return 0;
  if (g === 2) return Math.max(1, Math.round((ivl || 0.8) * 1.2));
  if (g === 3) return ivl < 1 ? 1 : ivl < 3 ? 3 : Math.round(ivl * ease);
  return ivl < 1 ? 4 : Math.round(ivl * ease * 1.3);
}
function rate(id, g) {
  const now = Date.now();
  let c = P.cards[id];
  if (!c) { c = P.cards[id] = { reps: 0, ivl: 0, ease: 2.5, lapses: 0, due: now }; if (P.newDay.d !== dayKey()) P.newDay = { d: dayKey(), n: 0 }; P.newDay.n++; }
  const ivl = nextIvl(c, g);
  if (g === 1) { c.lapses++; c.ease = Math.max(1.3, c.ease - 0.2); c.ivl = 0; c.due = now + 60000; }
  else {
    if (g === 2) c.ease = Math.max(1.3, c.ease - 0.15);
    if (g === 4) c.ease += 0.15;
    c.ivl = ivl; c.reps++; c.due = startOfDay() + ivl * DAY;
  }
  c.last = now; bump(); saveP();
}
const ivlLabel = (d) => (d === 0 ? 'soon' : d === 1 ? '1 day' : d < 31 ? `${d} days` : `${Math.round(d / 30)} mo`);
function status(id) { const c = P.cards[id]; return !c ? 'new' : c.ivl >= 7 ? 'known' : 'learning'; }

/* ------------------------------------------------------------------ router */
const routes = {};
let runId = 0;
function route() {
  runId++; stopAudio(); stopRec(); hideSheet();
  if (!C) { renderLock(); return; }
  $('#tabs').hidden = false;
  const [name, ...args] = (location.hash.slice(2) || 'home').split('/');
  $$('#tabs a').forEach((a) => a.classList.toggle('on', a.dataset.tab === name));
  window.scrollTo(0, 0);
  (routes[name] || routes.home)(...args);
}
window.addEventListener('hashchange', route);

/* ------------------------------------------------------------------ lock */
function renderLock() {
  $('#tabs').hidden = true; setTitle('Dutch');
  view.innerHTML = `<div class="lock card"><img src="icons/icon-192.png" alt=""><h2>Nederlands in gang</h2>
    <p class="muted">Enter your password</p>
    <form id="lf"><input type="password" id="pw" autocomplete="current-password" placeholder="Password">
    <label class="row small muted" style="justify-content:center;margin:12px 0"><input type="checkbox" id="rem" checked> Remember on this phone</label>
    <button class="primary big">Unlock</button></form><p id="lerr" class="small" style="color:var(--red)"></p></div>`;
  $('#lf').onsubmit = async (e) => {
    e.preventDefault(); $('#lerr').textContent = 'Checking…';
    try {
      const bits = await deriveBits($('#pw').value);
      await useBits(bits); await loadContent();
      if ($('#rem').checked) LS.set('nl.k', b64enc(bits));
      $('#lerr').textContent = ''; route();
    } catch (err) { KEY = null; C = null; $('#lerr').textContent = 'Wrong password'; }
  };
}

/* ------------------------------------------------------------------ home */
let pendingReg = null;
function todayPlan() {
  const due = dueIds();
  const fresh = newOrder().slice(0, newLeft());
  const gram = pickGrammar(4);
  const conv = pickDrills(5);
  return { due, fresh, gram, conv };
}
function streak() {
  let n = 0; const t = new Date(); t.setHours(12);
  if (!P.days[dayKey(t.getTime())]) t.setDate(t.getDate() - 1);
  while (P.days[dayKey(t.getTime())]) { n++; t.setDate(t.getDate() - 1); }
  return n;
}
routes.home = () => {
  setTitle('Dutch');
  const pl = todayPlan();
  const st = streak();
  let h = pendingReg ? `<div class="card row"><div class="grow">A new version is ready.</div><button class="primary" id="restart">Restart</button></div>` : '';
  h += `<div class="card"><div class="row"><h2 class="grow" style="margin:0">Today</h2>${st ? `<span class="chip warn">🔥 ${st} day${st > 1 ? 's' : ''}</span>` : ''}</div>
    <div class="stats"><div><b>${pl.due.length}</b><span>review</span></div><div><b>${pl.fresh.length}</b><span>new</span></div>
    <div><b>${pl.gram.length}</b><span>grammar</span></div><div><b>${pl.conv.length}</b><span>Q&amp;A</span></div></div>
    <button class="primary big" id="go">Start today's practice</button></div><h3>Chapters</h3><div class="list">`;
  for (const ch of C.chapters) {
    const ids = chapterReviewIds(ch.n); const known = ids.filter((i) => status(i) !== 'new').length;
    h += `<a href="#/ch/${ch.n}"><span class="num">${ch.n}</span><span class="grow"><b>${esc(ch.title)}</b>${+P.settings.chapter === ch.n ? ' <span class="chip ok">current</span>' : ''}<br><span class="small muted">${esc(ch.en)} · ${known}/${ids.length} sentences</span>${bar(known / ids.length)}</span></a>`;
  }
  h += `</div><p class="small muted center">More chapters will be added step by step.</p>`;
  view.innerHTML = h;
  $('#go').onclick = () => { location.hash = '#/today'; };
  if (pendingReg) $('#restart').onclick = () => { sessionStorage.setItem('nl.updating', '1'); if (pendingReg.waiting) pendingReg.waiting.postMessage('skip'); else location.reload(); };
};

/* ------------------------------------------------------------------ today */
routes.today = () => {
  setTitle("Today's practice", '#/home');
  const pl = todayPlan();
  const steps = [];
  if (pl.due.length || pl.fresh.length) steps.push(['Sentences', (done) => runReview([...pl.due, ...pl.fresh], { onDone: done, label: 'Sentences' })]);
  if (pl.gram.length) steps.push(['Grammar', (done) => runExercises(pl.gram, { onDone: done, label: 'Grammar' })]);
  if (pl.conv.length) steps.push(['Questions & answers', (done) => runDrills(pl.conv, { onDone: done, label: 'Q&A' })]);
  if (!steps.length) {
    view.innerHTML = `<div class="card center"><h2>All done for today ✓</h2><p class="muted">Nothing is due. You can learn extra sentences or practise a chapter.</p>
      <button class="primary big" id="more">Learn 5 more sentences</button></div>`;
    $('#more').onclick = () => { const ids = newOrder().slice(0, 5); if (ids.length) runReview(ids, { label: 'New sentences', back: '#/home' }); else toast('You have seen all sentences'); };
    return;
  }
  let i = 0;
  const next = () => {
    if (i >= steps.length) {
      view.innerHTML = `<div class="card center"><h2>Done for today ✓</h2><p class="muted">Great work. Come back tomorrow for your next review.</p><a class="btn primary" href="#/home">Home</a></div>`;
      return;
    }
    const [name, fn] = steps[i++];
    toast(`Step ${i}/${steps.length}: ${name}`);
    fn(next);
  };
  next();
};

/* ------------------------------------------------------------------ sentence review */
function runReview(queue, opts = {}) {
  queue = queue.slice();
  let i = 0; const total = queue.length; const again = [];
  const back = opts.back || '#/home';
  const next = () => {
    if (i >= queue.length && again.length) queue.push(...again.splice(0));
    if (i >= queue.length) {
      if (opts.onDone) return opts.onDone();
      view.innerHTML = `<div class="card center"><h2>Review done ✓</h2><p class="muted">${total} sentences practised.</p><a class="btn primary" href="${back}">Back</a></div>`;
      return;
    }
    showCard(queue[i++]);
  };
  function showCard(id) {
    stopAudio();
    const s = C.s[id]; const mode = opts.mode && opts.mode !== 'mixed' ? opts.mode : modeOf(id);
    const isNew = !P.cards[id];
    const prompt = { listen: 'Listen and try to understand', read: 'Read it out loud, then check', say: 'Say it in Dutch (or type it)' }[mode];
    let h = progressLine(Math.min(i, total), total) + `<div class="card center"><div class="mode">${opts.label ? esc(opts.label) + ' · ' : ''}${{ listen: '🎧 Listen', read: '📖 Read aloud', say: '🗣 Say it in Dutch' }[mode]}${isNew ? ' · new' : ''}</div><p class="muted small">${prompt}</p>`;
    if (mode === 'listen') h += `<button class="play lg primary" id="pl" aria-label="Play">▶</button><div id="front"></div>`;
    if (mode === 'read') h += `<div id="front">${nlHTML(id, 'xl')}</div><div class="row" style="justify-content:center;margin-top:12px">${micBtn('')}</div>`;
    if (mode === 'say') h += `<div id="front" class="nl xl">${esc(s.en)}</div><input type="text" id="typed" placeholder="Type it (optional)" autocomplete="off" autocapitalize="off" spellcheck="false" style="margin-top:12px"><div class="row" style="justify-content:center;margin-top:10px">${micBtn('')}</div>`;
    h += `<div id="reveal" hidden style="margin-top:14px"></div></div><button class="primary big" id="show">${mode === 'listen' ? 'Show' : 'Check'}</button><div id="rates"></div>`;
    view.innerHTML = h;
    if (mode === 'listen') { $('#pl').onclick = () => playS(id); if (P.settings.autoplay) playS(id); }
    $('#show').onclick = () => {
      const rv = $('#reveal'); let extra = '';
      if (mode === 'say') {
        const typed = $('#typed').value.trim();
        if (typed) extra = norm(typed) === norm(s.nl) ? `<div class="feedback ok">✓ Exactly right</div>` : `<div class="feedback bad small">You wrote: ${esc(typed)}</div>`;
      }
      rv.innerHTML = (mode === 'read' ? '' : `<div>${nlHTML(id, 'xl')}</div>`) + (mode === 'say' ? '' : `<div class="en" style="margin-top:6px">${esc(s.en)}</div>`) + extra + noteHTML(id) +
        `<div class="row" style="justify-content:center;margin-top:12px">${playBtn(id)}${micBtn(id)}</div>`;
      rv.hidden = false; $('#show').hidden = true;
      if (mode !== 'listen' || P.settings.autoplay) playS(id);
      const c = P.cards[id];
      $('#rates').innerHTML = `<div class="rate"><button class="again" data-g="1">Again<small>${ivlLabel(0)}</small></button><button class="hard" data-g="2">Hard<small>${ivlLabel(nextIvl(c, 2))}</small></button><button class="good" data-g="3">Good<small>${ivlLabel(nextIvl(c, 3))}</small></button><button class="easy" data-g="4">Easy<small>${ivlLabel(nextIvl(c, 4))}</small></button></div>`;
      $$('#rates [data-g]').forEach((b) => { b.onclick = () => { const g = +b.dataset.g; rate(id, g); if (g === 1) again.push(id); next(); }; });
    };
  }
  next();
}

/* ------------------------------------------------------------------ grammar */
const allExercises = () => C.g.flatMap((g) => g.ex.map((x) => ({ ...x, topic: g.id })));
function pickGrammar(n) {
  const now = Date.now(); const cur = +P.settings.chapter;
  const ex = allExercises();
  const seen = ex.filter((x) => P.gram[x.id] && P.gram[x.id].due <= now).sort((a, b) => P.gram[a.id].due - P.gram[b.id].due);
  const topicsCur = C.g.filter((g) => g.ch === cur).map((g) => g.id);
  const unseen = ex.filter((x) => !P.gram[x.id]).sort((a, b) => (topicsCur.includes(b.topic) - topicsCur.includes(a.topic)));
  return [...seen, ...unseen].slice(0, n);
}
function gradeEx(x, ok) {
  const now = Date.now();
  const r = P.gram[x.id] || (P.gram[x.id] = { n: 0, ok: 0, streak: 0, due: now });
  r.n++; r.last = now;
  if (ok) { r.ok++; r.streak++; r.due = startOfDay() + [1, 3, 7, 21, 45][Math.min(r.streak - 1, 4)] * DAY; } else { r.streak = 0; r.due = now; }
  bump(); saveP();
}
routes.gram = (id) => {
  const g = C.g.find((x) => x.id === id); if (!g) { location.hash = '#/home'; return; }
  setTitle(g.title, `#/ch/${g.ch}`);
  const done = g.ex.filter((x) => P.gram[x.id] && P.gram[x.id].streak > 0).length;
  view.innerHTML = `<div class="card gbody">${g.body}</div><h3>Examples from the book</h3>` +
    g.examples.map((sid) => `<div class="card row">${playBtn(sid)}<div class="grow">${nlHTML(sid)}<div class="en small">${esc(C.s[sid].en)}</div></div></div>`).join('') +
    `<button class="primary big" id="prac">Practise (${g.ex.length} exercises · ${done} correct)</button>`;
  $('#prac').onclick = () => runExercises(shuffle(g.ex), { back: `#/gram/${id}`, label: g.title });
};
function runExercises(list, opts = {}) {
  let i = 0, right = 0;
  const next = () => {
    if (i >= list.length) {
      if (opts.onDone) return opts.onDone();
      view.innerHTML = `<div class="card center"><h2>${right} / ${list.length} correct</h2><p class="muted">Mistakes come back in Today's practice.</p><a class="btn primary" href="${opts.back || '#/home'}">Back</a></div>`;
      return;
    }
    show(list[i++]);
  };
  function feedback(x, ok, extra = '') {
    if (ok) right++;
    gradeEx(x, ok);
    const fb = $('#fb');
    fb.className = 'feedback ' + (ok ? 'ok' : 'bad');
    fb.innerHTML = `<b>${ok ? '✓ Correct' : '✗ Not quite'}</b>${extra}<div class="row" style="margin-top:8px">${x.s ? playBtn(x.s) : `<button class="play" id="tts">▶</button>`}<div class="grow"><div class="nl">${esc(x.full)}</div><div class="en small">${esc(x.en || '')}</div></div></div>${x.why ? `<div class="small" style="margin-top:6px">${esc(x.why)}</div>` : ''}`;
    fb.hidden = false;
    if ($('#tts')) $('#tts').onclick = () => speak(x.full);
    if (x.s) playS(x.s); else speak(x.full);
    $('#nx').hidden = false; $('#chk') && ($('#chk').hidden = true);
  }
  function show(x) {
    stopAudio();
    let h = progressLine(i - 1, list.length) + `<div class="card"><div class="mode">${opts.label ? esc(opts.label) : 'Grammar'} · ${i}/${list.length}</div>`;
    if (x.type === 'choice') {
      h += `<p class="nl xl">${esc(x.q).replace('___', '<b>___</b>')}</p><div class="opts">${x.opts.map((o, k) => `<button data-k="${k}">${esc(o)}</button>`).join('')}</div>`;
    } else if (x.type === 'type') {
      h += `<p class="nl">${esc(x.q).replace('___', '<b>___</b>')}</p><input type="text" id="ans" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="Your answer"><button class="primary big" id="chk" style="margin-top:10px">Check</button>`;
    } else {
      h += `<p class="muted small">Put the words in the right order${x.en ? ': <i>' + esc(x.en) + '</i>' : ''}</p><div class="tiles answer" id="ansT"></div><div class="tiles" id="pool"></div><div class="row"><button class="ghost" id="clr">Reset</button><span class="grow"></span><button class="primary" id="chk">Check</button></div>`;
    }
    h += `<div id="fb" hidden></div></div><button class="primary big" id="nx" hidden>Next</button>`;
    view.innerHTML = h;
    $('#nx').onclick = next;
    if (x.type === 'choice') {
      $$('.opts button').forEach((b) => { b.onclick = () => {
        if (!$('#fb').hidden) return;
        const k = +b.dataset.k; $$('.opts button')[x.a].classList.add('right'); if (k !== x.a) b.classList.add('wrong');
        feedback(x, k === x.a);
      }; });
    } else if (x.type === 'type') {
      const go = () => { const v = $('#ans').value; if (!v.trim()) return; const ok = x.a.some((a) => norm(a) === norm(v)); feedback(x, ok, ok ? '' : `<div class="small">Answer: <b>${esc(x.a[0])}</b></div>`); };
      $('#chk').onclick = go; $('#ans').onkeydown = (e) => { if (e.key === 'Enter') go(); };
      $('#ans').focus();
    } else {
      let tiles = shuffle(x.tiles); const target = norm(x.a[0]);
      for (let t = 0; t < 4 && norm(tiles.join(' ')) === target; t++) tiles = shuffle(x.tiles);
      const picked = [];
      const draw = () => {
        $('#pool').innerHTML = tiles.map((t, k) => `<button class="tile ${picked.includes(k) ? 'used' : ''}" data-k="${k}">${esc(t)}</button>`).join('');
        $('#ansT').innerHTML = picked.map((k, q) => `<button class="tile" data-q="${q}">${esc(tiles[k])}</button>`).join('');
        $$('#pool .tile').forEach((b) => { b.onclick = () => { if (!$('#fb').hidden) return; const k = +b.dataset.k; if (!picked.includes(k)) { picked.push(k); draw(); } }; });
        $$('#ansT .tile').forEach((b) => { b.onclick = () => { if (!$('#fb').hidden) return; picked.splice(+b.dataset.q, 1); draw(); }; });
      };
      draw();
      $('#clr').onclick = () => { if (!$('#fb').hidden) return; picked.length = 0; draw(); };
      $('#chk').onclick = () => {
        if (picked.length < tiles.length) { toast('Use all the words'); return; }
        const v = norm(picked.map((k) => tiles[k]).join(' '));
        const ok = x.a.some((a) => norm(a) === v);
        feedback(x, ok, ok ? '' : `<div class="small">Answer: <b>${esc(x.a[0])}</b></div>`);
      };
    }
  }
  next();
}

/* ------------------------------------------------------------------ drills (Q&A conversation) */
function pickDrills(n) {
  const ch = chapterOf(P.settings.chapter) || C.chapters[0];
  const items = ch.drills.map((d, k) => ({ q: d[0], a: d[1], k }));
  const st = (x) => P.drills[x.q];
  const wrong = items.filter((x) => st(x) && !st(x).lastOk);
  const unseen = items.filter((x) => !st(x));
  const old = items.filter((x) => st(x) && st(x).lastOk).sort((a, b) => st(a).last - st(b).last);
  return [...wrong, ...unseen, ...old].slice(0, n);
}
routes.drill = (n) => {
  const ch = chapterOf(n); if (!ch) { location.hash = '#/home'; return; }
  setTitle(`Q&A · ${ch.n}. ${ch.title}`, `#/ch/${n}`);
  const done = ch.drills.filter((d) => P.drills[d[0]] && P.drills[d[0]].lastOk).length;
  view.innerHTML = `<div class="card"><h2 style="margin-top:0">Questions &amp; answers</h2><p>You hear a question from the book. <b>Answer out loud</b>, then check the model answer.</p>
    <p class="small muted">${ch.drills.length} questions · ${done} answered well</p>
    <label class="row small"><input type="checkbox" id="qtext"> Show the question text</label></div>
    <button class="primary big" id="start">Start</button><div style="height:8px"></div><button class="big" id="mix">Shuffle</button>`;
  const go = (order) => { P.settings.qText = $('#qtext').checked; saveP(); runDrills(order, { back: `#/drill/${n}`, label: 'Q&A' }); };
  $('#qtext').checked = !!P.settings.qText;
  $('#start').onclick = () => go(ch.drills.map((d, k) => ({ q: d[0], a: d[1], k })));
  $('#mix').onclick = () => go(shuffle(ch.drills.map((d, k) => ({ q: d[0], a: d[1], k }))));
};
function runDrills(list, opts = {}) {
  let i = 0, good = 0;
  const next = () => {
    if (i >= list.length) {
      if (opts.onDone) return opts.onDone();
      view.innerHTML = `<div class="card center"><h2>${good} / ${list.length} answered well</h2><p class="muted">Answers you missed are added to your sentence review.</p><a class="btn primary" href="${opts.back || '#/home'}">Back</a></div>`;
      return;
    }
    show(list[i++]);
  };
  function show(x) {
    stopAudio();
    const q = C.s[x.q], a = C.s[x.a];
    view.innerHTML = progressLine(i - 1, list.length) + `<div class="card center"><div class="mode">${opts.label || 'Q&A'} · ${i}/${list.length}</div>
      <button class="play lg primary" id="pq" aria-label="Play question">▶</button>
      <div id="qt" class="${P.settings.qText ? '' : 'hidden-text'}" style="margin-top:12px">${nlHTML(x.q, 'xl')}</div>
      <p class="muted small">Answer out loud. ${P.settings.qText ? '' : 'Tap the blurred text to read the question.'}</p>${micBtn('')}</div>
      <button class="primary big" id="chk">Show answer</button><div id="ans"></div>`;
    $('#pq').onclick = () => playS(x.q);
    $('#qt').onclick = (e) => { if ($('#qt').classList.contains('hidden-text')) { e.stopPropagation(); $('#qt').classList.remove('hidden-text'); } };
    playS(x.q);
    $('#chk').onclick = () => {
      $('#chk').hidden = true;
      $('#qt').classList.remove('hidden-text');
      $('#ans').innerHTML = `<div class="card"><div class="small muted">Model answer</div><div class="row">${playBtn(x.a)}<div class="grow">${nlHTML(x.a, 'xl')}<div class="en">${esc(a.en)}</div></div></div>
        <div class="small muted" style="margin-top:8px">Question: ${esc(q.en)}</div>${noteHTML(x.a)}</div>
        <div class="grid2"><button class="big" style="background:var(--red-soft);color:var(--red)" id="no">✗ Not yet</button><button class="big" style="background:var(--green-soft);color:var(--green)" id="yes">✓ Got it</button></div>`;
      playS(x.a);
      const grade = (ok) => {
        const r = P.drills[x.q] || (P.drills[x.q] = { n: 0, ok: 0 });
        r.n++; if (ok) r.ok++; r.lastOk = ok; r.last = Date.now();
        if (ok) good++;
        else { const id = rid(x.a); const c = P.cards[id]; if (c) { c.due = Date.now(); } else P.cards[id] = { reps: 0, ivl: 0, ease: 2.5, lapses: 0, due: Date.now() }; }
        bump(); saveP(); next();
      };
      $('#no').onclick = () => grade(false); $('#yes').onclick = () => grade(true);
    };
  }
  next();
}

/* ------------------------------------------------------------------ chapter */
routes.ch = (n) => {
  const ch = chapterOf(n); if (!ch) { location.hash = '#/home'; return; }
  setTitle(`${ch.n}. ${ch.title}`, '#/home');
  const ids = chapterReviewIds(n);
  const known = ids.filter((i) => status(i) === 'known').length, learning = ids.filter((i) => status(i) === 'learning').length;
  const due = dueIds(n).length;
  const drillsOk = ch.drills.filter((d) => P.drills[d[0]] && P.drills[d[0]].lastOk).length;
  let h = `<div class="card"><div class="small muted">${esc(ch.en)}</div><div class="stats"><div><b>${ids.length}</b><span>sentences</span></div><div><b>${learning}</b><span>learning</span></div><div><b>${known}</b><span>known</span></div><div><b>${due}</b><span>due</span></div></div>${bar((known + learning * 0.5) / ids.length)}
    ${+P.settings.chapter === ch.n ? '' : `<button class="ghost" id="cur" style="margin-top:12px;width:100%">Make this my current chapter</button>`}</div>
    <div class="list">
    <a href="#/dlg/${n}"><span class="num">💬</span><span class="grow"><b>Dialogue</b><br><span class="small muted">Listen, read, repeat after the speakers</span></span></a>
    <a href="#/role/${n}"><span class="num">🎭</span><span class="grow"><b>Role-play</b><br><span class="small muted">Play one person in the dialogue</span></span></a>
    <a href="#/drill/${n}"><span class="num">❓</span><span class="grow"><b>Questions &amp; answers</b><br><span class="small muted">${ch.drills.length} questions · ${drillsOk} answered well</span></span></a>
    <a href="#/rv/${n}"><span class="num">↻</span><span class="grow"><b>Review this chapter</b><br><span class="small muted">All ${ids.length} sentences</span></span></a>
    <a href="#/sent/${n}"><span class="num">☰</span><span class="grow"><b>All sentences</b><br><span class="small muted">Browse with audio and translation</span></span></a></div>
    <h3>Grammar</h3><div class="list">`;
  for (const id of ch.grammar) {
    const g = C.g.find((x) => x.id === id); const ok = g.ex.filter((x) => P.gram[x.id] && P.gram[x.id].streak > 0).length;
    h += `<a href="#/gram/${id}"><span class="num">G</span><span class="grow"><b>${esc(g.title)}</b><br><span class="small muted">${ok}/${g.ex.length} exercises correct</span></span></a>`;
  }
  view.innerHTML = h + '</div>';
  if ($('#cur')) $('#cur').onclick = () => { P.settings.chapter = ch.n; saveP(); toast('Current chapter: ' + ch.n); route(); };
};
routes.rv = (n) => {
  const ch = chapterOf(n); if (!ch) { location.hash = '#/home'; return; }
  setTitle(`Review · ${ch.n}. ${ch.title}`, `#/ch/${n}`);
  view.innerHTML = `<div class="card"><p>How do you want to practise all ${chapterReviewIds(n).length} sentences?</p></div><div class="list">
    <button class="item" data-m="mixed"><span class="num">★</span><span class="grow"><b>Mixed</b><br><span class="small muted">Each sentence at its own level</span></span></button>
    <button class="item" data-m="listen"><span class="num">🎧</span><span class="grow"><b>Listen</b><br><span class="small muted">Hear it, then see it</span></span></button>
    <button class="item" data-m="read"><span class="num">📖</span><span class="grow"><b>Read aloud</b><br><span class="small muted">Read it, then hear the speaker</span></span></button>
    <button class="item" data-m="say"><span class="num">🗣</span><span class="grow"><b>Say it in Dutch</b><br><span class="small muted">From English to Dutch</span></span></button></div>`;
  $$('[data-m]').forEach((b) => { b.onclick = () => runReview(chapterReviewIds(n), { mode: b.dataset.m, back: `#/ch/${n}`, label: `Chapter ${n}` }); });
};
routes.sent = (n, filter = 'all') => {
  const ch = chapterOf(n); if (!ch) { location.hash = '#/home'; return; }
  setTitle(`Sentences · ${ch.n}`, `#/ch/${n}`);
  const groups = { all: [...ch.dialogue, ...ch.drills.flat(), ...ch.listening], d: ch.dialogue, q: ch.drills.flat(), l: ch.listening };
  const ids = (groups[filter] || groups.all).filter((id) => !C.s[id].n);
  const tab = (k, t) => `<button class="${filter === k ? 'on' : ''}" data-f="${k}">${t}</button>`;
  view.innerHTML = `<div class="seg">${tab('all', 'All')}${tab('d', 'Dialogue')}${tab('q', 'Q&amp;A')}${ch.listening.length ? tab('l', 'Listening') : ''}</div>` +
    ids.map((id) => `<div class="card row" style="padding:12px"><span class="dot ${status(rid(id))}"></span><div class="grow">${nlHTML(id)}<div class="en small">${esc(C.s[id].en)}</div></div>${playBtn(id)}</div>`).join('');
  $$('[data-f]').forEach((b) => { b.onclick = () => { location.hash = `#/sent/${n}/${b.dataset.f}`; }; });
};

/* ------------------------------------------------------------------ dialogue */
routes.dlg = (n) => {
  const ch = chapterOf(n); if (!ch) { location.hash = '#/home'; return; }
  setTitle(ch.dialogueTitle || `Dialogue · ${ch.n}`, `#/ch/${n}`);
  const showEn = P.settings.showEn;
  view.innerHTML = `<div class="grid2"><button id="all">▶ Play all</button><button id="rep">🔁 Repeat after me</button></div>
    <div class="row" style="margin:10px 2px"><label class="row small grow"><input type="checkbox" id="en" ${showEn ? 'checked' : ''}> English</label><a class="btn primary" href="#/role/${n}">🎭 Role-play</a></div>
    <div class="card" style="padding:8px" id="lines">` +
    ch.dialogue.map((id) => {
      const s = C.s[id];
      if (s.n) return `<div class="line narr">${esc(s.nl)}</div>`;
      return `<div class="line" data-s="${id}"><div class="txt"><div class="sp">${esc(s.sp)}</div>${nlHTML(id)}<div class="en small" ${showEn ? '' : 'hidden'}>${esc(s.en)}</div><div class="turn small" hidden>🗣 Your turn…</div></div>${playBtn(id)}${micBtn(id)}</div>`;
    }).join('') + '</div>';
  $('#en').onchange = () => { P.settings.showEn = $('#en').checked; saveP(); $$('#lines .en').forEach((e) => { e.hidden = !P.settings.showEn; }); };
  const spoken = ch.dialogue.filter((id) => !C.s[id].n);
  let running = false;
  const reset = () => { running = false; $('#all').textContent = '▶ Play all'; $('#rep').textContent = '🔁 Repeat after me'; $$('.line.cur').forEach((l) => l.classList.remove('cur')); $$('.turn').forEach((t) => { t.hidden = true; }); };
  const run = async (repeat) => {
    if (running) { stopAudio(); reset(); return; }
    running = true; (repeat ? $('#rep') : $('#all')).textContent = '■ Stop';
    for (const id of spoken) {
      if (!running) break;
      const el = $(`.line[data-s="${id}"]`); $$('.line.cur').forEach((l) => l.classList.remove('cur')); el.classList.add('cur');
      el.scrollIntoView({ block: 'center', behavior: 'smooth' });
      const t0 = Date.now();
      const ok = await playS(id);
      if (!ok || !running) break;
      if (repeat) {
        const turn = $('.turn', el); turn.hidden = false;
        await sleep(Math.max(1500, (Date.now() - t0) * 1.3 + 600));
        turn.hidden = true;
      } else await sleep(350);
    }
    reset();
  };
  $('#all').onclick = () => run(false);
  $('#rep').onclick = () => run(true);
};

/* ------------------------------------------------------------------ role-play */
routes.role = (n) => {
  const ch = chapterOf(n); if (!ch) { location.hash = '#/home'; return; }
  setTitle(`Role-play · ${ch.n}`, `#/ch/${n}`);
  const count = (sp) => ch.dialogue.filter((id) => isMine(C.s[id], sp)).length;
  view.innerHTML = `<div class="card"><p>Choose who you are. The app plays the other people with the book's audio. When it's your turn, say your line out loud, then check.</p>
    <label class="row small"><input type="checkbox" id="hint" ${P.settings.roleHint ? 'checked' : ''}> Show the English of my line as a hint</label></div>
    <div class="list">${ch.speakers.map((sp) => `<button class="item" data-sp="${esc(sp)}"><span class="num">${esc(sp[0])}</span><span class="grow"><b>${esc(sp)}</b><br><span class="small muted">${count(sp)} lines</span></span></button>`).join('')}</div>`;
  $('#hint').onchange = () => { P.settings.roleHint = $('#hint').checked; saveP(); };
  $$('[data-sp]').forEach((b) => { b.onclick = () => rolePlay(ch, b.dataset.sp); });
};
const isMine = (s, me) => !!s.sp && (s.sp === me || s.sp.split(' en ').includes(me));
async function rolePlay(ch, me) {
  stopAudio();
  const run = ++runId;
  view.innerHTML = `<div class="card" style="padding:8px" id="chat"></div><div id="ctl"></div>`;
  const chat = $('#chat'), ctl = $('#ctl');
  const add = (html) => { chat.insertAdjacentHTML('beforeend', html); chat.lastElementChild.scrollIntoView({ block: 'end', behavior: 'smooth' }); return chat.lastElementChild; };
  const alive = () => run === runId;
  for (const id of ch.dialogue) {
    if (!alive()) return;
    const s = C.s[id];
    if (s.n) { add(`<div class="line narr">${esc(s.nl)}</div>`); continue; }
    if (!isMine(s, me)) {
      const el = add(`<div class="line cur"><div class="txt"><div class="sp">${esc(s.sp)}</div>${nlHTML(id)}</div>${playBtn(id)}</div>`);
      await playS(id); el.classList.remove('cur'); await sleep(250);
      continue;
    }
    const el = add(`<div class="line cur" style="background:var(--orange-soft)"><div class="txt"><div class="sp">You (${esc(me)})</div>
      <div class="me-hint">${P.settings.roleHint ? `<span class="en">${esc(s.en)}</span>` : '<span class="muted">Your line…</span>'}</div><div class="me-nl" hidden>${nlHTML(id)}</div></div>${micBtn('')}</div>`);
    await new Promise((resolve) => {
      ctl.innerHTML = `<div class="grid2" style="margin-top:10px"><button id="hw">Hint: first word</button><button class="primary" id="ck">Check</button></div>`;
      $('#hw').onclick = () => { $('.me-hint', el).insertAdjacentHTML('beforeend', ` <b>${esc(firstWord(s.nl))}…</b>`); $('#hw').disabled = true; };
      $('#ck').onclick = async () => {
        $('.me-nl', el).hidden = false;
        ctl.innerHTML = `<button class="primary big" id="nx" style="margin-top:10px">Next ▶</button>`;
        $('#nx').onclick = () => { ctl.innerHTML = ''; resolve(); };
        playS(id);
      };
    });
    el.classList.remove('cur'); el.style.background = '';
  }
  if (!alive()) return;
  ctl.innerHTML = `<div class="card center" style="margin-top:10px"><h2>Well done! 🎉</h2><p class="muted">Try the other role too.</p><div class="row" style="justify-content:center">${ch.speakers.filter((x) => x !== me).map((x) => `<button data-sp2="${esc(x)}">Play ${esc(x)}</button>`).join('')}</div></div>`;
  $$('[data-sp2]').forEach((b) => { b.onclick = () => rolePlay(ch, b.dataset.sp2); });
}

/* ------------------------------------------------------------------ review tab, progress, settings */
routes.review = () => {
  setTitle('Review');
  const due = dueIds(); const fresh = newOrder();
  view.innerHTML = `<div class="card"><div class="stats" style="grid-template-columns:1fr 1fr"><div><b>${due.length}</b><span>due now</span></div><div><b>${fresh.length}</b><span>not seen yet</span></div></div>
    <button class="primary big" id="rd" ${due.length ? '' : 'disabled'}>Review due sentences</button><div style="height:8px"></div>
    <button class="big" id="rn" ${fresh.length ? '' : 'disabled'}>Learn 5 new sentences</button></div><h3>Practise a chapter</h3><div class="list">` +
    C.chapters.map((c) => `<a href="#/rv/${c.n}"><span class="num">${c.n}</span><span class="grow"><b>${esc(c.title)}</b><br><span class="small muted">${dueIds(c.n).length} due</span></span></a>`).join('') + '</div>';
  $('#rd').onclick = () => runReview(due, { label: 'Due', back: '#/review' });
  $('#rn').onclick = () => runReview(fresh.slice(0, 5), { label: 'New', back: '#/review' });
};
routes.progress = () => {
  setTitle('Progress');
  const days = []; for (let k = 6; k >= 0; k--) { const t = Date.now() - k * DAY; days.push([new Date(t).toLocaleDateString('en', { weekday: 'short' }), P.days[dayKey(t)] || 0]); }
  const mx = Math.max(10, ...days.map((d) => d[1]));
  let h = `<div class="card"><div class="stats"><div><b>${streak()}</b><span>day streak</span></div><div><b>${P.days[dayKey()] || 0}</b><span>today</span></div><div><b>${Object.keys(P.cards).length}</b><span>sentences seen</span></div><div><b>${Object.keys(P.days).length}</b><span>days active</span></div></div>
    <div class="row" style="align-items:flex-end;height:80px;gap:6px">${days.map(([d, v]) => `<div class="grow center"><div style="height:${Math.round((v / mx) * 60)}px;background:var(--blue);border-radius:4px 4px 0 0;min-height:2px"></div><div class="small muted">${d}</div></div>`).join('')}</div></div>`;
  for (const ch of C.chapters) {
    const ids = chapterReviewIds(ch.n); const k = ids.filter((i) => status(i) === 'known').length, l = ids.filter((i) => status(i) === 'learning').length;
    const gx = ch.grammar.flatMap((g) => C.g.find((x) => x.id === g).ex); const gok = gx.filter((x) => P.gram[x.id] && P.gram[x.id].streak > 0).length;
    const dok = ch.drills.filter((d) => P.drills[d[0]] && P.drills[d[0]].lastOk).length;
    h += `<div class="card"><b>${ch.n}. ${esc(ch.title)}</b><div class="small muted" style="margin:6px 0">Sentences: ${k} known · ${l} learning · ${ids.length - k - l} new</div>${bar((k + l * 0.5) / ids.length)}
      <div class="small muted" style="margin-top:8px">Grammar: ${gok}/${gx.length} correct · Q&amp;A: ${dok}/${ch.drills.length} answered well</div></div>`;
  }
  const weak = Object.entries(P.cards).filter(([, c]) => c.lapses >= 2).sort((a, b) => b[1].lapses - a[1].lapses).slice(0, 8);
  if (weak.length) h += `<h3>Hardest sentences</h3>` + weak.map(([id]) => `<div class="card row" style="padding:12px">${playBtn(id)}<div class="grow">${nlHTML(id)}<div class="en small">${esc(C.s[id].en)}</div></div></div>`).join('');
  view.innerHTML = h;
};
routes.settings = () => {
  setTitle('Settings');
  const s = P.settings;
  const opt = (v, cur, t) => `<option value="${v}" ${String(v) === String(cur) ? 'selected' : ''}>${t || v}</option>`;
  view.innerHTML = `<div class="card"><label>Current chapter<select id="sc">${C.chapters.map((c) => opt(c.n, s.chapter, `${c.n}. ${c.title}`)).join('')}</select></label>
    <div style="height:10px"></div><label>New sentences per day<select id="sn">${[5, 10, 15, 20, 30].map((v) => opt(v, s.newPerDay)).join('')}</select></label>
    <div style="height:10px"></div><label>Audio speed<select id="sr">${opt(0.75, s.rate, 'Slow (0.75×)')}${opt(0.9, s.rate, 'A bit slower (0.9×)')}${opt(1, s.rate, 'Normal')}</select></label>
    <label class="row" style="margin-top:12px"><input type="checkbox" id="sa" ${s.autoplay ? 'checked' : ''}> Play audio automatically</label></div>
    <div class="card"><b>Backup</b><p class="small muted">Your progress is saved on this phone. Export it now and then, so you can restore it.</p>
    <div class="grid2"><button id="ex">Export</button><button id="im">Import</button></div><input type="file" id="file" accept=".json,application/json" hidden></div>
    <div class="card"><div class="grid2"><button class="ghost" id="lock">Lock app</button><button class="ghost" id="upd">Check for update</button></div>
    <p class="small muted" style="margin-top:12px">Version ${esc(C.v)} · built ${esc(C.built)} · chapters ${C.chapters.map((c) => c.n).join(', ')}</p>
    <button class="ghost" id="reset" style="width:100%;color:var(--red)">Reset all progress</button></div>`;
  $('#sc').onchange = (e) => { s.chapter = +e.target.value; saveP(); };
  $('#sn').onchange = (e) => { s.newPerDay = +e.target.value; saveP(); };
  $('#sr').onchange = (e) => { s.rate = +e.target.value; saveP(); };
  $('#sa').onchange = (e) => { s.autoplay = e.target.checked; saveP(); };
  $('#ex').onclick = () => {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([JSON.stringify(P)], { type: 'application/json' }));
    a.download = `dutch-progress-${dayKey()}.json`; document.body.appendChild(a); a.click(); a.remove();
  };
  $('#im').onclick = () => $('#file').click();
  $('#file').onchange = () => {
    const f = $('#file').files[0]; if (!f) return;
    const r = new FileReader();
    r.onload = () => {
      try { const d = JSON.parse(r.result); if (!d.cards || !d.settings) throw new Error('bad'); LS.set('nl.progress', d); loadP(); toast('Progress restored'); route(); }
      catch (e) { toast('This is not a backup file of this app'); }
    };
    r.readAsText(f);
  };
  $('#lock').onclick = () => { localStorage.removeItem('nl.k'); KEY = null; C = null; location.hash = '#/home'; route(); };
  $('#upd').onclick = async () => {
    if (!('serviceWorker' in navigator)) return;
    const reg = await navigator.serviceWorker.getRegistration(); if (!reg) return;
    try { await reg.update(); } catch (e) { toast('No internet'); return; }
    toast(reg.installing || reg.waiting ? 'Downloading the update…' : 'You have the latest version');
  };
  $('#reset').onclick = () => { if (confirm('Delete all progress on this phone? This cannot be undone.') && confirm('Are you sure?')) { localStorage.removeItem('nl.progress'); loadP(); toast('Progress reset'); route(); } };
};

/* ------------------------------------------------------------------ boot */
function netChip(t, cls) { const n = $('#net'); n.textContent = t; n.className = 'chip ' + (cls || ''); }
function registerSW() {
  if (!('serviceWorker' in navigator)) { netChip('online only', 'warn'); return; }
  const first = !navigator.serviceWorker.controller;
  netChip(first ? 'saving offline…' : 'offline ✓', first ? 'warn' : 'ok');
  navigator.serviceWorker.addEventListener('message', (e) => {
    const d = e.data || {};
    if (d.type === 'progress' && d.total) {
      const pct = Math.min(100, Math.round((d.done / d.total) * 100));
      netChip(pct < 100 ? `${first ? 'saving offline' : 'downloading update'} ${pct}%` : (first ? 'offline ✓' : 'update ready'), pct < 100 ? 'warn' : 'ok');
    }
  });
  navigator.serviceWorker.register('sw.js').then((reg) => {
    const watch = (w) => w && w.addEventListener('statechange', () => {
      if (w.state === 'installed' && navigator.serviceWorker.controller) {
        pendingReg = reg; netChip('update ready', 'ok');
        toast('New version downloaded – restarting…');
      }
    });
    reg.addEventListener('updatefound', () => watch(reg.installing));
    if (reg.waiting && navigator.serviceWorker.controller) pendingReg = reg;
    if (navigator.onLine) reg.update().catch(() => {});
    setInterval(() => { if (navigator.onLine) reg.update().catch(() => {}); }, 30 * 60 * 1000);
  }).catch(() => netChip('online only', 'warn'));
  navigator.serviceWorker.ready.then(() => { if (!pendingReg) netChip('offline ✓', 'ok'); });
}
let reloading = false;
if ('serviceWorker' in navigator) {
  // A new version took over this page: reload so the page runs the new version too.
  // (The very first install also takes over the page, but then nothing needs reloading.)
  const hadController = !!navigator.serviceWorker.controller;
  navigator.serviceWorker.addEventListener('controllerchange', () => {
    if (!reloading && (hadController || pendingReg || sessionStorage.getItem('nl.updating'))) { reloading = true; location.reload(); }
  });
}
// A version that finished downloading earlier is switched on as soon as the app opens.
async function applyWaitingUpdate() {
  if (!('serviceWorker' in navigator) || !navigator.serviceWorker.controller) return false;
  const reg = await navigator.serviceWorker.getRegistration();
  if (!reg || !reg.waiting) return false;
  sessionStorage.setItem('nl.updating', '1');
  reg.waiting.postMessage('skip');
  return true;
}
async function boot() {
  loadP();
  try {
    if (await applyWaitingUpdate()) { view.innerHTML = '<div class="card center">Updating…</div>'; setTimeout(() => location.reload(), 4000); return; }
  } catch (e) { /* keep going with the current version */ }
  sessionStorage.removeItem('nl.updating');
  try { META = await (await fetch('meta.json', { cache: 'no-cache' })).json(); }
  catch (e) { view.innerHTML = '<div class="card">Could not load the app. Open it once with internet.</div>'; return; }
  const lastV = LS.get('nl.ver', null);
  if (lastV !== META.v) {
    if (lastV || Object.keys(P.cards || {}).length) setTimeout(() => toast(`Updated to version ${META.v} ✓`), 800);
    LS.set('nl.ver', META.v);
  }
  const k = LS.get('nl.k', null);
  if (k) { try { await useBits(b64dec(k)); await loadContent(); } catch (e) { C = null; KEY = null; } }
  route();
  registerSW();
}
boot();
