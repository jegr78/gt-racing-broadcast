#!/usr/bin/env python3
"""The race setup of a new session, asked for once and changed by voice (#1667)."""
import sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src/scripts'))
import driver_radio_recording as recording
import driver_radio_setup_voice as voice
import gt7_context
from test_driver_radio_assessment import snapshot
from test_driver_radio_native import Harness
from test_driver_radio_recording import Radio,prepared
from test_driver_radio_service import Fixture


def event(library,name='ERF'):
    library.command(dict(action='create',name=name));library.command(dict(action='edit',values={'laps':12}))
    library.command(dict(action='session',session='qualifying'));library.command(dict(action='save'))


def grid(f,session):
    """A new session on the grid: samples, but no completed lap."""
    f.snap.update(session_id=session,laps=[],revision=f.snap['revision']+1)
    f.snap['current']=dict(f.snap['current'],session_id=session,lap=0)


def speaking(f,**announcements):
    f.access.update({'expected':f.access.read()['revision'],'providers':{'speech':True},
                     'announcements':dict(lap_updates=True,race_reports=True,**announcements)})


def asked(f):
    return [m['text'] for m in f.service.history()['messages'] if m['preset']=='interview']


def started(d,**announcements):
    f=Fixture(d);speaking(f,**announcements);event(f.session.library);f.poll()
    grid(f,'next');f.poll()
    return f


def t_the_confirm_answers():
    for text,want in (('yes',('yes',None)),('Ja.',('yes',None)),('no',('no',None)),('race',('session','race')),
                      ('nein, Rennen',('session','race')),('next setup',('setup','next')),('Setup zwei',('setup',2)),
                      ('banana',('unclear',None)),('',('unclear',None)),('race 12 laps',('unclear',None))):
        assert voice.confirm_reply(text)==want,(text,voice.confirm_reply(text))
    words=set(voice.interview_words())
    assert {'yes','ja','no','nein','next','setup','nächstes'}<=words,'the answer grammar knows every reply'


def t_a_new_session_is_asked_for_once():
    with tempfile.TemporaryDirectory() as d:
        f=started(d);binding=f.poll()['binding']
        assert asked(f)[-1]=='ERF, qualifying, confirm?' and f.service.interview_waiting(),asked(f)
        f.snap['revision']+=1;f.poll();assert len(asked(f))==1,'once per session'
        epoch=f.poll()['epoch']
        assert f.service.interview_answer('race',binding)['text']=='Copy, race, 12 laps.'
        assert not f.service.interview_waiting() and f.session.library.view()['confirmed']
        assert f.poll()['epoch']==epoch,'the answer keeps the radio session'
        assert f.session.read(binding)['setup']==dict(session='race',laps=12)


def t_yes_no_and_silence():
    with tempfile.TemporaryDirectory() as d:
        f=started(d);binding=f.poll()['binding']
        assert f.service.interview_answer('no',binding)['text']=='Which session is it?'
        assert f.service.interview_answer('practice',binding)['text']=='Copy, practice session.'
    with tempfile.TemporaryDirectory() as d:
        f=started(d);binding=f.poll()['binding']
        assert f.service.interview_answer('yes',binding)['text']=='Copy, qualifying.'
        assert f.session.library.view()['confirmed']
    with tempfile.TemporaryDirectory() as d:
        f=started(d);binding=f.poll()['binding']
        assert f.service.interview_answer('banana',binding)['text']=='Say again. ERF, qualifying, confirm?'
        assert f.service.interview_answer('banana',binding) is None and not f.service.interview_waiting()
        assert f.session.read(binding)['setup']['session']=='qualifying','the last choice stays'
    with tempfile.TemporaryDirectory() as d:
        f=started(d);binding=f.poll()['binding'];count=len(f.service.history()['messages'])
        assert f.service.interview_timeout(binding) is None and not f.service.interview_waiting()
        assert len(f.service.history()['messages'])==count and not f.session.library.view()['confirmed']


def t_a_click_on_the_desk_answers_the_question():
    with tempfile.TemporaryDirectory() as d:
        f=started(d);assert f.service.interview_waiting()
        f.session.library.command(dict(action='confirm'));f.snap['revision']+=1;f.poll()
        assert not f.service.interview_waiting() and len(asked(f))==1


def t_no_question_when_nothing_is_open():
    with tempfile.TemporaryDirectory() as d:
        f=started(d,setup_question=False);assert not asked(f),'switched off'
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);speaking(f);f.session.library.command(dict(action='create',name='Daily A'));f.poll()
        grid(f,'next');f.poll();assert not asked(f),'one part'
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);speaking(f);event(f.session.library);f.poll()
        f.snap.update(session_id='late',revision=f.snap['revision']+1)
        for row in (*f.snap['laps'],f.snap['current']):row['session_id']='late'
        f.poll();assert not asked(f),'laps are done, so the session runs already'


def t_the_start_report_waits_for_the_answer():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);speaking(f);event(f.session.library);f.session.library.command(dict(action='session',session='race'))
        f.poll();grid(f,'next');f.snap['instruments']['race_position']=4;f.poll()
        texts=lambda:[m['text'] for m in f.service.history()['messages']]
        assert not any(t.startswith('Starting ') for t in texts()),texts()
        f.service.interview_answer('yes',f.poll()['binding']);f.snap['revision']+=1;f.poll()
        f.at+=2;f.snap['revision']+=1;f.poll()
        assert "Starting P4, 12 laps. Let's go!" in texts(),texts()


def t_an_answer_after_the_line_still_reports_the_start_seen_on_the_grid():
    for declared,answer in (('race','yes'),('qualifying','race')):
        with tempfile.TemporaryDirectory() as d:
            f=Fixture(d);speaking(f);event(f.session.library);f.session.library.command(dict(action='session',session=declared))
            f.poll();grid(f,'next');f.snap['instruments']['race_position']=4;f.poll()
            f.snap['current']['lap']=1;f.snap['revision']+=1;f.poll()
            f.service.interview_answer(answer,f.poll()['binding']);f.snap['revision']+=1;f.poll()
            f.at+=2;f.snap['revision']+=1;f.poll()
            starts=[m['text'] for m in f.service.history()['messages'] if m['text'].startswith('Starting ')]
            assert starts==["Starting P4, 12 laps. Let's go!"],(declared,answer,starts)


def t_the_recognisers_spelling_of_setup_switches_too():
    for text,which in (('next set up','next'),('hey jeff next set up','next'),('naechstes set up','next'),('set up two',2),('set up to',2),('setup too',2)):
        assert voice.setup_command(voice.strip_wake(text))==which,text
    assert voice.setup_command('set up') is None and voice.setup_command('set up the car') is None


def t_setups_are_switched_by_voice():
    with tempfile.TemporaryDirectory() as d:
        f=Fixture(d);binding=f.poll()['binding']
        assert f.service.question('next setup',binding)['text']=='There are 0 race setups.'
        for name,laps in (('Daily A',5),('Daily B',8)):
            f.session.library.command(dict(action='create',name=name))
            f.session.library.command(dict(action='edit',values={'laps':laps}));f.session.library.command(dict(action='save'))
        binding=f.poll()['binding'];epoch=f.poll()['epoch']
        assert f.service.question('Hey Jeff, next setup',binding)['text']=='Copy, Daily A, race, 5 laps.'
        assert f.service.question('setup two',binding)['text']=='Copy, Daily B, race, 8 laps.'
        assert f.service.question('setup nine',binding)['text']=='There are 2 race setups.'
        assert f.poll()['epoch']==epoch and f.poll()['assessment']['race_laps']==8


def t_the_question_opens_the_microphone_without_a_wake_phrase():
    with tempfile.TemporaryDirectory() as d:
        h=Harness(d);speaking(h.f);event(h.f.session.library);h.f.poll()
        grid(h.f,'next');h.f.poll()
        assert h.f.service.interview_waiting()
        h.f.service.interview_cancel('Voice unavailable.')
        assert not h.f.service.interview_waiting() and len(asked(h.f))==1,'a failing microphone ends it silently'


def t_each_session_of_a_recording_gets_the_setup_in_use():
    with tempfile.TemporaryDirectory() as d:
        r=Radio(d);r.session.library.command(dict(action='create',name='Daily A'))
        r.session.library.command(dict(action='edit',values={'laps':8}));r.poll()
        assert prepared(d).read()['data']['sessions']['1']['settings']==dict(laps=8,session_type='race')
        r.snap.update(session_id='two',revision=r.snap['revision']+1)
        for row in (*r.snap['laps'],r.snap['current']):row.update(session_id='two',recording_session=2)
        r.engineer_reads_context(prepared(d));r.poll()
        assert prepared(d).read()['data']['sessions']['2']['settings']['laps']==8


def t_notes_of_an_earlier_relay_run_never_reach_a_new_session():
    with tempfile.TemporaryDirectory() as d:
        link=recording.Link(d,lambda:None)
        link.apply_setup(dict(snapshot(),laps=[]),dict(laps=3,session='practice'),'radio voice')
        store=prepared(d);doc=store.read();data=doc['data']
        data['sessions']['3']={'settings':{'laps':20},'stints':[{'id':'radio-start','start_lap':1}]}
        store.save(data,expected=doc['revision'])
        gt7_context.drop_radio_preparation(d)
        assert set(store.read()['data']['sessions'])=={'3'},'only what someone prepared by hand stays'


if __name__=='__main__':
    for name,fn in sorted(list(globals().items())):
        if name.startswith('t_') and callable(fn):fn();print('ok',name)
