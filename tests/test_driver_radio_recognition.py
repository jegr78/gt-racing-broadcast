#!/usr/bin/env python3
"""Bounded PCM, local wake gating and replaceable post-wake transcription."""
import io,json,sys,types,wave,struct
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src/scripts'))
import driver_radio_recognition as r


def t_capture_arguments_are_native_and_preserve_device_identity():
    for platform,fmt,spec in (('linux','pulse','source.id'),('win32','dshow','audio=source.id'),('darwin','avfoundation',':source.id')):
        args=r.capture_args(platform,'source.id')
        assert args[args.index('-f')+1]==fmt and args[args.index('-i')+1]==spec
        assert args[-2:]==['s16le','pipe:1'] and '16000' in args


def t_continuous_wake_and_question_uses_bounded_memory_and_no_ambient_transcription():
    state=r.Utterance();speech=struct.pack('<h',1000)*1280;silence=b'\0'*2560
    for _ in range(50):assert state.feed(speech,False) is None
    assert len(state.buffer)<=r.PRE_ROLL
    assert state.feed(speech,True) is None
    for _ in range(8):assert state.feed(speech,False) is None
    result=None
    for _ in range(12):
        result=state.feed(silence,False)
        if result is not None:break
    assert result and speech in result and len(result)<=r.PCM_MAX
    assert state.feed(silence,False) is None, 'one wake yields only one utterance'
    state=r.Utterance()
    for _ in range(300):state.feed(speech,True)
    assert len(state.buffer)<=r.PCM_MAX


def t_an_armed_capture_listens_without_wake_and_gives_up_without_speech():
    speech=struct.pack('<h',1000)*1280;silence=b'\0'*2560
    # Interview answers (#1088): no wake word, but speech has to start inside the window.
    state=r.Utterance(listen_s=5)
    result=None
    for _ in range(int(5*32000/2560)+2):
        result=state.feed(silence,False)
        if result is not None:break
    assert result==b'',result
    state=r.Utterance(listen_s=5)
    for _ in range(10):assert state.feed(silence,False) is None
    for _ in range(8):assert state.feed(speech,False) is None
    for _ in range(12):
        result=state.feed(silence,False)
        if result is not None:break
    assert result and speech in result
    # Silence before the answer never ends the capture early.
    state=r.Utterance(listen_s=5)
    assert all(state.feed(silence,False) is None for _ in range(30))


class Spoken:
    """A recogniser that reads each chunk as a script: None runs on, a tuple ends an utterance."""
    def __init__(self,last=(),partial=False):self.last,self.partial=last,partial
    def stream(self,pcm):return pcm if isinstance(pcm,tuple) else None
    def finish(self):return self.last
    def speaking(self):return self.partial


def _window(answer,chunks,limit=200):
    for n in range(limit):
        try:heard=answer.feed(chunks.get(n,b'\0'*2560))
        except ValueError as exc:return exc,(n+1)*2560/32000
        if heard:return heard,(n+1)*2560/32000
    raise AssertionError('the window never ended')


def t_noise_never_ends_an_answer_window():
    got,at=_window(r.Answer(Spoken(),5),{10:(),30:('yes',.9)})
    assert got==('yes',.9) and at<3,(got,at)
    got,at=_window(r.Answer(Spoken(),5),{10:(),20:()})
    assert str(got)=='utterance_timeout' and 4.9<at<5.3,(got,at)


def t_an_unsure_word_leaves_the_rest_of_the_window_for_a_clear_one():
    assert _window(r.Answer(Spoken(),5),{10:('this',.4),30:('yes',.9)})[0]==('yes',.9)
    got,at=_window(r.Answer(Spoken(),5),{10:('this',.4)})
    assert isinstance(got,r.Uncertain) and got.heard=='this' and 4.9<at<5.3,(got,at)


def t_an_answer_begun_in_the_window_may_end_after_it():
    assert _window(r.Answer(Spoken(partial=True),5),{75:('racing hard',.9)})[0]==('racing hard',.9)
    got,at=_window(r.Answer(Spoken(partial=True,last=('hard',.8)),5),{})
    assert got==('hard',.8) and 6.9<at<7.2,('the grace is bounded',got,at)


def t_an_answer_on_the_closing_signal_counts_but_older_speech_does_not():
    answer=r.Answer(Spoken(),5);fed=[]
    answer.recogniser.stream=fed.append
    for n in range(100):answer.hold(bytes([n])*2560)
    answer.feed(b'\0'*2560)
    assert sum(map(len,fed[:-1]))<=r.HELD_ROLL+2560 and fed[-2]==bytes([99])*2560,len(fed)


def t_a_pause_after_the_wake_phrase_still_gets_the_question():
    import driver_radio_setup_voice as voice
    window=lambda chunks:_window(r.Answer(Spoken(),5,voice.wake_only),chunks)
    assert window({5:('hey jeff',.9),30:('position',.9)})[0]==('position',.9)
    assert window({5:('hey jeff fuel',.9)})[0]==('hey jeff fuel',.9)
    got,at=window({5:('hey jeff',.9)})
    assert isinstance(got,r.Uncertain) and got.heard=='hey jeff',(got,at)
    assert voice.wake_only('hey jeff') and not voice.wake_only('hey jeff fuel') and not voice.wake_only('yes') and not voice.wake_only('')


def _run_worker(vosk,chunks,commands):
    """The worker's events for *chunks* of audio; *commands* maps a chunk number to its command."""
    import driver_radio_voice_worker as worker
    events=[];sent=[]
    class Stdout:
        n=0
        def read(self,size):
            if self.n in commands:sent[0].put(commands[self.n])
            self.n+=1;return chunks[self.n-1] if self.n<=len(chunks) else b''
        def close(self):pass
    class Proc:
        def __init__(self,*args,**kwargs):self.stdout=Stdout()
        def poll(self):return 0
    class Thread:
        def __init__(self,target,args,daemon):sent.append(args[1])
        def start(self):pass
    saved=worker.recognition.Vosk,worker.subprocess.Popen,worker.shutil.which,worker.emit,worker.threading
    worker.recognition.Vosk,worker.subprocess.Popen,worker.threading=vosk,Proc,types.SimpleNamespace(Thread=Thread)
    worker.shutil.which,worker.emit=lambda name:'ffmpeg',lambda event,**fields:events.append((event,fields.get('n'),fields.get('text') or fields.get('code')))
    try:
        worker.run(dict(version=1,platform='linux',microphone='source.id',language='en',wake='hey_jeff',stt='vosk',
            paths={'library':'lib','en':'en','de':'de'},whisper_exe='',whisper_model='',google_key=''),None)
    except ValueError as exc:assert str(exc)=='microphone_unavailable',exc
    finally:worker.recognition.Vosk,worker.subprocess.Popen,worker.shutil.which,worker.emit,worker.threading=saved
    return events


def t_one_capture_serves_window_after_window():
    loaded=[]
    class Vosk:
        def __init__(self,*args,phrase=None):loaded.append(phrase);self.n=0
        def renew(self,words=None):self.n=0
        def wake(self,pcm,phrase):self.n+=1;return self.n==2
        def stream(self,pcm):
            return {b'q':('hey jeff fuel',.9),b'y':('yes',.9)}.get(pcm[:1])
        def speaking(self):return False
        def finish(self):return ()
        def close(self):pass
    quiet=b'\0'*2560;yes=b'y'*2560
    wake=lambda n:dict(n=n,listen_s=None,grammar=None);answer=lambda n:dict(n=n,listen_s=1,grammar=['yes'])
    # An answer spoken just before its window opens counts, one while the engineer speaks does not.
    chunks=[quiet,quiet,b'q'*2560,yes,*[quiet]*8,yes,quiet,quiet,*[quiet]*14,quiet]
    events=_run_worker(Vosk,chunks,{0:wake(1),13:answer(2),14:answer(3)})
    assert events==[('listening',1,None),('woke',1,None),('question',1,'hey jeff fuel'),
                    ('listening',2,None),('question',2,'yes'),
                    ('listening',3,None),('error',3,'utterance_timeout')],events
    assert len(loaded)==2,'the models load once'


def t_the_wake_spotter_chooses_between_the_phrase_and_what_only_sounds_like_it():
    grammars=[]
    class Lib:
        def vosk_model_find_word(self,_model,word):return -1 if word==b'gets' else 0
        def vosk_recognizer_new_grm(self,_model,_rate,grammar):grammars.append(json.loads(grammar));return 1
        def vosk_recognizer_set_words(self,*_args):pass
    spotter=object.__new__(r.Vosk);spotter.lib,spotter.model,spotter.rec,spotter.phrase=Lib(),1,None,'hey jeff'
    spotter.renew()
    grammar=grammars[0]
    assert grammar[0]=='hey jeff' and grammar[-1]=='[unk]' and {'he just','they just'}<=set(grammar),grammar
    assert not any('gets' in d.split() for d in grammar),'a word the model lacks would void the grammar'
    assert not {'jeff','chef','engineer'}&{w for d in r.WAKE_DECOYS for w in d.split()},'the call itself is no decoy'


def t_cloud_transcriber_only_receives_the_bounded_utterance_and_selected_language():
    calls=[]
    class Reply:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def read(self,n):return json.dumps({'results':[{'alternatives':[{'transcript':'Wie viel Sprit habe ich?','confidence':.9}]}]}).encode()
    def request(url,**kwargs):calls.append((url,kwargs));return Reply()
    text=r.google_transcribe(b'\0'*3200,'de','private-key',open_url=request)
    assert text=='Wie viel Sprit habe ich?'
    data=json.loads(calls[0][1]['data']);assert data['config']['languageCode']=='de-DE'
    assert calls[0][1]['allow_redirects'] is False and 'private-key' not in calls[0][0]
    for key,pcm in (('',b'\0'*100),( 'key',b'x'*(r.PCM_MAX+1))):
        try:r.google_transcribe(pcm,'en',key,open_url=request)
        except ValueError:pass  # The unsafe input or failed cleanup must be rejected.
        else:raise AssertionError('Invalid or unconfigured STT accepted')
    assert len(calls)==1


def t_whisper_adapter_sends_wav_via_stdin_without_recording_a_file():
    seen=[]
    def process(invocation,prompt,stopped,budget,env,**kwargs):
        argv=invocation.argv;seen.append(argv)
        with wave.open(io.BytesIO(prompt),'rb') as f:assert f.getframerate()==16000 and f.getnchannels()==1
        assert argv[argv.index('-f')+1]=='-' and argv[argv.index('-l')+1]=='de'
        assert budget==8 and kwargs['output_limit']==4096 and kwargs['input_limit']<=1024*1024
        assert kwargs['inherit_tree'] is True, 'Whisper must stay inside the native owner tree'
        assert not list(Path(invocation.cwd).iterdir()), 'microphone audio must stay off disk'
        return b'Wie warm sind die Reifen?'
    assert 'Reifen' in r.whisper_transcribe(b'\0'*3200,'de','whisper-fixture','weights.bin',process=process)
    assert len(seen)==1



class FakeVoskLib:
    """The libvosk calls Vosk makes, with one scripted final result."""
    def __init__(self,result,known=('race','two')):
        self.result,self.known,self.grammar=result,known,None
        for name in ('vosk_set_log_level','vosk_model_free','vosk_recognizer_set_words','vosk_recognizer_free',
                     'vosk_recognizer_partial_result','vosk_recognizer_result'):
            setattr(self,name,self._fn(lambda *a:None))
        self.vosk_model_new=self._fn(lambda path:1)
        self.vosk_model_find_word=self._fn(lambda model,word:0 if word.decode() in self.known else -1)
        self.vosk_recognizer_new=self._fn(lambda model,rate:2)
        self.vosk_recognizer_new_grm=self._fn(lambda model,rate,grammar:setattr(self,'grammar',json.loads(grammar)) or 3)
        self.vosk_recognizer_accept_waveform=self._fn(lambda rec,pcm,n:0)
        self.vosk_recognizer_final_result=self._fn(lambda rec:json.dumps(self.result).encode())
    @staticmethod
    def _fn(body):
        def fn(*args):return body(*args)
        return fn


def vosk(tmp,result,words=None):
    from unittest.mock import patch
    lib=FakeVoskLib(result)
    with patch.object(r.ctypes,'CDLL',lambda path:lib):
        return lib,r.Vosk(str(Path(tmp)/'libvosk'),'model',words=words)


def t_an_answer_grammar_keeps_only_words_the_model_knows():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        lib,engine=vosk(d,{},words=['race','two','fünfundzwanzig'])
        assert lib.grammar==['race','two','[unk]'],lib.grammar
        engine.close()
        lib,engine=vosk(d,{})
        assert lib.grammar is None,'without words the free transcription runs'


def t_transcription_drops_unknown_words_and_reports_what_it_heard():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        _,engine=vosk(d,{'text':'[unk] race','result':[{'word':'[unk]','conf':.2},{'word':'race','conf':.9}]},words=['race'])
        try:text=engine.transcribe(b'\0'*3200)
        except r.Uncertain as exc:raise AssertionError(f'[unk] must not count as heard speech: {exc.heard!r}') from None
        assert text=='race' and engine.confidence==.9,(text,engine.confidence)
        for result,heard in (({'text':'two','result':[{'word':'two','conf':.55}]},'two'),
                             ({'text':'[unk]','result':[{'word':'[unk]','conf':1}]},'')):
            _,engine=vosk(d,result,words=['two'])
            try:engine.transcribe(b'\0'*3200)
            except r.Uncertain as exc:
                assert str(exc)=='transcription_uncertain' and exc.heard==heard,(exc,exc.heard)
            else:raise AssertionError(result)


if __name__=='__main__':
    for name,fn in sorted(list(globals().items())):
        if name.startswith('t_') and callable(fn):fn();print('PASS',name)
