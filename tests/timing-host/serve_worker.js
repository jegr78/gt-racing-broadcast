// The real timing host Worker over real sockets on loopback, for the public desk's browser
// test (#1714). Arguments: publish key, desk page file. Prints its port as the first line.
import worker, { setDeskPage, setPage, TimingRoom } from "../../src/timing-host/worker.js";

const [key, pageFile] = Deno.args;
setPage("<html>Live timing</html>");
setDeskPage(await Deno.readTextFile(pageFile));

class Storage {
  data = new Map();
  get(k) { return Promise.resolve(this.data.get(k)); }
  put(k, v) {
    for (const [a, b] of typeof k === "object" ? Object.entries(k) : [[k, v]]) this.data.set(a, structuredClone(b));
    return Promise.resolve();
  }
  delete(k) { return Promise.resolve(this.data.delete(k)); }
  deleteAll() { this.data.clear(); return Promise.resolve(); }
  setAlarm() { return Promise.resolve(); }
  deleteAlarm() { return Promise.resolve(); }
}

// Half of a WebSocketPair: queues until the real socket is open.
class Side {
  queue = [];
  real = null;
  closed = false;
  send(m) { if (this.closed) throw new Error("closed"); this.real?.readyState === 1 ? this.real.send(m) : this.queue.push(m); }
  close(code, reason) { this.closed = true; try { this.real?.close(code, reason); } catch { /* gone */ } }
}
globalThis.WebSocketPair = class { constructor() { this[0] = {}; this[1] = new Side(); this[0].peer = this[1]; } };
const RealResponse = globalThis.Response;
globalThis.Response = class extends RealResponse {
  constructor(body, init = {}) {
    super(body, init.status === 101 ? { status: 200 } : init);
    this.peer = init.webSocket?.peer;
  }
};

const rooms = new Map();
class Ctx {
  storage = new Storage();
  sockets = [];
  acceptWebSocket(ws, tags) { ws.tags = tags; this.sockets.push(ws); }
  getWebSockets(tag) { return this.sockets.filter((s) => !s.closed && s.tags.includes(tag)); }
  getTags(ws) { return ws.tags; }
}
const env = {
  PUBLISH_KEY: key,
  RACECAST_VERSION: "test",
  ROOMS: {
    idFromName: (n) => n,
    get: (id) => {
      if (!rooms.has(id)) rooms.set(id, new TimingRoom(new Ctx(), env));
      const room = rooms.get(id);
      return { fetch: async (r) => { const res = await room.fetch(r); if (res.peer) res.peer.room = room; return res; } };
    },
  },
};

Deno.serve({ port: 0, hostname: "127.0.0.1", onListen: ({ port }) => console.log(port) }, async (request) => {
  const res = await worker.fetch(request, env);
  if (!res.peer) return res;
  const { socket, response } = Deno.upgradeWebSocket(request);
  const side = res.peer;
  let chain = Promise.resolve();
  side.real = socket;
  socket.onopen = () => { for (const m of side.queue.splice(0)) socket.send(m); };
  socket.onmessage = (e) => { chain = chain.then(() => side.room.webSocketMessage(side, e.data)); };
  socket.onclose = () => { side.closed = true; chain = chain.then(() => side.room.webSocketClose(side, 1000, "", true)); };
  return response;
});
