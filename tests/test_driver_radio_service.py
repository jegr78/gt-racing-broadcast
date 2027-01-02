#!/usr/bin/env python3
"""Shared radio state, priority, bounded work and cancellation acknowledgement."""
import copy
import sys
import tempfile
import threading
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src/scripts'))
import driver_radio_access as access
import driver_radio_assessment as assessment
import driver_radio_service as radio
import gt7_telemetry
import race_engineer_live
import race_setups
from test_driver_radio_assessment import lap as lap_row,snapshot


def features(engineer=False,coach=False,agent=None):
    return {'engineer':{'enabled':engineer,'agent':agent},'coach':{'enabled':coach,'agent':agent}}


class Fixture:
    def __init__(self,d, snap=None):
        self.at=100.0
        self.snap=snap or snapshot((90,90,90,90,90,90))
        self.access=access.Store(d,True)
        self.access.update({'expected':0,'features':features(True,True),
                            'voice':{'enabled':True,'microphone':None,'input_language':'en'}})
        self.session=race_setups.Session()
        self.service=radio.Service(self.access,self.session,lambda:copy.deepcopy(self.snap),clock=lambda:self.at)
    def poll(self):return self.service.refresh(force=True)
    def request(self,preset='fuel'):
        return self.service.request(preset,assessment.binding(self.snap))


def error(fn,code):
    try:fn()
    except access.RadioError as exc:assert exc.code==code,(exc.code,code)
    else:raise AssertionError('Expected '+code)


def t_shared_requests_dedupe_and_one_playback_owner():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);f.poll()
        first=f.request();second=f.request()
        assert first['id']==second['id']
        assert len(f.service.history()['messages'])==1
        tickets=[]
        workers=[threading.Thread(target=lambda:tickets.append(f.service.take_playback())) for _ in range(4)]
        for w in workers:w.start()
        for w in workers:w.join()
        owned=[t for t in tickets if t is not None]
        assert len(owned)==1
        ticket=owned[0]
        assert not ticket.cancelled.is_set() and ticket.message['id']==first['id']
        assert not f.service.finish_playback('forged')
        assert f.service.take_playback() is None
        assert f.service.finish_playback(ticket.id)
        assert f.service.take_playback() is None, 'message must not replay after completion'


def t_preset_deduplication_cannot_reuse_an_alert_question_or_old_facts():
    for previous in ('alert','question','old_request'):
        with tempfile.TemporaryDirectory() as d:
            f=Fixture(d);state=f.poll()
            if previous=='alert':
                f.snap['instruments']['fuel_l']=1;f.snap['revision']+=1;f.poll()
                old=f.service.history()['messages'][-1]
            elif previous=='question':old=f.service.question('Fuel after one more lap?',state['binding'])
            else:
                old=f.request('fuel');f.snap['instruments']['fuel_l']=9;f.snap['revision']+=1
            result=f.request('fuel')
            assert result['id']!=old['id'],previous
            assert result['kind']=='requested' and 'Consumption ' in result['text']
            assert result['evidence']['fuel']['current_l']==f.snap['instruments']['fuel_l']
            assert f.request('fuel')['id']==result['id'], 'identical current presets still share work'


def explained(f,message):
    """An AI Coach message with the optional explanation still to come has this state."""
    f.service._messages[message['id']]['ai_state']='pending'


def t_measured_engineer_answers_ask_no_ai():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);state=f.poll();f.request('fuel');f.service.question('fuel',state['binding'])
        assert [m['ai_state'] for m in f.service.history()['messages']]==['not_requested']*2
        assert f.service.enrichment_work('ai') is None


def t_current_ai_can_finish_after_playback_without_reviving_audio():
    for outcome in ('text_only','spoken','failed'):
        with tempfile.TemporaryDirectory() as d:
            f=Fixture(d);f.poll();message=f.request();explained(f,message);ticket=f.service.take_playback()
            f.service.finish_playback(ticket.id,outcome)
            work=f.service.enrichment_work('ai')
            assert work and work['id']==message['id']
            assert f.service.remaining_for(message['id'],message['epoch'],kind='ai')>0
            assert f.service.attach(message['id'],message['epoch'],{'explanation':'Measured range is provisional.','ai_state':'ready'})
            assert not f.service.attach(message['id'],message['epoch'],{'audio':b'obsolete audio'})
            assert f.service.take_playback() is None
            assert f.service.history()['messages'][-1]['state']==outcome
    for invalidation in ('expiry','revocation','context'):
        with tempfile.TemporaryDirectory() as d:
            f=Fixture(d);f.poll();allowed=[True]
            message=f.service.request('fuel',assessment.binding(f.snap),requester='driver',authorization=lambda allowed=allowed:allowed[0])
            explained(f,message);ticket=f.service.take_playback();f.service.finish_playback(ticket.id,'text_only')
            if invalidation=='expiry':f.at+=31
            elif invalidation=='revocation':allowed[0]=False
            else:f.snap['context_revision']+=1
            assert not f.service.attach(message['id'],message['epoch'],{'explanation':'Obsolete explanation','ai_state':'ready'})
            assert f.service.remaining_for(message['id'],message['epoch'],kind='ai')==0


def t_fuel_crossings_refuel_hysteresis_and_urgent_preemption():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);f.poll();routine=f.request('pace')
        ticket=f.service.take_playback();assert ticket.message['id']==routine['id']
        f.snap['instruments']['fuel_l']=6;f.snap['revision']+=1;f.poll()
        for _ in range(10):f.poll()
        assert len(f.service.history()['messages'])==1, 'a warning waits for the lap status'
        f.snap['instruments']['fuel_l']=1;f.snap['revision']+=1;f.poll()
        assert ticket.cancelled.is_set(), 'urgent fuel must cancel the active routine'
        assert f.service.take_playback() is None, 'old owner has not acknowledged stop'
        f.service.finish_playback(ticket.id)
        urgent=f.service.take_playback()
        assert urgent.message['severity']=='urgent'
        f.service.finish_playback(urgent.id)
        f.snap['instruments']['fuel_l']=6.1;f.snap['revision']+=1;f.poll()
        f.snap['instruments']['fuel_l']=6;f.snap['revision']+=1;f.poll()
        f.snap['instruments']['fuel_l']=1;f.snap['revision']+=1;f.poll()
        assert [m['severity'] for m in f.service.history()['messages']].count('urgent')==2, 'refill must rearm'
        for fuel in (1.4,1):
            f.snap['instruments']['fuel_l']=fuel;f.snap['revision']+=1;f.poll()
        assert [m['severity'] for m in f.service.history()['messages']].count('urgent')==2, 'small threshold noise must not rearm'


def t_fuel_that_misses_the_lap_from_its_start_is_said_once_with_the_lap_status():
    for updates,want in ((False,'Urgent fuel. Fuel for 0.8 laps, not enough to finish this lap.'),(True,'Lap 8, last lap was a 1:30.000, fuel for 0.8 laps, not enough to finish this lap.')):
        with tempfile.TemporaryDirectory() as d:
            f=Fixture(d);f.access.update({'expected':1,'announcements':{'lap_updates':updates}});f.poll()
            f.snap['current'].update(id='next',lap=8,distance_m=50);f.snap['instruments']['fuel_l']=2.4
            for _ in range(2):f.at+=1;f.snap['revision']+=1;f.poll()
            f.snap['laps'].append(lap_row(7,90))
            for n in range(12):f.at+=1;f.snap['revision']+=1;f.snap['current']['distance_m']=100+100*n;f.poll()
            assert [m['text'] for m in f.service.history()['messages']]==[want],[m['text'] for m in f.service.history()['messages']]


def t_without_lap_updates_the_fuel_warning_speaks_once_after_the_line():
    for updates,want in ((False,['Fuel for 1.8 laps, box this lap.']),(True,['Lap 8, last lap was a 1:30.000, fuel for 1.8 laps, box this lap.'])):
        with tempfile.TemporaryDirectory() as d:
            f=Fixture(d);f.access.update({'expected':1,'announcements':{'lap_updates':updates}});f.poll()
            f.snap['instruments']['fuel_l']=6.6;f.snap['revision']+=1;f.poll()
            f.snap['laps'].append(lap_row(7,90));f.snap['current'].update(id='next',lap=8,distance_m=50);f.snap['instruments']['fuel_l']=5.4
            for _ in range(12):f.at+=1;f.snap['revision']+=1;f.poll()
            assert [m['text'] for m in f.service.history()['messages']]==want,(updates,[m['text'] for m in f.service.history()['messages']])


def t_a_race_on_time_calls_the_time_left():
    said=[]
    service=radio.Service.__new__(radio.Service)
    service._time_seen=service._time_due=None;service._race_reports=True
    service._publish=lambda preset,kind,severity,result,now:said.append(result['answers'][preset])
    def run(start,end,quiet=False,minutes=465,step=-1):
        for left in range(start,end,step):service._time_call({'race_left_s':left+.4,'race_minutes':minutes,'answers':{}},0,quiet)
        out=said[:];said.clear();return out
    assert run(3*3600+20,-60)==['3 hours to go.','2 hours to go.','1 hour to go.','30 minutes to go.','15 minutes to go.',
                                '10 minutes to go.','5 minutes to go.']
    assert run(1810,1795)==['30 minutes to go.']
    assert run(1801,1790)==[],'a small step back passes no mark twice'
    assert run(905,850,quiet=True)==[] and run(850,848)==['14 minutes to go.'],'a mark in the pit lane follows with the true time'
    assert run(3700,3690)==[] and run(3500,3400)==[],'a corrected time passed no mark'
    assert run(1000,890,minutes=60)==['15 minutes to go.']
    service._race_reports=False
    assert run(700,500)==[]
    service._race_reports=True
    assert run(499,400)==[],'a mark from before the switch is no news'


def t_the_time_calls_reach_the_radio():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d)
        f.access.update({'expected':f.access.read()['revision'],'announcements':{'race_reports':True}})
        f.poll();f.session.declare(f.poll()['binding'],{'duration_min':20,'session':'race'})
        for elapsed in range(40,75):   # 543 s of six laps before it
            f.at+=1;f.snap['revision']+=1;f.snap['current']['elapsed_s']=float(elapsed);f.poll()
        texts=[m['text'] for m in f.service._messages.values()]
        assert texts==['10 minutes to go.'],texts


def t_declared_minutes_count_from_their_entry():
    service=radio.Service.__new__(radio.Service);service._entered=None
    def left(clock,lap,minutes=60,session='a'):
        return service._race_left(dict(session_id=session,race_clock_s=clock,current=dict(lap=lap)),{'duration_min':minutes})
    assert left(100,302)==3600 and left(700,305)==3000
    assert left(760,305,session='b')==2940,'a new recording renames the session of the same race'
    assert left(800,306,minutes=45)==2700,'other minutes start over'
    service._entered=None
    assert left(900,306,minutes=45)==2700,'the same minutes said again start over'
    assert left(1000,1,minutes=45)==2700,'the next race has its whole length'
    assert left(1000,1,minutes=None) is None
    assert left(1100,0)==3600 and left(1160,0)==3600 and left(1170,1)==3590,'the grid does not count'


def t_context_pause_revocation_and_late_attachment():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);f.poll();message=f.request();ticket=f.service.take_playback()
        f.snap['receipt']['state']='paused';f.poll()
        assert ticket.cancelled.is_set() and f.service.take_playback() is None
        assert not f.service.attach(message['id'],message['epoch'],{'audio':'old'})
        f.service.finish_playback(ticket.id)
        f.snap['receipt']['state']='live';f.poll()
        f.at+=3;message=f.request()
        assert f.service.attach(message['id'],message['epoch'],{'explanation':'Current explanation'})
        f.snap['context_revision']+=1;f.poll()
        assert {m['state'] for m in f.service.history()['messages']}=={'superseded'}, 'kept as history only'
        assert not f.service.attach(message['id'],message['epoch'],{'explanation':'Obsolete'})
        error(lambda:f.service.request('fuel',{'generation':'old'}),'conflict')
        f.access.update({'expected':1,'features':features()});f.poll()
        assert {m['state'] for m in f.service.history()['messages']}=={'superseded'}, 'kept as history only'
        assert f.service.take_playback() is None


def t_a_new_session_keeps_the_shown_messages_as_history():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);f.poll();message=f.request('pace')
        assert f.service.hud_text('engineer')==message['text']
        f.snap['session_id']='S-next';f.snap['revision']+=1;f.poll()
        kept=[m for m in f.service.history()['messages'] if m['id']==message['id']]
        assert [m['state'] for m in kept]==['superseded'], 'the list lost a message the driver had seen'
        assert f.service.hud_text('engineer') is None, 'an old message stays off the HUD'
        assert f.service.take_playback() is None, 'an old message is never spoken'
        assert f.service.enrichment_work('ai') is None, 'an old message costs no AI call'


def t_history_queue_expiry_and_pace_cooldown_are_bounded():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);f.poll()
        for n in range(40):
            f.at+=3
            f.request(assessment.PRESETS[n%4])
        history=f.service.history()
        assert len(history['messages'])<=radio.HISTORY_MAX and f.service.pending_count()<=radio.QUEUE_MAX
        f.at+=31;f.poll()
        assert f.service.take_playback() is None
        f.snap=snapshot();f.snap['revision']+=1;f.poll()
        pace=[m for m in f.service.history()['messages'] if m['kind']=='pace']
        assert len(pace)==1
        f.snap['revision']+=1;f.poll()
        assert len([m for m in f.service.history()['messages'] if m['kind']=='pace'])==1
        f.at+=61;f.snap['laps'].append(dict(f.snap['laps'][-1],id='L7',lap=7));f.snap['revision']+=1;f.poll()
        assert len([m for m in f.service.history()['messages'] if m['kind']=='pace'])==2


def t_invalid_request_limits_and_shutdown():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);f.poll()
        error(lambda:f.request('arbitrary prompt'),'invalid_body')
        f.access.update({'expected':1,'limits':{'fuel_warning_laps':6,'fuel_urgent_laps':2}})
        assert f.poll()['assessment']['fuel']['severity']=='warning'
        message=f.request('tyres');ticket=f.service.take_playback()
        assert message and ticket
        assert not f.service.attach(message['id'],'forged',{'explanation':'wrong epoch'})
        assert not f.service.attach(message['id'],message['epoch'],{'explanation':'x'*601})
        assert not f.service.attach(message['id'],message['epoch'],{'audio':b'x'*(2*1024*1024+1)})
        f.service.close()
        assert ticket.cancelled.is_set() and f.service.take_playback() is None
        assert not f.service.attach(message['id'],message['epoch'],{'explanation':'late'})
        error(f.request,'feature_disabled')


def t_queued_request_rechecks_its_originating_authorization():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);f.poll();allowed={'first':True,'second':True}
        message=f.service.request('fuel',assessment.binding(f.snap),requester='first',authorization=lambda:allowed['first'])
        same=f.service.request('fuel',assessment.binding(f.snap),requester='second',authorization=lambda:allowed['second'])
        assert same['id']==message['id']
        ticket=f.service.take_playback()
        allowed['first']=False;f.poll()
        assert not ticket.cancelled.is_set(), 'another current requester still authorizes the shared answer'
        allowed['second']=False;f.poll()
        assert ticket.cancelled.is_set() and f.service.take_playback() is None
        assert not f.service.attach(message['id'],message['epoch'],{'explanation':'revoked answer'})
        assert f.service.finish_playback(ticket.id)


def t_evicted_active_message_stays_cancelled_until_owner_acknowledges():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);f.poll();first=f.request();ticket=f.service.take_playback()
        assert ticket.message['id']==first['id']
        for n in range(40):
            f.at+=.55
            f.request(assessment.PRESETS[(n+1)%4])
        assert first['id'] not in {m['id'] for m in f.service.history()['messages']}
        assert ticket.cancelled.is_set(), 'eviction must invalidate an active output'
        assert f.service.take_playback() is None
        assert f.service.finish_playback(ticket.id)


def t_fuel_recovery_cancels_old_warning_before_take_and_during_output():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);f.snap['instruments']['fuel_l']=1;f.poll()
        old=f.service.history()['messages'][-1]
        f.snap['instruments']['fuel_l']=15;f.snap['revision']+=1;f.poll()
        assert f.service.take_playback() is None, 'resolved risk must not play the old warning'
        assert not f.service.attach(old['id'],old['epoch'],{'explanation':'obsolete fuel'})
        f.snap['instruments']['fuel_l']=1;f.snap['revision']+=1;f.poll()
        ticket=f.service.take_playback();assert ticket.message['severity']=='urgent'
        f.snap['instruments']['fuel_l']=15;f.snap['revision']+=1;f.poll()
        assert ticket.cancelled.is_set() and f.service.take_playback() is None
        assert not f.service.attach(ticket.message['id'],ticket.message['epoch'],{'audio':b'old'})
        assert f.service.finish_playback(ticket.id)
        assert f.service.take_playback() is None


def t_gradual_refuel_rearms_below_the_separate_range_reset_threshold():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);f.snap['instruments']['fuel_l']=1;f.poll()
        ticket=f.service.take_playback();f.service.finish_playback(ticket.id)
        for fuel in (1.5,2,2.5,3,3.5,2,1):
            f.snap['instruments']['fuel_l']=fuel;f.snap['revision']+=1;f.poll()
        alerts=[m for m in f.service.history()['messages'] if m['kind']=='fuel']
        assert len([m for m in alerts if m['severity']=='urgent'])==2, alerts
        assert alerts[-1]['severity']=='urgent' and alerts[-1]['state']=='queued'


def t_native_playback_requires_explicit_profile_voice_enablement():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d)
        f.access.update({'expected':1,'voice':{'enabled':False,'microphone':None,'input_language':'en'}})
        f.poll();message=f.request()
        assert message['text'] and f.service.take_playback() is None
        f.access.update({'expected':2,'features':features(),'voice':{'enabled':True,'microphone':None,'input_language':'en'}})
        assert not f.poll()['enabled']
        error(f.request,'feature_disabled')


def t_readers_share_snapshot_work_but_attachments_recheck_current_context():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);calls=[]
        def source():calls.append(1);return copy.deepcopy(f.snap)
        f.service.source=source;f.poll()
        for _ in range(20):f.service.history()
        assert len(calls)==1, 'reader count must not multiply snapshot preparation'
        message=f.request()
        f.snap['context_revision']+=1
        assert not f.service.attach(message['id'],message['epoch'],{'explanation':'old context'})
        assert len(calls)>=3, 'attachment publication must bypass a cached context'


def t_queue_admission_and_pace_cooldown_cover_new_completed_laps():
    from unittest.mock import patch
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);f.poll()
        with patch.object(radio,'QUEUE_MAX',2):
            for preset in ('fuel','pace','tyres'):
                f.at+=3;f.request(preset)
            assert f.service.pending_count()==2
        f.snap=snapshot();f.snap['revision']+=1;f.poll()
        assert len([m for m in f.service.history()['messages'] if m['kind']=='pace'])==1
        f.at+=1
        f.snap['laps'].append(dict(f.snap['laps'][-1],id='L7',lap=7))
        f.snap['current']['lap']=8;f.snap['revision']+=1;f.poll()
        assert len([m for m in f.service.history()['messages'] if m['kind']=='pace'])==1
        f.at+=61
        for n in range(8,11):f.snap['laps'].append(dict(f.snap['laps'][-1],id='L'+str(n),lap=n,time_s=94))
        f.snap['current']['lap']=11;f.snap['revision']+=1;f.poll()
        assert len([m for m in f.service.history()['messages'] if m['kind']=='pace'])==2


def t_existing_profile_settings_migrate_limits_and_invalid_limits_never_write():
    import json
    with tempfile.TemporaryDirectory() as d:
        store=access.Store(d,True)
        old=dict(version=1,revision=1,enabled=True,drivers=['driver'],
                 voice=dict(enabled=False,microphone=None,input_language='en'))
        store.path.parent.mkdir(parents=True,exist_ok=True)
        store.path.write_text(json.dumps(old),encoding='utf8')
        assert store.read()['limits']==assessment.DEFAULTS
        store.update({'expected':1,'limits':{'fuel_warning_laps':3,'fuel_urgent_laps':1}})
        assert store.read()['limits']['fuel_warning_laps']==3
        error(lambda:store.update({'expected':2,'limits':{'fuel_warning_laps':1,'fuel_urgent_laps':2}}),'invalid_settings')
        assert store.read()['revision']==2 and store.read()['features']==features(True,True)


def t_urgent_work_precedes_queued_routine_answers():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);f.poll();f.request('pace');f.at+=3;f.request('tyres')
        f.snap['instruments']['fuel_l']=1;f.snap['revision']+=1;f.poll()
        ticket=f.service.take_playback()
        assert ticket.message['severity']=='urgent' and ticket.message['preset']=='fuel'


def t_signed_http_clients_share_messages_and_revalidate_access():
    import concurrent.futures
    import http.client
    import json
    from types import SimpleNamespace
    import test_console_gate as fixture
    m=fixture.m
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);f.poll()
        engine=SimpleNamespace(snapshot=lambda compact=False:copy.deepcopy(f.snap))
        versions=str(Path(d)/'console-versions.json')
        handler=m.make_handler(m.Relay(fixture._FakeSource([],[]),[53001,53002],d),
            console_secret=fixture.SECRET, console_versions_path=versions, engineer_access=m.race_engineer_access.Store(d,True),
            telemetry_store=SimpleNamespace(engineer=engine),radio_service=f.service)
        server=m.ThreadingHTTPServer(('127.0.0.1',0),handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        def request(path='snapshot',method='GET',body=None,subject='driver',headers=None):
            conn=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=5)
            hdr={'Content-Type':'application/json'}
            if subject:hdr['Cookie']='rc_console='+m.console_auth.mint_token(fixture.SECRET,subject)
            hdr.update(headers or {})
            try:
                conn.request(method,'/console/driver-radio/'+path,
                             body=json.dumps(body) if body is not None else None,headers=hdr)
                response=conn.getresponse()
                return response.status,json.loads(response.read()),response.getheader('Cache-Control')
            finally:conn.close()
        try:
            status,state,cache=request()
            assert status==200 and state['assessment']['fuel']['range_laps']==5 and cache=='no-store'
            body={'preset':'fuel','binding':state['binding']}
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                replies=list(pool.map(lambda _:request('request','POST',body),range(4)))
            assert all(status==200 for status,_,_ in replies),replies
            assert len({doc['message']['id'] for _,doc,_ in replies})==1
            status,history,_=request('messages')
            assert status==200 and len(history['messages'])==1
            assert request('messages?since='+str(history['revision']))[1]['messages']==[]
            for path,method,payload,headers,code,want in (
                ('request','POST',{'preset':'fuel','binding':{}},{},409,'conflict'),
                ('request','POST',{'preset':'prompt','binding':state['binding']},{},400,'invalid_body'),
                ('request','POST',{'preset':'fuel','binding':state['binding'],'command':'obs'},{},400,'invalid_body'),
                ('request','POST',body,{'Origin':'https://foreign.example.test'},403,'foreign_origin'),
                ('messages?since=bad','GET',None,{},400,'invalid_query')):
                status,doc,cache=request(path,method,payload,headers=headers)
                assert status==code and doc['error']['code']==want and cache=='no-store',(status,doc)
            assert request(subject=None)[0]==401
            assert request(subject='director')[0]==200, 'any signed-in Console subject may use the engineer'
            playing=f.service.take_playback()
            m.console_admin.bump_version(versions,'driver')
            f.service.refresh(force=True)
            assert playing.cancelled.is_set(), 'queued HTTP request must observe token revocation'
            assert request('messages')[0]==401
            f.service.finish_playback(playing.id)
            m.console_admin.write_versions(versions,{})  # Restore fixture identity for the independent feature check.
            f.access.update({'expected':1,'features':features(coach=True)})
            # The message lane serves either feature; with the engineer off, no engineer
            # message reaches the coach-only view and engineer facts stay refused.
            status,doc,_=request('messages')
            assert status==200 and doc['messages']==[],(status,doc)
            status,doc,_=request('snapshot')
            assert status==403 and doc['error']['code']=='feature_disabled'
            assert f.service.history()['messages']==[]
        finally:server.shutdown();server.server_close();f.service.close()


def t_worker_runs_without_clients_and_close_stops_it():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);reached=threading.Event()
        def source():reached.set();return copy.deepcopy(f.snap)
        f.service.source=source
        f.service.start()
        assert reached.wait(3)
        f.service.close()
        assert f.service._thread is not None and not f.service._thread.is_alive()
        assert f.service.take_playback() is None


def t_automatic_urgent_speech_is_brief_while_presets_keep_complete_measurements():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);f.poll()
        f.snap['instruments']['fuel_l']=1;f.snap['revision']+=1;f.poll()
        urgent=f.service.history()['messages'][-1]
        assert urgent['severity']=='urgent' and urgent['text'].startswith('Urgent fuel.')
        assert len(urgent['text'].split())<=25
        f.at+=3;requested=f.request('fuel')
        assert 'Consumption ' in requested['text']


def t_coach_messages_reach_every_console_view():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);f.poll()
        owner={'profile':Path(d).name,'subject':'local:producer'}
        published=f.service.publish_coach('Brake a little later into turn one.',{},owner,'training-token',
                                          authorize=lambda:True,ready=lambda:True)
        assert published is not None
        for requester in (None,'alice','bob'):
            coach=[m for m in f.service.history(requester=requester)['messages'] if m['kind']=='coach']
            assert [m['id'] for m in coach]==[published['id']],requester
            assert all('_coach_owner' not in m for m in coach)


def t_engineer_off_refuses_presets_but_coach_runs():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d)
        f.access.update({'expected':1,'features':features(False,True)});f.poll()
        try:f.request('fuel')
        except access.RadioError as exc:
            assert exc.code=='feature_disabled' and str(exc)==access.DISABLED['engineer'],(exc.code,str(exc))
        else:raise AssertionError('Expected feature_disabled')
        error(lambda:f.service.question('Fuel status?',assessment.binding(f.snap)),'feature_disabled')
        f.snap['instruments']['fuel_l']=1;f.snap['revision']+=1;f.poll()
        assert [m for m in f.service.history()['messages'] if m['kind']=='fuel']==[], 'no engineer alert while it is off'
        owner={'profile':Path(d).name,'subject':'local:producer'}
        published=f.service.publish_coach('Brake a little later into turn one.',{},owner,'training-token',
                                          authorize=lambda:True,ready=lambda:True)
        assert published is not None and published['source']=='coach'
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d)
        f.access.update({'expected':1,'features':features(True,False)});f.poll()
        assert f.request('fuel')['source']=='engineer'
        f.snap['instruments']['fuel_l']=1;f.snap['revision']+=1;f.poll()
        alert=f.service.history()['messages'][-1]
        assert alert['kind']=='fuel' and alert['source']=='engineer'
        owner={'profile':Path(d).name,'subject':'local:producer'}
        assert f.service.publish_coach('Brake later.',{},owner,'training-token',
                                       authorize=lambda:True,ready=lambda:True) is None, 'coach off publishes nothing'


def _speech_on(f):
    settings=f.access.read()
    f.access.update({'expected':settings['revision'],'providers':{'speech':True}})
    f.poll();f.service.set_audio_output(True)


def _lane(f):
    return [m['id'] for m in f.service.history()['messages']]


def t_text_waits_for_the_audio_to_start():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);_speech_on(f)
        first=f.request('pace');now=first['created_at']
        assert _lane(f)==[] and f.service.hud_text('engineer',now) is None and f.service.text_held(first['id'])
        ticket=f.service.take_playback()
        assert ticket and _lane(f)==[],'taking the slot starts no audio yet'
        assert f.service.attach(first['id'],first['epoch'],{'audio':b'wav','audio_state':'ready'})
        assert _lane(f)==[],'synthesized audio has not started yet'
        assert not f.service.playback_started('forged') and _lane(f)==[]
        assert f.service.playback_started(ticket.id)
        assert _lane(f)==[first['id']] and f.service.hud_text('engineer',now)==first['text']
        assert not f.service.text_held(first['id'])
        assert f.service.finish_playback(ticket.id) and _lane(f)==[first['id']]


def t_text_shows_at_once_when_no_audio_can_follow():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);f.poll();f.service.set_audio_output(True)
        first=f.request('pace');assert _lane(f)==[first['id']],'speech off holds nothing'
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);_speech_on(f);f.service.set_audio_output(False)
        first=f.request('pace');assert _lane(f)==[first['id']],'paused or muted output holds nothing'
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);_speech_on(f);first=f.request('pace')
        assert f.service.attach(first['id'],first['epoch'],{'audio_state':'failed','audio_error':'speech_failed'})
        assert _lane(f)==[first['id']],'a failed synthesis shows the text'


def t_held_text_appears_by_itself_after_the_bound():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);_speech_on(f);first=f.request('pace')
        before=f.service.history()
        assert before['messages']==[] and f.service.history(since=before['revision'])['changed'] is True
        f.at+=radio.AUDIO_HOLD_S
        assert _lane(f)==[first['id']],'a stuck player must not hide the text'
        assert f.service.history(since=f.service.history()['revision'])['changed'] is False


def t_one_slow_lap_reports_pace_but_sends_no_notice():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d,snapshot((90,90,92)));f.poll()
        assert f.poll() and not [m for m in f.service.history()['messages'] if m['kind']=='pace']
        assert '2.0 seconds slower' in f.request('pace')['text']
        f.at+=61;f.snap['laps'].append(dict(f.snap['laps'][-1],id='L4',lap=4));f.snap['current']['lap']=5
        f.snap['revision']+=1;f.poll()
        assert len([m for m in f.service.history()['messages'] if m['kind']=='pace'])==1,'a repeat is a trend'


def _race(d,announcements=None,laps=2,session=None,opening_lap=None,counter=0):
    """A session with a declared race length, first seen at GT7 lap `counter`."""
    f=Fixture(d,snapshot(()))
    f.snap['instruments']['race_position']=5;f.snap['current']['lap']=counter
    f.access.update({'expected':f.access.read()['revision'],'announcements':announcements or {'lap_updates':True,'race_reports':True}})
    f.poll()
    binding=f.service.refresh()['binding']
    declared=f.session.read(binding)
    setup={'laps':laps,'session':session} if session else {'laps':laps}
    if opening_lap:
        setup['opening_lap']=opening_lap
    f.session.update(binding,dict(binding=binding,expected=declared['revision'],setup=setup))
    f.snap['revision']+=1;f.poll();_settle(f)
    return f


def t_the_start_is_called_once_although_the_race_values_precede_the_session():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d,snapshot(()));f.snap['current']['lap']=0
        f.access.update({'expected':f.access.read()['revision'],'announcements':{'race_reports':True}})
        read=f.session.read  # The chosen race setup applies to every session.
        f.session.read=lambda bound:(lambda state:dict(state,setup=dict(state['setup'],laps=2)))(read(bound))
        f.poll();f.snap['instruments']['race_position']=5;f.snap['revision']+=1;f.poll()
        assert _lap_rows(f)==[],'the loading race is not the start yet'
        f.at+=.5
        f.snap.update(session_id='race',revision=f.snap['revision']+1);f.snap['current']['session_id']='race';f.poll()
        f.at+=.5;f.snap['revision']+=1;f.poll()
        assert _lap_rows(f)==[]
        _settle(f);_settle(f)
        assert [m['text'] for m in _lap_rows(f)]==["Starting P5, 2 laps. Let's go!"],_lap_rows(f)


def t_the_start_report_names_the_grid_place_gt7_settled_on_not_the_first_or_a_later_one():
    with tempfile.TemporaryDirectory() as d:
        f=_race(d)
        assert _lap_rows(f)[0]['text']=="Starting P5, 2 laps. Let's go!",_lap_rows(f)
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d,snapshot(()))
        f.access.update({'expected':f.access.read()['revision'],'announcements':{'race_reports':True}})
        read=f.session.read
        f.session.read=lambda bound:(lambda state:dict(state,setup=dict(state['setup'],laps=2)))(read(bound))
        f.snap['current']['lap']=0;f.snap['instruments']['race_position']=1;f.snap['revision']+=1;f.poll()
        f.at+=.2;f.snap['instruments']['race_position']=15;f.snap['revision']+=1;f.poll()
        f.at+=.2;f.snap['current']['lap']=1;f.snap['instruments']['race_position']=14;f.snap['revision']+=1;f.poll()
        _settle(f);_settle(f)
        assert [m['text'] for m in _lap_rows(f)]==["Starting P15, 2 laps. Let's go!"],_lap_rows(f)


def t_a_pit_exit_at_lap_counter_zero_is_no_race_start():
    def start(kinds):
        with tempfile.TemporaryDirectory() as d:
            f=Fixture(d,snapshot(()));f.snap['current']['lap']=0;f.snap['instruments']['race_position']=12
            f.access.update({'expected':f.access.read()['revision'],'announcements':{'race_reports':True}})
            read=f.session.read
            f.session.read=lambda bound:(lambda state:dict(state,setup=dict(state['setup'],laps=5)))(read(bound))
            for kind in kinds:
                f.snap['before_line']={'kind':kind};f.snap['revision']+=1;f.poll();_settle(f)
            f.snap['current']['lap']=1;f.snap['revision']+=1;f.poll();_settle(f);_settle(f)
            return [m['text'] for m in _lap_rows(f)]
    assert start([None,'pit_exit'])==[],'practice and qualifying leave the pit lane with a position too'
    assert start([None,None])==[],'an undecided start is not reported'
    assert start([None,'race'])==["Starting P12, 5 laps. Let's go!"]


def t_a_race_on_time_gets_its_start_report_with_the_minutes():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d,snapshot(()));f.snap['current']['lap']=0;f.snap['instruments']['race_position']=7
        f.access.update({'expected':f.access.read()['revision'],'announcements':{'race_reports':True}})
        read=f.session.read
        f.session.read=lambda bound:(lambda state:dict(state,setup=dict(state['setup'],duration_min=60)))(read(bound))
        f.poll();_settle(f);_settle(f)
        assert [m['text'] for m in _lap_rows(f)]==["Starting P7, 60 minutes. Let's go!"],_lap_rows(f)


def _race_lap(f,n,seconds,position):
    f.snap['laps'].append(dict(lap_row(n,seconds)));f.snap['instruments']['race_position']=position
    f.snap['current']['lap']=n+1;f.snap['revision']+=1;f.poll();_settle(f)


def t_lap_update_names_the_position_after_the_line_not_at_it():
    with tempfile.TemporaryDirectory() as d:
        f=_race(d,{'lap_updates':True})
        f.snap['laps'].append(dict(lap_row(1,90)));f.snap['instruments']['race_position']=4
        f.snap['current']['lap']=2;f.snap['revision']+=1;f.poll()
        assert _lap_rows(f)==[],'the update waits for GT7 to settle the position'
        f.snap['instruments']['race_position']=3;_settle(f)
        rows=_lap_rows(f)
        assert len(rows)==1 and ', P3,' in rows[0]['text'] and 'P4' not in rows[0]['text'],rows


def t_the_lap_status_is_known_ahead_while_it_waits_for_the_position():
    with tempfile.TemporaryDirectory() as d:
        f=_race(d,{'lap_updates':True});s=f.service
        s._speech_enabled=s._voice_enabled=s._audio_output=True
        assert s.lap_ahead() is None,'no lap is waiting'
        f.snap['laps'].append(dict(lap_row(1,90)));f.snap['instruments']['race_position']=4
        f.snap['current']['lap']=2;f.snap['revision']+=1;f.poll()
        s._speech_enabled=s._voice_enabled=s._audio_output=True
        ahead=s.lap_ahead()
        assert ahead and ', P4,' in ahead and _lap_rows(f)==[],ahead
        pit=s._assessment.get('pit');s._assessment['pit']={'visiting':True}
        assert s.lap_ahead() is None,'a pit visit has no lap status'
        s._assessment['pit'],s._stop_open=pit,{}
        assert s.lap_ahead() is None,'nor has an open stop'
        s._stop_open=None
        _settle(f)
        assert _lap_rows(f)[0]['text']==ahead and s.lap_ahead() is None,'the message says what was prepared'


def t_race_end_reports_start_finish_and_best_lap():
    with tempfile.TemporaryDirectory() as d:
        f=_race(d)
        _race_lap(f,1,90,4)
        assert _lap_rows(f)[0]['text']=="Starting P5, 2 laps. Let's go!",_lap_rows(f)
        assert ', final lap' in _lap_rows(f)[-1]['text'],_lap_rows(f)
        _race_lap(f,2,89.5,3)
        assert _lap_rows(f)[-1]['text']=='Started P5, finished P3, best lap: 1:29.500.',_lap_rows(f)
        f.snap['revision']+=1;f.poll()
        assert len(_lap_rows(f))==3,'one start and one closing message'


def t_a_formation_lap_moves_the_final_lap_and_the_flag_by_one():
    with tempfile.TemporaryDirectory() as d:
        f=_race(d,opening_lap='formation')
        _race_lap(f,1,150,5)
        texts=[m['text'] for m in _lap_rows(f)]
        assert texts[0]=="Starting P5, 2 laps. Let's go!",texts
        assert not texts[-1].startswith('Lap') and 'final lap' not in texts[-1],'the formation lap update names no lap'
        _race_lap(f,2,90,4)
        assert ', final lap' in _lap_rows(f)[-1]['text'] and _lap_rows(f)[-1]['text'].startswith('Lap 2,'),_lap_rows(f)
        _race_lap(f,3,89.5,3)
        assert _lap_rows(f)[-1]['text']=='Started P5, finished P3, best lap: 1:29.500.',_lap_rows(f)


def t_race_reports_and_lap_updates_switch_separately():
    with tempfile.TemporaryDirectory() as d:
        f=_race(d,{'lap_updates':False,'race_reports':True})
        _race_lap(f,1,90,4);_race_lap(f,2,89.5,3)
        assert [m['text'] for m in _lap_rows(f)]==["Starting P5, 2 laps. Let's go!",'Started P5, finished P3, best lap: 1:29.500.'],_lap_rows(f)
    with tempfile.TemporaryDirectory() as d:
        f=_race(d,{'lap_updates':True,'race_reports':False})
        _race_lap(f,1,90,4);_race_lap(f,2,89.5,3)
        texts=[m['text'] for m in _lap_rows(f)]
        assert len(texts)==2 and texts[0].startswith('Lap 2, ') and texts[1].startswith('P3, last lap was a 1:29.500'),texts
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d,snapshot(()))  # No declared race length: a practice session stays quiet.
        f.snap['instruments']['race_position']=5;f.snap['current']['lap']=0
        f.access.update({'expected':f.access.read()['revision'],'announcements':{'race_reports':True}})
        f.poll();f.snap['revision']+=1;f.poll()
        assert _lap_rows(f)==[]


def t_a_radio_that_joins_a_running_session_reports_no_start():
    for opening_lap in (None,'formation'):
        with tempfile.TemporaryDirectory() as d:
            f=_race(d,opening_lap=opening_lap,counter=1);_settle(f);_settle(f)
            assert _lap_rows(f)==[],('no start was seen at GT7 lap 1',opening_lap,_lap_rows(f))
    with tempfile.TemporaryDirectory() as d:
        f=_race(d,counter=1)
        _race_lap(f,1,90,4);_race_lap(f,2,89.5,3)
        texts=[m['text'] for m in _lap_rows(f)]
        assert not any(t.startswith('Start') for t in texts) and texts[-1]=='Finished P3, best lap: 1:29.500.',texts


def t_a_setup_saved_after_the_start_repeats_no_start_report():
    with tempfile.TemporaryDirectory() as d:
        f=_race(d);f.snap['current']['lap']=1;f.snap['revision']+=1;f.poll()
        assert len(_lap_rows(f))==1,_lap_rows(f)
        binding=f.service.refresh()['binding'];declared=f.session.read(binding)
        f.session.update(binding,dict(binding=binding,expected=declared['revision'],setup={'laps':3}))
        f.snap['revision']+=1;f.poll();_settle(f);_settle(f)
        assert not [m for m in _lap_rows(f) if m['state']!='superseded'],'the new radio epoch saw no start'
        _race_lap(f,1,90,4);_race_lap(f,2,90,4);_race_lap(f,3,89.5,3)
        assert _lap_rows(f)[-1]['text']=='Finished P3, best lap: 1:29.500.',_lap_rows(f)


def t_the_start_seen_on_the_grid_is_reported_after_the_line_too():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d,snapshot(()));f.snap['current']['lap']=0;f.snap['instruments']['race_position']=5
        f.access.update({'expected':f.access.read()['revision'],'announcements':{'race_reports':True}})
        read=f.session.read
        f.session.read=lambda bound:(lambda state:dict(state,setup=dict(state['setup'],laps=2)))(read(bound))
        f.poll();f.at+=1;f.snap['current']['lap']=1;f.snap['instruments']['race_position']=4;f.snap['revision']+=1;f.poll()
        assert _lap_rows(f)==[]
        _settle(f);_settle(f)
        assert [m['text'] for m in _lap_rows(f)]==["Starting P5, 2 laps. Let's go!"],_lap_rows(f)
        _race_lap(f,1,90,4);_race_lap(f,2,89.5,3)
        assert _lap_rows(f)[-1]['text']=='Started P5, finished P3, best lap: 1:29.500.',_lap_rows(f)


def t_a_session_seen_from_its_start_that_is_no_declared_race_reports_no_start():
    for session,laps in (('practice',2),('qualifying',2),(None,None)):
        with tempfile.TemporaryDirectory() as d:
            f=Fixture(d,snapshot(()));f.snap['current']['lap']=0;f.snap['instruments']['race_position']=5
            f.access.update({'expected':f.access.read()['revision'],'announcements':{'race_reports':True}})
            f.poll();binding=f.service.refresh()['binding'];declared=f.session.read(binding)
            setup={k:v for k,v in (('session',session),('laps',laps)) if v is not None}
            f.session.update(binding,dict(binding=binding,expected=declared['revision'],setup=setup))
            f.snap['revision']+=1;f.poll();_settle(f);_settle(f)
            f.snap['current']['lap']=1;f.snap['revision']+=1;f.poll();_settle(f)
            assert _lap_rows(f)==[],(session,laps,_lap_rows(f))


START_WALL=1700000000.0


def _drive(store,f,wall,seconds,lap,position):
    """GT7 packets at 10 Hz through the live store, the radio reading along."""
    from test_gt7_laps import _pkt
    for i in range(int(seconds*10)):
        packet=gt7_telemetry.parse_packet(_pkt(lap,30 if lap else 0,(wall+i/10)/50,pid=int((wall-START_WALL)*10)+i))
        store.put(packet._replace(on_track=position is not None,race_position=position,car_count=position and 12),wall+i/10)
        if i%5==4:
            assert store.flush(10);f.at+=.5;f.poll()
    return wall+seconds


def t_real_packets_report_a_start_only_when_the_counter_was_seen_at_zero():
    for joined,want in ((0,["Starting P5, 20 laps. Let's go!"]),(1,[])):
        with tempfile.TemporaryDirectory() as d,race_engineer_live.Store(lambda:True) as store:
            f=Fixture(d);f.service.source=store.snapshot
            f.access.update({'expected':f.access.read()['revision'],'announcements':{'race_reports':True}})
            read=f.session.read
            f.session.read=lambda bound,read=read:(lambda state:dict(state,setup=dict(state['setup'],laps=20)))(read(bound))
            wall=START_WALL
            if not joined:
                wall=_drive(store,f,wall,3,0,None)
                assert _lap_rows(f)==[],'no position, no start yet'
                wall=_drive(store,f,wall,12,0,5)
            epoch=f.poll()['epoch'];_drive(store,f,wall,6,1,5)
            assert joined or f.poll()['epoch']==epoch,'the first line crossing starts no new radio epoch'
            assert [m['text'] for m in _lap_rows(f)]==want,(joined,_lap_rows(f))


def _timed_race(d,grid_s=6,counter=0,loaded=True):
    """A 10-minute race the radio watched for `grid_s` before the first line crossing;
    `loaded`: it also saw the grid before the position appeared."""
    f=Fixture(d,snapshot(()));f.snap['current']['lap']=counter
    f.access.update({'expected':f.access.read()['revision'],'announcements':{'lap_updates':True,'race_reports':True}})
    read=f.session.read
    f.session.read=lambda bound:(lambda state:dict(state,setup=dict(state['setup'],duration_min=10)))(read(bound))
    if loaded:f.poll()
    f.snap['instruments']['race_position']=5;f.snap['revision']+=1
    f.poll();f.at+=grid_s;f.snap['current']['lap']=1;f.snap['revision']+=1;f.poll();_settle(f)
    return f


def _texts(f):
    return [m['text'] for m in _lap_rows(f)]


FINISHED='Started P5, finished P3, best lap: 1:30.000.'


def t_a_race_on_time_gets_its_final_lap_call_and_finish_report():
    with tempfile.TemporaryDirectory() as d:
        f=_timed_race(d)
        for n in range(1,6):_race_lap(f,n,90,4)
        assert not any('final lap' in t for t in _texts(f)),_texts(f)
        _race_lap(f,6,90,3)
        assert _texts(f)[-1].endswith(', final lap.') or ', final lap,' in _texts(f)[-1],_texts(f)
        _race_lap(f,7,90,3)
        assert _texts(f)[-1]==FINISHED,_texts(f)
    with tempfile.TemporaryDirectory() as d:
        f=_timed_race(d,counter=1)
        for n in range(1,8):_race_lap(f,n,90,3)
        assert not any('final lap' in t or 'inished' in t for t in _texts(f)),('the start was not seen',_texts(f))
    with tempfile.TemporaryDirectory() as d:
        f=_timed_race(d,loaded=False)
        for n in range(1,8):_race_lap(f,n,90,3)
        assert not any('final lap' in t or 'inished' in t for t in _texts(f)),('a grid found standing has no known age',_texts(f))


def _into_the_band(d):
    f=_timed_race(d)
    for n in range(1,6):_race_lap(f,n,100,4)
    return f


def _band_lap(f,n,seconds,position):
    """A lap whose status has waited out the verdict of GT7's auto drive."""
    _race_lap(f,n,seconds,position);f.at+=radio.AFTER_LINE_WAIT_S;f.snap['revision']+=1;f.poll()


def t_a_crossing_that_may_be_the_finish_is_called_by_what_follows():
    with tempfile.TemporaryDirectory() as d:
        f=_into_the_band(d);_band_lap(f,6,98,3);said=_texts(f)
        assert 'final lap' not in said[-1] and 'inished' not in said[-1],said
        _race_lap(f,7,90,3)
        assert _texts(f)[-1]=='Started P5, finished P3, best lap: 1:30.000.' and len(_texts(f))==len(said)+1,_texts(f)
    with tempfile.TemporaryDirectory() as d:
        f=_into_the_band(d);_band_lap(f,6,98,3);said=_texts(f)
        f.snap['receipt']={'state':'menu'};f.snap['revision']+=1;f.poll()
        assert [m['text'] for m in _lap_rows(f) if m['state']!='cancelled'][-1]=='Started P5, finished P3, best lap: 1:38.000.',_texts(f)
        f.snap['revision']+=1;f.poll();assert len(_texts(f))==len(said)+1,'said once'
    with tempfile.TemporaryDirectory() as d:
        f=_into_the_band(d);_band_lap(f,6,98,3);count=len(_texts(f))
        f.snap['receipt']={'state':'paused'};f.snap['revision']+=1;f.poll()
        assert len(_texts(f))==count,'a pause is not the end of the session'


def t_the_auto_drive_after_the_line_settles_a_crossing_that_may_be_the_finish():
    with tempfile.TemporaryDirectory() as d:
        f=_into_the_band(d);f.snap['after_line']=dict(lap=7,autopilot=True);_race_lap(f,6,98,3)
        assert _texts(f)[-1]=='Started P5, finished P3, best lap: 1:38.000.',_texts(f)
    with tempfile.TemporaryDirectory() as d:
        f=_into_the_band(d);_band_lap(f,6,98,3);count=len(_texts(f))
        f.snap['after_line']=dict(lap=7,autopilot=True);f.snap['revision']+=1;f.poll()
        assert _texts(f)[-1]=='Started P5, finished P3, best lap: 1:38.000.' and len(_texts(f))==count+1,'a late verdict still reports'
    with tempfile.TemporaryDirectory() as d:
        f=_into_the_band(d);f.snap['after_line']=dict(lap=7,autopilot=False);_race_lap(f,6,98,3)
        assert 'final lap' in _texts(f)[-1] and 'inished' not in _texts(f)[-1],_texts(f)
        f.snap['receipt']={'state':'menu'};f.snap['revision']+=1;f.poll()
        assert not any('inished' in t for t in _texts(f)),'the driver drove on, so that crossing was no finish'
    with tempfile.TemporaryDirectory() as d:
        f=_into_the_band(d);f.snap['after_line']=dict(lap=7,autopilot=None);_band_lap(f,6,98,3)
        assert 'final lap' not in _texts(f)[-1] and 'inished' not in _texts(f)[-1],'without pedal inputs the crossing stays open'
        f.snap['after_line']=dict(lap=8,autopilot=None);_race_lap(f,7,90,3)
        assert _texts(f)[-1]=='Started P5, finished P3, best lap: 1:30.000.',_texts(f)


def t_the_lap_status_waits_for_the_auto_drive_verdict_on_an_open_crossing():
    with tempfile.TemporaryDirectory() as d:
        f=_into_the_band(d);_race_lap(f,6,98,3);count=len(_texts(f))
        assert count==6,('the status of the open crossing waits',_texts(f))
        f.at+=1;f.snap['after_line']=dict(lap=7,autopilot=False);f.snap['revision']+=1;f.poll()
        assert len(_texts(f))==count+1 and 'final lap' in _texts(f)[-1],_texts(f)
    with tempfile.TemporaryDirectory() as d:
        f=_into_the_band(d);_race_lap(f,6,98,3);count=len(_texts(f))
        f.at+=1;f.snap['after_line']=dict(lap=7,autopilot=True);f.snap['revision']+=1;f.poll()
        assert _texts(f)[count:]==['Started P5, finished P3, best lap: 1:38.000.'],'the finish report replaces the status'


def _race_packets(store,f,wall,seconds,lap,last_ms=-1,throttle=255,pedal=255,position=5):
    """GT7 packets at 20 Hz with the car's throttle and the driver's pedal, the radio reading along."""
    from test_gt7_laps import _pkt
    for i in range(int(seconds*20)):
        at=wall+i/20
        packet=gt7_telemetry.parse_packet(_pkt(lap,30 if lap else 0,at/50,last_ms=last_ms,pid=int((at-START_WALL)*20)))
        store.put(packet._replace(on_track=True,race_position=position,car_count=position and 12,throttle=throttle,throttle_input=pedal),at)
        if i%10==9:
            assert store.flush(10);f.at+=.5;f.poll()
    return wall+seconds


def t_real_packets_settle_a_one_minute_race_whose_third_crossing_may_be_the_finish():
    finished='Started P5, finished P5, best lap: 19.000 seconds.'
    for throttle,pedal,want in ((0,255,'finish'),(255,255,'final lap'),(0,None,'open')):
        with tempfile.TemporaryDirectory() as d,race_engineer_live.Store(lambda:True) as store:
            f=Fixture(d);f.service.source=store.snapshot
            f.access.update({'expected':f.access.read()['revision'],'announcements':{'race_reports':True,'lap_updates':True}})
            read=f.session.read
            f.session.read=lambda bound,read=read:(lambda state:dict(state,setup=dict(state['setup'],duration_min=1)))(read(bound))
            wall=_race_packets(store,f,START_WALL,1,0,position=None)
            wall=_race_packets(store,f,wall,12,0)
            for lap,seconds,last_ms in ((1,20,-1),(2,20,20000),(3,19,20000)):
                wall=_race_packets(store,f,wall,seconds,lap,last_ms,pedal=pedal and 255)
            wall=_race_packets(store,f,wall,6,4,19000,throttle,pedal)
            said=_texts(f)[3:]
            if want=='finish':
                assert said==[finished],said
                continue
            assert len(said)==1 and ('final lap' in said[0])==(want=='final lap') and 'inished' not in said[0],(want,said)
            _race_packets(store,f,wall,6,5,20000,throttle,pedal)
            assert _texts(f)[4:]==[finished],(want,_texts(f))


def _asked(f):
    return [m['text'] for m in f.service.history()['messages'] if m['preset']=='interview']


def _hear(f):
    """Everything queued is spoken to its end, so the microphone opens."""
    while (ticket:=f.service.take_playback()) is not None:f.service.finish_playback(ticket.id)


def _tap(f,value):
    return f.service.answer_question(f.service.history()['question']['id'],value)


def t_jeff_asks_for_the_final_lap_only_when_the_clock_cannot_tell():
    with tempfile.TemporaryDirectory() as d:
        f=_timed_race(d)
        for n in range(1,5):_race_lap(f,n,100,4)
        assert _asked(f)==[] and f.service.history()['question'] is None
        _race_lap(f,5,100,4)
        assert _asked(f)==['Final lap?'] and [o['value'] for o in f.service.history()['question']['options']]==['yes','no']
        assert 'final lap' not in _texts(f)[-1]
        f.snap['revision']+=1;f.poll();assert _asked(f)==['Final lap?'],'asked once'
    with tempfile.TemporaryDirectory() as d:
        f=_timed_race(d)
        for n in range(1,8):_race_lap(f,n,90,3)
        assert _asked(f)==[],'a certain final lap needs no question'
    with tempfile.TemporaryDirectory() as d:
        f=_timed_race(d,counter=1)
        for n in range(1,6):_race_lap(f,n,100,4)
        assert _asked(f)==[],'the start was not seen'
    with tempfile.TemporaryDirectory() as d:
        f=_race(d,laps=6)
        for n in range(1,6):_race_lap(f,n,100,4)
        assert _asked(f)==[],'a lap race counts its laps'


def t_yes_makes_the_next_crossing_the_finish():
    with tempfile.TemporaryDirectory() as d:
        f=_into_the_band(d);count=len(_texts(f))
        assert _tap(f,'yes')['text']=='Copy, final lap.' and f.service.history()['question'] is None
        assert len(_texts(f))==count,'no second lap status'
        _race_lap(f,6,98,3)
        assert _texts(f)[count:]==['Started P5, finished P3, best lap: 1:38.000.'],'at the line, without waiting for the auto drive'
        f.snap['after_line']=dict(lap=7,autopilot=False);_race_lap(f,7,100,3)
        assert _texts(f)[count+1:]==[],'a wrong yes is followed by no second finish report'


def t_no_makes_the_lap_after_the_next_crossing_the_final_one():
    with tempfile.TemporaryDirectory() as d:
        f=_into_the_band(d)
        assert _tap(f,'no')['text']=='Copy, not the final lap.'
        _race_lap(f,6,98,3)
        assert 'final lap' in _texts(f)[-1] and 'inished' not in _texts(f)[-1] and _asked(f)==['Final lap?','Copy, not the final lap.'],_texts(f)
        _race_lap(f,7,100,3)
        assert _texts(f)[-1]=='Started P5, finished P3, best lap: 1:38.000.',_texts(f)


def t_the_final_lap_question_is_asked_once_more_and_then_dropped():
    with tempfile.TemporaryDirectory() as d:
        f=_into_the_band(d)
        f.at+=radio.PIT_ANSWER_S;f.snap['revision']+=1;f.poll()
        assert _asked(f)==['Final lap?','Say again. Final lap?']
        f.at+=radio.PIT_ANSWER_S;f.snap['revision']+=1;f.poll()
        assert f.service.history()['question'] is None and len(_asked(f))==2
        _band_lap(f,6,98,3)
        assert 'final lap' not in _texts(f)[-1] and 'inished' not in _texts(f)[-1],'without an answer the crossing stays open'
    with tempfile.TemporaryDirectory() as d:
        f=_into_the_band(d);binding=f.poll()['binding']
        assert f.service.interview_answer('yes',binding) is None,'heard before the question was spoken'
        _hear(f);assert f.service.interview_answer('banana',binding)['text']=='Say again. Final lap?'
        _hear(f);assert f.service.interview_answer('Ja.',binding)['text']=='Copy, final lap.'
    with tempfile.TemporaryDirectory() as d:
        f=_into_the_band(d);_race_lap(f,6,98,3)
        assert f.service.history()['question'] is None,'the question ends with its lap'


def t_race_end_without_a_known_start_leaves_it_out():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d)  # Relay started after laps were completed.
        f.snap['instruments']['race_position']=7
        f.access.update({'expected':f.access.read()['revision'],'announcements':{'race_reports':True}})
        f.poll()
        binding=f.service.refresh()['binding']
        declared=f.session.read(binding)
        f.session.update(binding,dict(binding=binding,expected=declared['revision'],setup={'laps':7}))
        f.snap['revision']+=1;f.poll();_race_lap(f,7,88,6)
        assert _lap_rows(f)[-1]['text']=='Finished P6, best lap: 1:28.000.',_lap_rows(f)


def _run_to(f,position,seconds):
    f.snap['instruments']['race_position']=position;f.snap['revision']+=1;f.poll()
    f.at+=seconds;f.snap['revision']+=1;f.poll()


def t_position_change_within_a_lap_names_the_count_and_the_position():
    with tempfile.TemporaryDirectory() as d:
        f=_race(d,{'lap_updates':True},laps=10)
        _race_lap(f,1,90,4)
        f.at+=radio.POSITION_COOLDOWN
        _run_to(f,2,radio.POSITION_SETTLE_S)
        assert _lap_rows(f)[-1]['text']=='Gained 2 positions, now P2.',_lap_rows(f)
        assert _lap_rows(f)[0]['state']=='queued','a position call never supersedes the lap update'
        asked=f.service.question("What's my position?",assessment.binding(f.snap))
        assert asked['preset']=='position',asked
        f.at+=radio.POSITION_COOLDOWN
        _run_to(f,3,radio.POSITION_SETTLE_S)
        assert _lap_rows(f)[-1]['text']=='Lost 1 position, now P3.',_lap_rows(f)
        answer=next(m for m in f.service.history()['messages'] if m['id']==asked['id'])
        assert answer['state']=='queued','a position call never supersedes the driver\'s question'
        assert len(_lap_rows(f))==3,'one lap update and two position calls'


def t_position_call_waits_for_a_settled_change():
    with tempfile.TemporaryDirectory() as d:
        f=_race(d,{'lap_updates':True},laps=10)
        _race_lap(f,1,90,4);f.at+=radio.POSITION_COOLDOWN
        _run_to(f,3,radio.POSITION_SETTLE_S-.5);_run_to(f,4,radio.POSITION_SETTLE_S)
        assert len(_lap_rows(f))==1,'a swap that is undone at once is not news'
        _run_to(f,6,radio.POSITION_SETTLE_S-.5)
        assert len(_lap_rows(f))==1,'the call waits until the position holds'
        f.at+=.5;f.snap['revision']+=1;f.poll()
        assert _lap_rows(f)[-1]['text']=='Lost 2 positions, now P6.',_lap_rows(f)


def t_position_calls_keep_a_gap_and_count_from_the_last_call():
    with tempfile.TemporaryDirectory() as d:
        f=_race(d,{'lap_updates':True},laps=10)
        _race_lap(f,1,90,4)
        _run_to(f,3,radio.POSITION_SETTLE_S)
        assert len(_lap_rows(f))==1,'no call right after the lap update'
        _run_to(f,2,radio.POSITION_SETTLE_S)
        f.at+=radio.POSITION_COOLDOWN;f.snap['revision']+=1;f.poll()
        assert _lap_rows(f)[-1]['text']=='Gained 2 positions, now P2.',_lap_rows(f)


def t_position_calls_follow_the_lap_update_switch_and_the_session():
    for announcements,session in (({'race_reports':True},None),({'lap_updates':True},'practice'),
                                  ({'lap_updates':True},'qualifying')):
        with tempfile.TemporaryDirectory() as d:
            f=_race(d,announcements,laps=10,session=session)
            _race_lap(f,1,90,4);f.at+=radio.POSITION_COOLDOWN
            before=len(_lap_rows(f))
            _run_to(f,2,radio.POSITION_SETTLE_S)
            assert len(_lap_rows(f))==before,(announcements,session,_lap_rows(f))


def _lap_rows(f):
    return [m for m in f.service.history()['messages'] if m['kind']=='lap']


def _settle(f):
    f.at+=radio.LAP_POSITION_SETTLE_S;f.snap['revision']+=1;f.poll()


def _complete_lap(f,n):
    f.snap['laps'].append(dict(f.snap['laps'][-1],id='L'+str(n),lap=n,time_s=90))
    f.snap['current']['lap']=n+1;f.snap['revision']+=1;f.poll();_settle(f)


def t_lap_updates_follow_their_switch_and_each_lap_once():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);f.poll();_complete_lap(f,7)
        assert _lap_rows(f)==[],'off by default'
        f.access.update({'expected':f.access.read()['revision'],'announcements':{'lap_updates':True}})
        f.poll();f.snap['revision']+=1;f.poll()
        assert _lap_rows(f)==[],'a lap completed before switching on is not news'
        _complete_lap(f,8)
        rows=_lap_rows(f)
        assert len(rows)==1 and rows[0]['text'].startswith('Lap 9, last lap was a 1:30.000') and rows[0]['ai_state']=='not_requested',rows
        f.snap['revision']+=1;f.poll()
        assert len(_lap_rows(f))==1,'one message per lap'
        _complete_lap(f,9)
        assert len(_lap_rows(f))==2
        f.access.update({'expected':f.access.read()['revision'],'announcements':{'lap_updates':False}})
        f.poll();_complete_lap(f,10)
        assert [m['state'] for m in _lap_rows(f)]==['superseded']*2,'no update follows; the shown ones stay as history'


def t_lap_update_on_a_relay_start_mid_session_stays_quiet():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d)
        f.access.update({'expected':f.access.read()['revision'],'announcements':{'lap_updates':True}})
        f.poll()
        assert _lap_rows(f)==[]
        _complete_lap(f,7)
        assert len(_lap_rows(f))==1


def t_hud_text_follows_message_life():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);f.poll()
        assert f.service.hud_text('engineer') is None
        first=f.request('pace')
        now=first['created_at']
        assert f.service.hud_text('engineer',now)==first['text']
        assert f.service.hud_text('coach',now) is None
        assert f.service.hud_text('engineer',first['expires_at']) is None, 'expired text must leave the HUD'
        second=f.request('status')
        assert second['id']!=first['id']
        assert f.service.hud_text('engineer',second['created_at'])==second['text'], 'newer engineer message replaces it'
        f.snap['context_revision']+=1;f.poll()
        assert f.service.hud_text('engineer',second['created_at']) is None, 'invalidation clears the HUD'
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);f.poll();message=f.request('pace')
        ticket=f.service.take_playback();f.service.finish_playback(ticket.id,'spoken')
        assert f.service.hud_text('engineer',message['created_at'])==message['text']
        f.snap['replay']['active']=True;f.snap['revision']+=1;f.poll()
        assert f.service.hud_text('engineer',message['created_at']) is None, 'a non-live session clears the HUD'
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);f.poll();allowed=[True]
        message=f.service.request('pace',assessment.binding(f.snap),requester='driver',
                                  authorization=lambda:allowed[0])
        assert f.service.hud_text('engineer',message['created_at'])==message['text']
        allowed[0]=False;f.poll()
        assert f.service.history()['messages'][-1]['state']=='cancelled'
        assert f.service.hud_text('engineer',message['created_at']) is None, 'a cancelled message leaves the HUD'


def t_refusal_never_evicts_queued_work_and_closed_is_not_a_disabled_feature():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d)
        f.access.update({'expected':1,'features':features(True,False)});f.poll()
        queued=[f.request(preset) for preset in assessment.PRESETS]
        assert f.service.pending_count()==radio.QUEUE_MAX
        refusal=f.service.refusal('coach',assessment.binding(f.snap))
        assert refusal['state']=='text_only' and refusal['text']==access.DISABLED['coach']
        states={m['id']:m['state'] for m in f.service.history()['messages']}
        assert all(states[m['id']]=='queued' for m in queued),states
        assert f.service.pending_count()==radio.QUEUE_MAX
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);f.poll();f.service.close()
        try:f.request('fuel')
        except access.RadioError as exc:
            assert exc.code=='feature_disabled' and str(exc)!=access.DISABLED['engineer'],str(exc)
        else:raise AssertionError('Expected a closed-service error')


if __name__=='__main__':
    for name,fn in sorted(list(globals().items())):
        if name.startswith('t_') and callable(fn):fn();print('PASS',name)
