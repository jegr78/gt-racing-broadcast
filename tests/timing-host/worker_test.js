// The timing host Worker and its Durable Object room (#1161). Run: deno test tests/timing-host/
import worker, { setDeskPage, setPage, TimingRoom } from "../../src/timing-host/worker.js";

const LINK = "linkAAAAAAAAAAAAAAAAAAAA";
const KEY = "publish-key-1-long-enough";
const MIN = 60 * 1000;
const DAY = 24 * 60 * MIN;

function assert(cond, msg) {
  if (!cond) throw new Error(msg);
}
function eq(a, b, msg) {
  const ja = JSON.stringify(a), jb = JSON.stringify(b);
  if (ja !== jb) throw new Error(`${msg}: ${ja} !== ${jb}`);
}

// Workers runtime stand-ins: Response that allows 101, WebSocketPair, DO state.
class FakeResponse {
  constructor(body, init = {}) {
    this.body = body ?? "";
    this.status = init.status ?? 200;
    this.headers = new Headers(init.headers || {});
    this.webSocket = init.webSocket;
  }
  text() {
    return Promise.resolve(String(this.body));
  }
}
globalThis.Response = FakeResponse;

class FakeSocket {
  constructor() {
    this.sent = [];
    this.closed = null;
  }
  send(m) {
    if (this.closed) throw new Error("closed");
    this.sent.push(JSON.parse(m));
  }
  close(code, reason) {
    this.closed = { code, reason };
  }
}
globalThis.WebSocketPair = class {
  constructor() {
    this[0] = new FakeSocket();
    this[1] = new FakeSocket();
  }
};

class FakeStorage {
  constructor() {
    this.data = new Map();
    this.alarm = null;
    this.puts = 0;
  }
  get(k) {
    return Promise.resolve(this.data.get(k));
  }
  put(k, v) {
    this.puts++;
    if (typeof k === "object") for (const [key, val] of Object.entries(k)) this.data.set(key, val);
    else this.data.set(k, v);
    return Promise.resolve();
  }
  delete(k) {
    this.data.delete(k);
    return Promise.resolve();
  }
  deleteAll() {
    this.data.clear();
    return Promise.resolve();
  }
  setAlarm(t) {
    this.alarm = t;
    return Promise.resolve();
  }
  getAlarm() {
    return Promise.resolve(this.alarm);
  }
  deleteAlarm() {
    this.alarm = null;
    return Promise.resolve();
  }
}

class FakeCtx {
  constructor() {
    this.storage = new FakeStorage();
    this.sockets = [];
  }
  acceptWebSocket(ws, tags) {
    ws.tags = tags;
    this.sockets.push(ws);
  }
  getWebSockets(tag) {
    return this.sockets.filter((s) => !s.closed && (!tag || s.tags.includes(tag)));
  }
  getTags(ws) {
    return ws.tags;
  }
}

function makeEnv() {
  const rooms = new Map();
  const env = { PUBLISH_KEY: KEY, RACECAST_VERSION: "v-test", calls: 0 };
  env.ROOMS = {
    idFromName: (n) => n,
    get: (id) => {
      env.calls++;
      if (!rooms.has(id)) rooms.set(id, new TimingRoom(new FakeCtx(), env));
      return rooms.get(id);
    },
  };
  env.rooms = rooms;
  return env;
}

function req(path, headers = {}) {
  return new Request("https://timing-demo.example.workers.dev" + path, { headers });
}
const WS = { Upgrade: "websocket" };
const PUB = { ...WS, Authorization: `Bearer ${KEY}` };

async function publisher(env, link = LINK) {
  const res = await worker.fetch(req(`/t/${link}/publish?v=1`, PUB), env);
  eq(res.status, 101, "publisher upgrade");
  const room = env.rooms.get(link);
  return { room, ws: room.ctx.sockets.find((s) => s.tags.includes("publisher")) };
}
async function viewer(env, link = LINK) {
  const res = await worker.fetch(req(`/t/${link}/ws`, WS), env);
  if (res.status !== 101) return { status: res.status };
  const room = env.rooms.get(link);
  const socks = room.ctx.getWebSockets("viewer");
  return { status: 101, ws: socks[socks.length - 1] };
}
function state(seq) {
  return JSON.stringify({ t: "state", seq, age_s: 0.5, fallback: "https://f/x", data: { v: 1 } });
}
async function publish(room, ws, text) {
  await room.webSocketMessage(ws, text);
}

setPage("<html>Live timing</html>");

Deno.test("malformed id never reaches a room", async () => {
  const env = makeEnv();
  for (const p of ["/t/short", "/t/../x", `/t/${LINK}/other`, "/x"]) {
    eq((await worker.fetch(req(p), env)).status, 404, p);
  }
  eq(env.calls, 0, "no Durable Object call");
});

Deno.test("wrong publish key is 401 before any room", async () => {
  const env = makeEnv();
  const res = await worker.fetch(req(`/t/${LINK}/publish?v=1`, { ...WS, Authorization: "Bearer x" }), env);
  eq(res.status, 401, "wrong key");
  eq(env.calls, 0, "no Durable Object call");
  eq((await worker.fetch(req(`/t/${LINK}/publish?v=2`, PUB), env)).status, 400, "unknown version");
});

Deno.test("a missing or short publish key refuses every publisher", async () => {
  for (const key of [undefined, "", "short"]) {
    const env = makeEnv();
    env.PUBLISH_KEY = key;
    for (const auth of ["Bearer undefined", "Bearer ", `Bearer ${key}`]) {
      const res = await worker.fetch(req(`/t/${LINK}/publish?v=1`, { ...WS, Authorization: auth }), env);
      eq(res.status, 401, `key ${key} auth ${auth}`);
    }
  }
});

Deno.test("version route", async () => {
  eq(await (await worker.fetch(req("/version"), makeEnv())).text(), "v-test", "version");
});

Deno.test("unknown room 404s the page and the socket", async () => {
  const env = makeEnv();
  eq((await worker.fetch(req(`/t/${LINK}`), env)).status, 404, "page");
  eq((await viewer(env)).status, 404, "socket");
});

Deno.test("first publish makes the room live and fans out to every viewer", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  await publish(room, ws, state(1));
  const page = await worker.fetch(req(`/t/${LINK}`), env);
  eq(page.status, 200, "page served");
  assert((await page.text()).includes("Live timing"), "the viewer page");
  const csp = page.headers.get("content-security-policy") || "";
  assert(csp.includes("default-src 'none'") && csp.includes("connect-src 'self'"), `strict CSP: ${csp}`);
  const a = await viewer(env), b = await viewer(env);
  eq(a.ws.sent[0].t, "state", "a late viewer gets the last state at once");
  await publish(room, ws, state(2));
  eq(a.ws.sent.at(-1).seq, 2, "viewer a");
  eq(b.ws.sent.at(-1).seq, 2, "viewer b");
});

Deno.test("requests_today counts page loads and socket upgrades", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  await publish(room, ws, state(1));
  await worker.fetch(req(`/t/${LINK}`), env);
  await viewer(env);
  await publish(room, ws, state(2));
  eq(ws.sent.at(-1).requests_today, 2, "one page load plus one socket");
});

Deno.test("requests_today is stored with the state, not per request", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  await publish(room, ws, state(1));
  const before = room.ctx.storage.puts;
  for (let i = 0; i < 20; i++) await viewer(env);
  eq(room.ctx.storage.puts, before, "no storage write per viewer");
});

Deno.test("a viewer that sends is closed", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  await publish(room, ws, state(1));
  const v = await viewer(env);
  await room.webSocketMessage(v.ws, "hello");
  assert(v.ws.closed, "viewers only listen");
});

Deno.test("the page CSP names the wss origin", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  await publish(room, ws, state(1));
  const page = await worker.fetch(req(`/t/${LINK}`), env);
  const csp = page.headers.get("content-security-policy");
  assert(csp.includes("wss://timing-demo.example.workers.dev"), csp);
});

Deno.test("a closing socket is closed by the room", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  await publish(room, ws, state(1));
  const v = await viewer(env);
  await room.webSocketClose(v.ws, 1001, "", true);
  assert(v.ws.closed, "the room completes the close handshake");
});

Deno.test("acks every state with viewers and requests_today", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  await publish(room, ws, state(1));
  await viewer(env);
  await viewer(env);
  await publish(room, ws, state(2));
  eq(ws.sent.at(-1), { t: "ack", seq: 2, viewers: 2, requests_today: 2 }, "ack");
});

Deno.test("publisher close tells viewers, reconnect tells them again", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  await publish(room, ws, state(1));
  const v = await viewer(env);
  ws.closed = { code: 1006 };
  await room.webSocketClose(ws, 1006, "", false);
  eq(v.ws.sent.at(-1), { t: "publisher", up: false }, "publisher down");
  assert(!v.ws.closed, "viewers stay");
  await publisher(env);
  eq(v.ws.sent.at(-1), { t: "publisher", up: true }, "publisher back");
});

Deno.test("a viewer joining while the publisher is away hears it", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  await publish(room, ws, state(1));
  ws.closed = { code: 1006 };
  await room.webSocketClose(ws, 1006, "", false);
  const v = await viewer(env);
  eq(v.ws.sent.map((m) => m.t), ["state", "publisher"], "state then publisher:false");
});

Deno.test("moved is forwarded and kept for late viewers until cleared", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  await publish(room, ws, state(1));
  const v = await viewer(env);
  await publish(room, ws, JSON.stringify({ t: "moved", to: "https://f/x" }));
  eq(v.ws.sent.at(-1), { t: "moved", to: "https://f/x" }, "forwarded");
  const late = await viewer(env);
  eq(late.ws.sent.at(-1), { t: "moved", to: "https://f/x" }, "a late viewer is moved too");
  await publish(room, ws, JSON.stringify({ t: "moved", to: null }));
  const later = await viewer(env);
  assert(!later.ws.sent.some((m) => m.t === "moved"), "cleared");
});

Deno.test("viewer messages are ignored", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  await publish(room, ws, state(1));
  const v = await viewer(env);
  await room.webSocketMessage(v.ws, JSON.stringify({ t: "end" }));
  eq((await worker.fetch(req(`/t/${LINK}`), env)).status, 200, "a viewer cannot end the room");
});

Deno.test("end closes viewers, keeps a tombstone, alarm purges it after 7 days", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  await publish(room, ws, state(1));
  const v = await viewer(env);
  await publish(room, ws, JSON.stringify({ t: "end" }));
  eq(v.ws.sent.at(-1), { t: "end" }, "end forwarded");
  assert(v.ws.closed, "viewer closed");
  const page = await worker.fetch(req(`/t/${LINK}`), env);
  eq(page.status, 410, "ended");
  assert((await page.text()).includes("ended"), "says ended");
  assert(!room.ctx.storage.data.has("state"), "state deleted");
  const at = room.ctx.storage.alarm;
  assert(at >= Date.now() + 7 * DAY - MIN, "alarm in 7 days");
  room.now = () => at;
  await room.alarm();
  eq(room.ctx.storage.data.size, 0, "tombstone purged");
});

Deno.test("30 min without a publisher ends the room via alarm", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  await publish(room, ws, state(1));
  const v = await viewer(env);
  ws.closed = { code: 1006 };
  await room.webSocketClose(ws, 1006, "", false);
  const at = room.ctx.storage.alarm;
  assert(at >= Date.now() + 30 * MIN - MIN && at <= Date.now() + 30 * MIN + MIN, "orphan alarm");
  room.now = () => at;
  await room.alarm();
  assert(v.ws.closed, "viewers closed");
  eq((await worker.fetch(req(`/t/${LINK}`), env)).status, 410, "ended");
});

Deno.test("a returning publisher cancels the orphan alarm", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  await publish(room, ws, state(1));
  ws.closed = { code: 1006 };
  await room.webSocketClose(ws, 1006, "", false);
  await publisher(env);
  eq(room.ctx.storage.alarm, null, "alarm cleared");
});

Deno.test("state is persisted at most every 30 s", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  let t = Date.now();
  room.now = () => t;
  for (let i = 1; i <= 15; i++) {
    await publish(room, ws, state(i));
    t += 2000;
  }
  const writes = room.ctx.storage.puts;
  assert(writes <= 4, `about one state write per 30 s, got ${writes} puts`);
  eq(JSON.parse(room.ctx.storage.data.get("state")).seq >= 1, true, "a state is stored");
});

Deno.test("a woken room answers a new viewer from storage", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  await publish(room, ws, state(1));
  const fresh = new TimingRoom(room.ctx, env); // eviction: memory gone, storage and sockets stay
  env.rooms.set(LINK, fresh);
  const v = await viewer(env);
  eq(v.ws.sent[0].t, "state", "state from storage");
});

Deno.test("a late viewer gets the state's age as of now, also from storage", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  let t = Date.now();
  room.now = () => t;
  await publish(room, ws, state(1));
  t += 40_000;
  const v = await viewer(env);
  eq(v.ws.sent[0].age_s, 40.5, "send-time age plus the time since the room got it");
  const fresh = new TimingRoom(room.ctx, env);
  fresh.now = () => t;
  env.rooms.set(LINK, fresh);
  const w = await viewer(env);
  eq(w.ws.sent[0].age_s, 40.5, "the receive time is stored with the state");
});

Deno.test("a stored state without a receive time replays as stored", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  await publish(room, ws, state(1));
  room.ctx.storage.data.delete("state_at");
  const fresh = new TimingRoom(room.ctx, env);
  env.rooms.set(LINK, fresh);
  const v = await viewer(env);
  eq(v.ws.sent[0].age_s, 0.5, "no NaN from an older room");
});

Deno.test("the ack starts a new day's count at 00:00 UTC without a viewer request", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  let t = 3 * DAY + 23 * 60 * MIN;
  room.now = () => t;
  await publish(room, ws, state(1));
  await viewer(env);
  await publish(room, ws, state(2));
  eq(ws.sent.at(-1).requests_today, 1, "one socket today");
  t = 4 * DAY + MIN;
  await publish(room, ws, state(3));
  eq(ws.sent.at(-1).requests_today, 0, "a new UTC day");
});

// Brand logos (the publisher's brand frames), delivered over the viewer sockets.
const PNG = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];
function png(extra = [1, 2, 3]) {
  return new Uint8Array([...PNG, ...extra]);
}
function b64(bytes) {
  let raw = "";
  for (const b of bytes) raw += String.fromCharCode(b);
  return btoa(raw);
}
function brand(key, bytes = png()) {
  return JSON.stringify({ t: "brand", key, png: typeof bytes === "string" ? bytes : b64(bytes) });
}
function logos(ws) {
  return ws.sent.filter((m) => m.t === "brand");
}

Deno.test("a viewer gets every stored logo over its socket, after the state", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  await publish(room, ws, state(1));
  await publish(room, ws, brand("bmw"));
  await publish(room, ws, brand("audi", png([7])));
  const v = await viewer(env);
  const kinds = v.ws.sent.map((m) => m.t);
  assert(kinds.indexOf("state") < kinds.indexOf("brand"), `timing first: ${kinds}`);
  eq(logos(v.ws).map((m) => m.key).sort(), ["audi", "bmw"], "each logo once");
  eq(logos(v.ws).find((m) => m.key === "bmw").png, b64(png()), "the bytes the relay sent");
  await publish(room, ws, state(2));
  eq(ws.sent.at(-1).requests_today, 1, "logos cost no request: only the socket upgrade counts");
});

Deno.test("a new or replaced logo reaches every connected viewer once", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  await publish(room, ws, state(1));
  const a = await viewer(env), b = await viewer(env);
  await publish(room, ws, brand("bmw"));
  await publish(room, ws, brand("bmw", png([9])));
  for (const v of [a, b]) {
    eq(logos(v.ws).map((m) => m.png), [b64(png()), b64(png([9]))], "added, then replaced");
  }
  const late = await viewer(env);
  eq(logos(late.ws).map((m) => m.png), [b64(png([9]))], "a late viewer gets only the current one");
});

Deno.test("logos survive the room's eviction", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  await publish(room, ws, state(1));
  await publish(room, ws, brand("bmw"));
  const fresh = new TimingRoom(room.ctx, env);   // hibernation drops the memory, not storage
  env.rooms.set(LINK, fresh);
  const v = await viewer(env);
  eq(logos(v.ws).map((m) => m.key), ["bmw"], "read back from storage");
});

Deno.test("only a small PNG under a valid key is kept, up to the brand cap", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  await publish(room, ws, state(1));
  await publish(room, ws, brand("svg", new TextEncoder().encode("<svg onload=alert(1)>")));
  await publish(room, ws, brand("Bad/Key"));
  await publish(room, ws, brand("big", png(new Array(256 * 1024 - 8 + 1).fill(0))));
  await publish(room, ws, brand("junk", "%%%not base64"));
  eq((await viewer(env)).ws.sent.filter((m) => m.t === "brand").length, 0, "nothing of that is kept");
  for (let i = 0; i < 70; i++) await publish(room, ws, brand(`b${i}`));
  eq(room.brands.length, 64, "a room holds at most 64 logos");
  const keys = logos((await viewer(env)).ws).map((m) => m.key);
  assert(keys.includes("b63") && !keys.includes("b64"), "past the cap nothing new is added");
  await publish(room, ws, brand("b0", png([9])));
  const b0 = logos((await viewer(env)).ws).find((m) => m.key === "b0");
  eq(b0.png, b64(png([9])), "a known brand is replaced even at the cap");
});

Deno.test("there is no logo route: logos never cost a request", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  await publish(room, ws, state(1));
  await publish(room, ws, brand("bmw"));
  const calls = env.calls;
  for (const p of [`/t/${LINK}/brand/bmw`, `/t/${LINK}/brand/publish`, `/t/${LINK}/brand/ws`]) {
    eq((await worker.fetch(req(p, WS), env)).status, 404, p);
  }
  eq(env.calls, calls, "no Durable Object call");
  assert(!ws.closed, "the relay's publisher keeps its socket");
});

Deno.test("the page may show logos from blob URLs", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  await publish(room, ws, state(1));
  const csp = (await worker.fetch(req(`/t/${LINK}`), env)).headers.get("content-security-policy");
  assert(/img-src [^;]*blob:/.test(csp), csp);
});

Deno.test("end clears the room's logos", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  await publish(room, ws, state(1));
  await publish(room, ws, brand("bmw"));
  await publish(room, ws, JSON.stringify({ t: "end" }));
  assert(!room.ctx.storage.data.has("brand:bmw") && room.brands.length === 0, "storage and memory cleared");
});

Deno.test("a state carrying the league widgets reaches every viewer as the relay sent it", async () => {
  const env = makeEnv();
  const { room, ws } = await publisher(env);
  const league = [{ id: "match-score", form: "score", title: "Match",
                    value: { provisional: true, values: [{ label: "<b>A</b>", value: "3" }] } }];
  const text = JSON.stringify({ t: "state", seq: 1, age_s: 0.5, fallback: "https://f/x",
                                data: { v: 1, mode: "race", delay_s: 30, entries: [], league } });
  await publish(room, ws, text);
  const a = await viewer(env);
  eq(a.ws.sent[0].data.league, league, "the block is carried unparsed, no Worker change");
});

// The public Race Engineer desk (#1714): a room of its own kind under /e/.
setDeskPage("<html>Public desk</html>");
const Z = btoa("zipped");
const DESK = `e:${LINK}`;
const live = (seq) => JSON.stringify({ t: "live", seq, data: { snap: { n: seq }, trace: { samples: [] } } });
const put = (key, v, push = true, z = Z) => JSON.stringify({ t: "put", key, v, z, push });

async function deskPublisher(env) {
  eq((await worker.fetch(req(`/e/${LINK}/publish?v=1`, PUB), env)).status, 101, "desk publisher");
  const room = env.rooms.get(DESK);
  return { room, ws: room.ctx.getWebSockets("publisher").at(-1) };
}
async function guest(env) {
  const res = await worker.fetch(req(`/e/${LINK}/ws`, WS), env);
  return res.status === 101 ? env.rooms.get(DESK).ctx.getWebSockets("viewer").at(-1) : res.status;
}

Deno.test("the desk and the timing of one link id stay apart", async () => {
  const env = makeEnv();
  const { room, ws } = await deskPublisher(env);
  await publish(room, ws, live(1));
  const page = await worker.fetch(req(`/e/${LINK}`), env);
  assert((await page.text()).includes("Public desk"), "the desk page");
  eq((await worker.fetch(req(`/t/${LINK}`), env)).status, 404, "no timing room came with it");
  eq((await worker.fetch(req(`/t/${LINK}/d/lap.a`), env)).status, 404, "timing has no items");
});

Deno.test("each of the league's two Workers answers its own route only", async () => {
  for (const [serves, other] of [["t", "e"], ["e", "t"]]) {
    const env = { ...makeEnv(), RACECAST_SERVES: serves };
    eq((await worker.fetch(req(`/${serves}/${LINK}/publish?v=1`, PUB), env)).status, 101, serves);
    eq((await worker.fetch(req(`/${other}/${LINK}/publish?v=1`, PUB), env)).status, 404, other);
  }
});

Deno.test("a guest who joins in the middle of a lap gets all of it", async () => {
  const env = makeEnv();
  const { room, ws } = await deskPublisher(env);
  eq(ws.sent[0], { t: "have", items: {} }, "the room says what it holds first");
  for (const f of [live(1), put("run.t0", "a"), put("run.t1", "b"), put("run", "c"), put("lap.x", "d", false)]) {
    await publish(room, ws, f);
  }
  const g = await guest(env);
  eq(g.sent.map((m) => m.key || m.t).sort(), ["live", "run", "run.t0", "run.t1"], "the pushed items");
  const lap = await worker.fetch(req(`/e/${LINK}/d/lap.x`), env);
  eq(JSON.parse(await lap.text()), { v: "d", z: Z }, "a completed lap is fetched when opened");
  await publish(room, ws, JSON.stringify({ t: "drop", keys: ["run.t1", "lap.x"] }));
  eq((await worker.fetch(req(`/e/${LINK}/d/lap.x`), env)).status, 404, "dropped");
  eq(g.sent.at(-1), { t: "drop", keys: ["run.t1", "lap.x"] }, "guests hear of it");
});

Deno.test("a race of a thousand laps fits into the room", async () => {
  const env = makeEnv();
  const { room, ws } = await deskPublisher(env);
  await publish(room, ws, live(1));
  for (let i = 0; i < 1000; i++) for (const kind of ["lap", "cmp"]) await publish(room, ws, put(`${kind}.${i}`, "a", false));
  for (const key of ["lap.0", "cmp.999"]) eq((await worker.fetch(req(`/e/${LINK}/d/${key}`), env)).status, 200, key);
});

Deno.test("fast values reach the guests and are never kept", async () => {
  const env = makeEnv();
  const { room, ws } = await deskPublisher(env);
  const fast = JSON.stringify({ t: "fast", dash: { gear: 4 } });
  await publish(room, ws, live(1));
  const g = await guest(env);
  const acks = ws.sent.length;
  await publish(room, ws, fast);
  eq(g.sent.at(-1), JSON.parse(fast), "passed on");
  eq(ws.sent.length, acks, "without an answer");
  await publish(room, ws, JSON.stringify({ t: "fast", pad: "x".repeat(20000) }));
  eq(g.sent.at(-1), JSON.parse(fast), "an oversized one is dropped");
  assert(!(await guest(env)).sent.some((m) => m.t === "fast"), "who joins gets the live values instead");
});

Deno.test("a room that lost its memory still names and serves what it stored", async () => {
  const env = makeEnv();
  const { room, ws } = await deskPublisher(env);
  for (const f of [live(1), put("history", "a"), put("run", "b"), put("lap.x", "c", false)]) await publish(room, ws, f);
  const again = new TimingRoom(room.ctx, env);
  env.rooms.set(DESK, again);
  const second = await deskPublisher(env);
  eq(second.ws.sent[0].items, { history: "a", "lap.x": "c" }, "the running lap is sent anew, the rest is kept");
  const g = await guest(env);
  assert(g.sent.some((m) => m.key === "history" && m.z === Z), "read back from storage");
});

Deno.test("a guest that sends anything is cut off, and nothing it sent counts", async () => {
  const env = makeEnv();
  const { room, ws } = await deskPublisher(env);
  await publish(room, ws, live(1));
  const g = await guest(env);
  await room.webSocketMessage(g, put("history", "evil"));
  eq(g.closed.code, 1008, "closed");
  eq(Object.keys(room.items), [], "nothing stored");
  for (const method of ["POST", "PUT", "DELETE"]) {
    const r = new Request(`https://timing-demo.example.workers.dev/e/${LINK}/d/history`, { method });
    eq((await worker.fetch(r, env)).status, 405, method);
  }
});

Deno.test("malformed items are ignored and the end empties the room", async () => {
  const env = makeEnv();
  const { room, ws } = await deskPublisher(env);
  await publish(room, ws, live(1));
  for (const f of [put("../x", "a"), put("BAD", "a"), put("ok", "a", true, "<script>"), put("ok", 5)]) await publish(room, ws, f);
  eq(Object.keys(room.items), [], "refused");
  await publish(room, ws, put("ok", "a"));
  await publish(room, ws, JSON.stringify({ t: "end" }));
  const gone = await worker.fetch(req(`/e/${LINK}`), env);
  eq([gone.status, await gone.text()], [410, "this desk link has ended"], "the link has ended");
  eq((await worker.fetch(req(`/e/${LINK}/d/ok`), env)).status, 410, "and its items with it");
  eq([...room.ctx.storage.data.keys()], ["phase"], "nothing stays stored");
});
