#!/usr/bin/env python3
"""AI execution with real controlled subprocesses and no provider credentials."""
import json
import textwrap
import os
import subprocess
import sys
import tempfile
import threading
import time
import types
from unittest import mock
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src/scripts'))
import ai_jobs as j
import ai_agents
import ai_package


def package():
    p={'selection':{'recording_id':'a'*32,'recording':'fixture.gt7rec','session':1,'laps':[2]},'template':'consistency','language':'en'}
    return dict(p,fingerprint=ai_package.fingerprint(p))


def error(fn, code):
    try: fn()
    except j.JobError as e: assert e.code==code,(e.code,code)
    else: raise AssertionError('expected '+code)


class FakeAdapter:
    def __init__(self, root, behavior='ok', timeout=10):
        self.config=ai_agents.agent_config(dict(id='fake',name='Fixture',provider='codex',model='exact',timeout=timeout))
        self.executable=sys.executable;self.provider='codex';self.calls=0
        self.script=Path(root)/'agent.py'
        self.script.write_text("""import json,sys,time,subprocess,os
from pathlib import Path
mode,out=sys.argv[1:]
sys.stdin.read()
if mode=='tree':
 child=subprocess.Popen([sys.executable,'-c',"import time;time.sleep(60)"])
 Path(out).with_name('child.pid').write_text(str(child.pid))
 print(json.dumps({'type':'turn.started'}),flush=True)
 time.sleep(60)
elif mode=='closed_tree':
 child=subprocess.Popen([sys.executable,'-c',"import time;time.sleep(60)"],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 Path(__file__).with_name('closed-child.pid').write_text(str(child.pid))
 Path(out).write_text('{\"ok\":true}')
 print(json.dumps({'type':'turn.completed'}),flush=True)
elif mode=='approval':
 print('interactive approval required',file=sys.stderr);sys.exit(2)
elif mode=='mxc':
 print('Windows MXC sandbox is unavailable on this device',file=sys.stderr);sys.exit(2)
elif mode=='claude_model':
 print('[claude-code:unrecognized_model] {\"model\":\"racecast-no-such-model\"}',file=sys.stderr);sys.exit(2)
elif mode=='model':
 print('model unavailable',file=sys.stderr);sys.exit(2)
elif mode=='symlink':
 target=Path(__file__).with_name('private.json');target.write_text('{\"secret\":true}')
 try: Path(out).symlink_to(target)
 except OSError:
  if os.name!='nt': raise
  private=target.parent/'private-dir';private.mkdir(exist_ok=True)
  (private/'result.json').write_text('{\"secret\":true}')
  Path(out).parent.rmdir()
  subprocess.run(['cmd','/c','mklink','/J',str(Path(out).parent),str(private)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
elif mode=='large': print('x'*5000000,flush=True)
elif mode=='malformed': Path(out).write_text('not-json')
else:
 Path(out).write_text(json.dumps({'ok':True}))
 print(json.dumps({'type':'turn.completed'}),flush=True)
""",encoding='utf-8')
        self.behavior=behavior
    def probe(self,env=None):return dict(status='ready',auth='subscription',version='fixture',capabilities=[])
    def check_execution(self,probe,model=None):return model or self.config['model']
    def invocation(self,pkg,out,schema,probe,model=None):
        self.calls+=1
        self.scratch_output=Path(out)
        return ai_agents.Invocation([sys.executable,str(self.script),self.behavior,str(Path(out)/'result.json')],str(pkg),str(Path(out)/'result.json'),self.config['timeout'],'codex')
    def reported_model(self,raw):return None
    def extract(self,raw,events):return ai_agents.Adapter(dict(id='fake',name='Fake',provider='codex',model='exact')).extract(raw,events)


def prepared(root):
    pkg=Path(root)/'package';pkg.mkdir();(pkg/'summary.md').write_text('synthetic only')
    (pkg/'result-schema.json').write_text('{}');(pkg/'detail.json').write_text(json.dumps(package()))
    (pkg/'manifest.json').write_text('{}')
    return pkg


def wait_for(fn,timeout=30,message='state did not arrive'):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if fn():return
        time.sleep(.02)
    raise AssertionError(message)


def t_continuous_status_polling_preserves_every_atomic_snapshot():
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/'ai-job.json';j._save(path,{'sequence':0,'payload':'x'*16000})
        stop=threading.Event();errors=[];reads=[0,0]
        def poll(index):
            try:
                while not stop.is_set():
                    doc=j._load(path)
                    assert doc is not None and len(doc['payload'])==16000,'polling lost a valid snapshot'
                    reads[index]+=1
            except Exception as exc:errors.append(exc);stop.set()
        workers=[threading.Thread(target=poll,args=(i,)) for i in range(2)]
        for worker in workers:worker.start()
        try:
            for sequence in range(1,201):j._save(path,{'sequence':sequence,'payload':'x'*16000})
        finally:
            stop.set()
            for worker in workers:worker.join(3)
        assert not errors,errors
        assert all(not worker.is_alive() for worker in workers)
        assert sum(reads)>0 and j._load(path)['sequence']==200


def t_reader_in_another_process_excludes_status_replacement():
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/'ai-job.json';j._save(path,{'state':'queued'})
        code="""import sys,json
sys.path.insert(0,sys.argv[1]);import ai_jobs as j
with j._state_io(sys.argv[2]),open(sys.argv[2],encoding='utf-8') as reader:
 print('ready',flush=True);sys.stdin.readline();print(reader.read(),flush=True)
"""
        attempted=threading.Event();errors=[];real_replace=os.replace
        def replace(source,destination):
            attempted.set();return real_replace(source,destination)
        def write():
            try:j._save(path,{'state':'running'})
            except OSError as exc:errors.append(exc)
        with subprocess.Popen([sys.executable,'-c',code,str(Path(j.__file__).parent),str(path)],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
            text=True,encoding='utf-8',errors='replace') as reader:
            assert reader.stdout.readline().strip()=='ready'
            with mock.patch.object(j.gt7_context.os,'replace',side_effect=replace):
                writer=threading.Thread(target=write);writer.start()
                try:
                    assert not attempted.wait(.1),'writer did not honor another process reader lock'
                finally:
                    output,stderr=reader.communicate(input='\n',timeout=3);writer.join(3)
            assert reader.returncode==0,stderr
            assert json.loads(output)=={'state':'queued'}
        assert not writer.is_alive() and not errors,errors
        assert attempted.is_set() and j._load(path)=={'state':'running'}


def t_failed_start_cleanup_always_releases_machine_admission():
    with tempfile.TemporaryDirectory() as d:
        runner=j.Runner(Path(d)/'machine',Path(d)/'profile','p')
        pkg=prepared(d);adapter=FakeAdapter(d)
        with mock.patch.object(j,'snapshot_package',side_effect=OSError('bad snapshot')), \
             mock.patch.object(j.gt7_context,'_unlink',side_effect=PermissionError('permanent cleanup failure')):
            try:runner.start(package(),pkg,adapter)
            except PermissionError:pass  # The persistent cleanup failure must remain visible.
            else:raise AssertionError('failed cleanup was hidden')
        lease=j.Lease(runner.machine).acquire();lease.close()
        assert adapter.calls==0


def t_success_handoff_and_frozen_profile():
    with tempfile.TemporaryDirectory() as d:
        pkg=prepared(d);adapter=FakeAdapter(d)
        runner=j.Runner(Path(d)/'machine',Path(d)/'profileA', 'profile-a')
        run=runner.run(package(),pkg,adapter,model='exact',validate=lambda result,p:dict(validated=result))
        assert run['state']=='completed' and run['profile']=='profile-a'
        assert run['requested_model']=='exact' and run['actual_model'] is None
        assert adapter.calls==1 and (Path(run['directory'])/'package'/'detail.json').is_file()
        assert run['agent']['id']=='fake' and 'executable' not in run['agent']
        assert runner.status('other')['active'] is None
        assert Path(run['directory']).is_relative_to((Path(d)/'profileA').resolve())
        pending=runner.run(package(),pkg,adapter)
        assert pending['state']=='awaiting_validation' and pending['report'] is None


def t_the_cleanup_shield_skips_signals_the_platform_lacks():
    import signal, types
    bare = types.SimpleNamespace(SIGTERM=signal.SIGTERM, getsignal=signal.getsignal, signal=signal.signal)
    with mock.patch.object(j, 'signal', bare), mock.patch.object(j.os, 'name', 'posix'):
        with j._cleanup_shielded():
            shielded = True
    assert shielded, "a platform without SIGHUP (Windows) still runs the cleanup"


def t_cleanup_rejects_unsafe_or_untyped_process_ids_before_any_signal():
    # Every termination primitive stays mocked even when the guard is broken.
    for platform_name in ('posix','nt'):
        for pid in (mock.MagicMock(),mock.Mock(),True,False,None,'42',-1,0,1,24680):
            proc=mock.Mock(pid=pid);tree=mock.Mock()
            with mock.patch.object(j.os,'name',platform_name), \
                 mock.patch.object(j.os,'getpgrp',return_value=24680,create=True), \
                 mock.patch.object(j.os,'killpg',create=True) as kill_group:
                if platform_name=='nt' and pid==24680:
                    continue  # Only POSIX process groups can target our own group.
                error(lambda owned=proc,job=tree:j.terminate_tree(owned,job),'cleanup_failed')
                kill_group.assert_not_called()
                proc.kill.assert_not_called()
                proc.poll.assert_not_called()
                proc.wait.assert_not_called()
                tree.close.assert_not_called()


def t_darwin_zombie_group_is_only_accepted_after_reap_and_absence_probe():
    proc = mock.Mock(pid=12345)
    proc.poll.return_value = None
    def signal_group(_pid, sig):
        if sig == 9:
            raise PermissionError(1, 'zombie-only group')
        assert reap.called, 'Probe must follow the owned leader reap'
        raise ProcessLookupError()
    with mock.patch.object(j.os, 'name', 'posix'), mock.patch.object(j.os, 'getpgrp', return_value=24680, create=True), mock.patch.object(j.sys, 'platform', 'darwin'), mock.patch.object(j.signal, 'SIGKILL', 9, create=True), mock.patch.object(j.os, 'killpg', create=True, side_effect=signal_group) as kill, mock.patch.object(j, '_reap') as reap:
        j.terminate_tree(proc)
    assert kill.call_args_list == [mock.call(proc.pid, 9), mock.call(proc.pid, 0)]
    assert reap.called


def t_darwin_cleanup_waits_for_transient_zombie_group_absence_without_resignalling():
    proc = mock.Mock(pid=12345)
    clock = [100.0]
    probes = iter([PermissionError(1, 'zombie-only group'), PermissionError(1, 'zombie-only group'), ProcessLookupError()])
    def signal_group(_pid, sig):
        if sig == 9:
            raise PermissionError(1, 'zombie-only group')
        assert reap.called, 'Group absence must follow leader reap'
        raise next(probes)
    def sleep(seconds):
        clock[0] += seconds
    with mock.patch.object(j.os, 'name', 'posix'), mock.patch.object(j.os, 'getpgrp', return_value=24680, create=True), mock.patch.object(j.sys, 'platform', 'darwin'), mock.patch.object(j.signal, 'SIGKILL', 9, create=True), mock.patch.object(j.os, 'killpg', create=True, side_effect=signal_group) as kill, mock.patch.object(j, '_reap') as reap, mock.patch.object(j.time, 'monotonic', side_effect=lambda: clock[0]), mock.patch.object(j.time, 'sleep', side_effect=sleep):
        j.terminate_tree(proc)
    assert kill.call_args_list == [mock.call(proc.pid, 9)] + [mock.call(proc.pid, 0)] * 3, 'Only read-only probes may repeat after reaping'
    assert 100 < clock[0] < 110, 'Transient absence must resolve within the existing cleanup budget'


def t_darwin_cleanup_does_not_accept_a_remaining_or_unsignalable_group():
    for probe in (None, PermissionError(1, 'group exists')):
        proc = mock.Mock(pid=12345)
        proc.poll.return_value = None
        with mock.patch.object(j.os, 'name', 'posix'), mock.patch.object(j.os, 'getpgrp', return_value=24680, create=True), mock.patch.object(j.sys, 'platform', 'darwin'), mock.patch.object(j.signal, 'SIGKILL', 9, create=True), mock.patch.object(j.os, 'killpg', create=True, side_effect=[PermissionError(1, 'group exists'), probe]) as kill, mock.patch.object(j, '_reap'), mock.patch.object(j.time, 'monotonic', side_effect=[100.0, 110.0]):
            error(lambda owned=proc: j.terminate_tree(owned), 'cleanup_failed')
        assert kill.call_args_list == [mock.call(proc.pid, 9), mock.call(proc.pid, 0)]


def t_darwin_group_probe_uses_the_remaining_leader_reap_budget():
    proc = mock.Mock(pid=12345)
    clock = [100.0]
    def reap(_proc, timeout):
        assert timeout == 10
        clock[0] += 9.999
    def sleep(seconds):
        clock[0] += seconds
    with mock.patch.object(j.os, 'name', 'posix'), mock.patch.object(j.os, 'getpgrp', return_value=24680, create=True), mock.patch.object(j.sys, 'platform', 'darwin'), mock.patch.object(j.signal, 'SIGKILL', 9, create=True), mock.patch.object(j.os, 'killpg', create=True, side_effect=PermissionError(1, 'group exists')) as kill, mock.patch.object(j, '_reap', side_effect=reap), mock.patch.object(j.time, 'monotonic', side_effect=lambda: clock[0]), mock.patch.object(j.time, 'sleep', side_effect=sleep):
        error(lambda: j.terminate_tree(proc), 'cleanup_failed')
    assert abs(clock[0] - 110) < 0.000001, 'Group probes must share the existing ten-second leader reap budget'
    assert [call for call in kill.call_args_list if call.args[1] != 0] == [mock.call(proc.pid, 9)], 'Never signal a potentially reused group again'


def t_darwin_cleanup_timeout_stays_a_failure():
    proc = mock.Mock(pid=12345)
    with mock.patch.object(j.os, 'name', 'posix'), mock.patch.object(j.os, 'getpgrp', return_value=24680, create=True), mock.patch.object(j.sys, 'platform', 'darwin'), mock.patch.object(j.signal, 'SIGKILL', 9, create=True), mock.patch.object(j.os, 'killpg', create=True, side_effect=PermissionError(1, 'denied')) as kill, mock.patch.object(j, '_reap', side_effect=subprocess.TimeoutExpired('provider', 10)):
        error(lambda owned=proc: j.terminate_tree(owned), 'cleanup_failed')
    assert kill.call_count == 1


def t_non_darwin_permission_errors_never_use_the_zombie_exception():
    proc = mock.Mock(pid=12345)
    with mock.patch.object(j.os, 'name', 'posix'), mock.patch.object(j.os, 'getpgrp', return_value=24680, create=True), mock.patch.object(j.sys, 'platform', 'linux'), mock.patch.object(j.signal, 'SIGKILL', 9, create=True), mock.patch.object(j.os, 'killpg', create=True, side_effect=PermissionError(1, 'denied')) as kill:
        error(lambda owned=proc: j.terminate_tree(owned), 'cleanup_failed')
    assert kill.call_count == 1


def t_failure_classification_and_no_retry():
    with tempfile.TemporaryDirectory() as d:
        pkg=prepared(d);runner=j.Runner(Path(d)/'machine',Path(d)/'profile','profile')
        for mode,code in [('approval','approval_required'),('model','unavailable_model'),('mxc','isolation_unavailable'),('claude_model','unavailable_model'),('malformed','invalid_output'),('large','output_limit'),('symlink','invalid_output')]:
            adapter=FakeAdapter(d,mode)
            result=runner.run(package(),pkg,adapter)
            assert result['state']=='failed' and result['error']['code']==code,(mode,result)
            assert adapter.calls==1 and result['report'] is None
            if mode=='symlink':assert not (Path(result['directory'])/'output'/'result.json').exists(), 'unselected data copied through output symlink'
            assert (Path(result['directory'])/'package'/'detail.json').is_file()
        result=runner.run(package(),pkg,FakeAdapter(d),validate=lambda _r,_p: (_ for _ in ()).throw(ValueError('invalid references')))
        assert result['state']=='failed' and result['error']['code']=='validation_failed'


def t_cancel_tree_and_machine_admission():
    with tempfile.TemporaryDirectory() as d:
        pkg=prepared(d);machine=Path(d)/'machine';runner=j.Runner(machine,Path(d)/'profileA','a')
        result=[];adapter=FakeAdapter(d,'tree',timeout=60)
        th=threading.Thread(target=lambda:result.append(runner.run(package(),pkg,adapter)))
        th.start()
        def running():
            active = runner.status('a')['active']
            if result:
                errors = [p.read_text(encoding='utf-8',errors='replace')
                          for p in (Path(d)/'profileA').glob('**/runner-error.log')]
                raise AssertionError('Provider ended before running: '+json.dumps(result)+'; diagnostics: '+repr(errors))
            return bool(active and active['state'] == 'running')
        wait_for(running)
        active=runner.status('a')['active'];job=active['id']
        wait_for((adapter.scratch_output/'child.pid').exists)
        other=j.Runner(machine,Path(d)/'profileB','b')
        error(lambda:other.run(package(),pkg,FakeAdapter(d)),'busy')
        hidden=other.status('b')['active']
        assert hidden['foreign'] is True and 'directory' not in hidden and 'selection' not in hidden
        assert runner.cancel(job) is True
        th.join(5);assert not th.is_alive()
        assert result[0]['state']=='cancelled' and result[0]['report'] is None
        assert other.run(package(),pkg,FakeAdapter(d))['state']=='awaiting_validation'
        error(lambda:runner.cancel('../x'),'invalid_job')


def t_timeout_and_clean_environment():
    with tempfile.TemporaryDirectory() as d:
        pkg=prepared(d);runner=j.Runner(Path(d)/'machine',Path(d)/'profile','p',timeout_scale=.03)
        result=runner.run(package(),pkg,FakeAdapter(d,'tree'))
        assert result['state']=='timed_out' and result['error']['code']=='timed_out'
        assert result['report'] is None
        env=j.execution_env(dict(os.environ,USER='fixture-user',RACECAST_CONSOLE_SECRET='private',OPENAI_API_KEY='private'))
        assert 'RACECAST_CONSOLE_SECRET' not in env and 'OPENAI_API_KEY' not in env
        assert 'PATH' in env and env.get('USER')=='fixture-user'


def t_cross_process_lease_and_prepared_snapshot_guard():
    with tempfile.TemporaryDirectory() as d:
        machine=Path(d)/'machine';held=j.Lease(machine).acquire()
        code="import sys;sys.path.insert(0,sys.argv[1]);import ai_jobs as j;j.Lease(sys.argv[2]).acquire()"
        r=subprocess.run([sys.executable,'-c',code,str(Path(j.__file__).parent),str(machine)],capture_output=True,text=True,errors='replace',timeout=5)
        assert r.returncode!=0 and 'already running' in r.stderr
        held.close()
        pkg=prepared(d);(pkg/'unrelated.txt').write_text('unselected-secret')
        runner=j.Runner(machine,Path(d)/'profile','p');adapter=FakeAdapter(d)
        result=runner.run(package(),pkg,adapter)
        assert result['state']=='failed' and result['error']['code']=='invalid_package'
        assert adapter.calls==0
        (pkg/'unrelated.txt').unlink();(pkg/'detail.json').write_text('{}')
        result=runner.run(package(),pkg,adapter)
        assert result['state']=='failed' and result['error']['code']=='invalid_package' and adapter.calls==0


def t_success_still_terminates_closed_stream_descendants():
    with tempfile.TemporaryDirectory() as d:
        pkg=prepared(d);runner=j.Runner(Path(d)/'machine',Path(d)/'profile','p')
        result=runner.run(package(),pkg,FakeAdapter(d,'closed_tree'))
        assert result['state']=='awaiting_validation'
        pid=int((Path(d)/'closed-child.pid').read_text())
        def dead():
            if os.name=='nt':
                import ctypes as ct
                kernel=ct.WinDLL('kernel32',use_last_error=True)
                kernel.OpenProcess.argtypes=[ct.c_uint32,ct.c_int,ct.c_uint32];kernel.OpenProcess.restype=ct.c_void_p
                kernel.WaitForSingleObject.argtypes=[ct.c_void_p,ct.c_uint32]
                kernel.CloseHandle.argtypes=[ct.c_void_p]
                h=kernel.OpenProcess(0x00100000,False,pid)
                if not h:return True
                try:return kernel.WaitForSingleObject(h,0)==0
                finally:kernel.CloseHandle(h)
            p=subprocess.run(['ps','-p',str(pid),'-o','stat='],capture_output=True,text=True,errors='replace')
            return not p.stdout.strip() or p.stdout.strip().startswith('Z')
        # A SIGKILLed process can still show as running until the kernel finishes its exit.
        try:wait_for(dead,message='normal CLI exit left a descendant alive')
        finally:
            if not dead():
                if os.name=='nt':subprocess.run(['taskkill','/PID',str(pid),'/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                else:
                    import signal
                    os.kill(pid,signal.SIGKILL)


def t_interruption_retains_cancelled_artifact_and_manual_guidance():
    with tempfile.TemporaryDirectory() as d:
        pkg=prepared(d);runner=j.Runner(Path(d)/'machine',Path(d)/'profile','p')
        adapter=FakeAdapter(d,'approval')
        result=runner.run(package(),pkg,adapter)
        guidance=json.loads((Path(result['directory'])/'manual-invocation.json').read_text())
        assert guidance['cwd']==str(Path(result['directory'])/'package')
        assert adapter.calls==1 and guidance['argv'][0]==sys.executable
        assert not any('racecast-ai-' in a for a in guidance['argv'])
        original=j.time.sleep
        def interrupt(_seconds):
            j.time.sleep=original
            raise KeyboardInterrupt()
        try:
            j.time.sleep=interrupt
            result=runner.run(package(),pkg,FakeAdapter(d,'tree'))
        finally:j.time.sleep=original
        assert result['state']=='cancelled' and result['finished_at'],result
        assert not runner.status('p')['busy']


def t_interruption_cleans_tree_before_temporary_directory_exit():
    with tempfile.TemporaryDirectory() as d:
        pkg=prepared(d);runner=j.Runner(Path(d)/'machine',Path(d)/'profile','p')
        original_temp=j.tempfile.TemporaryDirectory;original_sleep=j.time.sleep;original_kill=j.terminate_tree
        exited=[];cleaned=[]
        class CheckedTemp(original_temp):
            def __exit__(self,*args):
                exited.append(bool(cleaned))
                return super().__exit__(*args)
        def kill(proc,tree=None):
            original_kill(proc,tree);cleaned.append(True)
        def interrupt(_seconds):
            j.time.sleep=original_sleep
            raise KeyboardInterrupt()
        try:
            j.tempfile.TemporaryDirectory=CheckedTemp;j.terminate_tree=kill;j.time.sleep=interrupt
            result=runner.run(package(),pkg,FakeAdapter(d,'tree'))
        finally:
            j.tempfile.TemporaryDirectory=original_temp;j.terminate_tree=original_kill;j.time.sleep=original_sleep
        assert exited==[True], 'temporary directory cleanup preceded process-tree cleanup'
        assert result['state']=='cancelled',result


def t_windows_tree_waits_for_descendants_before_releasing_handle():
    calls=[]
    class Kernel:
        def TerminateJobObject(self,handle,code):calls.append('terminate');return True
        def QueryInformationJobObject(self,handle,kind,pointer,size,returned):
            calls.append('query');pointer._obj.active=1 if calls.count('query')==1 else 0
            return True
        def CloseHandle(self,handle):calls.append('close')
    tree=object.__new__(j.WindowsTree);tree.handle=1;tree.kernel=Kernel()
    tree.close();tree.close()
    assert calls==['terminate','query','query','close'] and tree.handle is None
    class FailedKernel(Kernel):
        def QueryInformationJobObject(self,*args):return False
    tree=object.__new__(j.WindowsTree);tree.handle=1;tree.kernel=FailedKernel()
    error(tree.close,'cleanup_failed')
    assert tree.handle is None and calls[-1]=='close'


def t_a_failed_resume_is_reported():
    if os.name!='nt':return
    tree=object.__new__(j.WindowsTree);tree.handle=None
    error(lambda:tree.resume(types.SimpleNamespace(_handle=0)),'isolation_unavailable')


def t_persistence_failure_never_returns_a_completed_report():
    with tempfile.TemporaryDirectory() as d:
        pkg=prepared(d);runner=j.Runner(Path(d)/'machine',Path(d)/'profile','p')
        original=runner._update
        def update(directory,state,phase,progress):
            original(directory,state,phase,progress)
            if phase=='completed':raise OSError('controlled persistence failure')
        runner._update=update
        result=runner.run(package(),pkg,FakeAdapter(d),validate=lambda result,_p:{'validated':result})
        assert result['state']=='failed' and result['report'] is None,result


def t_tree_cleanup_is_not_repeated_after_validation():
    with tempfile.TemporaryDirectory() as d:
        pkg=prepared(d);runner=j.Runner(Path(d)/'machine',Path(d)/'profile','p')
        original=j.terminate_tree;calls=[]
        def terminate(proc,tree=None):calls.append(proc.pid);return original(proc,tree)
        try:
            j.terminate_tree=terminate
            result=runner.run(package(),pkg,FakeAdapter(d),validate=lambda r,_p:{'validated':r})
        finally:j.terminate_tree=original
        assert result['state']=='completed' and len(calls)==1


def t_windows_runtime_locations_survive_without_credentials():
    values={key:'runtime-location' for key in ('ProgramData','ALLUSERSPROFILE','ProgramW6432','SystemDrive','ComSpec')}
    values.update(ANTHROPIC_API_KEY='private',CONSOLE_SECRET='private',RACECAST_OBS_WS_PASSWORD='private')
    filtered=j.execution_env(values)
    assert all(key in filtered for key in ('ProgramData','ALLUSERSPROFILE','ProgramW6432','SystemDrive','ComSpec'))
    assert not any(key in filtered for key in ('ANTHROPIC_API_KEY','CONSOLE_SECRET','RACECAST_OBS_WS_PASSWORD'))


def t_a_crash_left_job_record_stops_costing_the_lease():
    with tempfile.TemporaryDirectory() as d:
        runner = j.Runner(Path(d) / 'machine', Path(d) / 'profile', 'p')
        runner.machine.mkdir(parents=True)
        runner.active_path.write_text(json.dumps({'id': 'a' * 32, 'profile': 'p', 'state': 'running'}))
        assert runner.status('p') == {'active': None, 'busy': False}
        assert not runner.active_path.exists(), 'the record of a dead run goes once the lease shows it ended'
        with mock.patch.object(j.Lease, 'acquire', side_effect=AssertionError('status took the lease')):
            assert runner.status('p')['busy'] is False


TERMINATED_PARENT = """
import os, signal, subprocess, sys, time
sys.path.insert(0, sys.argv[1])
import ai_jobs
ai_jobs.interrupt_on_termination()
p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
SETUP
try:
    print(p.pid, flush=True)
    while p.poll() is None:
        time.sleep(0.05)
except KeyboardInterrupt:
    INTERRUPTED
    ai_jobs.terminate_tree(p)
    assert p.returncode is not None, 'cleanup returned without reaping the provider'
"""


def assert_parent_ends_provider(sig=None, setup='', interrupted='pass'):
    """Run a parent that polls its provider like Runner.run, optionally signal it, and require both gone."""
    import signal
    child = TERMINATED_PARENT.replace('SETUP', setup).replace('INTERRUPTED', interrupted)
    parent = subprocess.Popen([sys.executable, '-c', child, str(Path(j.__file__).parent)],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors='replace')
    provider = None
    try:
        provider = int(parent.stdout.readline())
        if sig is not None:
            parent.send_signal(sig)
        _out, err = parent.communicate(timeout=30)
        assert parent.returncode == 0, f'the parent failed its cleanup: {err.strip()}'
        try:
            os.kill(provider, 0)
        except ProcessLookupError:
            provider = None
        assert provider is None, 'the provider outlived its parent'
    finally:
        if parent.poll() is None:
            parent.kill()
            parent.wait()
        if provider is not None:
            try:
                os.kill(provider, signal.SIGKILL)
            except ProcessLookupError:
                pass  # already gone


def t_a_terminated_parent_still_ends_its_provider_tree():
    if os.name == 'nt':
        return                                    # the kill-on-close Job Object covers Windows
    import signal
    for sig in (signal.SIGTERM, signal.SIGHUP):
        assert_parent_ends_provider(sig)


def t_an_interrupt_inside_popen_bookkeeping_does_not_stall_the_cleanup():
    if os.name == 'nt':
        return
    # The signal lands while poll() holds Popen's waitpid lock, which the KeyboardInterrupt then leaves held.
    setup = textwrap.dedent("""
        class InterruptOnce:
            def __init__(self, lock):
                self.lock, self.fired = lock, False
            def acquire(self, *args, **kwargs):
                got = self.lock.acquire(*args, **kwargs)
                if got and not self.fired:
                    self.fired = True
                    os.kill(os.getpid(), signal.SIGTERM)
                return got
            def release(self):
                self.lock.release()
            def __enter__(self):
                return self.acquire()
            def __exit__(self, *exc):
                self.release()
        p._waitpid_lock = InterruptOnce(p._waitpid_lock)
    """)
    assert_parent_ends_provider(setup=setup)


def t_a_signal_during_cleanup_does_not_skip_the_group_kill():
    if os.name == 'nt':
        return
    import signal
    setup = textwrap.dedent("""
        kill_group = os.killpg
        def signalled_kill(pid, sig):
            os.kill(os.getpid(), signal.SIGHUP)
            kill_group(pid, sig)
        os.killpg = signalled_kill
    """)
    assert_parent_ends_provider(signal.SIGTERM, setup=setup)


def t_a_signal_after_cleanup_interrupts_again():
    if os.name == 'nt':
        return
    import signal
    after = textwrap.dedent("""
        ai_jobs.terminate_tree(p)
        try:
            signal.raise_signal(signal.SIGTERM)
        except KeyboardInterrupt:
            pass  # the handler is back
        else:
            raise AssertionError('a SIGTERM after cleanup was ignored')
    """).replace('\n', '\n    ')
    assert_parent_ends_provider(signal.SIGTERM, interrupted=after)


if __name__=='__main__':
    for name,fn in sorted(globals().copy().items()):
        if name.startswith('t_'):fn();print('PASS',name)
