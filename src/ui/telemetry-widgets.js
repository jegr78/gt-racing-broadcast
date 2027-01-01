(function () {
  "use strict";

  var WIDGETS = ["rpm", "speed", "position", "gear", "pedals", "tyres", "fuel", "laps", "delta", "trace"];
  var LABELS = {rpm: "Rev lights", speed: "Speed", position: "Position", gear: "Gear and rpm",
    pedals: "Pedals", tyres: "Tyres", fuel: "Fuel", laps: "Lap times", delta: "Delta", trace: "Pedal trace"};
  var DASH = "-";
  var DEG = "\u00b0";
  var LEDS = 15;
  var TRACE_S = 5;
  var WHEELS = ["FL", "FR", "RL", "RR"];
  var TYRE_MODES = {both: "avg 30 s / now", avg: "avg 30 s", now: "now"};

  function num(v) {
    return typeof v === "number" && isFinite(v);
  }

  function speed(mps, unit) {
    if (!num(mps)) return DASH;
    return String(Math.round(Math.max(0, mps) * (unit === "mph" ? 2.2369363 : 3.6)));
  }

  function temp(c, unit) {
    if (!num(c)) return DASH;
    return String(Math.round(unit === "f" ? c * 9 / 5 + 32 : c));
  }

  function band(c, unit, limits) {
    if (!num(c) || !Array.isArray(limits) || limits.length !== 3) return null;
    var f = unit === "f";
    var shown = Math.round(f ? c * 9 / 5 + 32 : c);
    var t = limits.map(function (x) { return f ? x * 9 / 5 + 32 : x; });
    return shown < t[0] ? "cold" : shown <= t[1] ? "optimal" : shown <= t[2] ? "hot" : "critical";
  }

  function pad(n, width) {
    var s = String(n);
    while (s.length < width) s = "0" + s;
    return s;
  }

  function lapTime(s) {
    if (!num(s) || s <= 0) return "-:--.---";
    var ms = Math.round(s * 1000);
    var h = Math.floor(ms / 3600000);
    var m = Math.floor(ms / 60000) % 60;
    return (h ? h + ":" + pad(m, 2) : String(m)) + ":" + pad(Math.floor(ms / 1000) % 60, 2) + "." + pad(ms % 1000, 3);
  }

  function clock(s) {
    if (!num(s) || s < 0) return DASH;
    var t = Math.round(s);
    var h = Math.floor(t / 3600);
    var m = Math.floor(t / 60) % 60;
    return (h ? h + ":" + pad(m, 2) : String(m)) + ":" + pad(t % 60, 2);
  }

  function delta(s) {
    if (!num(s)) return DASH;
    if (Math.abs(s) < 0.005) return "0.00";
    return (s > 0 ? "+" : "-") + Math.abs(s).toFixed(2);
  }

  // The sign the shown delta text has, so its colour never disagrees with it.
  function deltaSign(s) {
    var t = delta(s);
    return t === DASH ? null : t.charAt(0) === "+" ? "slower" : t.charAt(0) === "-" ? "faster" : "even";
  }

  function fixed(v, digits) {
    return num(v) ? v.toFixed(digits) : DASH;
  }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function add(parent, tag, cls, text) {
    return parent.appendChild(el(tag, cls, text));
  }

  function set(node, text) {
    if (node.textContent !== text) node.textContent = text;
  }

  function attr(node, name, value) {
    if (value === null || value === undefined) {
      if (node.hasAttribute(name)) node.removeAttribute(name);
    } else if (node.getAttribute(name) !== value) {
      node.setAttribute(name, value);
    }
  }

  function fit(node) {
    var key = node.textContent.length + "|" + node.clientWidth;
    if (node.twFit === key) return;
    node.twFit = key;
    node.style.fontSize = "";
    if (node.clientWidth > 0 && node.scrollWidth > node.clientWidth) {
      var size = parseFloat(window.getComputedStyle(node).fontSize);
      node.style.fontSize = Math.floor(size * node.clientWidth / node.scrollWidth) + "px";
    }
  }

  function clamp01(v) {
    return num(v) ? Math.min(1, Math.max(0, v)) : 0;
  }

  function stat(parent, label, cls) {
    var row = add(parent, "div", "tw-stat" + (cls ? " " + cls : ""));
    add(row, "span", "tw-k", label);
    return add(row, "span", "tw-v", DASH);
  }

  var BUILD = {
    rpm: function (slot) {
      var bar = add(slot, "div", "tw-leds");
      var leds = [];
      for (var i = 0; i < LEDS; i++) {
        leds.push(add(bar, "span", "tw-led " + (i < 9 ? "g" : i < 12 ? "a" : "r")));
      }
      return {bar: bar, leds: leds};
    },
    speed: function (slot) {
      return {v: add(slot, "div", "tw-big", DASH), u: add(slot, "div", "tw-unit")};
    },
    position: function (slot) {
      add(slot, "div", "tw-label", "Position");
      var line = add(slot, "div", "tw-pos");
      return {p: add(line, "span", "tw-big", DASH), n: add(line, "span", "tw-of")};
    },
    gear: function (slot) {
      var top = add(slot, "div", "tw-gearline");
      return {g: add(top, "div", "tw-g", DASH), s: add(top, "div", "tw-suggest"),
        r: add(slot, "div", "tw-rev", DASH)};
    },
    pedals: function (slot) {
      var parts = slot.getAttribute("data-part") ? [slot.getAttribute("data-part")] : ["brake", "throttle"];
      var bars = {};
      parts.forEach(function (part) {
        var bar = add(slot, "div", "tw-pedal " + part);
        bars[part] = {fill: add(bar, "div", "tw-fill"), v: add(bar, "div", "tw-pct", DASH)};
      });
      return bars;
    },
    tyres: function (slot) {
      var grid = add(slot, "div", "tw-grid");
      var cells = WHEELS.map(function (w) {
        var cell = add(grid, "div", "tw-tyre");
        add(cell, "span", "tw-wheel", w);
        return {cell: cell, v: add(cell, "span", "tw-tv", DASH), a: add(cell, "span", "tw-ta")};
      });
      return {cells: cells, mode: add(slot, "div", "tw-mode")};
    },
    fuel: function (slot) {
      add(slot, "div", "tw-label", "Fuel");
      var line = add(slot, "div", "tw-fuelline");
      var out = {lvl: add(line, "span", "tw-big", DASH)};
      add(line, "span", "tw-of", "L");
      var gauge = add(slot, "div", "tw-gauge");
      out.fill = add(gauge, "div", "tw-fill");
      var rows = add(slot, "div", "tw-stats");
      out.laps = stat(rows, "Laps left", "hi");
      out.time = stat(rows, "Time left");
      out.per = stat(rows, "Per lap");
      return out;
    },
    laps: function (slot) {
      if (slot.getAttribute("data-variant") === "avg") {
        add(slot, "div", "tw-label", "Average lap");
        return {avg: add(slot, "div", "tw-big tw-time", DASH), clean: add(slot, "div", "tw-unit")};
      }
      var head = add(slot, "div", "tw-lapline");
      var out = {lap: add(head, "span", "tw-lapno", DASH), now: add(head, "span", "tw-clock", DASH)};
      var rows = add(slot, "div", "tw-stats tw-times");
      out.pred = stat(rows, "Predicted", "hi");
      out.last = stat(rows, "Last");
      out.best = stat(rows, "Best");
      out.avg = stat(rows, "Average");
      out.opt = stat(rows, "Optimal");
      return out;
    },
    delta: function (slot) {
      add(slot, "div", "tw-label", "Delta");
      var line = add(slot, "div", "tw-deltaline");
      var out = {v: add(line, "span", "tw-big", DASH), t: add(line, "span", "tw-trend"),
        ref: add(line, "span", "tw-ref")};
      var bar = add(slot, "div", "tw-deltabar");
      add(bar, "div", "tw-mid");
      out.fill = add(bar, "div", "tw-fill");
      return out;
    },
    trace: function (slot) {
      return {c: add(slot, "canvas", "tw-canvas")};
    }
  };

  function gearText(g) {
    if (!num(g)) return DASH;
    return g === 0 ? "N" : String(g);
  }

  var UPDATE = {
    rpm: function (w, s) {
      var lit = num(s.rpm) && num(s.rpm_max) && s.rpm_max > 0 ? Math.round(clamp01(s.rpm / s.rpm_max) * LEDS) : 0;
      for (var i = 0; i < LEDS; i++) w.leds[i].classList.toggle("on", i < lit);
      w.bar.classList.toggle("shift", s.shift === true);
    },
    speed: function (w, s, p) {
      set(w.v, speed(s.speed_mps, p.speed));
      set(w.u, p.speed === "mph" ? "mph" : "km/h");
    },
    position: function (w, s) {
      set(w.p, num(s.position) ? "P" + s.position : DASH);
      set(w.n, num(s.car_count) ? "/" + s.car_count : "");
    },
    gear: function (w, s) {
      set(w.g, gearText(s.gear));
      var hint = num(s.suggested_gear) && num(s.gear) && s.suggested_gear !== s.gear && s.suggested_gear > 0;
      set(w.s, hint ? (s.suggested_gear > s.gear ? "\u25b2" : "\u25bc") + s.suggested_gear : "");
      w.g.classList.toggle("shift", s.shift === true);
      set(w.r, num(s.rpm) ? Math.round(s.rpm) + " rpm" : DASH);
    },
    pedals: function (w, s) {
      Object.keys(w).forEach(function (part) {
        var v = clamp01(s[part]);
        w[part].fill.style.height = (v * 100).toFixed(1) + "%";
        set(w[part].v, num(s[part]) ? String(Math.round(v * 100)) : DASH);
      });
    },
    tyres: function (w, s, p) {
      var mode = TYRE_MODES[p.tyre] ? p.tyre : "both";
      var now = s.tyre_now || [], avg = s.tyre_avg || [];
      var bandNow = s.tyre_band_now || [], bandAvg = s.tyre_band_avg || [];
      var unit = DEG + (p.temp === "f" ? "F" : "C");
      w.cells.forEach(function (c, i) {
        var main = mode === "now" ? now[i] : avg[i];
        var shownBand = s.tyre_bands ? band(main, p.temp, s.tyre_bands) : (mode === "now" ? bandNow[i] : bandAvg[i]);
        attr(c.cell, "data-band", shownBand || null);
        set(c.v, num(main) ? temp(main, p.temp) + DEG : DASH);
        set(c.a, mode === "both" ? "now " + (num(now[i]) ? temp(now[i], p.temp) + DEG : DASH) : "");
      });
      set(w.mode, TYRE_MODES[mode] + " " + unit);
    },
    fuel: function (w, s) {
      var f = s.fuel || {};
      set(w.lvl, fixed(f.level, 1));
      w.fill.style.width = (num(f.level) && num(f.capacity) && f.capacity > 0
        ? clamp01(f.level / f.capacity) * 100 : 0).toFixed(1) + "%";
      var about = f.projected ? "~" : "";
      set(w.laps, (num(f.laps_left) ? about : "") + fixed(f.laps_left, 1));
      set(w.time, clock(f.time_left_s));
      set(w.per, num(f.per_lap) ? about + f.per_lap.toFixed(2) + " L" : DASH);
    },
    laps: function (w, s) {
      if (w.clean) {
        set(w.avg, lapTime(s.avg_s));
        fit(w.avg);
        set(w.clean, num(s.clean_laps) ? s.clean_laps + (s.clean_laps === 1 ? " clean lap" : " clean laps") : "");
        return;
      }
      set(w.lap, num(s.lap) ? "Lap " + s.lap + (num(s.total_laps) && s.total_laps > 0 ? "/" + s.total_laps : "") : DASH);
      set(w.now, lapTime(s.lap_clock_s));
      set(w.pred, lapTime(s.predicted_s));
      set(w.last, lapTime(s.last_s));
      set(w.best, lapTime(s.best_s));
      set(w.avg, lapTime(s.avg_s));
      set(w.opt, lapTime(s.optimal_s));
    },
    delta: function (w, s) {
      var d = s.delta_s;
      set(w.v, delta(d));
      set(w.t, s.delta_trend === "up" ? "\u25b2" : s.delta_trend === "down" ? "\u25bc" : "");
      set(w.ref, num(s.ref_s) && s.ref_s > 0 ? "vs " + lapTime(s.ref_s) : "");
      attr(w.v.parentNode, "data-sign", deltaSign(d));
      var part = num(d) ? Math.min(1, Math.abs(d) / 2) * 50 : 0;
      w.fill.style.left = (num(d) && d < 0 ? 50 - part : 50).toFixed(1) + "%";
      w.fill.style.width = part.toFixed(1) + "%";
      attr(w.fill, "data-sign", num(d) && d < 0 ? "faster" : "slower");
    },
    trace: function (w, s) {
      var c = w.c;
      var ratio = window.devicePixelRatio || 1;
      var width = Math.round(c.clientWidth * ratio), height = Math.round(c.clientHeight * ratio);
      if (!width || !height) return;
      if (c.width !== width || c.height !== height) {
        c.width = width;
        c.height = height;
      }
      var ctx = c.getContext("2d");
      ctx.clearRect(0, 0, width, height);
      ctx.strokeStyle = "rgba(255,255,255,0.08)";
      ctx.lineWidth = 1;
      for (var g = 1; g < TRACE_S; g++) {
        var gx = Math.round(width * g / TRACE_S) + 0.5;
        ctx.beginPath();
        ctx.moveTo(gx, 0);
        ctx.lineTo(gx, height);
        ctx.stroke();
      }
      var pts = Array.isArray(s.trace) ? s.trace : [];
      var inset = 3 * ratio;
      [[1, "#37d67a"], [2, "#ff4d4f"]].forEach(function (line) {
        ctx.strokeStyle = line[1];
        ctx.lineWidth = 2.5 * ratio;
        ctx.lineJoin = "round";
        ctx.beginPath();
        var started = false;
        pts.forEach(function (pt) {
          if (!Array.isArray(pt) || !num(pt[0]) || !num(pt[line[0]])) return;
          var x = (pt[0] + TRACE_S) / TRACE_S * width;
          var y = height - inset - clamp01(pt[line[0]]) * (height - 2 * inset);
          if (started) ctx.lineTo(x, y);
          else ctx.moveTo(x, y);
          started = true;
        });
        ctx.stroke();
      });
    }
  };

  function render(root, snap, prefs) {
    var s = snap || {};
    var p = prefs || {};
    var hidden = Array.isArray(p.hidden) ? p.hidden : [];
    var slots = root.querySelectorAll("[data-widget]");
    for (var i = 0; i < slots.length; i++) {
      var slot = slots[i];
      var id = slot.getAttribute("data-widget");
      if (!BUILD[id]) continue;
      slot.hidden = hidden.indexOf(id) >= 0;
      if (slot.hidden) continue;
      if (!slot.twParts) {
        slot.classList.add("tw", "tw-" + id);
        slot.twParts = BUILD[id](slot);
      }
      UPDATE[id](slot.twParts, s, p);
    }
  }

  window.TelemetryWidgets = {WIDGETS: WIDGETS, LABELS: LABELS, render: render, speed: speed, temp: temp, band: band, clock: clock,
    lapTime: lapTime, delta: delta, deltaSign: deltaSign};
})();
