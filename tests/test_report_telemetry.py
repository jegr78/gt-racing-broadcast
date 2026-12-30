#!/usr/bin/env python3
"""Telemetry block of the post-event report: figures, groups, mini-sector map, SVG.
Run: python3 tests/test_report_telemetry.py"""
import math
import os
import statistics
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))

import gt7_laps
import report_telemetry as rtel

LENGTH = 2000.0
RADIUS = LENGTH / (2 * math.pi)
REC = "20261007-200000"
WINDOW = (1000.0, 2000.0)


def _trace(first_mps, second_mps):
    """A lap on a 2000 m circle, one speed per half, a point every 5 m."""
    pts, t = [], 0.0
    for i in range(int(LENGTH // 5) + 1):
        d = i * 5.0
        a = d / RADIUS
        v = first_mps if d < LENGTH / 2 else second_mps
        pts.append({"d": d, "t": t, "speed_kmh": v * 3.6, "throttle": 100, "brake": 0,
                    "steer_deg": 0.0, "gear": 5, "x": RADIUS * math.cos(a),
                    "z": RADIUS * math.sin(a)})
        t += 5.0 / v
    return pts


def _straight_trace(length_m, speed_mps, step=5.0):
    """A straight-line trace of length_m at a constant speed, ending exactly at
    length_m like a counted lap's trace (not necessarily on the step grid)."""
    pts, d = [], 0.0
    while d < length_m:
        pts.append({"d": d, "t": d / speed_mps, "speed_kmh": speed_mps * 3.6,
                    "throttle": 100, "brake": 0, "steer_deg": 0.0, "gear": 5,
                    "x": d, "z": 0.0})
        d += step
    pts.append({"d": length_m, "t": length_m / speed_mps, "speed_kmh": speed_mps * 3.6,
                "throttle": 100, "brake": 0, "steer_deg": 0.0, "gear": 5,
                "x": length_m, "z": 0.0})
    return pts


def _lap(n, start, trace=None, status="counted", reason="", fuel=2.0,
         tyres=(80.0, 81.0, 70.0, 71.0), track_id=101, car_id=3424,
         car="Porsche 911 RSR", relay=None, rec=REC, session=1):
    """One lap in the shape gt7_laps.index writes."""
    trace = trace or []
    gt7 = round(trace[-1]["t"], 3) if trace else None
    relay = relay if relay is not None else (gt7 or 0.0) + 0.02
    time_s = gt7 if gt7 is not None else relay
    known = track_id is not None
    return {"rec": rec, "session": session, "lap": n, "start_t_s": start,
            "end_t_s": start + time_s, "gt7_time_s": gt7, "relay_time_s": relay,
            "time_s": time_s, "status": status, "reason": reason, "fuel_used_l": fuel,
            "top_speed_kmh": 180.0, "car_id": car_id, "car": car, "track_id": track_id,
            "track": "Suzuka Circuit" if known else "",
            "layout": "Full Course" if known else "",
            "distance_m": trace[-1]["d"] if trace else 0.0, "tyre_avg_c": list(tyres),
            "points": [[p["x"], p["z"]] for p in trace],
            "sectors": gt7_laps.sectors(trace, gt7_laps.lap_length_m({"trace": trace})),
            "trace": trace}


def session_index():
    """Three counted laps and a pit lap. Lap 3 is the best (43.810 s); laps 1 and 2
    hold the fast halves, so the theoretical best is 40.000 s."""
    laps = [_lap(1, 10.0, _trace(50.0, 40.0), status="reference", fuel=2.0,
                 tyres=(80.0, 81.0, 70.0, 71.0)),
            _lap(2, 55.0, _trace(40.0, 50.0), fuel=2.2, tyres=(82.0, 83.0, 72.0, 73.0)),
            _lap(3, 100.0, _trace(50.0, 42.0), status="reference", fuel=2.1,
                 tyres=(84.0, 85.0, 74.0, 75.0)),
            _lap(4, 143.81, status="not counted", reason="pit", fuel=0.5,
                 tyres=(60.0, 60.0, 60.0, 60.0), relay=95.0)]
    return {"rec": REC, "started": "2026-10-07T20:00:00+02:00",
            "start_ts": 1000.0, "end_ts": 1240.0, "track": None, "laps": laps}


def block():
    return rtel.telemetry_block([session_index()], WINDOW)


def t_fmt_lap():
    assert rtel.fmt_lap(118.432) == "1:58.432"
    assert rtel.fmt_lap(43.81) == "0:43.810"
    assert rtel.fmt_lap(59.9996) == "1:00.000", "rounding to the millisecond carries into the minute"
    assert rtel.fmt_lap(None) == "—"
    assert rtel.fmt_lap(float("nan")) == "—"
    assert rtel.fmt_lap(float("inf")) == "—"


def t_track_label_as_in_the_control_center():
    assert rtel.track_label({"track": "Suzuka Circuit", "layout": "Full Course"}) == \
        "Suzuka Circuit - Full Course"
    assert rtel.track_label({"track": "Nürburgring", "layout": ""}) == "Nürburgring"
    assert rtel.track_label({"track": "", "layout": ""}) == "Unknown track"
    assert rtel.track_label({"track": "Grand Valley - Highway 1", "layout": "Highway 1"}) == \
        "Grand Valley - Highway 1", "a layout already ending the track name is not repeated"
    assert rtel.track_label({"track": "Grand Valley - Highway 1", "layout": "highway 1"}) == \
        "Grand Valley - Highway 1"
    assert rtel.track_label({"track": "Nordschleife", "layout": "Schleife"}) == \
        "Nordschleife - Schleife", "only a whole trailing name part counts as the layout"


def t_block_figures():
    b = block()
    assert b["laps_total"] == 4 and b["laps_counted"] == 3, b
    assert len(b["groups"]) == 1
    g = b["groups"][0]
    assert abs(g["best_s"] - 43.81) < 1e-9, g["best_s"]
    assert g["best_lap"]["lap"] == 3 and g["best_lap"]["n"] == 3, g["best_lap"]
    assert abs(g["theoretical_s"] - 40.0) < 1e-6, \
        "the theoretical best joins lap 1's first half and lap 2's second half"
    assert abs(g["consistency_s"] - statistics.pstdev([45.0, 45.0, 43.81])) < 1e-9, \
        g["consistency_s"]
    assert abs(g["fuel_per_lap_l"] - 2.1) < 1e-9, "the pit lap's fuel stays out"
    assert g["tyre_avg_c"] == [82.0, 83.0, 72.0, 73.0], g["tyre_avg_c"]
    assert g["track"] == "Suzuka Circuit - Full Course" and g["track_name"] == "Suzuka Circuit"
    assert g["car"] == "Porsche 911 RSR"
    assert [p["best"] for p in g["trend"]] == [False, False, True, False]


def t_group_counts_its_distinct_recordings():
    assert block()["groups"][0]["recs"] == 1, "one recording in the fixture"
    second = {"rec": "20261007-210000", "started": "2026-10-07T20:08:20+02:00",
              "start_ts": 1500.0, "end_ts": 1600.0, "track": None,
              "laps": [_lap(1, 5.0, _trace(50.0, 40.0), rec="20261007-210000")]}
    g = rtel.telemetry_block([second, session_index()], WINDOW)["groups"][0]
    assert g["recs"] == 2, "the same known track pools laps from both recordings"


def t_tyre_average_skips_laps_without_tyre_data():
    idx = session_index()
    idx["laps"][1]["tyre_avg_c"] = [0.0, 0.0, 0.0, 0.0]
    g = rtel.telemetry_block([idx], WINDOW)["groups"][0]
    assert g["tyre_avg_c"] == [82.0, 83.0, 72.0, 73.0], \
        f"a lap without a tyre sample must not count as 0 °C: {g['tyre_avg_c']}"


def t_lap_rows_in_driving_order():
    rows = block()["laps"]
    assert [(r["n"], r["lap"]) for r in rows] == [(1, 1), (2, 2), (3, 3), (4, 4)]
    assert rows[0]["ts"] == 1010.0 and rows[0]["counted"], rows[0]
    pit = rows[3]
    assert (pit["status"], pit["reason"], pit["time_s"], pit["counted"]) == \
        ("not counted", "pit", 95.0, False), pit
    assert rows[0]["track"] == "Suzuka Circuit - Full Course"


def t_session_laps_leave_out_what_never_became_a_lap():
    full = lambda n, at, **more: dict(_lap(n, at, _trace(50.0, 50.0), **more), lap_role="regular", pit_entry_lap=None)  # noqa: E731
    piece = lambda n, at, **more: dict(_lap(n, at, None, "not counted", "x", relay=11.0, **more),  # noqa: E731
                                       lap_role="partial", pit_entry_lap=None, gt7_time_s=None)
    idx = session_index()
    idx["laps"] = [piece(1, 5.0, session=1),
                   piece(0, 10.0, session=2), piece(1, 32.0, session=2), full(2, 80.0, session=2),
                   dict(piece(3, 120.0, session=2), lap_role="pit", pit_entry_lap=3)]
    got = rtel.session_laps(rtel.telemetry_block([idx], WINDOW))
    assert [(s["session"], [r["lap"] for r in s["laps"]]) for s in got] == [(2, [1, 2])], \
        f"no counter 0, no rest after the last line, no session without a lap: {got}"
    assert got[0]["pit_stops"] == 1, "a stop on the lap the driver never finished still happened"


def t_session_laps_give_each_session_its_laps_positions_and_pit_stops():
    idx = session_index()
    for lap, pos in zip(idx["laps"], (16, 14, 14, None), strict=True):
        lap.update(line_position=pos, line_car_count=16 if pos else None, lap_role="regular", pit_entry_lap=None)
    idx["laps"][2].update(lap_role="pit", pit_entry_lap=3)
    idx["laps"][3].update(lap_role="pit", pit_entry_lap=3, gt7_time_s=95.0)
    idx["laps"].append(dict(_lap(1, 200.0, _trace(50.0, 50.0), session=2), lap_role="first", pit_entry_lap=None))
    got = rtel.session_laps(rtel.telemetry_block([idx], WINDOW))
    assert [(s["rec"], s["session"], s["track"], s["car"], s["started"]) for s in got] == \
        [(REC, 1, "Suzuka Circuit - Full Course", "Porsche 911 RSR", 1010.0),
         (REC, 2, "Suzuka Circuit - Full Course", "Porsche 911 RSR", 1200.0)], got
    first = got[0]
    assert [(r["lap"], r["position"], r["cars"], r["pit"]) for r in first["laps"]] == \
        [(1, 16, 16, False), (2, 14, 16, False), (3, 14, 16, True), (4, None, None, False)], \
        f"a stop that crosses the line is one stop, marked on the lap it was entered in: {first['laps']}"
    assert first["pit_stops"] == 1 and got[1]["pit_stops"] == 0, got
    assert first["laps"][0]["time_ms"] == 45000 and first["laps"][0]["counted"], first["laps"][0]
    assert (first["laps"][3]["counted"], first["laps"][3]["reason"]) == (False, "pit"), first["laps"][3]
    assert first["best_ms"] == 43810 and got[1]["best_ms"] == 40000, "the best lap is the fastest counted one"
    assert rtel.session_laps(None) == [], "no telemetry block, no sessions"
    assert "trace" not in str(got) and "shift_analysis" not in str(got), "only what the review shows"


def t_consistency_needs_two_counted_laps():
    idx = session_index()
    idx["laps"] = idx["laps"][2:]
    g = rtel.telemetry_block([idx], WINDOW)["groups"][0]
    assert g["laps_counted"] == 1 and g["consistency_s"] is None, "one lap has no spread"


def t_laps_outside_the_window_are_ignored():
    assert rtel.telemetry_block([session_index()], (5000.0, 6000.0)) is None
    assert rtel.telemetry_block([], WINDOW) is None
    b = rtel.telemetry_block([session_index()], (1050.0, 2000.0))
    assert [r["lap"] for r in b["laps"]] == [2, 3, 4], \
        "a lap is in the report when it starts inside the window"


def t_groups_by_track_and_car_most_counted_first():
    other = {"rec": "20261007-210000", "started": "2026-10-07T20:08:20+02:00",
             "start_ts": 1500.0, "end_ts": 1600.0, "track": None,
             "laps": [_lap(1, 5.0, _trace(45.0, 45.0), track_id=None, car_id=1234,
                           car="Mazda Roadster", rec="20261007-210000")]}
    b = rtel.telemetry_block([other, session_index()], WINDOW)
    assert [g["car"] for g in b["groups"]] == ["Porsche 911 RSR", "Mazda Roadster"]
    unknown = b["groups"][1]
    assert (unknown["track"], unknown["track_name"]) == ("Unknown track", "")
    assert (unknown["rec"], unknown["session"]) == ("20261007-210000", 1)
    assert (b["groups"][0]["rec"], b["groups"][0]["session"]) == (None, None), \
        "a known track groups across recordings"
    assert b["laps"][-1]["car"] == "Mazda Roadster", "rows stay chronological across recordings"


def t_unknown_track_groups_per_session():
    idx = session_index()
    idx["laps"] = [_lap(1, 10.0, _trace(50.0, 40.0), track_id=None, session=1),
                   _lap(1, 100.0, _trace(40.0, 50.0), track_id=None, session=2)]
    groups = rtel.telemetry_block([idx], WINDOW)["groups"]
    assert [g["session"] for g in groups] == [1, 2], groups
    assert all(abs(g["theoretical_s"] - 45.0) < 1e-6 for g in groups), \
        "two GT7 sessions on an unknown track may be two circuits and share no theoretical best"


def t_summary_line():
    assert rtel.summary_line(block()) == \
        "Best lap 0:43.810, 3 laps, Suzuka Circuit"
    idx = session_index()
    idx["laps"] = idx["laps"][3:]
    assert rtel.summary_line(rtel.telemetry_block([idx], WINDOW)) == \
        "1 lap, none counted, Suzuka Circuit"


def t_summary_line_escapes_the_track_name_only_when_asked():
    idx = session_index()
    idx["laps"][0]["track"] = idx["laps"][1]["track"] = idx["laps"][2]["track"] = "A*B"
    b = rtel.telemetry_block([idx], WINDOW)
    assert rtel.summary_line(b).endswith("A*B"), "no escaping by default (the CLI summary)"
    assert rtel.summary_line(b, esc=lambda s: s.replace("*", r"\*")).endswith(r"A\*B"), \
        "the caller's escape applies to the track name, nowhere else in the line"


def t_partial_flag_from_an_open_recording():
    assert rtel.telemetry_block([dict(session_index(), partial=True)], WINDOW)["partial"] is True
    assert block()["partial"] is False


def t_theoretical_best_none_when_sector_counts_differ():
    """An unknown track closes each counted lap at its own distance; lengths straddling
    a 200 m boundary give the laps a different sector count, so no theoretical best."""
    idx = {"rec": REC, "started": "2026-10-07T20:00:00+02:00",
           "start_ts": 1000.0, "end_ts": 1100.0, "track": None,
           "laps": [_lap(1, 10.0, _straight_trace(1998.0, 50.0), track_id=None),
                    _lap(2, 60.0, _straight_trace(2000.2, 49.0), track_id=None)]}
    g = rtel.telemetry_block([idx], WINDOW)["groups"][0]
    assert g["theoretical_s"] is None, \
        "differing sector counts must not produce a theoretical best below the best lap"


def t_fuel_per_lap_none_when_consumption_is_off():
    idx = session_index()
    for lap in idx["laps"][:3]:
        lap["fuel_used_l"] = 0.0
    g = rtel.telemetry_block([idx], WINDOW)["groups"][0]
    assert g["fuel_per_lap_l"] is None, "all-zero fuel means consumption is off, not 0.00 L/lap"


def t_fuel_per_lap_none_without_any_fuel_samples():
    idx = session_index()
    for lap in idx["laps"]:
        lap["fuel_used_l"] = None
    g = rtel.telemetry_block([idx], WINDOW)["groups"][0]
    assert g["fuel_per_lap_l"] is None, "no fuel samples at all means no fuel figure either"


def t_best_lap_tiebreak_keeps_the_earliest():
    idx = {"rec": REC, "started": "2026-10-07T20:00:00+02:00",
           "start_ts": 1000.0, "end_ts": 1200.0, "track": None,
           "laps": [_lap(1, 10.0, _trace(50.0, 45.0)), _lap(2, 70.0, _trace(50.0, 45.0))]}
    g = rtel.telemetry_block([idx], WINDOW)["groups"][0]
    assert g["best_lap"]["n"] == 1, "a tie on best time keeps the earliest lap in driving order"


def t_theoretical_best_skips_a_counted_lap_without_sectors():
    idx = {"rec": REC, "started": "2026-10-07T20:00:00+02:00",
           "start_ts": 1000.0, "end_ts": 1200.0, "track": None,
           "laps": [_lap(1, 10.0, _trace(50.0, 50.0)), _lap(2, 70.0, _trace(45.0, 45.0))]}
    idx["laps"][1]["sectors"] = []
    g = rtel.telemetry_block([idx], WINDOW)["groups"][0]
    assert abs(g["theoretical_s"] - 40.0) < 1e-6, \
        "a counted lap without sectors drops out, the theoretical best still comes from the rest"


def t_gap_color_scale():
    assert rtel.gap_color(0.0, 0.5) == "#2e7d32"
    assert rtel.gap_color(0.5, 0.5) == "#c62828"
    assert rtel.gap_color(0.25, 0.5) == "#7a532d", "halfway is the RGB midpoint, rounded half up"
    assert rtel.gap_color(0.3, 0.0) == "#2e7d32", "a lap without any loss is all green"


def t_map_colours_sectors_by_gap_to_best():
    m = block()["groups"][0]["map"]
    assert len(m["sectors"]) == 10, len(m["sectors"])
    assert abs(m["worst_gap_s"] - (round(200 / 42, 3) - 4.0)) < 1e-9, m["worst_gap_s"]
    assert [s["color"] for s in m["sectors"][:5]] == ["#2e7d32"] * 5, "no loss is green"
    assert [s["color"] for s in m["sectors"][5:]] == ["#c62828"] * 5, "the largest loss is red"
    assert all(len(s["points"]) >= 2 for s in m["sectors"])


def t_map_greys_a_sector_without_time():
    idx = session_index()
    idx["laps"][2]["sectors"][0] = None
    m = rtel.telemetry_block([idx], WINDOW)["groups"][0]["map"]
    assert (m["sectors"][0]["gap_s"], m["sectors"][0]["color"]) == (None, "#bdbdbd"), m["sectors"][0]
    assert m["sectors"][9]["color"] == "#c62828", "the other sectors keep their colours"


def t_map_absent_when_the_best_lap_has_no_trace():
    idx = session_index()
    idx["laps"][2]["trace"] = []
    g = rtel.telemetry_block([idx], WINDOW)["groups"][0]
    assert g["map"] is None, "the map needs the best lap's x/z"
    assert abs(g["theoretical_s"] - 40.0) < 1e-6, "the sector times still give the theoretical best"


def t_svgs_are_well_formed_xml():
    g = block()["groups"][0]
    trend = ET.fromstring(rtel.svg_lap_trend(g["trend"]))
    tmap = ET.fromstring(rtel.svg_track_map(g["map"]))
    assert trend.tag == "svg" and tmap.tag == "svg"
    fills = [c.get("fill") for c in trend.iter("circle")]
    assert fills.count("#bdbdbd") == 1, "the pit lap is greyed"
    assert fills.count("#2e7d32") == 1, "the best lap is green"
    assert "#3 (lap 3): 0:43.810" in [t.text for t in trend.iter("title")], \
        "the tooltip names the driving-order number next to GT7's lap number"
    assert len(list(tmap.iter("polyline"))) == 10


def t_trend_pins_a_slow_lap_to_the_top_edge():
    trend = ET.fromstring(rtel.svg_lap_trend(block()["groups"][0]["trend"]))
    circles = list(trend.iter("circle"))
    pit = [c for c in circles if c.get("fill") == "#bdbdbd"][0]
    assert float(pit.get("cy")) == min(float(c.get("cy")) for c in circles), \
        "the 95 s pit lap sits on the top edge instead of stretching the scale"
    assert all(12.0 <= float(c.get("cy")) <= 138.0 for c in circles)


def t_svg_empty_inputs():
    assert rtel.svg_lap_trend([]) == ""
    assert rtel.svg_track_map(None) == ""


def t_theoretical_best_none_when_lap_lengths_differ():
    """Two counted laps share the same sector count (10) but end at different lengths
    (1998 m vs 1990 m), so the last sector's stub differs per lap and is incomparable,
    even though the sector-count check alone would not catch it."""
    idx = {"rec": REC, "started": "2026-10-07T20:00:00+02:00",
           "start_ts": 1000.0, "end_ts": 1100.0, "track": None,
           "laps": [_lap(1, 10.0, _straight_trace(1998.0, 50.0), track_id=None),
                    _lap(2, 60.0, _straight_trace(1990.0, 49.0), track_id=None)]}
    g = rtel.telemetry_block([idx], WINDOW)["groups"][0]
    assert g["theoretical_s"] is None, \
        "differing lap lengths must not produce a theoretical best from unequal stubs"
    m = g["map"]
    assert len(m["sectors"]) == 10, len(m["sectors"])
    last = m["sectors"][-1]
    assert (last["gap_s"], last["color"]) == (None, rtel.GREY), last
    assert m["worst_gap_s"] == 0.0, "the incomparable last sector must not set the scale"
    assert [s["color"] for s in m["sectors"][:-1]] == ["#2e7d32"] * 9, \
        "the comparable sectors stay green, not pulled red by the bad stub"


def t_theoretical_and_last_sector_unaffected_by_equal_lap_lengths():
    """A known track closes every counted lap at the same line length, so the
    length-equality guard must not blank the figures that already worked."""
    g = block()["groups"][0]
    assert g["theoretical_s"] is not None
    last = g["map"]["sectors"][-1]
    assert last["gap_s"] is not None and last["color"] != rtel.GREY, \
        "equal lap lengths keep the last sector's gap comparable"


def t_svg_trend_skips_non_finite_time():
    trend = [{"n": 1, "lap": 1, "time_s": 40.0, "counted": True, "best": True},
             {"n": 2, "lap": 2, "time_s": float("nan"), "counted": False, "best": False},
             {"n": 3, "lap": 3, "time_s": float("inf"), "counted": False, "best": False}]
    svg = rtel.svg_lap_trend(trend)
    root = ET.fromstring(svg)
    assert len(list(root.iter("circle"))) == 1, "nan/inf lap times must not reach the chart"


def t_map_drops_non_finite_trace_points():
    idx = session_index()
    idx["laps"][2]["trace"][5]["x"] = float("nan")
    g = rtel.telemetry_block([idx], WINDOW)["groups"][0]
    assert g["map"] is not None
    parsed = ET.fromstring(rtel.svg_track_map(g["map"]))
    assert parsed.tag == "svg", "a corrupt trace point must not blank the map or break its XML"


def t_finite_points_skips_null_and_text_coordinates():
    pts = [{"d": 0.0, "x": 1.0, "z": 2.0}, {"d": 5.0, "x": None, "z": 2.0},
           {"d": "10", "x": 1.0, "z": 2.0}, {"d": 15.0, "x": 1.0, "z": "nan"},
           {"d": 20.0, "x": True, "z": 2.0}, {"d": 25.0, "x": 3.0, "z": 4.0}]
    assert [p["d"] for p in rtel._finite_points(pts)] == [0.0, 25.0], \
        "a corrupt cache point is dropped, not raised on"


def t_track_map_thins_long_traces_but_sectors_still_join():
    def seg(x0, x1):
        return [[float(x), 0.0] for x in range(x0, x1 + 1, 5)]
    tm = {"sectors": [{"i": 1, "points": seg(0, 10000), "gap_s": 0.0, "color": "#2e7d32"},
                       {"i": 2, "points": seg(10000, 20000), "gap_s": 0.0, "color": "#c62828"}],
          "worst_gap_s": 0.0}
    svg = rtel.svg_track_map(tm)
    root = ET.fromstring(svg)
    polylines = list(root.iter("polyline"))
    assert len(polylines) == 2
    pts0 = polylines[0].get("points").split()
    pts1 = polylines[1].get("points").split()
    assert len(pts0) < 500 and len(pts1) < 500, "a long straight trace is thinned heavily"
    assert pts0[-1] == pts1[0], "the shared sector boundary still joins exactly"


def t_map_sector_tooltip_uses_its_own_index_even_when_a_sector_is_dropped():
    """Sector 1 (index 1, 200..400 m) has only its boundary point and is dropped; the
    sector after it must still read 'Sector 3', not be relabelled 'Sector 2'."""
    trace = ([{"d": float(d), "x": float(d), "z": 0.0} for d in range(0, 201, 5)]
             + [{"d": float(d), "x": float(d), "z": 0.0} for d in range(405, 2001, 5)])
    best = {"trace": trace, "sectors": [1.0] * 10}
    tm = rtel._sector_map(best, [best])
    assert [s["i"] for s in tm["sectors"]] == [1, 3, 4, 5, 6, 7, 8, 9, 10], \
        "the dropped sector must not shift the index of the ones after it"
    svg = rtel.svg_track_map(tm)
    assert "Sector 2:" not in svg and "Sector 3:" in svg


def t_larger_sector_headline_retains_source_laps_and_definition_snapshot():
    import tempfile
    import gt7_track_definitions as td
    import test_gt7_track_definitions as defs
    import test_gt7_laps as fixture
    with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as bundle:
        store = td.Store(root, bundle)
        store.save(defs.definition(), 0)
        laps = [defs.lap(2, (4, 4, 4, 4)), defs.lap(3, (3, 5, 3, 5))]
        for n, lap in enumerate(laps):
            lap.update(start_t_s=n*20, time_s=16, status='counted', fuel_used_l=None,
                       tyre_avg_c=[], car='Test car', track='Test ring', layout='Full',
                       sectors=td.gt7_laps.sectors(lap['trace'], 1000))
        idx = td.annotate_index({'rec': 'R', 'start_ts': 0, 'laps': laps}, {}, store, fixture.FakeTracks())
        block = rtel.telemetry_block([idx], (-1, 100))
        group = block['groups'][0]
        assert group.get('sector_theory') and group['sector_theory']['confirmed'], 'larger sectors must replace the headline composition'
        assert len(group['sector_theory']['best_sectors']) == 3
        assert group['sector_theory']['time_s'] > group['mini_sector_sum_s']
        assert block['track_definition_snapshots'], 'saved report blocks must retain the applied definition'
        line = rtel.summary_line(block)
        assert 'sector best' in line and 'theoretical 0:' not in line


def t_report_html_keeps_mini_sector_composition_in_diagnostics():
    import report_build
    report = report_build._telemetry_html(block())
    assert 'Mini-sector diagnostic sum' in report
    assert 'Theoretical best' not in report, 'mini-sector best sum must not be a theoretical-lap headline'


def t_report_retains_shift_reference_snapshots_and_neutral_observations():
    idx = session_index()
    reference = {'kind': 'manual-event', 'car_id': 485, 'event_confirmed': True,
                 'targets': [{'gear': 2, 'rpm': 5500, 'status': 'manual'}],
                 'configuration': 'Fixed test', 'provenance': 'Own test'}
    idx['shift_reference_snapshots'] = {'ref': reference}
    idx['laps'][1]['shift_analysis'] = {'reference_id': 'ref', 'reference': reference,
                                      'shifts': [{'from_gear': 2, 'to_gear': 3, 'pre_cut_rpm': 5600,
                                                  'acceleration_deviation_rpm': 100}]}
    block = rtel.telemetry_block([idx], (1000, 2000))
    assert block.get('shift_reference_snapshots') == {'ref': reference}, \
        'saved reports must retain the shift reference values and provenance'
    assert any((row.get('shift_analysis') or {}).get('shifts') for row in block['laps'])


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")


def t_driver_radio_messages_of_the_window_join_the_block():
    radio = [{"at": 1100.0, "lap": 2, "kind": "question", "source": "engineer", "question": "How many laps to go?",
              "text": "4 to go."},
             {"at": 1050.0, "lap": 1, "kind": "coach", "source": "coach", "question": None, "text": "Brake later."},
             {"at": 5000.0, "lap": 9, "kind": "lap", "source": "engineer", "question": None, "text": "Outside."},
             {"at": None, "text": "No time."}]
    tel = rtel.telemetry_block([dict(session_index(), radio=radio)], WINDOW)
    assert [m["text"] for m in tel["radio"]] == ["Brake later.", "4 to go."], tel["radio"]
    assert block()["radio"] == []


if __name__ == "__main__":
    run()
