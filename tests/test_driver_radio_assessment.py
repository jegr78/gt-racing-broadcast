#!/usr/bin/env python3
"""Deterministic radio replay cases, numerical evidence and uncertainty."""
import copy
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src/scripts'))
import driver_radio_assessment as radio


def lap(n, seconds=90, fuel=3, **values):
    return dict(id='L'+str(n), session_id='s', lap=n, state='confirmed',
                comparison_eligible=True, time_s=seconds, fuel_burn_l=fuel,
                fuel_used_l=fuel, car_id=1, track_id='track', compound='RM',
                analysis_role='regular', length_m=4500, capture_complete=True,
                context_settings={}, strategy={}, tyre_age_laps=n, **values)


def snapshot(times=(90, 90, 90, 91, 91, 91)):
    return dict(generation='g', session_id='s', context_revision=0, revision=10,
                receipt={'state':'live'}, replay={'active':False}, before_line={'kind':'race'},
                current=dict(id='current', session_id='s', lap=len(times)+1,
                             car_id=1, track_id='track', compound='RM', observed_from_line=True,
                             distance_m=2250, length_m=2250, elapsed_s=45, tyre_age_laps=len(times)+1),
                instruments=dict(fuel_l=15, tyres_c=[80,81,82,83]),
                laps=[lap(i+1,t) for i,t in enumerate(times)],
                dash=dict(fuel=dict(per_lap=3.0 if times else None, laps=len(times))))


def review(snap, session=None, limits=None):
    if session is not None:
        session=dict(session, binding={k:snap.get(k) for k in ('generation','session_id','context_revision')})
    return radio.assess(snap, session, limits)


def t_after_a_tyre_change_the_fuel_is_still_weighed_against_the_finish():
    snap=snapshot();snap['current']['after_service']=True;snap['instruments']['fuel_l']=6
    result=review(snap,{'setup':{'laps':7}})['fuel']
    assert result['finish']=='supported' and result['severity']=='normal',result
    result=review(snap,{'setup':{'laps':10}})['fuel']
    assert result['finish']=='short' and result['severity']=='warning',result
    for row in snap['laps']:
        row['track_id']='other'
    assert review(snap,{'setup':{'laps':7}})['fuel']['finish']=='unknown','another track says nothing about the length'


def t_the_lap_status_says_when_to_box_for_fuel():
    def call(fuel,setup=None,distance=0,**current):
        snap=snapshot();snap['current'].update(distance_m=distance,**current);snap['instruments']['fuel_l']=fuel
        result=review(snap,{'setup':setup or {'laps':20}});return result['fuel']['box'],result['fuel']['severity'],result['lap_text']
    box,severity,text=call(5.4)
    assert (box,severity)==('this','warning') and text.endswith('fuel for 1.8 laps, box this lap.'),(box,severity,text)
    box,severity,text=call(8.4)
    assert (box,severity)==('next','warning') and text.endswith('fuel for 2.8 laps, box next lap at the latest.'),(box,severity,text)
    assert call(9.3)[:2]==(None,'normal'),'three laps are enough to say nothing'
    assert call(5.4,{'laps':7})[:2]==(None,'normal'),'the fuel reaches the finish'
    assert call(3.9,distance=2250)[:2]==('this','warning'),'the running lap can still be finished'
    assert call(1.2,distance=2250)[:2]==('now','urgent'),'the fuel ends before the lap does'
    assert call(0.2,distance=4350)[:2]==('this','warning'),'the last metres before the line are within the measuring error'
    assert call(5.4,observed_from_line=False)[0]=='this','an unknown position counts as the start of the lap'


def t_the_status_after_a_stop_says_when_to_box_for_fuel():
    snap=snapshot();snap['current']['distance_m']=300;snap['instruments'].update(fuel_l=5.4,race_position=2)
    assert review(snap,{'setup':{'laps':20}})['pit_text']=='P2, 14 to go, fuel for 1.8 laps, box this lap.'


def t_short_status_and_lap_update_share_one_format():
    snap=snapshot((90,90,89.374));snap['instruments']['race_position']=1
    data=review(snap,{'setup':{'laps':6}})
    assert data['answers']['status']==data['lap_text']=='Lap 4, P1, last lap was a 1:29.374, your fastest lap, 3 to go, fuel for 5.0 laps.',data['answers']['status']
    early=review(snapshot(()))
    assert early['answers']['status']=='Lap 1, fuel 15.0 litres.',early['answers']['status']
    snap['receipt']={'state':'stale'}
    assert review(snap)['answers']['status']=='Live telemetry is unavailable.'


def t_lap_text_reads_like_a_radio_call_with_full_milliseconds():
    snap=snapshot((90,90,89.374));snap['instruments']['race_position']=1
    text=review(snap,{'setup':{'laps':6}})['lap_text']
    assert text=='Lap 4, P1, last lap was a 1:29.374, your fastest lap, 3 to go, fuel for 5.0 laps.',text


def t_lap_text_uses_the_newest_confirmed_lap():
    snap=snapshot((90,92.46));data=review(snap)
    assert data['latest_lap_id']=='L2' and data['lap_text'].startswith('Lap 3, last lap was a 1:32.460, fuel for ') and data['lap_text'].endswith(' laps.'),data['lap_text']
    snap['laps'][-1]=dict(snap['laps'][-1],state='provisional')
    assert review(snap)['latest_lap_id']=='L1'
    snap['instruments']={}
    assert review(snap)['lap_text']=='Lap 2, last lap was a 1:30.000.'
    assert review({})['lap_text'] is None


def t_pace_answer_gives_lap_times_as_minutes_seconds_millis():
    answer=review(snapshot((83.467,83.25)))['answers']['pace']
    assert answer.startswith('Last clean lap 1:23.250. ') and 'eligible' not in answer and 'comparable' not in answer,answer
    assert radio._lap_clock(59.9996)=='1:00.000.' and radio._lap_clock(58.1234)=='58.123 seconds.'


def t_position_is_in_the_status_and_the_lap_update_while_known():
    snap=snapshot((90,90,91));snap['instruments']['race_position']=3
    data=review(snap)
    assert data['answers']['status'].startswith('Lap 4, P3, last lap was a 1:31.000, fuel for ') and data['lap_text'].startswith('Lap 4, P3, last lap was a 1:31.000, fuel for '),data
    for value in (-1,0,None):
        snap['instruments']['race_position']=value
        data=review(snap)
        assert ', P' not in data['answers']['status'] and ', P' not in data['lap_text'],value
    snap['instruments']['race_position']=3;snap['receipt']={'state':'stale'}
    assert 'P3' not in review(snap)['answers']['status']


def t_a_fastest_newest_lap_is_never_reported_as_slower():
    data=review(snapshot((90,90,90,92,92,89)))
    assert data['pace']['state']!='slower' and 'your fastest lap' in data['lap_text'],data['pace']
    assert 'slower' not in data['answers']['status'] and not data['tyres']['concern']
    assert review(snapshot((90,90,90,92,89,92)))['pace']['state']=='slower','a repeat that is still slow stays a trend'


def t_answers_stay_with_measurements_and_skip_tyre_speculation():
    data=review(snapshot())
    assert data['pace']['state']=='slower'
    for answer in (data['answers']['pace'],data['answers']['status']):
        assert 'may' not in answer.casefold() and 'consider' not in answer.casefold() and 'unknown' not in answer.casefold(),answer


def t_laps_to_go_count_from_a_declared_race_length():
    def lap_text(done,total=12):
        return review(snapshot((90,)*done),{'setup':{'laps':total}})['lap_text']
    def status(done,total=12):
        return review(snapshot((90,)*done),{'setup':{'laps':total}})['answers']['status']
    assert ', 10 to go,' in lap_text(2) and ', 5 to go,' in lap_text(7) and ', 2 to go,' in lap_text(10) and ', final lap,' in lap_text(11)
    assert 'to go' not in lap_text(3) and 'to go' not in lap_text(1),'between the marks the lap update stays short'
    assert ', 9 to go,' in status(3) and ', final lap,' in status(11),'the status always knows'
    assert 'to go' not in lap_text(12) and 'final' not in lap_text(12) and not lap_text(12).startswith('Lap')
    undeclared=review(snapshot((90,)*3))
    assert 'to go' not in undeclared['lap_text'] and 'to go' not in undeclared['answers']['status']
    done=review(snapshot((90,91,89)),{'setup':{'laps':3}})
    assert done['race_finished'] and done['finish_text']=='finished, best lap: 1:29.000.',done['finish_text']
    assert not review(snapshot((90,91)),{'setup':{'laps':3}})['race_finished']


def t_a_formation_lap_is_not_a_race_lap():
    # A 12-lap race with a formation lap: GT7 counts 13 laps, its lap 2 is race lap 1.
    setup={'setup':{'laps':12,'opening_lap':'formation'}}
    def data(done):
        return review(snapshot((150,)+(90,)*(done-1)),setup)
    formation=review(snapshot(()),setup)
    assert not formation['answers']['status'].startswith('Lap'),'the non-race lap names no lap number'
    first=data(1)
    assert first['completed_laps']==0 and not first['lap_text'].startswith('Lap'),first['lap_text']
    assert first['answers']['status'].startswith('Lap 1,'),'race lap 1 runs after the formation lap'
    assert first['quick_answers']['stint']=='No race lap completed yet.',first['quick_answers']['stint']
    assert data(2)['lap_text'].startswith('Lap 2,'),data(2)['lap_text']
    assert ', 12 to go' in first['answers']['status'],first['answers']['status']
    assert data(11)['lap_text'].startswith('Lap 11,') and ', 2 to go,' in data(11)['lap_text'],data(11)['lap_text']
    final=data(12)
    assert ', final lap,' in final['lap_text'] and not final['race_finished'],final['lap_text']
    assert data(13)['race_finished'],'the flag falls after 12 race laps, GT7 lap 13'
    assert data(12)['quick_answers']['to_go']=='Final lap.',data(12)['quick_answers']['to_go']
    plain=review(snapshot((150,)+(90,)*11),{'setup':{'laps':12}})
    assert plain['race_finished'],'without the setting every GT7 lap stays a race lap'


def t_a_follow_up_lobby_counts_from_the_lap_after_the_box():
    # Stint lobby: lap 1 runs to the box, lap 2 is the first race lap of a 6-lap stint.
    setup={'setup':{'laps':6,'opening_lap':'to_box'}}
    def data(done):
        snap=snapshot((140,)+(90,)*(done-1));snap['laps'][0]['analysis_role']='pit'
        return review(snap,setup)
    assert not data(1)['lap_text'].startswith('Lap') and ', 6 to go' in data(1)['answers']['status']
    assert data(3)['quick_answers']['stint']=='2 laps since the start.',data(3)['quick_answers']['stint']
    assert ', final lap,' in data(6)['lap_text'] and not data(6)['race_finished'],data(6)['lap_text']
    assert data(7)['race_finished']
    snap=snapshot((140,95,90));snap['laps'][0]['analysis_role']='pit'
    stops=review(snap,{'setup':{'laps':6,'opening_lap':'to_box','mandatory_stops':1}})['mandatory']
    assert stops['stops_done']==0 and stops['stops_left']==1,'the box wait before the GO is no mandatory stop'
    snap=snapshot(());snap['current']['lap_role']='pit'
    stops=review(snap,{'setup':{'laps':6,'opening_lap':'to_box','mandatory_stops':1}})['mandatory']
    assert stops['stops_done']==0,'driving into the box on lap 1 is no mandatory stop either'


def t_a_stop_across_the_line_is_one_stop_and_starts_a_new_stint():
    snap=snapshot((90,)*10)
    for lap in (4,5):snap['laps'][lap-1].update(analysis_role='pit',lap_role='pit',pit_entry_lap=4)
    result=review(snap,{'setup':{'laps':20,'mandatory_stops':2}})
    assert result['mandatory']['stops_done']==1 and result['mandatory']['stops_left']==1,result['mandatory']
    assert result['quick_answers']['stint']=='5 laps since your last stop.',result['quick_answers']['stint']
    used=set(result['pace']['baseline_ids'])|set(result['pace']['recent_ids'])
    assert used and used<={'L6','L7','L8','L9','L10'},used


def t_a_timed_race_clock_starts_after_the_formation_lap():
    snap=snapshot((150,90,90,90,90,90,90))
    result=review(snap,{'setup':{'duration_min':10,'opening_lap':'formation'}})['fuel']
    assert result['remaining_race_laps']==round(15/90+1,3),'the formation lap time is not race time'


def t_the_non_race_lap_is_neither_fastest_nor_pace_evidence():
    setup={'setup':{'laps':12,'opening_lap':'formation'}}
    snap=snapshot((80,90,91,89))
    assert 'your fastest lap' in review(snap,setup)['lap_text'],'the formation lap sets no fastest lap'
    assert 'fastest' not in review(snap,{'setup':{'laps':12}})['lap_text']
    assert review(snapshot((80,90,90,90,91,91,91)),setup)['laps']['fastest_lap']==1,'race lap 1 is GT7 lap 2'


def t_practice_and_qualifying_ignore_the_opening_lap():
    for kind in ('practice','qualifying'):
        data=review(snapshot((80,90,89)),{'setup':{'session':kind,'opening_lap':'formation'}})
        assert data['lap_text'].startswith('Lap 4,'),(kind,data['lap_text'])


def t_tyre_answer_skips_the_wear_note_telemetry_can_never_fill():
    assert 'wear' not in review(snapshot())['answers']['tyres'].casefold()


def t_fastest_lap_is_named_only_when_a_comparable_lap_beats_the_earlier_ones():
    fastest=review(snapshot((90,91,89)))
    assert ', your fastest lap' in fastest['answers']['status'] and ', your fastest lap' in fastest['lap_text'],fastest['lap_text']
    for times in ((90,),(90,91),(90,90),(89,90,91)):
        data=review(snapshot(times))
        assert 'fastest' not in data['answers']['status'] and 'fastest' not in data['lap_text'],times
    snap=snapshot((90,91,89));snap['laps'][-1]['analysis_role']='pit'
    assert 'fastest' not in review(snap)['lap_text'],'a lap outside the comparison is never the fastest'
    # Per session: a tyre stop starts a new pace comparison, not a new fastest lap.
    stop={'lap_id':'L2','compound':'RH','confirmed_at':100}
    snap=snapshot((88,90,91,92,89))
    assert 'fastest' not in review(snap,{'setup':{},'service':stop})['lap_text'],'an earlier stint holds the fastest lap'
    snap=snapshot((88,90,91,92,87))
    assert 'your fastest lap' in review(snap,{'setup':{},'service':stop})['lap_text']
    snap=snapshot((90,91,89));snap['receipt']={'state':'stale'}
    assert 'fastest' not in review(snap)['answers']['status']


def t_all_presets_have_evidence_and_no_provider_dependency():
    data=review(snapshot(), {'setup':{}, 'service':None})
    assert set(data['answers'])=={'fuel','pace','tyres','status'}
    assert all(isinstance(v,str) and v for v in data['answers'].values())
    assert data['fuel']['consumption_l']==3 and data['fuel']['range_laps']==5
    assert data['fuel']['samples']==6,'the shared engine counted six laps'
    assert data['pace']['state']=='slower' and data['pace']['delta_s']==1
    assert data['pace']['baseline_ids']==['L1','L2','L3']
    assert data['pace']['recent_ids']==['L4','L5','L6']
    assert data['tyres']['temperatures_c']==[80,81,82,83]
    assert 'wear' in ' '.join(data['uncertainties']).lower()


def t_reserve_partial_lap_finish_and_warning():
    snap=snapshot();snap['instruments']['fuel_l']=5
    result=review(snap, {'setup':{'fuel_reserve_l':2,'laps':7}})['fuel']
    assert result['range_laps']==round(5/3,3) and result['usable_laps']==1
    assert result['remaining_race_laps']==.5, 'current trace length must not imply a complete lap'
    assert result['finish']=='supported' and result['severity']=='normal'
    result=review(snap, {'setup':{'fuel_reserve_l':2,'laps':10}})['fuel']
    assert result['severity']=='warning' and result['box']=='this' and result['finish']=='short'
    snap['current']['observed_from_line']=False
    result=review(snap, {'setup':{'laps':7}})['fuel']
    assert result['finish']=='unknown' and result['severity']=='warning'
    snap['current']['lap']=8
    assert review(snap, {'setup':{'laps':7}})['fuel']['finish']=='complete'


def t_pace_requires_repeated_comparable_evidence():
    assert review(snapshot((90,90,90,90,90,130)))['pace']['state']=='stable'
    assert review(snapshot((90,94,86,91,94,89)))['pace']['state']=='stable'
    assert review(snapshot((90,90,90,89,89,89)))['pace']['state']=='faster'
    assert review(snapshot((90,91)))['pace']['state']=='insufficient'
    early=review(snapshot((90,90,91)))
    assert early['pace']['state']=='slower' and early['pace']['delta_s']==1,'three comparable laps are enough'
    assert not early['pace']['repeated'] and not early['tyres']['concern'],'one slow lap is no tyre concern'
    four=review(snapshot((90,90,91,91)))['pace']
    assert four['baseline_ids']==['L1','L2'] and four['recent_ids']==['L3','L4'] and four['repeated']
    snap=snapshot();snap['laps'][2]['state']='unconfirmed'
    assert 'L3' not in review(snap)['pace']['baseline_ids'],'an unconfirmed lap never counts'
    for field,value in (('session_id','other'),('car_id',2),('track_id','other'),('compound','RS'),
                        ('strategy',{'fuel_map':6}),('after_service',True)):
        snap=snapshot()
        if field=='strategy':snap['current']['strategy']={'fuel_map':1}
        snap['laps'][-3][field]=value
        assert review(snap)['pace']['state']=='insufficient', (field,review(snap)['pace'])
    snap=snapshot();snap['laps'][2]['analysis_role']='pit'
    assert 'L3' not in review(snap)['pace']['baseline_ids'],'a pit lap never counts'


def t_service_resets_evidence_without_inventing_tyres_or_wear():
    snap=snapshot()
    result=review(snap, {'setup':{'starting_compound':'RS'},
                             'service':{'lap_id':'L4','compound':'RH','confirmed_at':100}})
    assert result['tyres']['compound']=='RH' and result['pace']['state']=='insufficient'
    snap['current']['compound']=None
    for row in snap['laps']:row['compound']=None
    result=review(snap)
    assert result['pace']['state']=='slower'
    assert result['tyres']['compound'] is None
    assert not any(word in result['answers']['pace'].lower() for word in ('box now','wear percent','ideal temperature'))
    assert any('traffic' in word.lower() for word in result['uncertainties'])


def t_bad_or_stale_measurements_are_explicitly_unavailable():
    for state in ('paused','loading','menu','stale','delayed','waiting'):
        snap=snapshot();snap['receipt']['state']=state
        result=review(snap)
        assert not result['live'] and result['fuel']['severity']=='normal'
        assert result['fuel']['range_laps'] is None and result['tyres']['temperatures_c']==[None]*4
        assert 'unavailable' in result['answers']['fuel'].lower()
    snap=snapshot();snap['replay']['active']=True
    assert not review(snap)['live']
    for value in (None,0,-1,float('nan'),float('inf'),True,1e-320):
        snap=snapshot()
        snap['dash']['fuel']['per_lap']=value
        result=review(snap)
        assert result['fuel']['range_laps'] is None
    assert review({})['pace']['state']=='insufficient'


def _after_stop(first, second=None, **service):
    """Six laps, a stop in lap 7, the out lap 8 and one or two flying laps."""
    snap=snapshot((90,90,90,90,90,90,110,100,first,*([second] if second else [])))
    snap['laps'][6].update(analysis_role='pit',comparison_eligible=False)
    snap['laps'][7]['after_service']=True
    return snap,dict(service=dict(lap_id='L7',confirmed_at=1,**service))


def t_the_first_flying_lap_after_a_stop_is_weighed_against_the_stint_before():
    def say(*laps,**service):return review(*_after_stop(*laps,**service))['answers']['pace']
    assert say(91.4)=='Last clean lap 1:31.400. That is 1.4 seconds slower than your laps before the stop.'
    assert say(90.1)=='Last clean lap 1:30.100. That is about as fast as your laps before the stop.'
    assert say(88,88.4)=='Last clean lap 1:28.400, best 1:28.000. Your first 2 laps are 1.8 seconds faster than your laps before the stop.'
    other=say(91.4,compound='RH',fitted=['RM','RH'])
    assert other=='Last clean lap 1:31.400. No pace trend yet.','another compound compares with nothing before'
    result=review(*_after_stop(95,95))
    assert result['pace']['state']=='insufficient' and not result['tyres']['concern'],'an early trend is an answer, never an alert'


def t_the_second_lap_and_a_relay_restart_already_give_a_trend():
    assert review(snapshot((90,91.5)))['answers']['pace'].endswith('That is 1.5 seconds slower than the lap before.')
    assert review(snapshot((90,)))['answers']['pace']=='Last clean lap 1:30.000. No pace trend yet.'
    snap=snapshot((90,));snap['dash']['fuel']['resumed_s']=[88,88.2,88.1]
    assert review(snap)['answers']['pace'].endswith('That is 1.9 seconds slower than your laps before.')


def t_a_projected_fuel_use_is_named_as_such():
    snap=snapshot(());snap['dash']['fuel']=dict(per_lap=3.0,laps=0,projected=True)
    result=review(snap)
    assert result['fuel']['state']=='provisional' and result['fuel']['usable_laps']==5
    assert 'about 3.0 litres per lap, projected from the lap so far' in result['answers']['fuel'] and 'provisional' in result['answers']['fuel']
    assert result['quick_answers']['consumption']=='About 3.0 litres per lap, projected from the lap so far.'
    assert 'for about 5.0 laps' in result['quick_answers']['fuel_finish'] and 'fuel for about 5.0 laps' in result['answers']['status']
    assert 'about' not in review(snapshot())['answers']['status']
    snap['instruments']['fuel_l']=3.5;low=review(snap)
    assert low['fuel']['box'] is None and low['fuel']['severity']=='normal','a projection never calls the car in'
    assert 'for about 1.2 laps' in low['quick_answers']['fuel_finish'],low['quick_answers']['fuel_finish']
    snap['dash']['fuel'].update(laps=1,projected=False);assert review(snap)['fuel']['box']=='this'


def t_a_service_restarts_pace_but_fuel_per_lap_keeps_every_lap():
    snap=snapshot();snap['current']['after_service']=True
    result=review(snap)
    assert result['pace']['state']=='insufficient', 'pace starts over after a stop'
    assert result['fuel']['range_laps']==5 and result['fuel']['consumption_l']==3, \
        'fuel per lap is the shared value over every lap, the pit lap too: %r' % result['fuel']
    snap=snapshot();snap['dash']['fuel']['per_lap']=0
    assert review(snap)['fuel']['range_laps'] is None, 'no fuel use is no consumption'
    snap=snapshot();snap['instruments']['fuel_l']=None
    assert review(snap)['fuel']['state']=='unavailable'


def t_timed_race_requires_observed_start_and_publishes_final_lap_assumption():
    snap=snapshot((90,90,90,90,90,90))
    result=review(snap, {'setup':{'duration_min':10}})['fuel']
    assert result['remaining_race_laps']==round(15/90+1,3)
    assert result['finish_assumption']=='one extra lap after timer expiry'
    assert result['finish']=='estimated_supported'
    partial=dict(lap(0,None),state='unconfirmed',analysis_role='partial')
    assert review(dict(snap,laps=[partial,*snap['laps']]),{'setup':{'duration_min':10}})['fuel']==result,'the stretch before the line is no race lap'
    snap['laps']=snap['laps'][1:]
    assert review(snap, {'setup':{'duration_min':10}})['fuel']['finish']=='unknown'


def _timed(times,span=6,after=None,setup=None,drop=0):
    """A 10-minute race at the crossing that ended lap len(times)."""
    snap=snapshot(times);snap['laps']=[dict(lap(0,None),state='unconfirmed',analysis_role='partial'),*snap['laps']][drop:]
    if after is not None:snap['after_line']=dict(lap=len(times)+1,autopilot=after)
    session=dict(setup=setup or {'duration_min':10},binding={k:snap.get(k) for k in ('generation','session_id','context_revision')})
    result=radio.assess(snap,session,start_span_s=span)
    return result['race_finished'],result['race_finish_open'],'final lap' in result['lap_text']


def t_a_race_on_time_ends_at_the_first_crossing_past_the_time_and_tolerance():
    assert _timed((90,)*7)==(True,False,False),'630 s is past 602 s'
    assert _timed((100,)*5+(101,),span=0)==(False,False,True),'1 s after the time GT7 still grants a lap, the final one'
    assert _timed((100,)*5+(101,100),span=0)==(True,False,False),'the crossing after it is the finish'
    assert _timed((90,)*6)==(False,False,True),'the next crossing is surely past the time'
    assert _timed((90,)*5)==(False,False,False),'another lap may still fit'


def t_a_crossing_the_start_span_leaves_open_is_neither_finish_nor_final_lap():
    band=(100,)*5+(98,)
    assert _timed(band)==(False,True,False),'598 s, GT7 may read up to 604 s'
    assert _timed(band+(100,))==(True,False,False)
    assert _timed(band,after=True)==(True,False,False),'the auto drive took over: the finish'
    assert _timed(band,after=False)==(False,False,True),'the driver drives on: the final lap'
    assert _timed((90,)*6,after=True)==(False,False,True),'a clear clock is not overruled'
    snap_other=_timed(band,after=None);assert snap_other==(False,True,False)


def _asks(times,answer=None,**more):
    snap=snapshot(times)
    if 'after' in more:snap['after_line']=dict(lap=len(times)+1,autopilot=more['after'])
    session=dict(setup=more.get('setup') or {'duration_min':10},binding={k:snap.get(k) for k in ('generation','session_id','context_revision')})
    result=radio.assess(snap,session,start_span_s=more.get('span',6),final_lap=answer)
    return result['race_final_ask'],result['race_finished'],result['race_finish_open'],'final lap' in result['lap_text']


def t_the_final_lap_is_asked_only_while_the_clock_cannot_tell():
    assert _asks((100,)*5)==(True,False,False,False),'the next crossing may fall on either side of the limit'
    assert _asks((90,)*5)[0] is False,'another lap surely fits'
    assert _asks((90,)*6)==(False,False,False,True),'the final lap is certain'
    assert _asks((100,)*5,span=None)[0] is False and _asks((100,)*5,setup={'laps':6})[0] is False


def t_the_drivers_answer_names_the_final_lap_and_settles_the_next_crossing():
    band=(100,)*5+(98,)
    assert _asks((100,)*5,(6,True))==(False,False,False,True),'yes: this is the final lap'
    assert _asks((100,)*5,(6,False))==(False,False,False,False),'no: nothing more to say or ask in this lap'
    assert _asks(band,(6,True))==(False,True,False,False),'yes: the next crossing is the finish'
    assert _asks(band,(6,False))==(False,False,False,True),'no: it is not, and the lap after it is the final one'
    assert _asks(band,(6,True),after=False)[1:]==(False,False,True),'the car drives on: the yes was wrong'
    assert _asks(band,(6,False),after=True)[1] is True,'the auto drive took over: the no was wrong'
    assert _asks((100,)*7,(6,False))[1] is True,'a clear clock is not overruled'
    assert _asks((100,)*4+(90,95),(6,True))[1] is True and _asks((100,)*4+(90,95))[1:]==(False,False,True),'yes ends the race before the band too'


def t_a_race_on_time_without_an_observed_start_gets_no_finish_calls():
    assert _timed((90,)*7,span=None)==(False,False,False),'the radio never saw the lap counter at 0'
    assert _timed((90,)*7,drop=2)==(False,False,False),'the first race lap is missing'
    assert _timed((90,)*7,setup={'duration_min':10,'opening_lap':'formation'})==(False,False,False)
    assert _timed((90,)*7,setup={'duration_min':10,'session':'practice'})==(False,False,False)
    laps=radio.assess(snapshot((90,)*7),{'setup':{'laps':7},'binding':{'generation':'g','session_id':'s','context_revision':0}})
    assert laps['race_finished'] and not laps['race_finish_open'],'a lap race needs no clock'


def t_limits_are_validated_and_pure_inputs_are_unchanged():
    snap=snapshot();before=copy.deepcopy(snap)
    result=review(snap, limits={'fuel_warning_laps':6,'fuel_urgent_laps':2})
    assert result['fuel']['severity']=='warning' and snap==before
    for limits in ({'fuel_warning_laps':1,'fuel_urgent_laps':2}, {'fuel_urgent_laps':True},
                   {'fuel_warning_laps':float('nan')}, {'recent_laps':0}, {'unknown':1}):
        try:review(snap,limits=limits)
        except ValueError:pass  # expected invalid configuration
        else:raise AssertionError('Invalid limits accepted: '+str(limits))


def t_stored_settings_with_the_old_consumption_window_still_load():
    old=dict(radio.DEFAULTS, consumption_laps=5)
    assert radio.settings(old)==radio.DEFAULTS, 'settings saved before #1394 keep working'


def t_fuel_per_lap_is_the_shared_engines_value_not_the_lap_rows():
    snap=snapshot()
    for row in snap['laps']:row['fuel_burn_l']=9;row['fuel_used_l']=9
    snap['dash']['fuel']['per_lap']=2.5
    assert review(snap)['fuel']['consumption_l']==2.5, 'one fuel per lap on every surface'


def t_a_loading_blip_or_a_skipped_lap_never_raises_a_fuel_warning():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import test_gt7_dash_engine as dash_test
    sim=dash_test._Sim()
    dash_test._blip_gap_and_skip(sim)
    fuel=sim.snap()['fuel']
    snap=snapshot();snap['instruments']['fuel_l']=fuel['level'];snap['dash']['fuel']=fuel
    result=review(snap)['fuel']
    assert result['severity']=='normal' and abs(result['consumption_l']-3)<.01, \
        'a reading GT7 sent while loading, an unseen gap or a skipped lap adds no fuel: %r' % result


def t_real_replay_supplies_production_snapshot_facts():
    import tempfile
    import gt7_recording
    import gt7_telemetry
    import gt7_dash_engine
    import race_engineer_live
    from test_gt7_laps import FakeCars, FakeTracks, write_circle_recording
    with tempfile.TemporaryDirectory() as d:
        path=write_circle_recording(d)
        with race_engineer_live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(),
                                      queue_max=4096, clock=lambda:100.0) as store:
            telemetry=gt7_telemetry.TelemetryStore(engineer=store, dash=gt7_dash_engine)
            store.fuel=telemetry.fuel
            start=None
            for wall,_kind,plain in gt7_recording.Recording(path).packets():
                if start is None:start=wall
                pkt=gt7_telemetry.parse_packet(plain)._replace(fuel_level=60-(wall-start)/10)
                telemetry.update(pkt, wall)
            assert store.flush(10)
            snap=store.snapshot()
            result=review(snap)
            assert result['live'] and result['fuel']['consumption_l'] > 0
            assert result['fuel']['current_l']==snap['instruments']['fuel_l']
            assert result['fuel']['range_laps'] > 0
            assert result['fuel']['consumption_l']==round(snap['dash']['fuel']['per_lap'],3), 'the radio reads the shared value'
            assert all(result['answers'][preset] for preset in radio.PRESETS)


def t_stale_setup_and_service_never_suppress_current_fuel_risk():
    snap=snapshot();snap['instruments']['fuel_l']=5
    good={k:snap[k] for k in ('generation','session_id','context_revision')}
    for key,value in (('generation','old'),('session_id','old'),('context_revision',99)):
        stale=dict(binding=dict(good, **{key:value}), setup={'laps':1},
                   service={'compound':'RH','lap_id':'L4','confirmed_at':100})
        result=radio.assess(snap,stale)
        assert result['fuel']['finish']=='unknown' and result['fuel']['severity']=='warning'
        assert result['tyres']['compound']=='RM' and result['pace']['state']=='slower'
    result=radio.assess(snap, {'setup':{'laps':1}})
    assert result['fuel']['severity']=='warning' and result['fuel']['finish']=='unknown'


def t_a_supported_finish_is_quiet_and_large_windows_require_repeats():
    snap=snapshot((90,));snap['instruments']['fuel_l']=5
    result=review(snap, {'setup':{'fuel_reserve_l':2,'laps':2}})['fuel']
    assert result['finish']=='supported' and result['state']=='provisional' and result['severity']=='normal'
    snap=snapshot((90,90,90,90.3,90.3,90.3,91.1,91.1,91.1))
    assert review(snap,limits={'recent_laps':6})['pace']['state']=='stable'


def t_preset_text_contains_required_measurements_and_status_stays_brief():
    snap=snapshot((90,90,90,91,91,91))
    snap['current']['tyre_age_laps']=3
    result=radio.assess(snap)
    assert 'Consumption ' in result['answers']['fuel'] and 'litres per lap' in result['answers']['fuel']
    assert 'Last clean lap' in result['answers']['pace']
    assert '3 completed laps' in result['answers']['tyres']
    assert len(result['answers']['status'].split())<=55


if __name__=='__main__':
    for name,fn in sorted(list(globals().items())):
        if name.startswith('t_') and callable(fn):fn();print('PASS',name)
