#!/usr/bin/env python3
"""The Race Engineer desk dims only for a lost connection, not for one failed poll.
Runs the page's own functions under node (skipped without it).
Run: python3 tests/test_engineer_desk_dim.py"""
import json

from test_engineer_program_still import _html, _run_js

STUB = """
let clock=0;const performance={now:()=>clock},NA='N/A',num=(v,d)=>v.toFixed(d),console={warn(){}};
const els={},$=id=>els[id]??={textContent:'',classList:{on:false,toggle(_n,v){this.on=v;}}};
class SourceUnavailable extends Error{}
const snap=()=>({receipt:{state:'live',packet_age_s:0.1,packet_received_at:1}});
const state={stopped:false,snapshot:snap(),received:0,connected:true,problem:null,failing:null,lastFail:''};
const answered=()=>{state.snapshot=snap();state.received=clock;state.connected=true;state.problem=state.failing=null;age();};
const seen=()=>[els.protected.classList.on,els.status.textContent],out=[];
"""


def _page():
    html = _html()
    i = html.index("const FAIL_GRACE_MS=")
    failed = html[i:html.index("async function tick()", i)]
    i = html.index("function age(){")
    return STUB + html[i:html.index("\n}", i) + 2] + "\n" + failed


def _seen(steps):
    out = _run_js(_page() + steps + "\nprocess.stdout.write(JSON.stringify(out));")
    return None if out is None else json.loads(out)


def t_one_failed_poll_does_not_dim():
    got = _seen("answered();clock=500;pollFailed(new Error('reset'),500);age();out.push(seen(),els.receipt.textContent);"
                "clock=1000;answered();out.push(seen());")
    if got is None:
        return
    assert got[0] == got[2] == [False, "Telemetry live"], got
    assert "last failed request" in got[1] and "reset" in got[1], "the reason stays readable: " + got[1]


def t_a_lasting_failure_dims_and_recovers():
    got = _seen("answered();for(clock=500;clock<=4000;clock+=500){pollFailed(new Error('down'),clock);age();out.push(seen()[0]);}"
                "answered();out.push(seen()[0]);")
    if got is None:
        return
    assert got == [False] * 6 + [True, True, False], got


def t_an_unanswered_poll_dims_when_it_times_out():
    got = _seen("answered();clock=4500;const e=new Error('x');e.name='AbortError';pollFailed(e,500);out.push(seen()[0]);")
    assert got in (None, [True]), got


def t_a_tab_that_slept_does_not_flash():
    got = _seen("answered();clock=60000;age();out.push(seen()[0]);")
    assert got in (None, [False]), got


def t_stale_telemetry_still_dims():
    got = _seen("state.snapshot.receipt.packet_age_s=6;age();out.push(seen());")
    assert got in (None, [[True, "Telemetry stale"]]), got


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("t_"):
            fn()
            print("PASS", name)
    print("ALL PASS")
