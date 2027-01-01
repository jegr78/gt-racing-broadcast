#!/usr/bin/env python3
"""The status and the compound question after a pit stop (#1660)."""
import json,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src/scripts'))
import driver_radio_setup_voice as voice
import gt7_telemetry as tm
from test_driver_radio_assessment import lap,snapshot
from test_driver_radio_service import Fixture,error
from test_pit_stops import REAL

STATUS='P5, 4 to go, fuel for 5.0 laps.'


class Journal:
    def __init__(self):self.events=[]
    def journal(self,event):self.events.append(json.loads(json.dumps(event)));return True
    def target(self):return 'rec'
    def apply_setup(self,*_a):return False
    def confirm_service(self,_snapshot,compound,_source):self.events.append({'event':'service','compound':compound});return True


class Race:
    """A running race with one stop. `line`: where the start line lies seen from the box."""
    def __init__(self,d,interview=True,lap_updates=True,voice_on=False,setup=None):
        self.f=Fixture(d,snapshot((90,90,90)));f=self.f
        self.journal=f.service.recording=Journal()
        f.snap['instruments']['race_position']=5;f.snap['pit']={'visiting':False,'stop':None}
        doc=f.access.read()
        f.access.update({'expected':doc['revision'],'announcements':{'lap_updates':lap_updates,'pit_interview':interview},
                         'voice':dict(doc['voice'],enabled=voice_on)})
        f.poll();f.session.declare(f.poll()['binding'],setup or {'laps':8,'mandatory_stops':1});self.step(1)
        self.mark=len(f.service._messages)
    def step(self,seconds=1.0,**instruments):
        for _ in range(max(1,int(seconds))):
            self.f.at+=1;self.f.snap['revision']+=1;self.f.snap['instruments'].update(instruments);self.f.poll()
    def cross(self,pit_entry=None,seconds=99.5):
        """The lap counter steps; the finished lap is a pit lap when it holds the stop."""
        snap=self.f.snap;n=len(snap['laps'])+1
        row=lap(n,seconds)
        if pit_entry is not None:row.update(lap_role='pit',analysis_role='pit',pit_entry_lap=pit_entry,comparison_eligible=False)
        snap['laps'].append(row);snap['current'].update(id='c%d'%(n+1),lap=n+1)
    def stop(self,line='before',tyres=True,fuel_l=20.0,stands=20,confirmed=True):
        snap=self.f.snap;entry=snap['current']['lap'];snap['pit']['visiting']=True
        if line=='before':self.cross(entry)
        self.step(stands,race_position=9)
        if line=='after':self.cross(entry)
        elif line is None:snap['current'].update(lap_role='pit',pit_entry_lap=entry)
        self.step(3,race_position=5)
        snap['pit']['visiting']=False
        if confirmed:
            snap['pit']['stop']=dict(id='1-%d-%s'%(entry,self.f.at),lap=entry,entry=1.0,exit=2.0,stand_s=9.0,tyres=tyres,fuel_l=fuel_l,line=line)
    @property
    def texts(self):return [m['text'] for m in list(self.f.service._messages.values())[self.mark:]]
    @property
    def question(self):return self.f.service.history()['question']
    def tap(self,value):return self.f.service.answer_question(self.question['id'],value)
    def hear(self):
        """The open question is spoken to its end, so the microphone opens."""
        ticket=self.f.service.take_playback()
        if ticket is not None:self.f.service.finish_playback(ticket.id)
    def say(self,text):self.hear();return self.f.service.interview_answer(text,self.f.service._binding)
    def events(self):return [e for e in self.journal.events if e['event']=='pit_stop']


def race(**options):
    d=tempfile.TemporaryDirectory();r=Race(d.name,**options);r.dir=d
    return r


def t_without_the_interview_one_status_follows_the_exit_on_every_kind_of_track():
    for line,want in (('before',STATUS),('after',STATUS),(None,'P5, 5 to go, fuel for 5.0 laps.')):
        r=race(interview=False);r.stop(line)
        assert r.texts==[],(line,'nothing is said in the pits: no lap status, no position call',r.texts)
        r.step(4);assert r.texts==[],line
        r.step(3);assert r.texts==[want],(line,r.texts)
        r.step(20);assert r.texts==[want] and r.question is None,(line,r.texts)
        assert r.events()[0]['answers']=={} and r.events()[0]['measured']['tyres'] is True


def t_from_the_next_lap_on_the_lap_status_comes_as_usual():
    r=race(interview=False);r.stop();r.step(10);r.cross(None,91.0);r.step(4)
    assert len(r.texts)==2 and r.texts[1].startswith('Lap 6, P5, last lap was a 1:31.000'),r.texts


def t_after_a_tyre_change_only_the_compound_is_asked():
    r=race();r.stop();r.step(6)
    assert r.texts==['Which compound?'],r.texts
    values=[o['value'] for o in r.question['options']]
    assert 'RH' in values and values[-1]=='unknown' and not {'yes','no','changed','unchanged'}&set(values),values
    message=r.tap('RH')
    assert message['text']==r.texts[-1]=='Copy, now on racing hard. '+STATUS,r.texts
    assert r.question is None and r.f.session.read(r.f.service._binding)['service']['compound']=='RH'
    event=r.events()[0]
    assert event['answers']=={'compound':'RH'} and event['by']=='button' and event['lap']==4,event
    r.step(30);assert len(r.texts)==2,r.texts


def t_a_stop_without_new_tyres_asks_nothing():
    for lap_updates in (True,False):
        r=race(lap_updates=lap_updates);r.stop(tyres=False);r.step(20)
        assert r.texts==[STATUS] and r.question is None,(lap_updates,r.texts)
        assert r.f.session.read(r.f.service._binding)['service'] is None
        assert r.f.service.refresh()['assessment']['mandatory']['stops_left']==0,'the measured stop counts'


def t_the_new_tyres_count_from_the_lap_they_were_fitted_in():
    for line in ('before','after',None):
        r=race();r.stop(line);r.step(6);r.tap('RH')
        want={'before':5,'after':4,None:4}[line]
        row=next(x for x in [*r.f.snap['laps'],r.f.snap['current']] if x['lap']==want)
        assert r.f.session.read(r.f.service._binding)['service']['lap_id']==row['id'],line


def t_an_unknown_compound_still_starts_a_new_tyre_stint():
    r=race();r.stop();r.step(6);r.tap('unknown')
    service=r.f.session.read(r.f.service._binding)['service']
    assert r.texts[-1]==STATUS and service['compound'] is None and r.events()[0]['answers']=={},(r.texts,service)


def t_the_lap_to_the_box_is_no_stop_to_ask_about():
    with tempfile.TemporaryDirectory() as d:
        r=Race(d,setup={'laps':8,'opening_lap':'to_box'});snap=r.f.snap
        snap['laps'].clear();snap['current'].update(id='c1',lap=1);r.stop('before');r.step(8)
        assert r.question is None and r.texts==['P5, 8 to go, fuel for 5.0 laps.'],r.texts


def t_a_stop_in_the_first_lap_names_the_whole_race():
    r=race(interview=False);r.f.snap['laps'].clear();r.f.snap['current'].update(lap=1);r.stop(None);r.step(8)
    assert r.texts==['P5, 8 to go, fuel for 5.0 laps.'],r.texts


def t_no_answer_asks_once_more_and_then_the_compound_stays_unknown():
    r=race();r.stop();r.step(6);r.step(16)
    assert r.texts==['Which compound?','Say again. Which compound?'],r.texts
    r.step(16);assert r.texts[-1]==STATUS and len(r.texts)==3 and r.question is None,r.texts
    service=r.f.session.read(r.f.service._binding)['service']
    assert service['compound'] is None,'new tyres were measured, their compound stays unknown'
    assert r.f.service.refresh()['assessment']['tyres']['compound'] is None
    assert r.f.service.refresh()['assessment']['mandatory']['stops_left']==0


def t_spoken_answers_in_english_and_german():
    for answer in ('racing medium','Rennreifen mittel','medium','now on medium'):
        r=race(voice_on=True);r.stop();r.step(6);assert r.f.service.interview_waiting()
        message=r.say(answer)
        assert message['text']=='Copy, now on racing medium. '+STATUS and not r.f.service.interview_waiting(),(answer,message['text'])
        assert r.events()[0]['by']=='voice'
    r=race(voice_on=True);r.stop();r.step(6)
    assert r.say('banana')['text']=='Say again. Which compound?'
    assert r.say('yes')['text']==STATUS,'unclear twice: the compound stays unknown'


def t_the_answer_vocabulary():
    for text,want in (('racing hard','RH'),('intermediate','IM'),('hard','RH'),('now on medium','RM'),('jetzt auf medium','RM'),
                      ('sports hard','SH'),('yes',None),('banana',None),('',None),(None,None)):
        assert voice.pit_reply(text)==want,(text,voice.pit_reply(text))
    pit=set(voice.pit_words())
    assert {'yes','no','racing','hard','intermediate','jetzt'}<=pit and not {'pass','this','eight','boxenstopp'}&pit,\
        'words of the setup interview must not compete with a short answer'


def t_silence_and_a_failing_microphone_leave_the_buttons():
    r=race(voice_on=True);r.stop();r.step(6);binding=r.f.service._binding
    ticket=r.f.service.take_playback();assert ticket.message['text']=='Which compound?'
    assert r.f.service.interview_timeout(binding) is None and len(r.texts)==1,'the question is still being spoken'
    r.f.service.finish_playback(ticket.id)
    assert r.f.service.interview_timeout(binding)['text']=='Say again. Which compound?'
    assert r.f.service.interview_cancel('Voice unavailable.') is None and not r.f.service.interview_waiting()
    assert r.question is not None;r.tap('RH');assert r.texts[-1].startswith('Copy, now on racing hard.')


def t_a_tap_ends_the_spoken_question():
    r=race(voice_on=True);r.stop();r.step(6);ticket=r.f.service.take_playback()
    r.tap('RH');assert ticket.cancelled.is_set() and r.question is None


def t_speech_from_before_the_question_was_spoken_answers_nothing():
    r=race(voice_on=True);r.stop();r.step(6);binding=r.f.service._binding
    assert r.f.service.interview_answer('racing hard',binding) is None and r.f.service.interview_unclear(binding) is None
    assert r.texts==['Which compound?'],r.texts
    assert r.say('racing hard')['text'].startswith('Copy, now on racing hard.'),'after the question the same words are an answer'


def t_lost_telemetry_closes_the_question_and_asks_again_when_it_returns():
    r=race();r.stop();r.step(6);old=r.question['id'];receipt=r.f.snap['receipt'];state=receipt['state']
    receipt['state']='stale';r.step(1);assert r.question is None
    error(lambda:r.f.service.answer_question(old,'RH'),'conflict')
    r.step(60);assert len(r.texts)==1,r.texts
    receipt['state']=state;r.step(2);assert r.question['text']=='Which compound?' and len(r.texts)==2,r.texts


def t_an_old_question_or_a_foreign_answer_is_refused():
    r=race();r.stop();r.step(6);old=r.question['id']
    error(lambda:r.f.service.answer_question(old,'yes'),'invalid_body');error(lambda:r.f.service.answer_question(old,['RH']),'invalid_body')
    r.tap('RH');error(lambda:r.f.service.answer_question(old,'RH'),'conflict')


def t_no_fuel_call_in_the_pit_lane():
    r=race();r.f.snap['pit']['visiting']=True;r.step(1,fuel_l=5.0);assert r.texts==[],r.texts
    r.cross();r.step(3,fuel_l=1.0);assert r.texts==[],('the car is where it gets fuel',r.texts)
    r.f.snap['pit']['visiting']=False;r.step(1)
    assert r.texts and r.texts[0].startswith('Urgent fuel.'),('out again without fuel',r.texts)
    r=race();r.step(1,fuel_l=1.0);assert r.texts[0].startswith('Urgent fuel.'),r.texts
    r.f.snap['pit']['visiting']=True;r.step(1)
    assert [m['state'] for m in r.f.service._messages.values() if m['kind']=='fuel']==['cancelled'],'a waiting call ends at the pit entry'
    r=race(interview=False,lap_updates=False);r.stop();r.step(8,fuel_l=3.9)
    assert r.texts==['Fuel for 1.3 laps, box this lap.'],'a warning that still holds follows after the stop'


def t_a_pit_lane_visit_without_a_stop_only_delays_the_lap_status():
    r=race();r.stop(confirmed=False);r.step(2)
    assert len(r.texts)==1 and r.texts[0].startswith('Lap 5, P5, last lap was') and r.question is None,r.texts


def t_a_second_stop_replaces_the_open_interview():
    r=race();r.stop();r.step(6);old=r.question['id'];r.stop();r.step(6)
    assert r.texts==['Which compound?']*2 and r.question['id']!=old,r.texts


def t_the_final_lap_question_of_a_race_on_time_waits_for_the_pit_interview():
    r=race(setup={'duration_min':8,'mandatory_stops':1});r.f.service._start_span=('s',0.0,20.0)
    r.f.service._signature=None;r.stop();r.step(6)
    assert r.texts==['Which compound?'],r.texts
    r=race(setup={'duration_min':8,'mandatory_stops':1});r.f.service._start_span=('s',0.0,20.0)
    r.f.service._signature=None;r.stop();r.step(6);r.tap('RH')
    assert r.texts[-1].startswith('Copy, now on racing hard.') and 'Final lap?' not in r.texts,r.texts
    r.step(1);assert r.texts[-1]=='Final lap?',r.texts
    r.tap('yes');assert r.texts[-1]=='Copy, final lap.' and r.question is None


def t_an_open_final_lap_question_makes_the_pit_interview_wait():
    r=race(setup={'duration_min':8,'mandatory_stops':1});r.f.service._start_span=('s',0.0,20.0)
    r.f.service._signature=None;r.cross();r.step(6)
    assert r.texts[-1]=='Final lap?',r.texts
    r.stop(line=None,stands=3);r.step(2)
    assert r.question['text']=='Final lap?' and 'Which compound?' not in r.texts,r.texts
    r.tap('no');assert r.texts[-1]=='Copy, not the final lap.' and r.question is None,r.texts
    r.step(8);assert r.texts[-1]=='Which compound?' and r.question['text']=='Which compound?',r.texts


def t_a_stop_from_before_the_start_and_a_new_session_ask_nothing():
    with tempfile.TemporaryDirectory() as d:
        snap=snapshot((90,90,90));snap['pit']={'visiting':False,'stop':dict(id='old',lap=2,entry=1,exit=2,stand_s=2,tyres=True,fuel_l=0,line=None)}
        f=Fixture(d,snap);f.access.update({'expected':f.access.read()['revision'],'announcements':{'lap_updates':True,'pit_interview':True}})
        for _ in range(12):f.at+=1;f.snap['revision']+=1;f.poll()
        assert not f.service._messages
    r=race();r.stop();r.step(6);r.f.snap.update(session_id='s2',laps=[],current=dict(r.f.snap['current'],session_id='s2',lap=1),pit={'visiting':False,'stop':None})
    r.step(30);assert r.question is None and len(r.texts)==1,r.texts


def t_the_race_finished_in_the_pits_reports_the_finish_only():
    r=race(setup={'laps':4});doc=r.f.access.read()
    r.f.access.update({'expected':doc['revision'],'announcements':{'lap_updates':True,'pit_interview':True,'race_reports':True}})
    r.step(1);mark=len(r.texts);r.stop();r.step(20)
    assert [t for t in r.texts[mark:]]==['Finished P9, best lap: 1:30.000.'] and r.question is None,r.texts


def t_a_changed_radio_setting_during_the_interview_still_ends_with_the_status():
    r=race();r.stop();r.step(6);doc=r.f.access.read()
    r.f.access.update({'expected':doc['revision'],'announcements':dict(doc['announcements'],race_reports=True)})
    r.step(3);assert r.texts[-1]==STATUS and r.question is None,r.texts


def t_an_unknown_race_length_leaves_the_laps_to_go_out():
    r=race(interview=False,setup={'fuel_reserve_l':0.0});r.stop();r.step(8);assert r.texts==['P5, fuel for 5.0 laps.'],r.texts


def t_a_stop_across_the_line_leaves_the_out_lap_to_the_stint_with_an_opening_lap():
    import driver_radio_assessment as assessment
    row=dict(lap(5,95),lap_role='pit',analysis_role='pit',pit_entry_lap=4)
    snap=snapshot((90,90,90,90));snap['laps'].append(row)
    shifted=assessment._counted_in_race_laps(snap,1)['laps'][-1]
    assert shifted['lap']==4 and shifted['pit_entry_lap']==3 and assessment._left_in(shifted)


def t_the_engine_reports_a_real_stop_with_its_service():
    from test_gt7_telemetry import _packet
    for name,tyres in (('line_before_box_both',True),('line_after_box_none',False),('reset_onto_the_track',None)):
        eng=tm.TelemetryEngine();rows=REAL[name];t=0.0;seen=[]
        first=rows[0]
        for _i in range(120):
            eng.update(tm.parse_packet(_packet(lap=first[1],speed_mps=50.0,fuel=first[6])),t);t+=.1
        assert eng.pit_state()=={'visiting':False,'stop':None}
        for r in rows:
            flags=(tm.FLAG_ON_TRACK if r[3] else 0)|(tm.FLAG_PAUSED if r[4] else 0)|(tm.FLAG_LOADING if r[5] else 0)
            pkt=tm.parse_packet(_packet(lap=r[1],speed_mps=r[2],fuel=r[6],flags=flags))._replace(tyre_temp=tuple(map(float,r[7])))
            eng.update(pkt,t+r[0]);seen.append(eng.pit_state()['visiting'])
        stop=eng.pit_state()['stop'];assert any(seen),name
        assert (stop is None if tyres is None else stop['tyres'] is tyres and stop['id'].startswith('1-')),(name,stop)
        json.dumps(eng.pit_state())


if __name__=='__main__':
    for name,fn in sorted(globals().items()):
        if name.startswith('t_') and callable(fn):fn();print('ok',name)
