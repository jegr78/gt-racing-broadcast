#!/usr/bin/env python3
"""Named race setups with practice, qualifying and race that outlive a GT7 session (#1667)."""
import json,os,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src/scripts'))
import driver_radio_access as access
import race_setups


def binding(session,context=0):
    return dict(generation='relay',session_id=session,context_revision=context)


def rejected(fn,code):
    try:fn()
    except access.RadioError as exc:assert exc.code==code,(exc.code,code)
    else:raise AssertionError('expected '+code)


def event(library):
    """One setup with all three parts, as for an event evening."""
    library.command(dict(action='create',name='ERF Round 3'))
    for kind,values in (('practice',{'duration_min':30}),('qualifying',{'duration_min':15}),('race',{'laps':40,'mandatory_stops':1})):
        library.command(dict(action='session',session=kind))
        library.command(dict(action='edit',values=values))
    return library.command(dict(action='save'))


def t_a_setup_chosen_before_the_race_is_there_after_every_session_start():
    library=race_setups.Library();session=race_setups.Session(library)
    library.command(dict(action='create',name='Daily A'))
    library.command(dict(action='edit',values={'laps':8,'starting_compound':'RM'}))
    assert session.read(None)['setup']==dict(session='race',laps=8,starting_compound='RM'),'usable in the race menu'
    for name in ('race','restart','menu scene','next race'):
        assert session.read(binding(name))['setup']['laps']==8,name


def t_switching_setups_and_session_types_swaps_every_value():
    library=race_setups.Library();session=race_setups.Session(library);event(library)
    library.command(dict(action='create',name='Daily B'));library.command(dict(action='edit',values={'laps':5}))
    library.command(dict(action='save'))
    assert session.read(binding('a'))['setup']==dict(session='race',laps=5)
    first=library.view()['setups'][0]['id']
    library.command(dict(action='use',id=first,session='qualifying'))
    assert session.read(binding('a'))['setup']==dict(session='qualifying',duration_min=15)
    library.command(dict(action='session',session='race'))
    assert session.read(binding('a'))['setup']==dict(session='race',laps=40,mandatory_stops=1)
    before=session.read(binding('a'))['revision']
    library.command(dict(action='next'))
    after=session.read(binding('a'))
    assert after['setup']==dict(session='race',laps=5) and after['revision']>before
    library.command(dict(action='next'))
    assert library.view()['selected']==first,'the last setup is followed by the first'


def t_a_new_session_needs_a_confirmation_only_with_several_parts():
    library=race_setups.Library();session=race_setups.Session(library);event(library)
    library.command(dict(action='session',session='practice'))
    session.read(binding('menu'));session.read(binding('practice'))
    assert library.view()['confirmed'],'chosen in the menu, valid for the session that follows'
    session.driven();session.read(binding('qualifying'))
    view=library.view()
    assert not view['confirmed'] and view['session']=='practice','the last choice stays, unconfirmed'
    library.command(dict(action='confirm'));assert library.view()['confirmed']
    library.command(dict(action='create',name='Daily A'));library.command(dict(action='save'))
    session.driven();session.read(binding('next'))
    assert library.view()['confirmed'],'one part leaves nothing to confirm'


def t_a_change_is_temporary_until_it_is_saved():
    library=race_setups.Library();session=race_setups.Session(library);event(library)
    session.declare(binding('a'),{'laps':12,'duration_min':None})
    view=library.view()
    assert view['changed'] and view['parts']['race']['laps']==12
    assert view['setups'][0]['parts']['race']['laps']==40,'the stored setup is untouched'
    library.command(dict(action='use',id=view['selected'],session='race'))
    assert session.read(binding('a'))['setup']['laps']==40 and not library.view()['changed']
    session.declare(binding('a'),{'laps':12});library.command(dict(action='save'))
    assert library.view()['setups'][0]['parts']['race']['laps']==12 and not library.view()['changed']


def t_setups_survive_a_relay_restart_and_an_event_start():
    with tempfile.TemporaryDirectory() as d:
        path=os.path.join(d,'race-setups.json')
        event(race_setups.Library(path))
        library=race_setups.Library(path);session=race_setups.Session(library)
        session.declare(binding('a'),{'laps':12})
        again=race_setups.Library(path)
        assert race_setups.Session(again).read(binding('b'))['setup']['laps']==12,'a relay restart keeps the change'
        race_setups.Library(path).event_start()
        view=again.view()
        assert view['selected'] and view['session']=='race' and not view['confirmed'] and not view['changed']
        assert race_setups.Session(again).read(binding('c'))['setup']['laps']==40


def t_an_event_start_clears_values_that_belong_to_no_setup():
    library=race_setups.Library();session=race_setups.Session(library)
    session.declare(binding('a'),{'session':'practice','laps':3})
    assert session.read(binding('b'))['setup']==dict(session='practice',laps=3)
    library.event_start()
    assert session.read(binding('c'))['setup']=={}


def t_a_length_declared_before_the_session_type_moves_with_it():
    library=race_setups.Library();session=race_setups.Session(library)
    session.declare(binding('a'),{'laps':12})
    session.declare(binding('a'),{'session':'race'})
    assert session.read(binding('a'))['setup']==dict(session='race',laps=12)


def t_a_spoken_race_length_reaches_the_race_while_qualifying_runs():
    library=race_setups.Library();session=race_setups.Session(library);event(library)
    library.command(dict(action='session',session='qualifying'))
    session.declare(binding('a'),{'laps':12,'duration_min':None},part='race')
    assert session.read(binding('a'))['setup']==dict(session='qualifying',duration_min=15)
    assert library.view()['parts']['race']['laps']==12


def t_saving_a_draft_applies_and_stores_it_in_one_step():
    library=race_setups.Library();library.command(dict(action='create',name='Daily A'))
    view=library.command(dict(action='save',values={'laps':9}))
    assert view['setups'][0]['parts']['race']=={'laps':9} and not view['changed']


def t_managing_setups():
    library=race_setups.Library();event(library)
    first=library.view()['setups'][0]['id']
    copied=library.command(dict(action='copy',id=first,name='ERF Round 4'))
    assert [s['name'] for s in copied['setups']]==['ERF Round 3','ERF Round 4']
    assert copied['selected']!=first and copied['parts']==copied['setups'][0]['parts']
    library.command(dict(action='rename',id=first,name='ERF Round 3b'))
    rejected(lambda:library.command(dict(action='rename',id=first,name='erf round 4')),'invalid_body')
    rejected(lambda:library.command(dict(action='create',name=' ')),'invalid_body')
    library.command(dict(action='drop_part',session='practice'));library.command(dict(action='save'))
    assert set(library.view()['parts'])=={'qualifying','race'}
    view=library.command(dict(action='delete',id=library.view()['selected']))
    assert [s['name'] for s in view['setups']]==['ERF Round 3b'] and view['selected'] is None and view['parts']=={}
    for body in ({},{'action':'use','id':'nope'},{'action':'edit','values':{'laps':-1}},{'action':'session','session':'sprint'},
                 {'action':'confirm','extra':1},[]):
        rejected(lambda body=body:library.command(body),'invalid_body')


def t_a_stale_view_and_a_full_library_are_refused():
    library=race_setups.Library();revision=library.view()['revision']
    library.command(dict(action='create',name='A',expected=revision))
    rejected(lambda:library.command(dict(action='create',name='B',expected=revision)),'conflict')
    for index in range(race_setups.MAX_SETUPS-1):library.command(dict(action='create',name=f'S{index}'))
    rejected(lambda:library.command(dict(action='create',name='too many')),'invalid_body')


def t_a_damaged_file_is_reported_and_never_overwritten():
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/'race-setups.json'
        for raw in ('{',json.dumps({'version':9}),json.dumps({'version':1,'revision':0,'setups':[{}],'current':{}})):
            path.write_text(raw,encoding='utf-8');library=race_setups.Library(str(path))
            rejected(library.view,'settings_unavailable')
            rejected(lambda library=library:library.command(dict(action='create',name='A')),'settings_unavailable')
            assert path.read_text(encoding='utf-8')==raw
            assert race_setups.Session(library).read(binding('a'))['setup']=={},'live telemetry goes on without a setup'


def t_a_tyre_change_belongs_to_one_session():
    session=race_setups.Session(race_setups.Library())
    session.declare(binding('a'),compound='RH',lap_id='L4')
    assert session.read(binding('a'))['service']['compound']=='RH'
    assert session.read(binding('b'))['service'] is None
    rejected(lambda:session.declare(None,compound='RH'),'session_unavailable')


def t_the_spoken_summary_names_type_and_length():
    assert race_setups.describe(dict(session='race',laps=12))=='race, 12 laps'
    assert race_setups.describe(dict(session='practice',duration_min=1))=='practice session, 1 minute'
    assert race_setups.describe({})=='no race setup'


if __name__=='__main__':
    for name,fn in sorted(globals().items()):
        if name.startswith('t_'):fn();print('ok',name)
