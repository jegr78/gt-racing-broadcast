"""Local prepared wake recognition and bounded post-wake transcription adapters."""
import base64
import collections
import ctypes
import io
import json
import math
import os
import struct
import threading
import wave
from pathlib import Path

import ai_agents
import ai_jobs
import http_util
from driver_radio_process import run_process,temporary_directory
from driver_radio_voice_config import PHRASES

PCM_MAX=16*32000
PRE_ROLL=2*32000
CONFIDENCE_MIN=.65
# With only the wake phrase to choose from, Vosk takes "he just" for "hey jeff". The name
# alone and "chef" are left out: the driver's own call is often heard as those.
WAKE_DECOYS=(*'''he she they we you i it just gets get has had have is was the a to say see hey his him her'''.split(),
    'he just','they just','hey just','she just','he gets','they get','he has','he had','i have to say','hey there',
    'he said','they said','and he','he is')
# An answer begun inside the window may end this much later.
ANSWER_GRACE_S=2
# The end of a held capture that still counts: an answer given on the closing signal.
HELD_ROLL=16000


def capture_args(platform,microphone):
    if not isinstance(microphone,str) or not microphone or len(microphone)>256 or any(ord(c)<32 for c in microphone):
        raise ValueError('microphone_unavailable')
    if platform.startswith('win'):source=['-f','dshow','-i','audio='+microphone]
    elif platform=='darwin':source=['-f','avfoundation','-i',':'+microphone]
    elif platform.startswith('linux'):source=['-f','pulse','-i',microphone]
    else:raise ValueError('microphone_unavailable')
    return ['-hide_banner','-loglevel','error','-nostdin',*source,'-vn','-ac','1','-ar','16000','-f','s16le','pipe:1']


class Utterance:
    def __init__(self,listen_s=None):
        self.buffer=bytearray();self.active=False;self.quiet=0;self.after=0
        # Armed (#1088): an interview answer needs no wake word, but must start within listen_s.
        self.window=int(listen_s*32000) if listen_s else None;self.spoke=self.window is None
        if self.window:self.active=True
    def feed(self,pcm,woke):
        if not isinstance(pcm,bytes) or len(pcm)%2 or len(pcm)>4096:raise ValueError('Invalid PCM chunk')
        self.buffer.extend(pcm)
        if not self.active:
            del self.buffer[:-PRE_ROLL]
            if not woke:return None
            self.active=True;self.after=0;self.quiet=0
        self.after+=len(pcm)
        samples=struct.unpack('<'+'h'*(len(pcm)//2),pcm)
        rms=math.sqrt(sum(v*v for v in samples)/max(1,len(samples)))
        self.quiet=self.quiet+len(pcm) if rms<200 else 0
        if not self.spoke:
            if rms<200:
                del self.buffer[:-PRE_ROLL]
                if self.after>=self.window:
                    self.buffer.clear();self.active=False;return b''
                return None
            self.spoke=True
        if len(self.buffer)>PCM_MAX:
            self.buffer.clear();self.active=False;return b''
        if self.after>=16000 and self.quiet>=25600:
            result=bytes(self.buffer);self.buffer.clear();self.active=False;return result
        return None


class Answer:
    """One window of *listen_s* seconds, recognised while the driver speaks (#1660). Noise in
    which *recogniser* hears no word never ends it, nor does text that is *unfinished*."""
    def __init__(self,recogniser,listen_s,unfinished=lambda text:False):
        self.recogniser=recogniser;self.unfinished=unfinished;self.left=int(listen_s*32000);self.unsure=None;self.held=collections.deque()

    def hold(self,pcm,limit=HELD_ROLL):
        """Audio from before the window opens: only its last *limit* bytes are kept."""
        self.held.append(pcm)
        while sum(map(len,self.held))-len(self.held[0])>=limit:self.held.popleft()

    def feed(self,pcm):
        """None while listening, then (text, confidence). Raises Uncertain when words were heard
        but none clearly, ValueError('utterance_timeout') when there were none."""
        while self.held:
            answer=self._words(self.recogniser.stream(self.held.popleft()))
            if answer:return answer
        self.left-=len(pcm)
        words=self.recogniser.stream(pcm) if pcm else None
        if words is None and self.left<=0 and (not self.recogniser.speaking() or self.left<=-ANSWER_GRACE_S*32000):
            words=self.recogniser.finish()
        answer=self._words(words)
        if answer:return answer
        if words is None or self.left>0:return None
        if self.unsure:raise Uncertain(*self.unsure)
        raise ValueError('utterance_timeout')

    def _words(self,words):
        if not words:return None
        heard,confidence=words
        if confidence>=CONFIDENCE_MIN and not self.unfinished(heard):return clean_text(heard),confidence
        self.unsure=words
        return None


def wav_bytes(pcm):
    if not isinstance(pcm,bytes) or not 0<len(pcm)<=PCM_MAX or len(pcm)%2:raise ValueError('Invalid utterance')
    out=io.BytesIO()
    with wave.open(out,'wb') as wav:
        wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(16000);wav.writeframes(pcm)
    return out.getvalue()


class Uncertain(ValueError):
    """transcription_uncertain, with the words the recogniser heard and its confidence."""
    def __init__(self,heard='',confidence=0.0):
        super().__init__('transcription_uncertain');self.heard,self.confidence=heard,confidence


class Vosk:
    def __init__(self,library,model,phrase=None,words=None):
        """*phrase* makes a wake spotter; *words* limits transcription to that vocabulary."""
        self.model=None;self.rec=None;self._dll=None;self.confidence=0.0;self.phrase=phrase
        if os.name=='nt':self._dll=os.add_dll_directory(str(Path(library).parent.resolve()))
        self.lib=ctypes.CDLL(str(library))
        for name,args,result in (
            ('vosk_set_log_level',[ctypes.c_int],None),
            ('vosk_model_new',[ctypes.c_char_p],ctypes.c_void_p),
            ('vosk_model_free',[ctypes.c_void_p],None),
            ('vosk_model_find_word',[ctypes.c_void_p,ctypes.c_char_p],ctypes.c_int),
            ('vosk_recognizer_new',[ctypes.c_void_p,ctypes.c_float],ctypes.c_void_p),
            ('vosk_recognizer_new_grm',[ctypes.c_void_p,ctypes.c_float,ctypes.c_char_p],ctypes.c_void_p),
            ('vosk_recognizer_accept_waveform',[ctypes.c_void_p,ctypes.c_char_p,ctypes.c_int],ctypes.c_int),
            ('vosk_recognizer_set_words',[ctypes.c_void_p,ctypes.c_int],None),
            ('vosk_recognizer_partial_result',[ctypes.c_void_p],ctypes.c_char_p),
            ('vosk_recognizer_result',[ctypes.c_void_p],ctypes.c_char_p),
            ('vosk_recognizer_final_result',[ctypes.c_void_p],ctypes.c_char_p),
            ('vosk_recognizer_free',[ctypes.c_void_p],None)):
            fn=getattr(self.lib,name);fn.argtypes=args;fn.restype=result
        self.lib.vosk_set_log_level(-1)
        self.model=self.lib.vosk_model_new(str(model).encode())
        try:
            if not self.model:raise ValueError('model_unavailable')
            self.renew(words)
        except Exception:self.close();raise

    def renew(self,words=None):
        """Start over without a trace of earlier audio, on the model that is already loaded."""
        if self.rec:self.lib.vosk_recognizer_free(self.rec);self.rec=None
        phrase=self.phrase
        if words is not None:
            # A word the model lacks would make Vosk reject the whole grammar.
            known=[w for w in words if self.lib.vosk_model_find_word(self.model,w.encode())>=0]
            if not known:raise ValueError('model_unavailable')
            self.rec=self.lib.vosk_recognizer_new_grm(self.model,16000,json.dumps([*known,'[unk]']).encode())
        elif phrase is None:self.rec=self.lib.vosk_recognizer_new(self.model,16000)
        else:
            if phrase not in PHRASES.values() or any(self.lib.vosk_model_find_word(self.model,w.encode())<0 for w in phrase.split()):
                raise ValueError('model_unavailable')
            decoys=[d for d in WAKE_DECOYS if all(self.lib.vosk_model_find_word(self.model,w.encode())>=0 for w in d.split())]
            self.rec=self.lib.vosk_recognizer_new_grm(self.model,16000,json.dumps([phrase,*decoys,'[unk]']).encode())
        if not self.rec:raise ValueError('model_unavailable')
        self.lib.vosk_recognizer_set_words(self.rec,1)

    def wake(self,pcm,phrase):
        final=self.lib.vosk_recognizer_accept_waveform(self.rec,pcm,len(pcm))
        raw=(self.lib.vosk_recognizer_result(self.rec) if final else self.lib.vosk_recognizer_partial_result(self.rec))
        doc=json.loads(raw)
        return (' '+phrase+' ') in (' '+(doc.get('text') or doc.get('partial') or '')+' ')

    @staticmethod
    def _heard(parts):
        """(words, mean confidence); a grammar recogniser marks out-of-vocabulary speech as [unk]."""
        words=[word for part in parts for word in part.get('result',[]) if word.get('word')!='[unk]']
        return (' '.join(str(w.get('word','')) for w in words)[:400],
                sum(w.get('conf',0) for w in words)/len(words) if words else 0.0)

    def stream(self,pcm):
        """None while an utterance runs; at its end its (words, confidence), or () without a word."""
        if not self.lib.vosk_recognizer_accept_waveform(self.rec,pcm,len(pcm)):return None
        heard=self._heard([json.loads(self.lib.vosk_recognizer_result(self.rec))])
        return heard if heard[0] else ()

    def finish(self):
        heard=self._heard([json.loads(self.lib.vosk_recognizer_final_result(self.rec))])
        return heard if heard[0] else ()

    def speaking(self):
        """Whether the running utterance holds a known word."""
        partial=json.loads(self.lib.vosk_recognizer_partial_result(self.rec)).get('partial') or ''
        return any(word!='[unk]' for word in partial.split())

    def transcribe(self,pcm):
        wav_bytes(pcm)
        parts=[]
        for at in range(0,len(pcm),2560):
            chunk=pcm[at:at+2560]
            if self.lib.vosk_recognizer_accept_waveform(self.rec,chunk,len(chunk)):
                parts.append(json.loads(self.lib.vosk_recognizer_result(self.rec)))
        parts.append(json.loads(self.lib.vosk_recognizer_final_result(self.rec)))
        heard,self.confidence=self._heard(parts)
        if not heard or self.confidence<CONFIDENCE_MIN:raise Uncertain(heard,self.confidence)
        return clean_text(heard)

    def close(self):
        if self.rec:self.lib.vosk_recognizer_free(self.rec);self.rec=None
        if self.model:self.lib.vosk_model_free(self.model);self.model=None
        if self._dll is not None:self._dll.close();self._dll=None


def clean_text(text):
    if not isinstance(text,str) or not text.strip() or len(text)>400 or any(ord(c)<32 for c in text):
        raise ValueError('transcription_uncertain')
    return text.strip()


def whisper_transcribe(pcm,language,executable,model,process=run_process):
    if language not in ('en','de') or not executable or not model:raise ValueError('transcription_unconfigured')
    payload=wav_bytes(pcm)
    # Private PCM is passed through stdin and is never written into scratch.
    with temporary_directory(prefix='racecast-radio-stt-') as scratch:
        invocation=ai_agents.Invocation([executable,'-m',model,'-f','-','-of','result','-l',language,'-t','2','-np','-nt'],scratch,'',8,'speech')
        raw=process(invocation,payload,threading.Event(),8,ai_jobs.execution_env(os.environ),
                    output_limit=4096,input_limit=PCM_MAX+128,inherit_tree=True)
    return clean_text(raw.decode('utf8','replace').strip())


def google_transcribe(pcm,language,key,open_url=http_util.open_url):
    wav_bytes(pcm)
    if language not in ('en','de') or not isinstance(key,str) or not key or len(key)>256 or any(ord(c)<32 for c in key):
        raise ValueError('transcription_unconfigured')
    body={'config':{'encoding':'LINEAR16','sampleRateHertz':16000,'languageCode':'en-US' if language=='en' else 'de-DE'},
          'audio':{'content':base64.b64encode(pcm).decode()}}
    with open_url('https://speech.googleapis.com/v1/speech:recognize',data=json.dumps(body).encode(),method='POST',
                  headers={'Content-Type':'application/json','X-Goog-Api-Key':key},timeout=8,allow_redirects=False) as reply:
        raw=reply.read(65537)
    if len(raw)>65536:raise ValueError('transcription_failed')
    doc=json.loads(raw)
    parts=[row['alternatives'][0] for row in doc.get('results',[]) if row.get('alternatives')]
    if not parts or any(part.get('confidence',0)<.65 for part in parts):raise ValueError('transcription_uncertain')
    return clean_text(' '.join(part['transcript'] for part in parts))
