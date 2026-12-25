"""Private native capture worker. All microphone PCM is volatile and bounded."""
import collections
import json
import shutil
import subprocess
import sys
import threading
import time

import logsetup
import driver_radio_recognition as recognition
import driver_radio_setup_voice as setup_voice
from driver_radio_voice_config import PHRASES


FIELDS={'version','platform','microphone','language','wake','stt','paths','whisper_exe','whisper_model','google_key','listen_s','hold',
        'grammar'}
# An interview answer window (#1088): seconds without a wake word, or None for wake-gated capture.
MAX_LISTEN_S=10
# How long a question may take to follow its wake phrase.
WAKE_LISTEN_S=5


def validate(body):
    if (not isinstance(body,dict) or set(body)!=FIELDS or type(body['version']) is not int or body['version']!=1
            or body['language'] not in ('en','de') or body['wake'] not in PHRASES
            or body['stt'] not in ('vosk','whisper','google')
            or not isinstance(body['paths'],dict) or set(body['paths'])!={'library','en','de'}
            or any(not isinstance(v,str) or not v or len(v)>4096 or any(ord(c)<32 for c in v) for v in body['paths'].values())
            or any(not isinstance(body[k],str) or len(body[k])>4096 or any(ord(c)<32 for c in body[k])
                   for k in ('whisper_exe','whisper_model','google_key'))
            or body['listen_s'] is not None and (type(body['listen_s']) not in (int,float)
                                                 or not 1<=body['listen_s']<=MAX_LISTEN_S)
            or type(body['hold']) is not bool
            # An answer window may limit Vosk to the answer vocabulary (#1101).
            or body['grammar'] is not None and (body['listen_s'] is None or not isinstance(body['grammar'],list)
                                                or not 0<len(body['grammar'])<=1000
                                                or any(not isinstance(w,str) or not 0<len(w)<=40 or not w.isalpha()
                                                       or w!=w.lower() for w in body['grammar']))):
        raise ValueError('invalid_request')
    recognition.capture_args(body['platform'],body['microphone'])
    return body


def wait_for_release(stream,released):
    """Set *released* when the supervisor writes the release line (#1095). EOF or any
    other line leaves the capture held until the supervisor stops it."""
    try:line=stream.readline(16)
    except (OSError,ValueError):return
    if line.strip()==b'go':released.set()


def emit(event,**fields):
    sys.stdout.write(json.dumps(dict(event=event,**fields),ensure_ascii=True)+'\n');sys.stdout.flush()


def run(body):
    body=validate(body);proc=None;wake=None;transcriber=None
    try:
        paths=body['paths'];phrase=PHRASES[body['wake']]
        wake=recognition.Vosk(paths['library'],paths['en'],phrase=phrase)
        if body['stt']=='vosk':
            transcriber=recognition.Vosk(paths['library'],paths[body['language']],words=body['grammar'])
        if body['stt']=='whisper' and (not body['whisper_exe'] or not body['whisper_model']):
            raise ValueError('transcription_unconfigured')
        if body['stt']=='google' and not body['google_key']:raise ValueError('transcription_unconfigured')
        exe=shutil.which('ffmpeg')
        if not exe:raise ValueError('microphone_unavailable')
        # Inherit the supervisor's owned group/Job Object, never create an escape.
        proc=subprocess.Popen([exe,*recognition.capture_args(body['platform'],body['microphone'])],
                              stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        released=threading.Event()
        if body['hold']:
            # Models and microphone are ready while the question still plays; its audio is
            # dropped until the supervisor releases the window at the question's end.
            threading.Thread(target=wait_for_release,args=(sys.stdin.buffer,released),daemon=True).start()
        else:released.set()
        # Vosk follows the driver live; the other transcribers need one finished utterance.
        answer=recognition.Answer(transcriber,body['listen_s']) if body['listen_s'] and transcriber else None
        recent=collections.deque(maxlen=recognition.PRE_ROLL//2560)
        capture=recognition.Utterance(listen_s=body['listen_s']);heartbeat=time.monotonic();emit('listening')
        while pcm:=proc.stdout.read(2560):
            if time.monotonic()-heartbeat>=1:emit('heartbeat');heartbeat=time.monotonic()
            if not released.is_set():
                if answer:answer.hold(pcm)
                continue
            if answer is None and transcriber:
                recent.append(pcm)
                if not wake.wake(pcm,phrase):continue
                # "Hey Jeff" and the question may come with a pause between them.
                answer=recognition.Answer(transcriber,WAKE_LISTEN_S,setup_voice.wake_only)
                for pcm in recent:answer.hold(pcm,recognition.PRE_ROLL)
                pcm=b'';emit('woke')
            if answer:
                heard=answer.feed(pcm)
                if heard is None:continue
                emit('question',text=heard[0],confidence=heard[1]);return
            woke=not capture.active and wake.wake(pcm,phrase)
            if woke:emit('woke')
            utterance=capture.feed(pcm,woke)
            if utterance is None:continue
            if not utterance:raise ValueError('utterance_timeout')
            emit('transcribing')
            confidence=None
            if body['stt']=='vosk':text=transcriber.transcribe(utterance);confidence=transcriber.confidence
            elif body['stt']=='whisper':text=recognition.whisper_transcribe(utterance,body['language'],body['whisper_exe'],body['whisper_model'])
            else:text=recognition.google_transcribe(utterance,body['language'],body['google_key'])
            emit('question',text=text,confidence=confidence);return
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


def main():
    logsetup.harden_stdio()
    try:
        raw=sys.stdin.buffer.readline(16385)
        if len(raw)>16384:raise ValueError('invalid_request')
        run(json.loads(raw))
    except Exception as exc:
        code=str(exc) if type(exc) in (ValueError,recognition.Uncertain) else 'transcription_failed'
        if code not in ('microphone_unavailable','model_unavailable','transcription_failed','transcription_uncertain',
                        'transcription_unconfigured','utterance_timeout','invalid_request'):
            code='native_unavailable'
        if isinstance(exc,recognition.Uncertain):
            emit('error',code=code,heard=exc.heard,confidence=round(exc.confidence,2))
        else:emit('error',code=code)
    return 0


if __name__=='__main__':raise SystemExit(main())
