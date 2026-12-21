#!/usr/bin/env python3
"""Pure helpers for the Sheet-driven OBS stream target, a service and key per
Producer Part. No I/O: the CLI and Control Center fetch the Producer and Channel
CSVs, call the `get_stream_key` webhook and drive OBS. Resolution and response
parsing live here so they are unit-testable and the key stays out of every log and
print path.

The stream key only ever appears as the return of parse_stream_key_response, which
is handed straight to obs_ws.set_stream_service. Callers never render it."""
import json


def resolve_part_ref(producer_rows, part):
    """The stream-key reference for a Part label from parsed Producer rows, dicts
    carrying 'part' and 'stream_key'. Case-insensitive exact match on the trimmed
    Part. Returns the ref, or "" when no row matches or the row has no
    reference."""
    want = (part or "").strip().lower()
    for r in producer_rows or []:
        if (r.get("part") or "").strip().lower() == want:
            return (r.get("stream_key") or "").strip()
    return ""


def event_platform(channel_rows):
    """The single event platform from parsed Channel rows [(platform, channel)]:
    the first non-empty platform, lowercased, or "". One channel per event."""
    for platform, _chan in channel_rows or []:
        p = (platform or "").strip().lower()
        if p:
            return p
    return ""


SIMULCAST_PLATFORMS = ("youtube", "twitch")   # primary first


def stream_mode(kind, channel_rows):
    """("dual", ("youtube", "twitch")) for a solo profile whose Channel tab names both
    platforms, else ("single", event_platform(rows)). Endurance is always single."""
    platforms = {(p or "").strip().lower() for p, _chan in channel_rows or []}
    if (kind or "").strip().lower() == "solo" and set(SIMULCAST_PLATFORMS) <= platforms:
        return "dual", SIMULCAST_PLATFORMS
    return "single", event_platform(channel_rows)


def dual_refs(row):
    """({"youtube": ref, "twitch": ref}, "") from a Producer row in dual mode, or
    (None, error) when a reference is missing."""
    yt = ((row or {}).get("stream_key") or "").strip()
    tw = ((row or {}).get("twitch_stream_key") or "").strip()
    if not yt:
        return None, "no YouTube reference in the Producer tab's Stream Key column"
    if not tw:
        return None, ("the Channel tab names YouTube and Twitch, but the Producer tab "
                      "has no Twitch Stream Key reference")
    return {"youtube": yt, "twitch": tw}, ""


def parse_stream_key_response(body):
    """Parse an Apps Script `get_stream_key` response, bytes or str, to
    (key, error). Success {"ok":true,"action":"get_stream_key","key":"..."} gives
    (key, ""); ok:false gives ("", <error>); a missing action echo reports an
    outdated script; anything malformed gives ("", msg). Never raises."""
    try:
        text = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else body
        d = json.loads(text)
    except (ValueError, AttributeError, TypeError):
        return "", "webhook returned a non-JSON response"
    if not isinstance(d, dict):
        return "", "webhook returned an unexpected response"
    if not d.get("ok"):
        return "", str(d.get("error") or "webhook rejected the request")
    if d.get("action") != "get_stream_key":
        return "", ("webhook script outdated (no get_stream_key action). Redeploy "
                    "the Apps Script")
    key = d.get("key")
    if not key:
        return "", "webhook returned no key for that reference"
    return str(key), ""
