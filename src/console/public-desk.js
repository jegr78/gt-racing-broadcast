/* The public Race Engineer desk's side of the timing host (#1714): it receives what the relay
   published and answers the desk page's requests from it. It never sends anything. */
(() => {
  'use strict';
  const base = location.pathname.replace(/\/+$/, '');
  const items = new Map();      // pushed key -> {v, data}
  const opened = new Map();     // key + version -> data, or the time a fetch failed
  const loading = new Set();
  const OPENED_MAX = 24, RETRY_MS = 5000, QUIET_MS = 12000;
  let live = null, liveAt = 0, samples = [], generation = null, running = null;
  let failures = 0, chain = Promise.resolve();

  async function unpack(z) {
    const bytes = Uint8Array.from(atob(z), c => c.charCodeAt(0));
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
    return JSON.parse(await new Response(stream).text());
  }

  // The running lap comes in finished sections plus its tail: only a complete set replaces the shown one.
  function assemble() {
    const doc = items.get('run')?.data;
    if (!doc) { running = null; return; }
    const rows = {};
    for (const part of ['t', 'd']) {
      const found = doc[part].parts.map((v, i) => { const it = items.get(`run.${part}${i}`); return it?.v === v ? it.data : null; });
      if (found.includes(null)) return;
      rows[part] = found.flat().concat(doc[part].tail);
    }
    const lap = {...doc.lap, trace: rows.t};
    running = {lap, pair: doc.pair && {...doc.pair, delta: rows.d}};
  }

  async function put(m) {
    items.set(m.key, {v: m.v, data: await unpack(m.z)});
    if (m.key.startsWith('run')) assemble();
  }

  function onLive(m) {
    const snap = m.data.snap, age = Number(m.age_s) || 0;
    if (!snap) { live = null; return; }
    if (snap.generation !== generation) { generation = snap.generation; samples = []; }
    samples.push(...m.data.trace.samples);
    if (samples.length > 600) samples = samples.slice(-300);
    live = snap; liveAt = performance.now() - age * 1000;
    guest.changed?.();
  }

  // The moving values between two live readings.
  function onFast(m) {
    if (!live) return;
    samples.push(...m.trace.samples);
    live = {...live, dash: live.dash && m.dash ? {...live.dash, ...m.dash} : live.dash, instruments: {...live.instruments, ...m.instruments}};
    guest.changed?.();
  }

  function onMessage(m) {
    if (m.t === 'live') onLive(m);
    else if (m.t === 'fast') onFast(m);
    else if (m.t === 'put') return put(m);
    else if (m.t === 'drop') { for (const k of m.keys) items.delete(k); }
    else if (m.t === 'end') guest.ended = 'This desk link has ended.';
  }

  const index = () => items.get('history')?.data.index || {};

  // A completed lap or comparison, fetched from the host once a guest opens it.
  function load(entry) {
    if (!entry) return null;
    const [key, v] = entry, id = key + v, held = opened.get(id);
    if (held && typeof held !== 'number') return held;
    if (loading.has(id) || (held && performance.now() - held < RETRY_MS)) return null;
    loading.add(id);
    fetch(`${base}/d/${key}`, {cache: 'no-store'}).then(async r => {
      if (!r.ok) throw new Error(String(r.status));
      const doc = await r.json();
      if (doc.v !== v) throw new Error('changed');
      opened.set(id, await unpack(doc.z));
      while (opened.size > OPENED_MAX) opened.delete(opened.keys().next().value);
    }).catch(() => opened.set(id, performance.now())).finally(() => loading.delete(id));
    return null;
  }

  function lap(id) {
    if (running?.lap.id === id) return running.lap;
    return load(index()[id]?.lap);
  }
  const answer = (data) => data ? {state: 'ready', ...data} : {state: 'pending'};

  const routes = {
    access: () => ({analysis_available: !!live && items.has('history'), references: []}),
    snapshot() {
      const quiet = performance.now() - liveAt;
      if (!live || quiet > QUIET_MS) throw new Error('no live data');
      const snap = structuredClone(live), r = snap.receipt;
      if (r?.packet_age_s != null) r.packet_age_s += quiet / 1000;
      return snap;
    },
    history(q) {
      const h = items.get('history').data;
      return {generation: h.generation, revision: h.revision, changed: q.since !== h.revision, laps: h.laps, sessions: h.sessions};
    },
    lap(q) {
      const found = lap(q.id);
      if (!found && items.get('history').data.laps.some(r => r.id === q.id && r.detail_state !== 'ready')) return {state: 'unavailable'};
      return answer(found && {lap: found});
    },
    compare(q) {
      const pair = running?.lap.id === q.b ? running.pair : load(index()[q.b]?.cmp), a = lap(q.a), b = lap(q.b);
      return answer(pair?.a === q.a && a && b ? {...pair, a, b} : null);
    },
    trace: (q) => ({generation, samples: q.since ? samples.filter(s => s.t > Number(q.since)) : samples.slice()}),
    outline(q) {
      const line = items.get('outline')?.data;
      return line?.track_id === q.track ? {state: 'ready', trace: line.trace} : {state: 'unavailable', trace: []};
    },
  };

  const guest = window.DeskGuest = {
    ended: '',
    changed: null,              // the page redraws its moving values
    values: () => live,
    async request(route, query) { return routes[route.split('/').pop()](query); },
    // [lap id, 'pinned' | 'best'] the relay compares lap `b` with.
    reference(b) {
      if (running?.lap.id === b) return running.pair ? [running.pair.a, running.pair.kind] : ['', ''];
      return index()[b]?.ref || ['', ''];
    },
  };

  function connect() {
    const sock = new WebSocket(location.origin.replace(/^http/, 'ws') + base + '/ws');
    sock.onopen = () => { failures = 0; };
    sock.onmessage = (e) => { chain = chain.then(() => onMessage(JSON.parse(e.data))).catch(() => {}); };
    sock.onclose = () => {
      if (guest.ended) return;
      failures++;
      // A link that never opens again stops asking: each try costs the league a request.
      if (failures > 40) { guest.ended = 'This desk is not available. Reload the page to try again.'; return; }
      setTimeout(connect, Math.min(60000, 1000 * 2 ** Math.min(failures, 6)) * (0.75 + Math.random() / 2));
    };
  }
  if (window.DecompressionStream) connect();
  else guest.ended = 'This browser is too old for this desk. Please update it. An iPhone or iPad needs iOS 16.4 or newer.';
})();
