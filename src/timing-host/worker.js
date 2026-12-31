// The league's timing host (#1161): a Cloudflare Worker that fans the relay's public
// live timing out to viewers. One Durable Object room per timing link id; the relay
// publishes over one WebSocket, viewers attach through the Hibernation API.
// Deploy bundles this module with page.js, desk-page.js (the viewer pages as strings) and
// index.js. A second kind of room under /e/ carries the public read-only Race Engineer desk
// (#1714): keyed items the relay keeps current, the live values and the latest OBS still.

const LINK_ID = /^[A-Za-z0-9_-]{16,64}$/;
const ROUTE = /^\/([te])\/([^/]+)(\/ws|\/publish|\/d\/[a-z0-9.]{1,64})?$/;
const PROTOCOL_V = "1";
const PERSIST_EVERY_MS = 30 * 1000;
const ORPHAN_MS = 30 * 60 * 1000;
const TOMBSTONE_MS = 7 * 24 * 60 * 60 * 1000;
// Brand logos reach viewers over their socket, never as requests. The relay's caps
// (brand_logos.MAX_BYTES, MAX_LOGOS); SQLite storage takes 8 MB per value and a socket
// message up to 32 MiB, so a base64 logo always fits.
const BRAND_KEY = /^[a-z0-9-]{1,64}$/;
const BRAND_MAX_BYTES = 256 * 1024;
const MAX_BRANDS = 64;
const PNG_MAGIC = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];

// The desk's caps; the relay stays far below them (public_desk.py, public_desk_publish.py).
const ITEM_KEY = /^[a-z0-9.]{1,64}$/;
const ITEM_MAX_CHARS = 1024 * 1024;
const MAX_ITEMS = 512;
const STILL_MAX_CHARS = 512 * 1024;
const BASE64 = /^[A-Za-z0-9+/]+={0,2}$/;
const RUNNING = "run"; // replaced every few seconds, so it is never stored

let PAGE = "";
let DESK_PAGE = "";

export function setPage(html) {
  PAGE = html;
}

export function setDeskPage(html) {
  DESK_PAGE = html;
}

// Older Safari versions do not count wss: as 'self', so the socket origin is named too.
function pageCsp(host) {
  return "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; " +
    `img-src 'self' data: blob:; connect-src 'self' wss://${host}; base-uri 'none'; ` +
    "form-action 'none'; frame-ancestors 'none'";
}

function text(body, status, type = "text/plain; charset=utf-8", host = null) {
  const headers = { "content-type": type, "cache-control": "no-store", "x-content-type-options": "nosniff" };
  if (host) headers["content-security-policy"] = pageCsp(host);
  return new Response(body, { status, headers });
}

const MIN_KEY = 16;

// The publisher's Authorization header against the deployed key; no key, no publisher.
function publisherAllowed(header, key) {
  if (typeof key !== "string" || key.length < MIN_KEY) return false;
  return sameKey(header, `Bearer ${key}`);
}

function sameKey(given, expected) {
  if (typeof given !== "string" || typeof expected !== "string" || !expected) return false;
  let diff = given.length ^ expected.length;
  for (let i = 0; i < given.length; i++) {
    diff |= given.charCodeAt(i) ^ expected.charCodeAt(i % expected.length);
  }
  return diff === 0;
}

// The PNG in a brand frame, or null for anything else.
function brandPng(b64) {
  if (typeof b64 !== "string" || b64.length > Math.ceil(BRAND_MAX_BYTES / 3) * 4) return null;
  let raw;
  try {
    raw = atob(b64);
  } catch (_e) {
    return null;
  }
  if (raw.length > BRAND_MAX_BYTES || raw.length < PNG_MAGIC.length) return null;
  const bytes = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  return PNG_MAGIC.every((b, i) => bytes[i] === b) ? bytes : null;
}

function utcDay(ms) {
  return Math.floor(ms / 86400000);
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/version") return text(env.RACECAST_VERSION || "", 200);
    const m = url.pathname.match(ROUTE);
    if (!m || !LINK_ID.test(m[2])) return text("not found", 404);
    const isData = (m[3] || "").startsWith("/d/");
    if (isData && m[1] !== "e") return text("not found", 404);
    const isSocket = m[3] !== undefined && !isData;
    if (m[3] === "/publish") {
      const auth = request.headers.get("Authorization") || "";
      if (!publisherAllowed(auth, env.PUBLISH_KEY)) return text("unauthorized", 401);
      if (url.searchParams.get("v") !== PROTOCOL_V) return text("unsupported protocol version", 400);
    }
    if (isSocket && request.headers.get("Upgrade") !== "websocket") {
      return text("expected a WebSocket upgrade", 426);
    }
    if (!isSocket && request.method !== "GET") return text("method not allowed", 405);
    // The prefix keeps a desk's room apart from a timing room with the same link id.
    return env.ROOMS.get(env.ROOMS.idFromName(m[1] === "e" ? `e:${m[2]}` : m[2])).fetch(request);
  },
};

export class TimingRoom {
  constructor(ctx, env) {
    this.ctx = ctx;
    this.env = env;
    this.loaded = false;
    this.phase = null; // null (unknown) | "live" | "ended"
    this.state = null;
    this.stateAt = null;
    this.moved = null;
    this.day = null;
    this.requestsToday = 0;
    this.lastPersist = 0;
    this.brands = []; // keys stored as brand:<key> (base64 PNG)
    this.desk = false; // the public Race Engineer desk instead of the timing
    this.items = {}; // desk: key -> {v, push}; a value is stored as item:<key>
    this.values = new Map(); // desk: the pushed values held in memory
    this.still = null; // desk: the latest OBS still, in memory only
  }

  now() {
    return Date.now();
  }

  async load() {
    if (this.loaded) return;
    const s = this.ctx.storage;
    this.phase = (await s.get("phase")) ?? null;
    this.state = (await s.get("state")) ?? null;
    this.stateAt = (await s.get("state_at")) ?? null;
    this.moved = (await s.get("moved")) ?? null;
    this.day = (await s.get("day")) ?? null;
    this.requestsToday = (await s.get("requests_today")) ?? 0;
    this.brands = (await s.get("brands")) ?? [];
    this.desk = (await s.get("kind")) === "desk";
    this.items = (await s.get("items")) ?? {};
    this.loaded = true;
  }

  viewers() {
    return this.ctx.getWebSockets("viewer");
  }

  publishers() {
    return this.ctx.getWebSockets("publisher");
  }

  broadcast(message) {
    for (const ws of this.viewers()) {
      try {
        ws.send(message);
      } catch (_e) {
        // a viewer that went away; the runtime closes it
      }
    }
  }

  async fetch(request) {
    await this.load();
    const url = new URL(request.url);
    const m = url.pathname.match(ROUTE) || [];
    if (m[1] === "e") this.desk = true;
    if (m[3] === "/publish") return this.acceptPublisher();
    this.countRequest();
    if (m[3] === "/ws") return this.acceptViewer();
    if (m[3]) return this.serveItem(m[3].slice(3));
    if (this.phase === "live") {
      return text(this.desk ? DESK_PAGE : PAGE, 200, "text/html; charset=utf-8", url.host);
    }
    if (this.phase === "ended") return text("this timing link has ended", 410);
    return text("unknown timing link", 404);
  }

  async onBrand(msg) {
    if (!BRAND_KEY.test(msg.key) || !brandPng(msg.png) || this.phase !== "live") return;
    const known = this.brands.includes(msg.key);
    if (!known && this.brands.length >= MAX_BRANDS) return;
    if (!known) this.brands = [...this.brands, msg.key];
    await this.ctx.storage.put({ [`brand:${msg.key}`]: msg.png, brands: this.brands });
    this.broadcast(JSON.stringify({ t: "brand", key: msg.key, png: msg.png }));
  }

  async sendBrands(ws) {
    for (const key of this.brands) {
      const png = await this.ctx.storage.get(`brand:${key}`);
      if (typeof png === "string") ws.send(JSON.stringify({ t: "brand", key, png }));
    }
  }

  async acceptPublisher() {
    if (this.phase === "ended") return text("this timing link has ended", 410);
    for (const old of this.publishers()) old.close(1000, "replaced by a newer publisher");
    const pair = new WebSocketPair();
    this.ctx.acceptWebSocket(pair[1], ["publisher"]);
    await this.ctx.storage.deleteAlarm();
    if (this.phase === "live") this.broadcast(JSON.stringify({ t: "publisher", up: true }));
    if (this.desk) {
      const items = Object.fromEntries(Object.entries(this.items).map(([k, i]) => [k, i.v]));
      pair[1].send(JSON.stringify({ t: "have", items }));
    }
    return new Response(null, { status: 101, webSocket: pair[0] });
  }

  async acceptViewer() {
    if (this.phase === "ended") return text("this timing link has ended", 410);
    if (this.phase !== "live") return text("unknown timing link", 404);
    const pair = new WebSocketPair();
    const ws = pair[1];
    this.ctx.acceptWebSocket(ws, ["viewer"]);
    if (this.desk) await this.sendDesk(ws);
    else if (this.state) ws.send(this.replay());
    await this.sendBrands(ws);
    if (this.moved) ws.send(JSON.stringify({ t: "moved", to: this.moved }));
    if (this.publishers().length === 0) ws.send(JSON.stringify({ t: "publisher", up: false }));
    return new Response(null, { status: 101, webSocket: pair[0] });
  }

  async item(key) {
    const known = this.items[key];
    if (!known) return null;
    const z = this.values.get(key) ?? (await this.ctx.storage.get(`item:${key}`));
    return typeof z === "string" ? { ...known, z } : null;
  }

  // A completed lap or its comparison: guests fetch one when they open it.
  async serveItem(key) {
    if (this.phase !== "live") return text("unknown desk link", this.phase === "ended" ? 410 : 404);
    const item = await this.item(key);
    if (!item) return text("not found", 404);
    return text(JSON.stringify({ v: item.v, z: item.z }), 200, "application/json; charset=utf-8");
  }

  // Everything a guest who just joined needs, the running lap from its start included.
  async sendDesk(ws) {
    for (const key of Object.keys(this.items)) {
      if (!this.items[key].push) continue;
      const item = await this.item(key);
      if (item) ws.send(JSON.stringify({ t: "put", key, v: item.v, z: item.z }));
    }
    if (this.state) ws.send(this.replay());
    if (this.still) ws.send(this.still);
  }

  async onPut(msg) {
    if (typeof msg.key !== "string" || !ITEM_KEY.test(msg.key) || typeof msg.v !== "string" || msg.v.length > 64) return;
    if (typeof msg.z !== "string" || msg.z.length > ITEM_MAX_CHARS || !BASE64.test(msg.z)) return;
    if (!(msg.key in this.items) && Object.keys(this.items).length >= MAX_ITEMS) return;
    const push = msg.push === true;
    this.items[msg.key] = { v: msg.v, push };
    if (push) this.values.set(msg.key, msg.z);
    if (msg.key !== RUNNING) await this.ctx.storage.put({ [`item:${msg.key}`]: msg.z, items: this.stored() });
    if (push) this.broadcast(JSON.stringify({ t: "put", key: msg.key, v: msg.v, z: msg.z }));
  }

  stored() {
    const { [RUNNING]: _running, ...rest } = this.items;
    return rest;
  }

  async onDrop(msg) {
    const keys = (Array.isArray(msg.keys) ? msg.keys : []).filter((k) => typeof k === "string" && k in this.items);
    if (!keys.length) return;
    for (const key of keys) {
      delete this.items[key];
      this.values.delete(key);
      if (key !== RUNNING) await this.ctx.storage.delete(`item:${key}`);
    }
    await this.ctx.storage.put("items", this.stored());
    this.broadcast(JSON.stringify({ t: "drop", keys }));
  }

  onStill(msg) {
    if (typeof msg.jpg !== "string" || msg.jpg.length > STILL_MAX_CHARS || !BASE64.test(msg.jpg)) return;
    this.still = JSON.stringify({ t: "still", jpg: msg.jpg });
    this.broadcast(this.still);
  }

  // The last state with its age as of now: age_s was the age when the relay sent it.
  replay() {
    if (typeof this.stateAt !== "number") return this.state;
    try {
      const msg = JSON.parse(this.state);
      const age = typeof msg.age_s === "number" ? msg.age_s : 0;
      msg.age_s = Math.round((age + Math.max(0, this.now() - this.stateAt) / 1000) * 10) / 10;
      return JSON.stringify(msg);
    } catch (_e) {
      return this.state;
    }
  }

  rollDay() {
    const day = utcDay(this.now());
    if (day !== this.day) {
      this.day = day;
      this.requestsToday = 0;
    }
  }

  // Viewer page loads and socket upgrades since 00:00 UTC; stored with the state.
  countRequest() {
    this.rollDay();
    this.requestsToday++;
  }

  async webSocketMessage(ws, message) {
    if (!this.ctx.getTags(ws).includes("publisher")) {
      ws.close(1008, "viewers only listen"); // every inbound message is billed
      return;
    }
    await this.load();
    let msg;
    try {
      msg = JSON.parse(message);
    } catch (_e) {
      return;
    }
    if (this.desk) {
      if (msg.t === "live") await this.onState(ws, message, msg);
      else if (msg.t === "put") await this.onPut(msg);
      else if (msg.t === "drop") await this.onDrop(msg);
      else if (msg.t === "still") this.onStill(msg);
      else if (msg.t === "end") await this.end();
    } else if (msg.t === "state") {
      await this.onState(ws, message, msg);
    } else if (msg.t === "moved") {
      this.moved = typeof msg.to === "string" ? msg.to : null;
      await this.ctx.storage.put("moved", this.moved);
      this.broadcast(JSON.stringify({ t: "moved", to: this.moved }));
    } else if (msg.t === "brand") {
      await this.onBrand(msg);
    } else if (msg.t === "end") {
      await this.end();
    }
  }

  async onState(ws, raw, msg) {
    const now = this.now();
    this.state = raw;
    this.stateAt = now;
    this.rollDay();
    if (this.phase !== "live") {
      this.phase = "live";
      await this.ctx.storage.put(this.desk ? { phase: "live", kind: "desk" } : { phase: "live" });
    }
    if (now - this.lastPersist >= PERSIST_EVERY_MS) {
      this.lastPersist = now;
      await this.ctx.storage.put({
        state: raw,
        state_at: now,
        day: this.day,
        requests_today: this.requestsToday,
      });
    }
    this.broadcast(raw);
    ws.send(JSON.stringify({
      t: "ack",
      seq: msg.seq,
      viewers: this.viewers().length,
      requests_today: this.requestsToday,
    }));
  }

  async webSocketClose(ws, _code, _reason, _clean) {
    try {
      ws.close(1000, "closing"); // completes the handshake on runtimes without the automatic reply
    } catch (_e) {
      // already closed
    }
    if (!this.ctx.getTags(ws).includes("publisher")) return;
    await this.load();
    if (this.phase !== "live") return;
    if (this.publishers().some((p) => p !== ws)) return;
    this.broadcast(JSON.stringify({ t: "publisher", up: false }));
    await this.ctx.storage.setAlarm(this.now() + ORPHAN_MS);
  }

  async webSocketError(ws, _error) {
    await this.webSocketClose(ws, 1011, "", false);
  }

  async end() {
    this.broadcast(JSON.stringify({ t: "end" }));
    for (const ws of this.viewers()) ws.close(1000, "this timing link has ended");
    this.phase = "ended";
    this.state = null;
    this.stateAt = null;
    this.moved = null;
    this.brands = [];
    this.items = {};
    this.values.clear();
    this.still = null;
    await this.ctx.storage.deleteAll();
    await this.ctx.storage.put("phase", "ended");
    await this.ctx.storage.setAlarm(this.now() + TOMBSTONE_MS);
  }

  async alarm() {
    await this.load();
    if (this.phase === "ended") {
      await this.ctx.storage.deleteAll();
      this.phase = null;
      this.brands = [];
      return;
    }
    if (this.phase === "live" && this.publishers().length === 0) await this.end();
  }
}
