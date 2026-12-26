"""Private native capture worker. All microphone PCM is volatile and bounded."""
import collections
import json
import queue
import shutil
import subprocess
import sys
import threading
import time

import logsetup
import driver_radio_recognition as recognition
import driver_radio_setup_voice as setup_voice
from driver_radio_voice_config import PHRASES


FIELDS={'version','platform','microphone','language','wake','stt','paths','whisper_exe','whisper_model','google_key'}
# An interview answer window (#1088): seconds without a wake word, or None for wake-gated capture.
MAX_LISTEN_S=10
# These end one window; the capture itself goes on.
WINDOW_ERRORS=('utterance_timeout','transcription_uncertain')
# How long a question may take to follow its wake phrase.
WAKE_LISTEN_S=5


def validate(body):
    if (not isinstance(body,dict) or set(body)!=FIELDS or type(body['version']) is not int or body['version']!=1
            or body['language'] not in ('en','de') or body['wake'] not in PHRASES
            or body['stt'] not in ('vosk','whisper','google')
            or not isinstance(body['paths'],dict) or set(body['paths'])!={'library','en','de'}
            or any(not isinstance(v,str) or not v or len(v)>4096 or any(ord(c)<32 for c in v) for v in body['paths'].values())
            or any(not isinstance(body[k],str) or len(body[k])>4096 or any(ord(c)<32 for c in body[k])
                   for k in ('whisper_exe','whisper_model','google_key'))):
        raise ValueError('invalid_request')
    recognition.capture_args(body['platform'],body['microphone'])
    return body


def validate_command(body):
    """{'hold': True} closes the window; {'n','listen_s','grammar'} opens window number n."""
    if body=={'hold':True} and body['hold'] is True:return body
    if (not isinstance(body,dict) or set(body)!={'n','listen_s','grammar'} or type(body['n']) is not int
            or body['listen_s'] is not None and (type(body['listen_s']) not in (int,float)
                                                 or not 1<=body['listen_s']<=MAX_LISTEN_S)
            # An answer window may limit Vosk to the answer vocabulary (#1101).
            or body['grammar'] is not None and (body['listen_s'] is None or not isinstance(body['grammar'],list)
                                                or not 0<len(body['grammar'])<=1000
                                                or any(not isinstance(w,str) or not 0<len(w)<=40 or not w.isalpha()
                                                       or w!=w.lower() for w in body['grammar']))):
        raise ValueError('invalid_request')
    return body


def read_commands(stream,commands):
    """Queue the supervisor's commands; its end or a bad line queues None."""
    try:
        while line:=stream.readline(16385):
            if len(line)>16384:break
            commands.put(validate_command(json.loads(line)))
    except (OSError,ValueError,RecursionError):pass  # Reported as the end below.
    commands.put(None)


def emit(event,**fields):
    sys.stdout.write(json.dumps(dict(event=event,**fields),ensure_ascii=True)+'\n');sys.stdout.flush()


class Window:
    """One request: wake-gated, or the wake-free answer to a question (listen_s)."""
    def __init__(self,body,command,wake,transcriber,held):
        self.body,self.wake,self.transcriber=body,wake,transcriber
        self.n,listen_s=command['n'],command['listen_s'];self.phrase=PHRASES[body['wake']]
        if listen_s is None:wake.renew()
        if transcriber:transcriber.renew(command['grammar'])
        # Vosk follows the driver live; the other transcribers need one finished utterance.
        self.answer=recognition.Answer(transcriber,listen_s) if listen_s and transcriber else None
        if self.answer:
            for pcm in held:self.answer.hold(pcm)
        self.recent=collections.deque(maxlen=recognition.PRE_ROLL//2560)
        self.capture=recognition.Utterance(listen_s=listen_s)

    def feed(self,pcm):
        """None while listening, then (text, confidence)."""
        if self.answer is None and self.transcriber:
            self.recent.append(pcm)
            if not self.wake.wake(pcm,self.phrase):return None
            # "Hey Jeff" and the question may come with a pause between them.
            self.answer=recognition.Answer(self.transcriber,WAKE_LISTEN_S,setup_voice.wake_only)
            for pcm in self.recent:self.answer.hold(pcm,recognition.PRE_ROLL)
            pcm=b'';emit('woke',n=self.n)
        if self.answer:return self.answer.feed(pcm)
        woke=not self.capture.active and self.wake.wake(pcm,self.phrase)
        if woke:emit('woke',n=self.n)
        utterance=self.capture.feed(pcm,woke)
        if utterance is None:return None
        if not utterance:raise ValueError('utterance_timeout')
        emit('transcribing',n=self.n);body=self.body
        if body['stt']=='whisper':
            return recognition.whisper_transcribe(utterance,body['language'],body['whisper_exe'],body['whisper_model']),None
        return recognition.google_transcribe(utterance,body['language'],body['google_key']),None


def run(body,stream):
    """Capture until *stream* ends; its commands open and close the windows. Outside a
    window all audio is dropped except the last moment, for an answer given right away."""
    body=validate(body);proc=None;wake=None;transcriber=None
    try:
        paths=body['paths']
        wake=recognition.Vosk(paths['library'],paths['en'],phrase=PHRASES[body['wake']])
        if body['stt']=='vosk':transcriber=recognition.Vosk(paths['library'],paths[body['language']])
        if body['stt']=='whisper' and (not body['whisper_exe'] or not body['whisper_model']):
            raise ValueError('transcription_unconfigured')
        if body['stt']=='google' and not body['google_key']:raise ValueError('transcription_unconfigured')
        exe=shutil.which('ffmpeg')
        if not exe:raise ValueError('microphone_unavailable')
        # Inherit the supervisor's owned group/Job Object, never create an escape.
        proc=subprocess.Popen([exe,*recognition.capture_args(body['platform'],body['microphone'])],
                              stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        commands=queue.Queue()
        threading.Thread(target=read_commands,args=(stream,commands),daemon=True).start()
        held=collections.deque(maxlen=recognition.HELD_ROLL//2560+1);window=None;heartbeat=time.monotonic()
        while pcm:=proc.stdout.read(2560):
            if time.monotonic()-heartbeat>=1:emit('heartbeat');heartbeat=time.monotonic()
            while not commands.empty():
                command=commands.get()
                if command is None:return
                window=None
                if 'hold' not in command:
                    window=Window(body,command,wake,transcriber,held)
                    # Sound arrives and the window is open: only now may the driver be told so.
                    emit('listening',n=window.n)
            if window is None:held.append(pcm);continue
            try:heard=window.feed(pcm)
            except ValueError as exc:
                if str(exc) not in WINDOW_ERRORS:raise
                fail(exc,n=window.n)
            else:
                if heard is None:continue
                emit('question',text=heard[0],confidence=heard[1],n=window.n)
            window=None;held.clear()
        raise ValueError('microphone_unavailable')
    finally:
        if proc is not None:
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=2)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=2)
            proc.stdout.close()
        if transcriber is not None:transcriber.close()
        if wake is not None:wake.close()


def fail(exc,**fields):
    code=str(exc) if type(exc) in (ValueError,recognition.Uncertain) else 'transcription_failed'
    if code not in ('microphone_unavailable','model_unavailable','transcription_failed','transcription_uncertain',
                    'transcription_unconfigured','utterance_timeout','invalid_request'):
        code='native_unavailable'
    if isinstance(exc,recognition.Uncertain):fields.update(heard=exc.heard,confidence=round(exc.confidence,2))
    emit('error',code=code,**fields)


def main():
    logsetup.harden_stdio()
    try:
        # Unbuffered: a thread blocked in a buffered stdin would break the interpreter's exit.
        with open(sys.stdin.fileno(),'rb',buffering=0,closefd=False) as stream:
            raw=stream.readline(16385)
            if len(raw)>16384:raise ValueError('invalid_request')
            run(json.loads(raw),stream)
    except Exception as exc:fail(exc)
    return 0


if __name__=='__main__':raise SystemExit(main())
