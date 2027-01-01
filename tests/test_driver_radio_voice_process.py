#!/usr/bin/env python3
"""Owned private voice workers use real controlled fixtures, never audio devices."""
import json,sys,time,tempfile,os,subprocess
from pathlib import Path
from unittest.mock import patch,Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src/scripts'))
import driver_radio_voice_process as p
import driver_radio_voice_config as config
import ai_jobs


def t_native_ipc_is_bounded_and_shutdown_owns_the_worker():
    child=p.Owned([sys.executable,'-c','import sys,time;sys.stdin.buffer.read();print(\'{"event":"listening"}\',flush=True);time.sleep(30)'],b'fixture',config.execution_env(),events=True)
    try:
        deadline=time.monotonic()+3;events=[]
        while time.monotonic()<deadline and not events:events=child.read();time.sleep(.01)
        assert events==[{'event':'listening'}] and child.poll() is None
    finally:child.close()
    assert child.closed and child.proc.poll() is not None
    child.close()
    flood=p.Owned([sys.executable,'-c','import sys,time;sys.stdin.buffer.read();print("x"*5000,flush=True);time.sleep(30)'],b'fixture',config.execution_env(),events=True)
    try:
        assert flood.failed.wait(3) and flood.poll()==1
    finally:flood.close()


def t_commands_reach_the_running_worker_without_blocking_the_sender():
    script='import sys,time;time.sleep(.5)\nfor line in sys.stdin.buffer:print(line.decode().strip(),flush=True)'
    child=p.Owned([sys.executable,'-c',script],b'{"n":0}\n',config.execution_env(),events=True,commands=True)
    try:
        started=time.monotonic()
        # Larger than a pipe buffer, while the process does not read yet.
        for n in (1,2,3):child.send(dict(n=n,grammar=['x'*40]*80))
        assert time.monotonic()-started<.4,'the sender waited for the worker'
        deadline=time.monotonic()+10;events=[]
        while time.monotonic()<deadline and len(events)<4:events+=child.read();time.sleep(.01)
        assert [e['n'] for e in events]==[0,1,2,3] and child.poll() is None,events
    finally:child.close()
    assert child.closed and child.proc.poll() is not None


def t_fed_bytes_arrive_in_order_and_finish_ends_the_input():
    script='import sys,json;print(json.dumps({"got":sys.stdin.buffer.read().decode()}),flush=True)'
    child=p.Owned([sys.executable,'-c',script],b'one ',config.execution_env(),events=True,commands=True)
    try:
        child.feed(b'two ');child.feed(b'three');child.finish()
        deadline=time.monotonic()+10;events=[]
        while time.monotonic()<deadline and not events:events+=child.read();time.sleep(.01)
        assert events==[{'got':'one two three'}],events
    finally:child.close()


def t_an_error_line_fails_a_process_that_still_exits_cleanly():
    # ffplay exits with 0 when it cannot open its output device.
    for line,expected in (('No more combinations to try, audio open failed',1),('harmless',0)):
        owner=p.Owned([sys.executable,'-c','import sys;sys.stdin.buffer.read();print(%r,file=sys.stderr)'%line],
                      b'fixture',config.execution_env(),error_line=b'audio open failed')
        try:
            until=time.monotonic()+10
            while owner.poll() is None and time.monotonic()<until:time.sleep(.01)
            assert owner.poll()==expected,(line,owner.poll())
        finally:owner.close()


def t_cleanup_failure_does_not_mark_an_owned_process_closed_or_release_it():
    # Every process primitive stays mocked in this failure path.
    owner=object.__new__(p.Owned)
    owner.proc=Mock(pid=12345);owner.tree=Mock();owner.closed=False;owner.threads=[]
    with patch.object(ai_jobs,'terminate_tree',side_effect=ai_jobs.JobError('cleanup_failed','fixture')) as stop:
        for _ in range(2):
            try:owner.close()
            except ai_jobs.JobError as e:assert e.code=='cleanup_failed'
            else:raise AssertionError('Cleanup failure hidden')
            assert not owner.closed
        assert stop.call_count==2


def t_private_voice_and_model_entries_skip_profile_bootstrap():
    import test_racecast
    import driver_radio_voice_worker as worker
    import driver_radio_models as models
    m=test_racecast.m
    with patch.object(m,'_bootstrap',side_effect=AssertionError('Private worker loaded a profile')),patch.object(worker,'main',return_value=0) as start:
        assert m.main(['_radio-voice-worker'])==0;start.assert_called_once_with()
    with patch.object(m,'_bootstrap',side_effect=AssertionError('Model check loaded a profile')),patch.object(models,'main',return_value=0) as check:
        assert m.main(['_radio-model-check','fixture-models'])==0;check.assert_called_once_with(['fixture-models'])


def t_private_voice_worker_masks_bad_requests_and_never_opens_a_device():
    import subprocess
    path=Path(__file__).resolve().parents[1]/'src/scripts/driver_radio_voice_worker.py'
    done=subprocess.run([sys.executable,str(path)],input=b'{"microphone":"private device"}\n',
                        capture_output=True,timeout=3)
    assert done.returncode==0
    assert json.loads(done.stdout)=={'event':'error','code':'invalid_request'}
    assert b'private device' not in done.stdout


def t_nested_transcription_cannot_escape_the_outer_native_owner():
    with tempfile.TemporaryDirectory() as d:
        pidfile=Path(d)/'nested.pid'
        inner='import os,time,pathlib;pathlib.Path('+repr(str(pidfile))+').write_text(str(os.getpid()));time.sleep(30)'
        script=("import sys,threading;sys.path.insert(0,"+repr(str(Path(__file__).resolve().parents[1]/'src/scripts'))+");import ai_agents,ai_jobs;from driver_radio_process import run_process;"+
                "run_process(ai_agents.Invocation([sys.executable,'-c',"+repr(inner)+"],"+repr(d)+",'',30,'speech'),None,threading.Event(),30,ai_jobs.execution_env({}),inherit_tree=True)")
        owner=p.Owned([sys.executable,'-c',script],b'',config.execution_env(),events=True)
        pid=None
        def dead(wait=0):
            if os.name=='nt':
                import ctypes as ct
                kernel=ct.WinDLL('kernel32',use_last_error=True)
                kernel.OpenProcess.argtypes=[ct.c_uint32,ct.c_int,ct.c_uint32];kernel.OpenProcess.restype=ct.c_void_p
                kernel.WaitForSingleObject.argtypes=[ct.c_void_p,ct.c_uint32];kernel.CloseHandle.argtypes=[ct.c_void_p]
                handle=kernel.OpenProcess(0x00100000,False,pid)
                if not handle:return True
                try:return kernel.WaitForSingleObject(handle,int(wait*1000))==0
                finally:kernel.CloseHandle(handle)
            until=time.monotonic()+wait
            while True:
                result=subprocess.run(['ps','-p',str(pid),'-o','stat='],capture_output=True,text=True,errors='replace',check=False)
                if not result.stdout.strip() or result.stdout.strip().startswith('Z'):return True
                if time.monotonic()>=until:return False
                time.sleep(.05)
        try:
            until=time.monotonic()+5
            while time.monotonic()<until:
                try:pid=int(pidfile.read_text());break
                except (OSError,ValueError):time.sleep(.01)
            assert type(pid) is int and pid>1, 'nested fixture must start before cancellation'
            assert not dead()
            owner.close()
            assert dead(wait=10), 'transcription process escaped native owner cancellation'
        finally:
            owner.close()
            if pid is not None and not dead():
                if os.name=='nt':subprocess.run(['taskkill','/PID',str(pid),'/F'],capture_output=True,check=False)
                else:
                    import signal
                    os.kill(pid,signal.SIGKILL)


if __name__=='__main__':
    for name,fn in sorted(list(globals().items())):
        if name.startswith('t_') and callable(fn):fn();print('PASS',name)
