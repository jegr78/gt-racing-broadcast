#!/usr/bin/env python3
"""Native lifecycle uses fake devices and owned-process adapters, never a microphone."""
import contextlib,io,logging,math,os,struct,sys,tempfile,threading,time,types,wave
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src/scripts'))
import driver_radio_native as native
import driver_radio_access as access
from test_driver_radio_service import Fixture,features


class Worker:
    def __init__(self):self.events=[];self.closed=False;self.dead=False;self.sent=[]
    def poll(self):return 1 if self.dead else None
    def read(self):events=self.events;self.events=[];return events
    def send(self,command):self.sent.append(command)
    @property
    def window(self):
        """The window that is open now, or None while the capture is held."""
        return self.sent[-1] if self.sent and 'hold' not in self.sent[-1] else None
    def close(self):self.closed=True


class Player:
    def __init__(self):self.closed=False;self.done=False;self.fed=[];self.finished=False
    def poll(self):return 0 if self.done else None
    def feed(self,data):self.fed.append(data)
    def finish(self):self.finished=True
    def close(self):self.closed=True


class Harness:
    def __init__(self,d):
        self.f=Fixture(d);self.f.poll();self.workers=[];self.players=[];self.args=[]
        def worker(config):
            self.args.append(config);w=Worker();self.workers.append(w);return w
        def player(audio,volume,more=False):
            self.args.append(volume);p=Player();p.audio,p.more=audio,more;self.players.append(p);return p
        self.n=native.Supervisor(self.f.service,Path(d)/'machine',microphone=lambda:'Machine Mic',
                                 worker=worker,player=player,clock=lambda:self.f.at,ready=lambda:True)
    def control(self,**fields):
        state=self.n.status()
        return self.n.control(dict(binding=state['binding'],expected=state['revision'],**fields))


def t_native_output_releases_the_text_when_its_player_starts():
    with tempfile.TemporaryDirectory() as d:
        h=Harness(d);settings=h.f.access.read()
        h.f.access.update({'expected':settings['revision'],'providers':{'speech':True}})
        h.f.poll();h.n.step();first=h.f.request('pace')
        assert h.f.service.history()['messages']==[]
        h.n.step();assert h.f.service.history()['messages']==[] and not h.players
        assert h.f.service.attach(first['id'],first['epoch'],{'audio':b'wav','audio_state':'ready'})
        h.n.step();assert len(h.players)==1
        assert [m['id'] for m in h.f.service.history()['messages']]==[first['id']]
        h.control(paused=True);h.n.step()
        second=h.f.request('status')
        assert second['id'] in [m['id'] for m in h.f.service.history()['messages']],'paused output holds nothing'
        h.n.close()


def t_playback_waits_for_slow_speech_while_the_text_is_held():
    with tempfile.TemporaryDirectory() as d:
        h=Harness(d);settings=h.f.access.read()
        h.f.access.update({'expected':settings['revision'],'providers':{'speech':True}})
        h.f.poll();h.n.step();first=h.f.request('pace')
        for _ in range(4):h.n.step()  # Speech still synthesizing: the slot must stay open.
        assert h.f.service.provider_current(first['id'],first['epoch'],kind='audio'),'playback gave up on held text'
        assert h.f.service.attach(first['id'],first['epoch'],{'audio':b'wav','audio_state':'ready'})
        h.n.step();assert len(h.players)==1,'the speech never reached the player'
        h.n.close()


def _speaking(h,more):
    """A message whose first sentence plays; *more* says the rest is still synthesised."""
    h.n.step();message=h.f.request('pace')
    assert h.f.service.attach(message['id'],message['epoch'],{'audio':_wav(),'audio_state':'ready','audio_more':more})
    h.n.step()
    return message


def t_the_first_sentence_plays_while_the_rest_is_synthesised():
    with tempfile.TemporaryDirectory() as d:
        h=Harness(d);message=_speaking(h,True);player=h.players[0]
        assert player.more and player.audio==native.with_signal(_wav()),'the radio signal comes once, in front'
        h.n.step();assert player.fed==[] and not player.finished,'an answer with more to come keeps its player open'
        for more in (True,False):
            assert h.f.service.attach(message['id'],message['epoch'],{'audio':_wav(),'audio_state':'ready','audio_more':more})
        h.n.step();h.n.step()
        assert player.fed==[native.pause(24000)+native.pcm(_wav())[1]]*2 and player.finished,'each sentence once, then the end'
        player.done=True;h.n.step()
        assert len(h.players)==1 and h.f.service.history()['messages'][-1]['state']=='spoken'
        h.n.close()


def t_sentences_ready_before_playback_join_into_one_sound():
    with tempfile.TemporaryDirectory() as d:
        h=Harness(d);h.n.step();message=h.f.request('pace')
        for more in (True,False):
            assert h.f.service.attach(message['id'],message['epoch'],{'audio':_wav(),'audio_state':'ready','audio_more':more})
        h.n.step();player=h.players[0];samples=native.pcm(_wav())[1]
        assert not player.more and native.pcm(player.audio)[1].endswith(samples+native.pause(24000)+samples)
        h.n.close()


def t_an_answer_that_loses_its_rest_ends_and_is_not_reported_as_spoken():
    with tempfile.TemporaryDirectory() as d:
        h=Harness(d);message=_speaking(h,True);player=h.players[0]
        assert h.f.service.attach(message['id'],message['epoch'],{'audio_state':'failed','audio_error':'speech_failed'})
        h.n.step();assert player.finished and not player.closed,'the started sentence is spoken to its end'
        player.done=True;h.n.step()
        assert h.f.service.history()['messages'][-1]['state']=='failed' and h.n.status()['error'] is None
        h.n.close()


def _game(h,state):
    h.f.snap['receipt']={'state':state};h.f.snap['revision']+=1;h.f.poll()


def t_an_answer_being_spoken_ends_in_a_paused_game():
    for state in ('paused','menu','stale'):
        with tempfile.TemporaryDirectory() as d:
            h=Harness(d);message=_speaking(h,True);player=h.players[0]
            _game(h,state);h.n.step()
            assert not player.closed,state
            assert h.f.service.provider_current(message['id'],message['epoch']) and h.f.service.remaining_for(message['id'],message['epoch'])>0,'the rest is still synthesised'
            assert h.f.service.attach(message['id'],message['epoch'],{'audio':_wav(),'audio_state':'ready','audio_more':False})
            h.n.step();assert len(player.fed)==1 and player.finished,'the last sentence is spoken as well'
            player.done=True;h.n.step()
            assert h.f.service.history()['messages'][-1]['state']=='spoken'
            assert h.f.service.take_playback() is None,'nothing new starts in a paused game'
            h.n.close()


def t_a_paused_game_drops_an_answer_that_has_not_started():
    with tempfile.TemporaryDirectory() as d:
        h=Harness(d);h.n.step();message=h.f.request('pace');h.n.step()
        _game(h,'paused')
        assert not h.f.service.attach(message['id'],message['epoch'],{'audio':_wav(),'audio_state':'ready'})
        h.n.step();assert h.players==[]
        h.n.close()


def t_a_long_answer_is_not_cut_at_its_time_limit():
    with tempfile.TemporaryDirectory() as d:
        h=Harness(d);_speaking(h,True);h.f.at+=45;h.f.poll();h.n.step()
        assert not h.players[0].closed
        h.f.at+=20;h.f.poll();h.n.step()
        assert h.players[0].closed,'a player that never ends is still stopped'
        h.n.close()


def t_a_cut_answer_leaves_a_log_line():
    out=io.StringIO();handler=logging.StreamHandler(out);log=logging.getLogger('racecast');level=log.level
    log.addHandler(handler);log.setLevel(logging.INFO)
    try:
        with tempfile.TemporaryDirectory() as d:
            h=Harness(d);message=_speaking(h,True)
            assert h.f.service.attach(message['id'],message['epoch'],{'audio_state':'failed','audio_error':'timed_out'})
            h.n.step();h.players[0].done=True;h.n.step();h.n.close()
    finally:log.removeHandler(handler);log.setLevel(level)
    assert 'cut off while it was spoken: pace (timed_out)' in out.getvalue(),out.getvalue()


def t_mute_stops_an_answer_between_two_sentences():
    with tempfile.TemporaryDirectory() as d:
        h=Harness(d);message=_speaking(h,True);h.control(muted=True);h.n.step()
        assert h.players[0].closed
        assert not h.f.service.attach(message['id'],message['epoch'],{'audio':_wav(),'audio_state':'ready','audio_more':False})
        h.n.close()


def t_an_open_ended_wav_keeps_its_sound_and_leaves_the_length_open():
    audio=native.open_ended(_wav())
    assert audio[:4]==b'RIFF' and audio[40:44]==b'\xff'*4 and audio[44:]==native.pcm(_wav())[1]


def t_enabled_startup_pause_resume_and_device_override_do_not_depend_on_views():
    with tempfile.TemporaryDirectory() as d:
        h=Harness(d);h.n.step();assert len(h.workers)==1 and h.args[-1]['microphone']=='Machine Mic'
        h.control(paused=True);h.n.step();assert h.workers[-1].closed and h.n.status()['phase']=='paused'
        h.control(paused=False);h.n.step();assert len(h.workers)==2
        h.f.access.update({'expected':1,'voice':dict(enabled=True,microphone='Engineer Mic',input_language='de')})
        h.n.step();assert h.workers[1].closed and h.args[-1]['microphone']=='Engineer Mic'
        assert h.args[-1]['language']=='de'
        h.f.access.update({'expected':2,'voice':dict(enabled=False,microphone=None,input_language='en')})
        h.n.step();assert h.workers[-1].closed and h.n.status()['phase']=='disabled'
        h.n.close()


def t_native_questions_speak_once_and_nothing_is_heard_during_output():
    with tempfile.TemporaryDirectory() as d:
        h=Harness(d);h.n.step();h.workers[0].events=[{'event':'question','text':'Fuel status?'}]
        h.n.step();assert h.workers[0].window is None and h.f.service.pending_count()==1
        message=h.f.service.history()['messages'][-1]
        assert message['question']=='Fuel status?'
        h.f.service.attach(message['id'],message['epoch'],{'audio':b'fixture audio','audio_state':'ready'})
        h.n.step();assert len(h.players)==1
        for _ in range(3):h.n.step()
        assert len(h.players)==1 and h.workers[0].window is None
        h.players[0].done=True;h.n.step();h.f.at+=1;h.n.step()
        assert len(h.workers)==1 and not h.workers[0].closed and h.workers[0].window
        assert h.f.service.history()['messages'][-1]['state']=='spoken'
        h.n.close()


def t_revocation_expiry_mute_and_shutdown_stop_owned_output_before_reuse():
    for action in ('revocation','expiry','mute','close'):
        with tempfile.TemporaryDirectory() as d:
            h=Harness(d);h.n.step();message=h.f.request('pace')
            h.f.service.attach(message['id'],message['epoch'],{'audio':b'fixture audio','audio_state':'ready'})
            h.n.step();assert len(h.players)==1 and h.workers[0].window is None
            if action=='revocation':h.f.access.update({'expected':1,'features':features()})
            elif action=='expiry':h.f.at+=61
            elif action=='mute':h.control(muted=True)
            else:h.n.close()
            h.n.step();assert h.players[0].closed
            assert h.f.service.audio_for('unknown') is None
            h.n.close()


def t_the_chosen_output_device_reaches_the_player():
    base={'PATH':'x'}
    for unset in ('','  ','default',None):
        assert 'SDL_AUDIO_DEVICE_NAME' not in native.player_env(base,unset),'the system default stays in charge'
    env=native.player_env(base,'CABLE Input (VB-Audio Virtual Cable)')
    assert env['SDL_AUDIO_DEVICE_NAME']=='CABLE Input (VB-Audio Virtual Cable)' and base=={'PATH':'x'}
    named=native.player_env(base,'Kopfh\u00f6rer',ansi='cp1252')['SDL_AUDIO_DEVICE_NAME']
    assert named.encode('cp1252')=='Kopfh\u00f6rer'.encode('utf-8'),'SDL must read the name as UTF-8 on Windows'
    assert native.player_env(base,'Kopfh\u00f6rer',ansi=None)['SDL_AUDIO_DEVICE_NAME']=='Kopfh\u00f6rer'


def _wav(rate=24000,frames=b'\x01\x02'*2400):
    out=io.BytesIO()
    with wave.open(out,'wb') as stream:
        stream.setnchannels(1);stream.setsampwidth(2);stream.setframerate(rate);stream.writeframes(frames)
    return out.getvalue()


def t_the_radio_signal_leads_the_speech_and_leaves_it_untouched():
    for rate in (8000,24000,48000):
        with wave.open(io.BytesIO(native.with_signal(_wav(rate))),'rb') as stream:
            assert stream.getframerate()==rate
            frames=stream.readframes(stream.getnframes())
        assert frames.endswith(b'\x01\x02'*2400),'the speech itself must not change'
        signal=frames[:-4800]
        assert len(signal)/2/rate<.2,'short enough not to delay the message'
        values=struct.unpack(f'<{len(signal)//2}h',signal)
        assert max(map(abs,values))<32768*.2,'quiet enough to hear before every message'
        noise=values[:round(rate*.05)];rms=math.sqrt(sum(v*v for v in noise)/len(noise))
        assert 1000<rms<2500,('the noise is equally loud at every sample rate',rate,rms)
    assert native.with_signal(b'not a wav')==b'not a wav'


def t_the_signal_to_speak_differs_from_the_one_ahead_of_a_message():
    with wave.open(io.BytesIO(native.cue()),'rb') as stream:
        rate=stream.getframerate();frames=stream.readframes(stream.getnframes())
    values=struct.unpack(f'<{len(frames)//2}h',frames)
    def tone(samples):
        step=2*math.pi*native.SIGNAL_BEEP_HZ/rate
        return math.hypot(sum(v*math.sin(step*i) for i,v in enumerate(samples)),sum(v*math.cos(step*i) for i,v in enumerate(samples)))
    message=struct.unpack(f'<{len(native.radio_signal(rate))//2}h',native.radio_signal(rate))
    assert tone(values)>3*tone(message),'only the signal to speak has a beep'
    assert len(values)/rate<.2 and max(map(abs,values))<32768*.2


def t_only_engineer_messages_get_the_radio_signal():
    with tempfile.TemporaryDirectory() as d:
        h=Harness(d);played=[]
        h.n.player_factory=lambda audio,volume:played.append(audio) or Player()
        for source in ('engineer','coach'):
            h.n._ticket=types.SimpleNamespace(message={'source':source});h.n._play([_wav()],True)
        h.n._ticket=None
        assert played==[native.with_signal(_wav()),_wav()]
        h.n.close()


def t_a_player_without_its_output_device_is_not_reported_as_spoken():
    with tempfile.TemporaryDirectory() as d:
        h=Harness(d);h.n.step();message=h.f.request('pace')
        h.f.service.attach(message['id'],message['epoch'],{'audio':b'fixture audio','audio_state':'ready'})
        h.n.step();h.players[0].poll=lambda:1;h.n.step()
        assert h.n.status()['error']=='playback_failed'
        assert h.f.service.history()['messages'][-1]['state']!='spoken'
        h.n.close()


def t_worker_failure_retries_are_bounded_and_controls_are_revisioned():
    with tempfile.TemporaryDirectory() as d:
        h=Harness(d);h.n.step();h.workers[0].dead=True;h.n.step()
        assert h.n.status()['phase']=='error'
        for _ in range(5):h.n.step()
        assert len(h.workers)==1
        h.f.at+=6;h.n.step();assert len(h.workers)==2
        for change in ({'volume':True},{'volume':2},{'paused':'yes'},{'input_language':'fr'},{'arbitrary_path':'x'}):
            try:h.control(**change)
            except access.RadioError as e:assert e.code=='invalid_body'
            else:raise AssertionError('Invalid native control accepted')
        state=h.n.status();h.control(volume=.3)
        try:h.n.control(dict(binding=state['binding'],expected=state['revision'],paused=True))
        except access.RadioError as e:assert e.code=='conflict'
        else:raise AssertionError('Stale native control accepted')
        h.n.close()


def t_a_signal_starts_at_once_beside_a_busy_relay():
    stop=threading.Event()
    def busy():
        while not stop.is_set():sum(range(1000))
    thread=threading.Thread(target=busy,daemon=True);thread.start();proc=None
    try:
        began=time.monotonic();proc=native.Owned([sys.executable,'-c','pass'],b'',dict(os.environ))
        took=time.monotonic()-began
    finally:
        stop.set();thread.join()
        if proc is not None:proc.close()
    assert took<5,f'starting an owned process took {took:.1f} s beside a busy thread'


@contextlib.contextmanager
def _logged():
    records=[];handler=logging.Handler();handler.emit=lambda record:records.append(record.getMessage())
    level=native.LOG.level;native.LOG.setLevel(logging.INFO);native.LOG.addHandler(handler)
    try:yield records
    finally:native.LOG.removeHandler(handler);native.LOG.setLevel(level)


def t_a_lost_capture_is_logged_with_its_reason():
    for held in (False,True):
        with _logged() as records,tempfile.TemporaryDirectory() as d:
            h=Harness(d);h.n.step();records.clear();h.workers[0].dead=True
            if held:h.n._hold()
            h.n.step()
            assert h.workers[0].closed and any('worker_failed' in r for r in records),(held,records)
            h.n.close()


def t_a_wake_without_a_question_is_logged():
    with _logged() as records,tempfile.TemporaryDirectory() as d:
        h=Harness(d);h.n.step();n=h.workers[-1].window['n']
        h.workers[-1].events=[{'event':'woke','n':n},{'event':'error','code':'utterance_timeout','n':n}];h.n.step()
        assert any('woke, but no question' in r for r in records),records
        h.n.close()


def t_a_lasting_capture_failure_is_logged_once_until_the_driver_is_heard_again():
    with _logged() as records,tempfile.TemporaryDirectory() as d:
        h=Harness(d);h.n.step()
        def fail():
            h.workers[-1].events=[{'event':'error','code':'microphone_unavailable'}];h.n.step();h.f.at+=6;h.n.step()
        def lost():return sum('microphone_unavailable' in r for r in records)
        fail();fail();fail()
        assert len(h.workers)==4 and lost()==1,records
        h.workers[-1].events=[{'event':'listening','n':h.workers[-1].window['n']}];h.n.step();fail()
        assert lost()==2,'a new failure after a working capture was not logged'
        h.n.close()


def t_a_capture_stopped_by_the_relay_is_logged_with_what_changed():
    with _logged() as records,tempfile.TemporaryDirectory() as d:
        h=Harness(d);h.n.step();assert not records,records
        h.f.access.update({'expected':1,'voice':dict(enabled=True,microphone='Engineer Mic',input_language='en')})
        h.n.step();assert h.workers[0].closed and any('settings' in r for r in records),records
        records.clear();h.control(paused=True);h.n.step()
        assert any('controls' in r for r in records),records
        h.n.close()


def t_cleanup_failure_retains_the_native_slot_and_controls_do_not_block_on_process_io():
    with tempfile.TemporaryDirectory() as d:
        h=Harness(d);h.n.step();message=h.f.request('pace')
        h.f.service.attach(message['id'],message['epoch'],{'audio':b'fixture audio','audio_state':'ready'})
        h.n.step();player=h.players[0]
        def failed():raise ValueError('fixture cleanup failure')
        player.close=failed
        h.control(paused=True)  # HTTP controls only queue the change; no process I/O.
        try:h.n.step()
        except ValueError:pass  # The unsafe input or failed cleanup must be rejected.
        else:raise AssertionError('Cleanup failure hidden')
        assert h.f.service.take_playback() is None and h.n._ticket is not None
        player.close=lambda:None;h.n.step();assert h.n._ticket is None
        h.n.close()


def t_blocked_cleanup_does_not_block_status_controls_or_consent_updates():
    import threading
    with tempfile.TemporaryDirectory() as d:
        h=Harness(d);h.n.step();entered=threading.Event();release=threading.Event()
        closed=threading.Event();failures=[]
        def slow_close():
            entered.set()
            try:assert release.wait(3), 'test did not release native cleanup'
            finally:closed.set()
        def step():
            try:h.n.step()
            except Exception as exc:failures.append(exc)
        h.workers[0].close=slow_close
        h.control(paused=True)
        thread=threading.Thread(target=step);thread.start()
        try:
            assert entered.wait(1), 'native cleanup did not start'
            # The cleanup owner cannot advance until release. Check the actual
            # lock invariant before filesystem reads/writes on the caller thread.
            assert h.n._lock.acquire(blocking=False), 'native process I/O owns the status/control lock'
            h.n._lock.release()
            state=h.n.status()
            updated=h.n.control(dict(binding=state['binding'],expected=state['revision'],paused=True))
            assert updated['paused'] and updated['revision']>state['revision']
            consent=h.f.access.update({'expected':1,'features':features()})
            assert not any(feature['enabled'] for feature in consent['features'].values())
            assert not closed.is_set(), 'cleanup finished before the control and consent checks'
        finally:
            release.set();thread.join(3);h.n.close()
        assert not thread.is_alive() and not failures, failures
        assert closed.is_set()


def t_consent_revoked_while_a_worker_stops_cannot_admit_its_replacement():
    import threading
    with tempfile.TemporaryDirectory() as d:
        h=Harness(d);h.n.step();entered=threading.Event();release=threading.Event()
        def slow_close():entered.set();assert release.wait(3)
        h.workers[0].close=slow_close
        h.f.access.update({'expected':1,'voice':dict(enabled=True,microphone='New mic',input_language='en')})
        thread=threading.Thread(target=h.n.step);thread.start();assert entered.wait(1)
        try:h.f.access.update({'expected':2,'features':features()})
        finally:release.set();thread.join(3)
        assert len(h.workers)==1,'cleanup admitted replacement capture after consent revocation'
        h.n.step();assert not h.n.status()['enabled'];h.n.close()


def t_unreadable_settings_fail_closed_while_listening_or_speaking():
    import threading
    for speaking in (False,True):
        with tempfile.TemporaryDirectory() as d:
            h=Harness(d);h.n.step()
            if speaking:
                message=h.f.request('pace')
                h.f.service.attach(message['id'],message['epoch'],{'audio':b'fixture audio','audio_state':'ready'})
                h.n.step()
            h.f.access.path.write_text('{invalid settings')
            h.n.start()
            deadline=threading.Event()
            # Poll only the status; a missing valid settings document cannot admit work.
            for _ in range(100):
                if h.n.status()['phase']=='error':break
                deadline.wait(.01)
            assert h.n.status()['phase']=='error' and not h.n.status()['enabled']
            assert h.workers[0].closed
            if speaking:assert h.players[0].closed
            h.n.close()


def t_disabled_startup_never_opens_a_microphone_or_player():
    for field in ('profile','voice'):
        with tempfile.TemporaryDirectory() as d:
            h=Harness(d)
            body={'expected':1,'features':features()} if field=='profile' else {
                'expected':1,'voice':{'enabled':False,'microphone':None,'input_language':'en'}}
            h.f.access.update(body)
            for _ in range(3):h.n.step()
            assert h.workers==[] and h.players==[] and h.n.status()['phase']=='disabled'
            h.n.close()


def t_setup_corrections_discard_a_question_captured_under_the_old_radio_epoch():
    with tempfile.TemporaryDirectory() as d:
        h=Harness(d);h.n.step();old=h.workers[0]
        old.events=[{'event':'question','text':'And one more lap?'}]
        binding=h.f.service.refresh()['binding'];state=h.f.session.read(binding)
        h.f.session.update(binding,dict(binding=binding,expected=state['revision'],setup={'laps':24}))
        h.f.poll();h.n.step()
        assert old.closed and len(h.workers)==2
        assert not any(m['kind']=='question' for m in h.f.service.history()['messages'])
        h.n.close()


def t_stalled_transcription_is_cancelled_at_its_own_short_deadline():
    with tempfile.TemporaryDirectory() as d:
        h=Harness(d);h.n.step();worker=h.workers[0]
        worker.events=[{'event':'transcribing'}];h.n.step()
        h.f.at+=9;h.n.step()
        assert worker.closed and h.n.status()['error']=='transcription_timed_out'
        assert not h.f.service.history()['messages']
        h.n.close()


def t_voice_requests_for_a_disabled_feature_are_refused_with_its_hint():
    for off,on,text in (('engineer','coach','Fuel status?'),('coach','engineer','Start training')):
        with tempfile.TemporaryDirectory() as d:
            h=Harness(d)
            h.f.access.update({'expected':1,'features':{off:{'enabled':False,'agent':None},on:{'enabled':True,'agent':None}}})
            h.f.poll();h.n.step();assert h.workers
            h.workers[-1].events=[{'event':'question','text':text}]
            h.n.step()
            messages=h.f.service.history()['messages']
            assert len(messages)==1,(off,messages)
            refusal=messages[0]
            assert refusal['text']==access.DISABLED[off] and refusal['source']==off,(off,refusal)
            assert refusal['kind']=='refusal' and refusal['state']=='queued' and refusal['ai_state']=='not_requested'
            assert 'question' not in refusal, 'the refused request is not stored as an answer'
            assert h.f.service.pending_count()==1, 'voice on: the hint is spoken'
            assert h.f.service.hud_text(off) is None, 'a refusal hint never reaches the broadcast HUD'
            h.n.close()


if __name__=='__main__':
    for name,fn in sorted(list(globals().items())):
        if name.startswith('t_') and callable(fn):fn();print('PASS',name)
