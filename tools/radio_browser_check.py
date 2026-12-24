#!/usr/bin/env python3
"""Synthetic browser acceptance for shared driver radio views and producer setup."""
import json
import sys
import time
import traceback
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def check(browser,outdir,shots=None):
    sys.path.insert(0,str(ROOT/'tests'))
    from test_driver_radio_ui import RadioFixture,console,switch
    import e2e_visual as V
    out=Path(outdir);out.mkdir(parents=True,exist_ok=True)
    results=[]
    def shot(page,name,viewport='desktop',wiki=None):
        path=out/(name+'-'+viewport+'.png');page.screenshot(path=str(path),full_page=True)
        results.append(V.SurfaceResult(name,viewport,path.name,[],0,None))
        if shots and wiki:
            import shutil
            Path(shots).mkdir(parents=True,exist_ok=True);shutil.copyfile(path,Path(shots)/wiki)
    context=browser.new_context(viewport={'width':1440,'height':1000})
    context.route('https://fonts.googleapis.com/**',lambda route:route.fulfill(status=200,content_type='text/css',body='/* Offline synthetic fixture. */'))
    try:
        with RadioFixture() as f:
            first=context.new_page();second=context.new_page();errors=[]
            first.on('pageerror',lambda error:errors.append(str(error)))
            first.goto(f.url+'/console/driver-radio?t='+f.token)
            second.goto(f.url+'/console/driver-radio')
            a=first.locator('#driver-radio');b=second.locator('#driver-radio')
            a.locator('[data-preset=fuel]').wait_for(state='visible')
            a.locator('[data-preset=fuel]').click();b.locator('[data-preset=fuel]').click()
            first.wait_for_function("() => document.getElementById('driver-radio').shadowRoot.getElementById('latest').textContent.includes('Fuel')")
            second.wait_for_function("() => document.getElementById('driver-radio').shadowRoot.getElementById('latest').textContent.includes('Fuel')")
            assert len(f.f.service.history()['messages'])==1,'views multiplied shared radio requests'
            f.enricher.step('audio')
            library=f.f.session.library
            def pressed(page,text):page.wait_for_function("text=>Array.from(document.getElementById('driver-radio').shadowRoot.querySelectorAll('#setups .choice[aria-pressed=true]')).some(n=>n.textContent.includes(text))",arg=text)
            a.locator('#setup-list').wait_for(state='visible')
            a.locator('.manage summary').click();a.locator('#setup-name').fill('Daily A');a.locator('#setup-create').click();pressed(first,'Daily A')
            a.locator('#race-mode').select_option('laps');a.locator('#race-length').fill('37')
            a.locator('[data-preset=fuel]').click();first.wait_for_timeout(1100)
            assert a.locator('#race-length').input_value()=='37','preset request discarded an unsaved setup draft'
            # A successful save must not discard edits made while awaiting its response.
            first.evaluate("""window.__realRadioFetch=window.fetch;window.fetch=async(...args)=>{
                const response=await window.__realRadioFetch(...args);
                if(String(args[0]).endsWith('/driver-radio/setups')&&args[1]?.method==='POST')
                    await new Promise(resolve=>window.__releaseRadioSave=resolve);
                return response;
            };""")
            a.locator('#setup-apply').click()
            first.wait_for_function("() => typeof window.__releaseRadioSave==='function'")
            a.locator('#race-length').fill('38')
            first.evaluate('window.__releaseRadioSave();window.fetch=window.__realRadioFetch')
            first.wait_for_timeout(1100)
            assert a.locator('#race-length').input_value()=='38','save acknowledgement discarded newer edits'
            a.locator('#setup-apply').click();first.wait_for_timeout(1100)
            assert f.f.session.read(f.f.service.refresh()['binding'])['setup']['laps']==38
            a.locator('#opening-lap').select_option('formation');a.locator('#setup-save').click();first.wait_for_timeout(1100)
            assert f.f.session.read(f.f.service.refresh()['binding'])['setup'].get('opening_lap')=='formation','the desk saves lap 1 as a formation lap'
            assert library.view()['setups'][0]['parts']['race']=={'laps':38,'opening_lap':'formation'},'Save to setup stores the draft'
            assert b.locator('#opening-lap').input_value()=='formation','a second view shows the saved opening lap'
            # A draft stays with its own session when another one is chosen.
            a.locator('#race-length').fill('40');a.locator('[data-session=qualifying]').click();pressed(first,'Qualifying')
            assert library.view()['parts']['race']['laps']==40 and a.locator('#race-length').input_value()=='','the draft went to the wrong session'
            a.locator('#race-mode').select_option('duration_min');a.locator('#race-length').fill('10');a.locator('#setup-save').click();first.wait_for_timeout(1100)
            library.new_session();first.wait_for_timeout(1100)
            assert a.locator('#setup-state').inner_text()=='Session not confirmed'
            a.locator('#setup-confirm').click();first.wait_for_timeout(300)
            assert library.view()['confirmed'] and a.locator('#setup-confirm').is_hidden()
            a.locator('#setup-name').fill('League round 4');a.locator('#setup-copy').click();pressed(first,'League round 4')
            a.locator('#setup-delete').click();assert len(library.view()['setups'])==2,'deleting needs a second click'
            a.locator('.manage summary').click()
            a.locator('[data-session=race]').click();pressed(first,'Race')
            a.locator('#race-length').fill('39')
            first.route('**/driver-radio/snapshot',lambda route:route.fulfill(status=503,content_type='application/json',body='{"error":{"message":"Synthetic temporary outage"}}'))
            first.wait_for_timeout(1200)
            assert a.locator('#race-length').input_value()=='39','temporary outage discarded the setup draft'
            first.unroute('**/driver-radio/snapshot');first.wait_for_timeout(4200)
            assert a.locator('#race-length').input_value()=='39'
            a.locator('#setup-apply').click();first.wait_for_timeout(1100)
            binding=f.f.service.refresh()['binding']
            old=f.f.service.question('Fuel range?',binding)
            assert f.f.service.attach(old['id'],old['epoch'],{'explanation':'Current range may vary.','ai_state':'ready'})
            f.f.service.question('What about pace?',binding)
            first.wait_for_timeout(1100)
            lane=first.evaluate("fetch('/console/driver-radio/messages').then(r=>r.json())")
            assert any(m.get('explanation')=='Current range may vary.' for m in lane['messages']),'the lane lost a completed interpretation'
            # An edited form keeps its original revision while another view saves.
            a.locator('#race-mode').select_option('laps');a.locator('#race-length').fill('20')
            b.locator('#race-mode').select_option('laps');b.locator('#race-length').fill('24')
            b.locator('#setup-apply').click()
            first.wait_for_timeout(1100)
            a.locator('#setup-apply').click()
            a.locator('#setup-reload').wait_for(state='visible')
            assert 'changed' in a.locator('#setup-problem').inner_text()
            a.locator('#setup-reload').click()
            first.wait_for_function("() => document.getElementById('driver-radio').shadowRoot.getElementById('race-length').value==='24'")
            b.locator('#service-compound').select_option('RM');b.locator('#service-form button').click()
            first.wait_for_timeout(1200)
            assert f.f.session.read(f.f.service.refresh()['binding'])['service']['compound']=='RM'
            for preset in ('pace','tyres','status'):
                b.locator('[data-preset='+preset+']').click();first.wait_for_timeout(150)
            b.locator('#pause').click();first.wait_for_timeout(1100)
            assert f.native.status()['paused']
            a.locator('#pause').click();first.wait_for_timeout(1100)
            assert not f.native.status()['paused']
            # Provider text is rendered as text, including a hostile-looking transcript.
            f.f.at+=3
            f.f.service.question('<img src=x onerror=window.__injected=true> fuel?',f.f.service.refresh()['binding'])
            first.wait_for_function("() => document.getElementById('driver-radio').shadowRoot.getElementById('question').textContent.includes('<img')")
            assert first.evaluate('window.__injected===undefined')
            # Keep hostile transcript checks out of operator wiki screenshots.
            f.f.snap['context_revision']+=1;f.f.snap['revision']+=1;f.f.poll()
            binding=f.f.service.refresh()['binding']
            library.command(dict(action='save',values={'laps':24,'starting_compound':'RM','fuel_reserve_l':2}))
            f.f.poll();f.native.step();f.f.service.request('pace',binding);f.f.service.request('tyres',binding)
            f.f.service.question('Will the fuel last at this pace?',binding);f.enricher.step('audio')
            first.wait_for_function("() => document.getElementById('driver-radio').shadowRoot.getElementById('question').textContent.includes('Will the fuel')")
            a.locator('summary').filter(has_text='Measurement evidence').click()
            # Two labelled sections: engineer answers stay in the AI Race Engineer section.
            assert a.locator('#engineer-section h3').first.inner_text()=='AI Race Engineer'
            assert a.locator('#coach-section h3').first.inner_text()=='AI Coach'
            assert a.locator('#history').count()==0 and a.locator('#coach-messages').count()==0,'the desk must not list messages'
            for width,view,wiki in ((1440,'desktop','console-driver-radio-desktop.png'),(1024,'tablet','console-driver-radio-tablet.png'),(390,'phone','console-driver-radio-phone.png')):
                first.set_viewport_size({'width':width,'height':1000})
                assert first.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),'driver desk overflows viewport'
                # Shadow controls must also fit inside the viewport.
                assert first.evaluate("Array.from(document.getElementById('driver-radio').shadowRoot.querySelectorAll('button,input,select,textarea')).filter(n=>n.getBoundingClientRect().width).every(n=>n.getBoundingClientRect().right<=innerWidth+1)")
                shot(first,'driver-radio',view,wiki)
            first.set_viewport_size({'width':1440,'height':1000})
            menu=context.new_page();menu.goto(f.url+'/console');menu.get_by_text('Driver radio',exact=True).wait_for()
            shot(menu,'driver-radio-console',wiki='console-driver-radio-launcher.png')
            display=context.new_page();display.goto(f.url+'/console/driver-radio/messages-view')
            display.locator('#messages li').first.wait_for()
            assert display.locator('button,input,select,textarea').count()==0
            for width,view in ((1024,'tablet'),(390,'phone'),(1440,'desktop')):
                display.set_viewport_size({'width':width,'height':1000})
                assert display.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),'messages display overflows viewport'
                shot(display,'driver-radio-messages',view)
            # The wiki shows a current message above one past its validity.
            now=time.time()
            aged=[dict(id=n,source='engineer',kind='requested',severity='normal',state='spoken',text=text,created_at=now+age,expires_at=now+age+30)
                  for n,text,age in ((1,'Fuel 83.3 litres, usable range 15.9 laps. Pace trend is not yet available.',-180),
                                     (2,'Fuel 77.8 litres, usable range 14.8 laps. Pace trend is not yet available.',-5))]
            display.route('**/console/driver-radio/messages',lambda route:route.fulfill(status=200,content_type='application/json',body=json.dumps(dict(messages=aged))))
            display.locator('#messages li.old').first.wait_for()
            shot(display,'driver-radio-messages-aged',wiki='console-driver-radio-messages.png')
            display.close()
            f.f.request('fuel');f.enricher.step('audio')
            # A Director's Console landing; the Director Panel has no driver radio card.
            panel_context=browser.new_context(viewport={'width':1440,'height':1000})
            panel_context.route('https://fonts.googleapis.com/**',lambda route:route.fulfill(status=200,content_type='text/css',body='/* Offline fixture. */'))
            token=console.m.console_auth.mint_token(console.SECRET,'director')
            landing=panel_context.new_page();landing.goto(f.url+'/console?t='+token)
            landing.get_by_text('Director Panel',exact=True).wait_for()
            shot(landing,'driver-radio-director-console',wiki='console-landing.png')
            cc=context.new_page();cc.goto(f.cc_url)
            cc.wait_for_function("() => document.body.classList.contains('tpl-pov')")
            cc.evaluate("showView('telemetry')")
            cc.locator('#driver-radio-admin').locator('#ai-engineer-enabled').wait_for(state='visible')
            cc.wait_for_function("() => document.getElementById('ver-note').textContent==='dev build'")
            assert cc.locator('#driver-radio-admin').locator('#voice-enabled').is_checked()
            cc.locator('#driver-radio-admin').locator('#setup-list button').first.wait_for()
            cc.locator('#driver-radio-admin').evaluate('node=>node.scrollIntoView()')
            shot(cc,'driver-radio-control-center',wiki='cc-telemetry.png')
            f.f.service.question('Fuel range?',f.f.service.refresh()['binding'])
            first.wait_for_function("() => document.getElementById('driver-radio').shadowRoot.getElementById('question').textContent.includes('Fuel range?')")
            # Hold an already-authorized poll while a later request observes revocation.
            first.evaluate("""window.__realRadioFetch=window.fetch;window.__radioReplies=0;
                window.fetch=async(...args)=>{
                    const response=await window.__realRadioFetch(...args);
                    if(['snapshot','messages','native','setup'].some(name=>String(args[0])==='/console/driver-radio/'+name)&&args[1]?.method==='GET'){
                        window.__radioReplies++;
                        if(String(args[0]).endsWith('/snapshot'))await new Promise(resolve=>window.__releaseRadioPoll=resolve);
                    }
                    return response;
                };""")
            first.wait_for_function("() => window.__radioReplies===4&&typeof window.__releaseRadioPoll==='function'")
            switch(f,coach=True)  # The producer switches the AI Race Engineer off.
            a.locator('[data-preset=fuel]').click()
            # Only the AI Race Engineer section switches off; the AI Coach section stays.
            first.wait_for_function("() => document.getElementById('driver-radio').shadowRoot.getElementById('engineer-body').hidden")
            first.evaluate('window.__releaseRadioPoll();window.fetch=window.__realRadioFetch')
            first.wait_for_timeout(200)
            assert first.evaluate("document.getElementById('driver-radio').shadowRoot.getElementById('engineer-body').hidden"),'late authorized poll revived a revoked section'
            assert first.evaluate("document.getElementById('driver-radio').shadowRoot.getElementById('question').textContent===''"),'revoked view retained transcript'
            assert a.locator('#engineer-off').inner_text()=='Off · enable it in the Control Center'
            assert not first.evaluate("document.getElementById('driver-radio').shadowRoot.getElementById('content').hidden"),'engineer switch-off hid the AI Coach section'
            a.locator('#coach-start').wait_for(state='visible')
            # The shared Voice row serves the AI Coach too and stays usable.
            first.wait_for_timeout(1200)
            assert a.locator('#voice-section').is_visible() and a.locator('#pause').is_enabled(),'engineer switch-off removed the shared voice controls'
            # A voice request for the switched-off engineer shows its hint as text in the Voice row.
            f.f.service.refusal('engineer',f.f.service.refresh()['binding'])
            a.locator('#voice-hint').wait_for(state='visible')
            assert a.locator('#voice-hint').inner_text().startswith('Feature off'),a.locator('#voice-hint').inner_text()
            assert 'Enable the' not in a.locator('#coach-section').inner_text(),'refusal hint leaked into the AI Coach section'
            shot(first,'driver-radio-denied',wiki='console-driver-radio-access.png')
            # Finish only synthetic queued work, then closing views must not pause native service.
            for _ in range(12):
                f.enricher.step('audio');f.native.step();f.f.at+=1
            assert f.native._worker_proc is not None
            owner=f.native._worker_proc
            first.close();second.close();menu.close();cc.close();panel_context.close();f.native.step()
            assert f.native._worker_proc is owner and not owner.closed,'closing views stopped the enabled native service'
            assert not errors,errors
        # Refresh the standard Director image as well, using the production endurance layout.
        with RadioFixture(solo=False) as f:
            page=context.new_page();token=console.m.console_auth.mint_token(console.SECRET,'director')
            page.goto(f.url+'/console/panel?t='+token);page.locator('#pgmBus button').first.wait_for()
            shot(page,'driver-radio-endurance-panel',wiki='director-panel.png');page.close()
        print('PASS driver radio browser: presets, shared work, revision conflicts, native controls, XSS, revocation and closed-view lifetime')
    except Exception:
        results.append(V.SurfaceResult('driver-radio-acceptance','desktop',None,[],0,traceback.format_exc()))
    finally:context.close()
    return results


def check_pit_interview(browser,outdir,shots=None):
    """The questions after a pit stop as buttons (#1660), answered in one of two open desks."""
    sys.path.insert(0,str(ROOT/'tests'))
    from test_driver_radio_ui import RadioFixture
    import e2e_visual as V
    out=Path(outdir);results=[]
    context=browser.new_context(viewport={'width':1440,'height':1000})
    context.route('https://fonts.googleapis.com/**',lambda route:route.fulfill(status=200,content_type='text/css',body=''))
    try:
        with RadioFixture() as f:
            radio=f.f;snap=radio.snap
            def step(seconds=1):
                radio.at+=seconds;snap['revision']+=1;radio.poll()
            radio.access.update({'expected':radio.access.read()['revision'],'announcements':{'lap_updates':True,'pit_interview':True}})
            snap['instruments']['race_position']=5;snap['pit']={'visiting':False,'stop':None}
            f.f.session.library.command(dict(action='edit',values={'laps':12}));step()
            page=context.new_page();other=context.new_page();errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
            page.goto(f.url+'/console/driver-radio?t='+f.token);other.goto(f.url+'/console/driver-radio')
            ask=page.locator('#driver-radio #ask');page.locator('#driver-radio [data-preset=fuel]').wait_for(state='visible')
            assert ask.is_hidden(),'no question without a stop'
            snap['pit']={'visiting':False,'stop':dict(id='1-6-1',lap=6,entry=1.0,exit=2.0,stand_s=9.0,tyres=True,fuel_l=20.0,line='before')}
            step();step(6)
            for text,answer in (('Confirm pit stop?','yes'),('I see new tyres, confirm?','changed'),('Which compound?','RH')):
                ask.get_by_text(text).wait_for(state='visible')
                for width,view in ((1440,'desktop'),(390,'phone')):
                    page.set_viewport_size({'width':width,'height':1000})
                    assert page.evaluate("Array.from(document.getElementById('driver-radio').shadowRoot.querySelectorAll('#ask button')).every(n=>n.getBoundingClientRect().right<=innerWidth+1&&n.getBoundingClientRect().height>=44)"),text
                    path=out/('pit-interview-%s-%s.png'%(answer,view));ask.screenshot(path=str(path))
                    results.append(V.SurfaceResult('pit-interview-'+answer,view,path.name,[],0,None))
                    if shots and answer=='changed' and view=='desktop':
                        import shutil
                        shutil.copyfile(path,Path(shots)/'console-driver-radio-pit-interview.png')
                page.set_viewport_size({'width':1440,'height':1000})
                other.locator('#driver-radio #ask').get_by_text(text).wait_for(state='visible')
                ask.locator('[data-answer=%s]'%answer).click()
            ask.wait_for(state='hidden');other.locator('#driver-radio #ask').wait_for(state='hidden')
            page.wait_for_function("() => document.getElementById('driver-radio').shadowRoot.getElementById('latest').textContent.startsWith('Copy, now on racing hard.')")
            assert radio.session.read(radio.service.refresh()['binding'])['service']['compound']=='RH'
            assert not errors,errors
    finally:context.close()
    return results


def main():
    import argparse
    from playwright.sync_api import sync_playwright
    parser=argparse.ArgumentParser();parser.add_argument('--report',default=str(ROOT/'runtime/radio-browser-report'));parser.add_argument('--shots')
    args=parser.parse_args()
    import e2e_visual as V
    with sync_playwright() as pw:
        browser=pw.chromium.launch()
        try:results=check(browser,args.report,args.shots)+check_pit_interview(browser,args.report,args.shots)
        finally:browser.close()
    (Path(args.report)/'report.html').write_text(V.render_report(results,[]),encoding='utf8')
    print(V.summarize(results,[]));return V.result_code(results)


if __name__=='__main__':raise SystemExit(main())
