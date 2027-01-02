"""Relay-owned native voice lifecycle. Closing browser clients has no effect."""
import copy
import io
import json
import logging
import math
import os
import random
import shutil
import struct
import sys
import threading
import time
import wave
from pathlib import Path

import driver_radio_access as access
import driver_radio_assessment as assessment
import driver_coach_controls as coaching
import driver_radio_kokoro
import driver_radio_setup_voice as setup_voice
import driver_radio_voice_config as config
from driver_radio_voice_process import Owned

LOG=logging.getLogger('racecast.relay.radio')

# The answer window after an interview question (#1088), decided by the maintainer.
INTERVIEW_LISTEN_S=5
# The capture worker takes about 4 s until it hears (models, then the microphone), longer than
# a short question. So one worker stays up, and the signal to answer waits for its reply.

# The two-way radio click ahead of an engineer message, and the one with a beep when
# the driver may speak: (kind, seconds, peak level).
SIGNAL=(('noise',.05,.2),('pause',.08,0))
LISTEN_SIGNAL=(('noise',.035,.2),('beep',.05,.07),('pause',.09,0))
SIGNAL_BEEP_HZ=1250
# Silence between two sentences, on top of the little each one ends with.
SENTENCE_PAUSE_S=.25
SIGNAL_NOISE_BAND_HZ=(318,2283)


def player_env(env,device,ansi='mbcs' if os.name=='nt' else None):
    """*env* for ffplay, playing on the output device named *device*; empty or
    "default" leaves the choice to the system."""
    name=(device or '').strip()
    if not name or name.lower()=='default':return env
    # SDL reads its variables through the Windows ANSI code page but expects UTF-8.
    if ansi:name=name.encode('utf-8').decode(ansi,'replace')
    return {**env,'SDL_AUDIO_DEVICE_NAME':name}


def radio_signal(rate,parts=SIGNAL):
    """The signal made of *parts* as mono 16-bit samples, the same on every call."""
    noise=random.Random(1);low=high=0;samples=[]
    high_pass,low_pass=(1-math.exp(-2*math.pi*f/rate) for f in SIGNAL_NOISE_BAND_HZ)
    # Filtered noise gets quieter with the rate; this keeps it as loud as at 24 kHz.
    loudness=math.sqrt(rate/24000)
    for kind,seconds,peak in parts:
        count=round(rate*seconds)
        for i in range(count):
            if kind=='noise':
                low+=low_pass*(noise.uniform(-1,1)-low);high+=high_pass*(low-high);value=(low-high)*loudness
            elif kind=='beep':value=math.tanh(1.8*math.sin(2*math.pi*SIGNAL_BEEP_HZ*i/rate))
            else:value=0
            # Short ramps at both ends keep the parts free of clicks.
            value*=peak*min(1,i/(rate*.004),(count-i)/(rate*.012))
            samples.append(round(32767*max(-1,min(1,value))))
    return struct.pack(f'<{len(samples)}h',*samples)


def cue(rate=24000):
    """The signal to speak as a WAV: the engineer listens now."""
    out=io.BytesIO()
    with wave.open(out,'wb') as stream:
        stream.setnchannels(1);stream.setsampwidth(2);stream.setframerate(rate);stream.writeframes(radio_signal(rate,LISTEN_SIGNAL))
    return out.getvalue()


def pcm(audio):
    """Sample rate and samples of a mono 16-bit WAV."""
    try:
        with wave.open(io.BytesIO(audio),'rb') as stream:
            if stream.getnchannels()!=1 or stream.getsampwidth()!=2:raise ValueError('unsupported_audio')
            return stream.getframerate(),stream.readframes(stream.getnframes())
    except (wave.Error,EOFError) as exc:raise ValueError('unsupported_audio') from exc


def pause(rate):
    return bytes(2*round(rate*SENTENCE_PAUSE_S))


def joined(clips):
    """The sentences *clips* as one WAV. A single one unchanged."""
    if len(clips)==1:return clips[0]
    rate=pcm(clips[0])[0];out=io.BytesIO()
    with wave.open(out,'wb') as stream:
        stream.setnchannels(1);stream.setsampwidth(2);stream.setframerate(rate)
        stream.writeframes(pause(rate).join(pcm(clip)[1] for clip in clips))
    return out.getvalue()


def open_ended(audio):
    """*audio* as a WAV of unknown length, to be continued with bare samples."""
    rate,samples=pcm(audio)
    return struct.pack('<4sI4s4sIHHIIHH4sI',b'RIFF',0xffffffff,b'WAVE',b'fmt ',16,1,1,rate,2*rate,2,16,
                       b'data',0xffffffff)+samples


def with_signal(audio):
    """*audio* (mono 16-bit WAV) with the radio signal in front. Anything else unchanged."""
    try:
        with wave.open(io.BytesIO(audio),'rb') as stream:
            if stream.getnchannels()!=1 or stream.getsampwidth()!=2:return audio
            rate=stream.getframerate();speech=stream.readframes(stream.getnframes())
    except (wave.Error,EOFError,ValueError):return audio
    out=io.BytesIO()
    with wave.open(out,'wb') as stream:
        stream.setnchannels(1);stream.setsampwidth(2);stream.setframerate(rate)
        stream.writeframes(radio_signal(rate)+speech)
    return out.getvalue()


class Supervisor:
    def __init__(self,service,machine,microphone=lambda:'',worker=None,player=None,
                 clock=time.monotonic,ready=None):
        self.service,self.machine,self.microphone=service,Path(machine),microphone
        self.worker_factory=worker or self._worker
        self.player_factory=player or self._player
        self.clock,self.ready=clock,ready or (lambda:config.ready(self.machine))
        self._lock=threading.RLock();self._stop=threading.Event();self._thread=None
        self._work_lock=threading.RLock()
        self._worker_proc=None;self._player_proc=None;self._ticket=None;self._signature=None
        self._binding=None;self._revision=0;self._paused=False;self._closed=False
        self._phase='disabled';self._error=None;self._retry_at=0;self._heartbeat=0;self._settle=0;self._armed=False
        self._volume=.8;self._muted=False;self._language='en';self._wake='hey_jeff';self._enabled=False
        self._control_changed=False
        self._fed=None;self._held=False;self._window=0;self._cue_proc=None;self._lost=None

    def _worker(self,body):
        executable=([sys.executable,'_radio-voice-worker'] if getattr(sys,'frozen',False) else
                    [sys.executable,str(Path(__file__).with_name('driver_radio_voice_worker.py'))])
        return Owned(executable,json.dumps(body).encode()+b'\n',config.execution_env(),events=True,commands=True)

    def _player(self,audio,volume,more=False):
        """*more* keeps the player open for feed() until finish()."""
        exe=shutil.which('ffplay')
        if not exe:raise ValueError('player_unavailable')
        # Without these limits ffplay reads far ahead and stays silent until the rest arrives.
        early=['-f','wav','-analyzeduration','1','-probesize','32'] if more else []
        return Owned([exe,'-nodisp','-autoexit','-loglevel','error','-volume',str(round(volume*100)),
                      *early,'-i','pipe:0'],open_ended(audio) if more else audio,player_env(config.execution_env(),os.environ.get('RACECAST_RADIO_OUTPUT')),
                     commands=more,error_line=b'audio open failed')

    def _play(self,clips,complete):
        audio=joined(clips)
        if self._ticket.message['source']=='engineer':
            audio=with_signal(audio)
        self._fed=None if complete else len(clips)
        return self.player_factory(audio,self._volume) if complete else self.player_factory(audio,self._volume,more=True)

    def _feed(self,clips,complete):
        """Pass the sentences finished since the last call to the running player."""
        if self._fed is None:return
        for clip in clips[self._fed:]:
            rate,samples=pcm(clip);self._player_proc.feed(pause(rate)+samples)
        self._fed=len(clips)
        if complete:self._player_proc.finish();self._fed=None

    def _set(self,phase,error=None):
        with self._lock:
            if self._closed and phase!='disabled':return
            if (self._phase,self._error)!=(phase,error):
                self._phase,self._error=phase,error;self._revision+=1

    def status(self):
        phrases=list(config.PHRASES) if self.ready() else []
        kokoro=driver_radio_kokoro.ready(self.machine)
        with self._lock:
            return copy.deepcopy(dict(version=1,revision=self._revision,binding=self._binding,
                enabled=self._enabled and not self._closed,paused=self._paused,phase=self._phase,error=self._error,
                volume=self._volume,muted=self._muted,input_language=self._language,wake=self._wake,
                phrases=phrases,kokoro=kokoro,topology='local_pc'))

    def control(self,body):
        with self._lock:
            if (not isinstance(body,dict) or set(body)-{'binding','expected','paused','volume','muted','input_language'}
                    or not {'binding','expected'}<=set(body)
                    or any(type(body[k]) is not bool for k in ('paused','muted') if k in body)
                    or 'volume' in body and (type(body['volume']) not in (int,float) or not 0<=body['volume']<=1)
                    or 'input_language' in body and body['input_language'] not in ('en','de')):
                raise access.RadioError('invalid_body','Invalid native voice controls')
            if type(body['expected']) is not int or body['expected']!=self._revision or body['binding']!=self._binding:
                raise access.RadioError('conflict','Native voice state changed; reload')
            for field,target in (('paused','_paused'),('volume','_volume'),('muted','_muted'),('input_language','_language')):
                if field in body:setattr(self,target,body[field])
            self._control_changed=True
            self._revision+=1
        return self.status()

    def _stop_capture(self):
        self._held=False
        if self._worker_proc is not None:
            self._worker_proc.close();self._worker_proc=None

    def _lost_capture(self,code):
        """Log a failure once; the same one counts again only after a working capture."""
        if code!=self._lost:LOG.warning('radio voice capture lost (%s), starting it again',code)
        self._lost=code;self._stop_capture()

    def _end_capture(self,reason):
        if self._worker_proc is not None:LOG.info('radio voice capture stopped: %s',reason)
        self._stop_capture()

    def _hold(self):
        """Close the window; the capture stays up for the next one."""
        if self._worker_proc is not None and not self._held:
            self._worker_proc.send({'hold':True});self._held=True

    def _open(self,native,armed):
        """Open a window: wake-gated, or *armed* for the answer to an interview question."""
        self._window+=1;listen_s=INTERVIEW_LISTEN_S if armed else None
        self._worker_proc.send(dict(n=self._window,listen_s=listen_s,grammar=self._grammar(listen_s,native)))
        self._armed=armed;self._held=False;self._set('listening')

    def _cue(self):
        """The signal to speak: from now on the driver is heard. Best effort."""
        self._stop_cue()
        if self._muted:return
        try:self._cue_proc=self.player_factory(cue(),self._volume)
        except (OSError,ValueError):LOG.warning('radio cue could not be played')

    def _stop_cue(self):
        if self._cue_proc is not None:
            self._cue_proc.close();self._cue_proc=None

    def _stop_player(self):
        self._stop_cue()
        if self._player_proc is not None:
            self._player_proc.close();self._player_proc=None

    def _stop_output(self,outcome):
        self._stop_player()
        if self._ticket is not None:
            self.service.finish_playback(self._ticket.id,outcome);self._ticket=None
            self._settle=self.clock()+.3

    def _radio_read(self, read):
        ticket = self._ticket
        if self._player_proc is None or ticket is None or ticket.message.get('kind') != 'coach':
            return read()
        # One read may wait for grant I/O. The sole native owner keeps polling
        # cancellation and closes its player itself; no second process owner.
        done = threading.Event(); results = []; failures = []; cleanup = []
        def run():
            try:results.append(read())
            except Exception as exc:failures.append(exc)
            finally:done.set()
        worker = threading.Thread(target=run, name='radio-native-read', daemon=True)
        worker.start()
        def cancel():
            with self._lock:
                cancelled = (self._closed or self._paused or self._muted
                             or self._control_changed or ticket.cancelled.is_set()
                             or self.service.clock() >= ticket.deadline)
            if cancelled and not cleanup:
                try:self._stop_player()
                except (OSError, ValueError, TypeError) as exc:
                    cleanup.append(exc);self._set('error','cleanup_failed')
        while not done.wait(.02):cancel()
        cancel(); worker.join()
        if cleanup:raise cleanup[0]
        if failures:raise failures[0]
        if not results:raise ValueError('radio_unavailable')
        return results[0]

    def _current(self,signature,output=False):
        # Consent may change while a previous process is stopping. Revalidate
        # outside the state lock before admitting its replacement.
        settings,state=self._radio_read(lambda:(self.service.settings.read(),self.service.refresh(force=True)))
        with self._lock:
            return (not self._closed and not self._paused and not self._control_changed
                    and (not output or not self._muted)
                    and settings['revision']==signature[0] and state['epoch']==signature[2])

    def _local_training_rights(self):
        settings = self.service.settings.read()
        actor = getattr(self.service, 'coach', None)
        return (self.service.settings.available and settings['features']['coach']['enabled'] is True and actor is not None
                and actor.profile == self.service.settings.path.parent.name)

    def _input_authorized(self, signature):
        settings = self.service.settings.read()
        if (not self._local_training_rights() or settings['voice']['enabled'] is not True
                or settings['revision'] != signature[0]
                or assessment.binding(self.service.source()) != signature[1]
                or not self.service.current_binding(signature[1], signature[2])):
            return False
        with self._lock:
            return not (self._closed or self._paused or self._control_changed) and self._signature == signature

    def _coaching(self, text, signature):
        if coaching.voice_plan(text) is not None and not self.service.settings.enabled('coach'):
            self.service.refusal('coach', self._binding)
            return True
        actor = getattr(self.service, 'coach', None)
        if actor is None:
            return False
        result = coaching.voice_result(actor, text, lambda:self._input_authorized(signature),
                                       training_authorize=self._local_training_rights)
        if result is None:
            return False
        owner = dict(profile=actor.profile, subject=coaching.orchestration.PROFILE_OWNER_SUBJECT)
        def current():
            if not self._input_authorized(signature):
                return False
            state = actor.view(owner)
            return (state.get('epoch') == result['epoch'] and (result['kind'] != 'question'
                    or state['revision'] == result['revision'] and state['phase'] == result['phase']))
        self.service.publish_coach(result['text'], {}, owner, result['epoch'], authorize=current,
                                   ready=lambda:True, completed_at=self.service.wall(), latest=True)
        return True

    def _cancel_interview(self, reason):
        try:self.service.interview_cancel(reason)
        except (access.RadioError, OSError, ValueError, TypeError):pass  # Ending is best effort; capture is already stopped.

    def _question(self, text):
        try:
            self.service.question(text, self._binding)
        except access.RadioError as exc:
            # A question while the AI Race Engineer is off gets its hint, never an answer.
            if exc.code != 'feature_disabled' or self.service.settings.enabled('engineer'):
                raise
            self.service.refusal('engineer', self._binding)

    def _capture_body(self,voice,native):
        """The worker request, or None without a microphone."""
        mic=voice['microphone'] or self.microphone()
        if not mic:return None
        with self._lock:language,wake=self._language,self._wake
        return dict(version=1,platform=sys.platform,microphone=mic,language=language,wake=wake,
                    stt=native['stt'],paths=config.paths(self.machine),
                    whisper_exe=os.environ.get('RACECAST_RADIO_WHISPER_EXE') or shutil.which('whisper-cli') or '',
                    whisper_model=os.environ.get('RACECAST_RADIO_WHISPER_MODEL') or str(self.machine/'radio-voice'/'ggml-tiny.bin'),
                    google_key=os.environ.get('RACECAST_GCLOUD_STT_KEY','') if native['stt']=='google' else '')

    def _grammar(self,listen_s,native):
        """An answer window transcribes against the vocabulary of its interview (#1101)."""
        if not listen_s or native['stt']!='vosk':return None
        return list(setup_voice.pit_words() if self.service.pit_waiting() else setup_voice.interview_words())

    def _prearm(self,voice,native,signature):
        """Start a missing capture while the engineer speaks (#1095). Best effort: any miss
        leaves the start after the message."""
        if self._worker_proc is not None or self._muted:return
        if not self.ready() or not self._current(signature,output=True):return
        body=self._capture_body(voice,native)
        if body is None:return
        try:self._worker_proc=self.worker_factory(body)
        except (OSError,ValueError):return
        self._held=True;self._heartbeat=self.clock()

    def _drain_held(self):
        """Keep a held capture alive during playback; a failing one is dropped quietly."""
        if self._worker_proc is None or not self._held:return
        for event in self._worker_proc.read():
            # A window that closed meanwhile may still report; only the capture's own failure counts.
            if event.get('event')=='error' and event.get('n') is None:self._lost_capture(event.get('code'));return
            self._heartbeat=self.clock()
        if self._worker_proc.poll() is not None or self.clock()-self._heartbeat>20:self._lost_capture('worker_failed')

    def _unclear(self,event):
        """An uncertain transcription asks the driver again instead of failing (#1101).
        True when handled."""
        heard=event.get('heard') if isinstance(event.get('heard'),str) else ''
        self._hold()
        try:
            if self._armed and self.service.interview_waiting():self.service.interview_unclear(self._binding)
            elif not self._armed:self.service.not_understood(heard.strip()[:400],self._binding)
            else:return False
        except access.RadioError:
            if self._armed:self._cancel_interview('Radio unavailable.')
            self._set('error','question_rejected');return True
        self._set('responding');return True

    def step(self):
        # Only the owner loop touches process references. HTTP controls use the
        # separate state lock and remain available during spawn/termination.
        with self._work_lock:
            if self._closed:return
            settings,state=self._radio_read(lambda:(self.service.settings.read(),self.service.refresh()))
            voice=settings['voice'];native=config.settings(settings.get('native'))
            signature=(settings['revision'],state['binding'],state['epoch'])
            enabled=(any(f['enabled'] for f in settings['features'].values())
                     and self.service.settings.available and voice['enabled'])
            if signature!=self._signature:
                old_binding=self._binding
                reasons=[name for name,old,new in zip(('settings','session','radio epoch'),self._signature or signature,signature,strict=True) if old!=new]
                self._end_capture(' and '.join(reasons)+' changed');self._stop_output('text_only')
                with self._lock:
                    self._binding=copy.deepcopy(state['binding']);self._signature=copy.deepcopy(signature)
                    self._volume,self._muted=native['volume'],native['muted']
                    self._language,self._wake=voice['input_language'],native['wake']
                    if self._binding!=old_binding:self._paused=False
                    self._revision+=1
            with self._lock:
                self._enabled=enabled
                changed=self._control_changed;self._control_changed=False
                output=enabled and not self._closed and not self._paused and not self._muted
            self.service.set_audio_output(output)
            if changed:
                self._end_capture('controls changed');self._stop_output('text_only')
            if self._closed or not enabled or self._paused:
                self._end_capture('closed, off or paused');self._stop_output('text_only')
                self._set('disabled' if not enabled else 'paused');return
            if self._ticket is not None:
                self._drain_held()
                # Force freshness and cancellation checks before every player poll.
                audio=self._radio_read(lambda:self.service.audio_for(self._ticket.id))
                if self._ticket.cancelled.is_set() or self._muted:
                    self._stop_output('text_only');return
                if self._player_proc is not None:
                    rc=self._player_proc.poll()
                    if rc is not None:
                        cut=self._radio_read(lambda:self.service.ticket_audio_state(self._ticket.id))=='failed'
                        self._stop_output('failed' if rc or cut else 'spoken')
                        if rc:
                            LOG.warning('radio voice playback failed on output device %r (RACECAST_RADIO_OUTPUT)',
                                        os.environ.get('RACECAST_RADIO_OUTPUT') or 'default')
                            self._set('error','playback_failed')
                    elif audio is not None:self._feed(*audio)
                    return
                if audio is not None:
                    if not self._current(signature,output=True):return
                    try:
                        self._player_proc=self._play(*audio)
                        self.service.playback_started(self._ticket.id)
                    except (OSError,ValueError):
                        self._stop_output('failed');self._set('error','playback_unavailable')
                    else:self._prearm(voice,native,signature)
                    if not self._current(signature,output=True):self._stop_output('text_only')
                    return
                state=self._radio_read(lambda:self.service.ticket_audio_state(self._ticket.id))
                if state is None or state in ('unconfigured','failed','not_requested'):
                    self._stop_output('text_only');return
                self._set('responding');return
            if self.service.pending_count():
                if not self._current(signature):return
                self._ticket=self.service.take_playback()
                if self._ticket is not None:
                    self._hold()
                    if not self._current(signature):self._stop_output('text_only');return
                    self._set('responding')
                    if self._muted:self._stop_output('text_only')
                    else:
                        audio=self._radio_read(lambda:self.service.audio_for(self._ticket.id))
                        if audio is not None:
                            if not self._current(signature,output=True):self._stop_output('text_only');return
                            try:
                                self._player_proc=self._play(*audio)
                                self.service.playback_started(self._ticket.id)
                            except (OSError,ValueError):self._stop_output('failed');self._set('error','playback_unavailable')
                            else:self._prearm(voice,native,signature)
                            if not self._current(signature,output=True):self._stop_output('text_only')
                    return
            waiting=self.service.interview_waiting()
            if self._worker_proc is not None and not self._held and waiting!=self._armed:
                self._hold()  # An interview began or ended without a message.
            if self._worker_proc is not None and self._held:
                self._drain_held()
                if self._worker_proc is not None:
                    if waiting and self._muted:self._cancel_interview('Replies muted.');return
                    self._open(native,waiting);return
            if self._worker_proc is not None:
                for event in self._worker_proc.read():
                    if event.get('n',self._window)!=self._window:continue  # From a window closed since.
                    if event.get('event')=='question':
                        LOG.info('radio voice heard %r (confidence %s, %s)',event.get('text'),event.get('confidence'),
                                 'interview answer' if self._armed else 'wake request')
                        self._hold()
                        current=self.service.refresh(force=True)
                        if (self._closed or self._control_changed or self._paused
                                or current['epoch']!=state['epoch']):
                            if self._armed:self._cancel_interview('Listening paused.')
                            return
                        try:
                            text=event.get('text')
                            if isinstance(text,str):text=setup_voice.strip_wake(text.strip())
                            if self._armed and self.service.interview_waiting():
                                # An interview answer never reaches coaching or the question router.
                                try:self.service.interview_answer(text,self._binding)
                                except access.RadioError:self._cancel_interview('Radio unavailable.');raise
                            # A setup command such as "Training" never reaches the coaching vocabulary.
                            elif (setup_voice.plan(text) is not None or setup_voice.interview_start(text)
                                    or setup_voice.setup_command(text) is not None
                                    or not self._coaching(text,signature)):
                                self._question(text)
                        except (access.RadioError, coaching.calibration.CoachError):self._set('error','question_rejected')
                        else:self._set('responding')
                        return
                    if event.get('event')=='woke':
                        self._heartbeat=self.clock();self._set('transcribing');self._cue();continue
                    if event.get('event') in ('heartbeat','listening','transcribing'):
                        self._heartbeat=self.clock()
                        if event['event']!='heartbeat':self._set(event['event'])
                        if event['event']=='listening':
                            self._lost=None
                            if self._armed:self._cue()
                    elif event.get('event')=='error':
                        if event.get('code')=='transcription_uncertain':
                            LOG.info('radio voice unsure, heard %r (confidence %s, %s)',event.get('heard'),
                                     event.get('confidence'),'interview answer' if self._armed else 'wake request')
                            if self._unclear(event):return
                        if event.get('code')=='utterance_timeout':
                            self._hold()
                            if not self._armed:
                                LOG.info('radio voice woke, but no question followed')
                                return
                            # Silence after an interview question: repeat it once, then end.
                            try:self.service.interview_timeout(self._binding)
                            except access.RadioError:self._cancel_interview('Radio unavailable.');self._set('error','question_rejected')
                            return
                        if self._armed:self._cancel_interview('Voice unavailable.')
                        self._lost_capture(event.get('code'));self._retry_at=self.clock()+5
                        self._set('error',event.get('code') if event.get('code') in (
                            'microphone_unavailable','model_unavailable','transcription_failed','transcription_uncertain',
                            'transcription_unconfigured','utterance_timeout') else 'worker_failed');return
                budget=8 if self._phase=='transcribing' else 20
                if self._worker_proc.poll() is not None or self.clock()-self._heartbeat>budget:
                    code='transcription_timed_out' if self._phase=='transcribing' else 'worker_failed'
                    if self._armed:self._cancel_interview('Voice unavailable.')
                    self._lost_capture(code);self._retry_at=self.clock()+5;self._set('error',code)
                return
            if self.clock()<max(self._retry_at,self._settle):return
            if not self.ready():self._set('error','models_unavailable');return
            body=self._capture_body(voice,native)
            if body is None:self._set('error','microphone_unavailable');return
            if not self._current(signature):return
            with self._lock:
                if self._closed or self._control_changed or self._paused:return
            # Muted replies give no signal that the microphone opens.
            if waiting and self._muted:self._cancel_interview('Replies muted.');return
            try:self._worker_proc=self.worker_factory(body)
            except (OSError,ValueError):
                self._retry_at=self.clock()+5;self._set('error','worker_failed');return
            if not self._current(signature):
                self._end_capture('state changed during the start');return
            self._heartbeat=self.clock();self._open(native,waiting)

    def fail_closed(self):
        with self._work_lock:
            with self._lock:self._enabled=False
            failed=False
            for stop in (self._stop_capture,lambda:self._stop_output('failed')):
                try:stop()
                except (OSError,ValueError,TypeError):failed=True
            self._set('error','cleanup_failed' if failed else 'native_unavailable')

    def start(self):
        with self._lock:
            if self._thread is not None or self._closed:return
            def run():
                while not self._stop.is_set():
                    try:self.step()
                    except (OSError,ValueError,TypeError):
                        # Lost consent must stop capture/output. Failed termination
                        # retains its ownership reference and never grants a new slot.
                        self.fail_closed()
                        self._stop.wait(5)
                    self._stop.wait(.1)
            self._thread=threading.Thread(target=run,name='radio-native',daemon=True);self._thread.start()

    def close(self):
        self._stop.set()
        with self._lock:
            self._closed=True;self._enabled=False;self._set('disabled')
        with self._work_lock:
            error=None
            for stop in (self._stop_capture,lambda:self._stop_output('text_only')):
                try:stop()
                except (OSError,ValueError,TypeError) as exc:error=error or exc
            if error is not None:raise error
        if self._thread is not None:self._thread.join(2)
