#!/usr/bin/env python3
"""One detection for every GT7 pit stop (#1660); the extracts are real stops, 10 rows a second."""
import json,sys
from collections import namedtuple
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src/scripts'))
import pit_stops

Pkt=namedtuple('Pkt','lap speed_mps on_track paused loading fuel_level tyre_temp car_id pos_x pos_z',defaults=(0.0,0.0))
REAL=json.loads((Path(__file__).parent/'fixtures/pit-stops.json').read_text(encoding='utf-8'))


def run(rows):
    """Every stop of the rows, after a kilometre driven on the same lap."""
    detector=pit_stops.Detector();stops=[];start=rows[0]
    for n in range(20):
        lead=Pkt(start[1],50.0,True,False,False,start[6],tuple(start[7]),1)
        assert detector.update(lead,n-20) is None
    for t,lap,speed,on,paused,loading,fuel,tyres,*car in rows:
        stop=detector.update(Pkt(lap,speed,bool(on),bool(paused),bool(loading),fuel,tuple(tyres),(car or [1])[0]),t)
        if stop:stops.append(stop)
    return stops,detector


def stop_rows(line='before',stand=4.0,tyres=False,fuel=0.0,lap=3,on_track_at_step=1,all_loading=False):
    """A synthetic stop at 10 Hz; `line` says where the counter steps."""
    rows=[];t=0.0;temp=[80]*4;level=50.0
    def add(speed,seconds,loading=0,on=1):
        nonlocal t
        for _ in range(max(1,round(seconds*10))):
            rows.append([round(t,1),lap,speed,on,0,loading,level,list(temp)]);t+=.1
    add(60.0,2)
    if line=='before':lap+=1
    add(0.0,.1,1,on_track_at_step)
    add(16.0,1.5);add(0.0,stand/2,int(all_loading))
    if tyres:temp=[60]*4
    level+=fuel
    add(0.0,stand/2,int(all_loading));add(22.0,2)
    if line=='after':lap+=1
    add(22.0,.1,1,on_track_at_step);add(22.0,2);add(40.0,3)
    return rows


def t_real_stops_count_once_with_their_service():
    want=dict(line_before_box_none=('before',False,False),line_before_box_tyres=('before',True,False),
              line_before_box_fuel_blinks=('before',False,True),line_before_box_both=('before',True,True),
              line_after_box_none=('after',False,False),line_after_box_tyres=('after',True,False),
              line_after_box_fuel=('after',False,True),box_mid_lap_both=(None,True,True),
              cold_tyres_changed=('after',True,False))
    for name,(line,tyres,fuel) in want.items():
        stops,detector=run(REAL[name])
        assert len(stops)==1,(name,stops)
        assert (stops[0].line,stops[0].tyres,stops[0].fuel_l>0)==(line,tyres,fuel),(name,stops)
        assert stops[0].lap==REAL[name][0][1] and not detector.visiting,(name,stops)


def t_a_real_spin_with_a_standstill_is_no_stop():
    stops,detector=run(REAL['spin'])
    assert any(r[2]<.5 for r in REAL['spin']) and not stops and not detector.visiting


def t_a_real_reset_onto_the_track_is_no_stop():
    stops,detector=run(REAL['reset_onto_the_track'])
    assert any(r[5] for r in REAL['reset_onto_the_track']) and not stops and not detector.visiting


def t_a_short_step_into_the_lane_shows_in_sampled_telemetry():
    rows=[[*r[:5],0,*r[6:]] for r in REAL['box_mid_lap_both']]
    assert len(run(rows)[0])==1,'the car is set rolling at lane speed, the loading packet fell between two samples'


def t_box_before_and_after_the_line_with_every_service():
    for line in ('before','after',None):
        for tyres in (False,True):
            for fuel in (0.0,20.0):
                stops,_=run(stop_rows(line,1.6,tyres,fuel))
                assert [(s.lap,s.line,s.tyres,s.fuel_l) for s in stops]==[(3,line,tyres,fuel)],(line,tyres,fuel,stops)


def t_cold_tyres_changed_for_new_ones_are_a_tyre_change():
    for worn,want in (([62.9,61.3,67.5,65.9],True),(None,False)):
        rows=stop_rows(tyres=True,stand=7.0)
        for r in rows:
            r[7]=(worn or [80.0,78.0,75.0,76.0]) if r[7]==[80]*4 else [60.0]*4 if worn else [79.0,77.0,74.0,75.0]
        assert [s.tyres for s in run(rows)[0]]==[want],worn


def t_flags_at_the_lap_step_and_during_the_whole_stand():
    for line in ('before','after'):
        assert len(run(stop_rows(line,on_track_at_step=0))[0])==1,line
        assert len(run(stop_rows(line,all_loading=True))[0])==1,line


def t_the_step_into_the_lane_shows_without_its_loading_packet():
    for gap,want in ((.1,1),(3.0,0)):
        detector=pit_stops.Detector();stops=[];t=0.0;x=0.0
        for speed,seconds,jump in ((60.0,20,0),(0.0,.1,80+gap*120),(4.0,.5,0),(8.0,1,0),(0.0,1.6,0),(22.0,2,0),(40.0,3,0)):
            for n in range(round(seconds*10)):
                step=gap if jump and not n else .1
                t+=step;x+=speed*step+(jump if not n else 0)
                stop=detector.update(Pkt(3,speed,True,False,False,50.0,(80,)*4,1,x,0.0),t)
                if stop:stops.append(stop)
        assert len(stops)==want,(gap,stops)


def t_a_car_put_back_on_the_track_is_no_stop():
    for stand,creep in ((0.0,0),(5.0,0),(5.0,1)):
        detector=pit_stops.Detector();rejected=[]
        rows=[(60.0,20,0),(0.0,.1,1)]+[(4.0,.5,0)]*creep+([(0.0,stand,0)] if stand else [])+[(v,.5,0) for v in range(2,40,2)]
        t=0.0
        for speed,seconds,loading in rows:
            for _ in range(round(seconds*10)):
                t+=.1
                assert detector.update(Pkt(3,speed,True,False,bool(loading),50.0,(80,)*4,1),t) is None,stand
                rejected.append(detector.rejected)
        assert sum(rejected)==creep and not detector.visiting,(stand,creep)


def t_two_stops_in_consecutive_laps_and_on_the_first_lap():
    first=stop_rows('before',lap=1);offset=first[-1][0]+1
    second=[[r[0]+offset,*r[1:]] for r in stop_rows('before',lap=2)]
    assert [s.lap for s in run(first+second)[0]]==[1,2]


def t_a_gap_in_the_telemetry_during_the_stand():
    rows=stop_rows('before',stand=8.0)
    kept=[r for r in rows if not 5<r[0]<9]
    assert len(run(kept)[0])==1


def t_the_start_a_restart_the_menu_and_a_car_change_are_no_stop():
    grid=[[n/10,1 if n>50 else 0,0.0 if n<50 else 40.0,1,0,int(n<4),100.0,[60]*4] for n in range(100)]
    detector=pit_stops.Detector()
    for r in grid:assert detector.update(Pkt(r[1],r[2],True,False,bool(r[5]),r[6],tuple(r[7]),1),r[0]) is None
    for change in ('restart','menu','car'):
        rows=stop_rows('before',stand=8.0);cut=60
        for row in rows[cut:]:
            if change=='restart':row[1]=0
            if change=='menu':row[3]=0
            if change=='car':row.append(2)
        assert not run(rows)[0],change


def t_the_visit_is_known_with_the_lap_step_and_the_stand():
    detector=pit_stops.Detector();seen=[]
    rows=REAL['line_before_box_tyres']
    for n in range(20):detector.update(Pkt(rows[0][1],50.0,True,False,False,60.0,(80,)*4,1),n-20)
    lap=rows[0][1]
    for r in rows:
        detector.update(Pkt(r[1],r[2],bool(r[3]),bool(r[4]),bool(r[5]),r[6],tuple(r[7]),1),r[0])
        if r[1]!=lap:seen.append(detector.visiting);lap=r[1]
    assert seen==[True],'the lap update knows it is in the pit lane'


if __name__=='__main__':
    for name,fn in sorted(list(globals().items())):
        if name.startswith('t_') and callable(fn):fn();print('ok',name)
