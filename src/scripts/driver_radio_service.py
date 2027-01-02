"""Relay-owned bounded radio messages and one acknowledged native playback slot."""

import collections
import copy
import logging
import math
import threading
import time
import uuid
from dataclasses import dataclass

import driver_radio_access as access
import driver_radio_assessment as assessment
import driver_radio_questions as questions
import driver_radio_recording as radio_recording
import driver_radio_setup_voice as setup_voice
import race_setups
from driver_radio_providers import ACK_TEXT, ANSWER_PREFIX, LIVE_ANSWER_MAX_CHARS, LIVE_ANSWER_MAX_S

LOG = logging.getLogger('racecast.relay.radio')

HISTORY_MAX = 32
QUEUE_MAX = 4
ROUTINE_TTL = 30
PLAYBACK_MAX_S = 60  # longer than any answer: only a player that hangs reaches it
URGENT_TTL = 15
PACE_COOLDOWN = 60
TEXT_STATES = ('queued','playing','text_only','spoken','failed')
# With speech on, a message's text waits for its audio, at most this long: the 8 s
# synthesis budget plus the start of playback. A failed or slow voice never hides text.
AUDIO_HOLD_S = 10.0
# Wake-free answer windows per interview: every question asked at most twice (#1088).
INTERVIEW_MAX_WINDOWS = 12
# GT7 reports the new race position about a second after the lap line, so a lap
# message waits this long and then reads the position.
LAP_POSITION_SETTLE_S = 2.0
# While a race loads, its position and length can appear just before GT7 starts the session.
START_SETTLE_S = 2.0
START_SPAN_SLACK_S = 1.0  # the grid and the first crossing are each read up to half a second late
AFTER_LINE_WAIT_S = 1.5  # a lap status waits this much longer for GT7's auto drive to settle the finish
LAP_STATUS_LEFT = .9  # with more than this of a lap to go, its status is still coming
# A position change within a lap is called once it holds this long, and at most once
# per cooldown after the previous position or lap call.
POSITION_SETTLE_S = 3.0
POSITION_COOLDOWN = 15.0
# The status after a pit stop, or its interview, starts this long after the pit exit (#1660).
AFTER_STOP_S = 5.0
# How long one question after a stop waits: for a tap in the panel, or for a spoken answer
# whose window only opens after the question was synthesised and played.
PIT_ANSWER_S = 15.0
PIT_VOICE_ANSWER_S = 40.0
TIME_MARKS_MIN = (30, 15, 10, 5)   # besides every full hour
TIME_JUMP_S = 30

PIT_QUESTION = 'Which compound?'
PIT_OPTIONS = [*((code, name[0].upper()+name[1:]) for code, name in assessment.COMPOUND_NAMES.items()), ('unknown', "Don't know")]
# A message leaves the HUD in these states even before it expires.
FINAL_OPTIONS = [('yes', 'Yes, final lap'), ('no', 'No, not yet')]
HUD_GONE = ('superseded','cancelled','expired')


def _evidence(result):
    evidence={k:result[k] for k in ('fuel','pace','tyres','uncertainties')}
    if 'laps' in result:evidence['laps']=result['laps']
    return evidence


@dataclass
class Ticket:
    id: str
    message: dict
    cancelled: threading.Event
    deadline: float


def _time_text(left_s):
    hours, minutes = divmod(max(1, round(left_s/60)), 60)
    parts = [f'{n} {unit}{"" if n == 1 else "s"}' for n, unit in ((hours, 'hour'), (minutes, 'minute')) if n]
    return ' '.join(parts)+' to go.'


class Service:
    def __init__(self, settings, session, source, clock=time.monotonic, wall=time.time, recording=None):
        self.settings, self.session, self.source = settings, session, source
        self.recording = recording  # driver_radio_recording.Link, or None without telemetry recording
        self.clock, self.wall = clock, wall
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread = None
        self._closed = False
        self._key = None
        self._signature = None
        self._read_at = float('-inf')
        self._epoch = uuid.uuid4().hex
        self._revision = 0
        self._messages = collections.OrderedDict()
        self._queue = []
        self._audio = {}
        self._ticket = None
        self._time_seen = self._time_due = None  # (race minutes, seconds left) last read; a mark is due
        self._entered = None      # the declared minutes, and where race clock and lap stood then
        self._assessment = None
        self._binding = None
        self._live = False
        self._enabled = False
        self._features = dict.fromkeys(access.FEATURES, False)
        self._fuel_level = 0
        self._previous_fuel = None
        self._refuel_total = 0
        self._voice_enabled = False
        self._lap_updates = False
        self._race_reports = False
        self._start_position = None
        self._start_seen = False
        self._start_reported, self._start_due = False, None
        self._start_span = None  # (session, first position at lap counter 0, seconds to the first crossing)
        self._gridless = False  # the last read showed no position at lap counter 0 yet
        self._finish_open = None  # (lap id, assessment) of a crossing that may have ended a race on time
        self._finish_said = False
        self._final = None  # the driver's answer in a race on time: (race lap, whether it is the final lap)
        self._final_due = None  # the lap id whose "Final lap?" is still to ask
        self._stop_closing = False
        self._lap_due = None
        self._lap_at = None  # when the lap of the next lap status was first seen
        self._lap_seen, self._lap_key = False, None
        self._rank_said, self._rank_seen, self._rank_at = None, None, float('-inf')
        self._speech_enabled = False
        self._audio_output = False
        self._pace_at = float('-inf')
        self._pace_key = None
        self._conversation = collections.deque(maxlen=4)
        self._coach_cancel = threading.Event()
        self._voice_declared = None
        self._interview = None  # the running session interview (#1088): step, repeated, readbacks
        self._setup_question = False
        self._asked = None  # the session already asked to confirm its setup (#1667)
        self._noted = None  # the session and setup last written to the recording context
        self._pit_interview = False
        self._pit_reset(None)
        self._recording_session = None  # the recording's session number, for the journal

    def start(self):
        with self._lock:
            if self._closed or self._thread is not None:
                return
            self._thread = threading.Thread(target=self._run, name='driver-radio', daemon=True)
            self._thread.start()

    def _run(self):
        while not self._stop.is_set():
            try:
                self.refresh(force=True)
            except (access.RadioError, OSError, ValueError, TypeError):
                with self._lock:
                    self._invalidate()
            self._stop.wait(.25)

    def _cancel(self, keep=None):
        """Drop all unspoken output, except the message *keep*."""
        for mid, message in self._messages.items():
            if mid != keep and message['state'] in ('queued', 'playing'):
                message['state'] = 'cancelled'
                self._audio.pop(mid, None)
        self._queue.clear()
        if self._ticket is not None and self._ticket.message['id'] != keep:
            self._ticket.cancelled.set()
        self._revision += 1

    def _being_spoken(self):
        """The id of the answer the driver hears right now, or None. A question of an
        interview is none: without telemetry its answer cannot be booked."""
        ticket = self._ticket
        message = self._messages.get(ticket.message['id']) if ticket is not None else None
        return (message['id'] if message is not None and message['state'] == 'playing'
                and message.get('_audio_started') and message['kind'] != 'coach'
                and message['preset'] != 'interview' else None)

    def _audible(self, message_id):
        """Output needs live telemetry; an answer being spoken also ends in a paused game."""
        return not self._closed and (self._live or message_id == self._being_spoken())

    def _invalidate(self):
        self._interview = None
        # What the driver already saw stays in the list as history; the rest is dropped.
        seen = [mid for mid, m in self._messages.items()
                if m['state'] != 'cancelled' and m['kind'] != 'refusal' and not self._text_held(m)]
        self._cancel()
        self._messages = collections.OrderedDict((mid, self._messages[mid]) for mid in seen)
        for message in self._messages.values():
            message['state'] = 'superseded'
        self._conversation.clear()
        self._assessment = None
        self._signature = None
        self._epoch = uuid.uuid4().hex
        self._fuel_level, self._previous_fuel, self._refuel_total = 0, None, 0
        self._pace_key, self._pace_at = None, float('-inf')
        self._lap_seen, self._lap_key = False, None
        self._start_position = None
        self._start_seen = False
        self._start_reported, self._start_due = False, None
        self._finish_open, self._finish_said = None, False
        self._final = self._final_due = None
        self._lap_due = None
        self._rank_said, self._rank_seen, self._rank_at = None, None, float('-inf')
        self._live = False

    def _answer_text(self, message, text):
        if message.get('answer_mode')=='live_ai':
            # A late answer is valid from its arrival, not from the question.
            message.update(_deadline=self.clock()+ROUTINE_TTL, expires_at=self.wall()+ROUTINE_TTL, _answered=self.clock())
        message['text'] = text
        self._record(message, 'answer')
        for turn in self._conversation:
            if turn['id'] == message['id']:
                turn['answer'] = text[:1200]

    def _pit_reset(self, session):
        self._pit_session = session
        self._stop_seen, self._stop_key = False, None
        self._stop_open = None  # the finished stop whose status is still due: stop, due, asked
        self._lap_held = None   # the lap whose status a pit visit holds back

    def _expire(self, now):
        for message in self._messages.values():
            unfinished = message['state'] in ('queued','playing') or (
                message['state'] in TEXT_STATES and message['ai_state']=='pending')
            if now >= message['_deadline'] and unfinished:
                message['state'] = 'expired'
                self._audio.pop(message['id'], None)
                if self._ticket and self._ticket.message['id'] == message['id']:
                    self._ticket.cancelled.set()
                self._revision += 1
                continue
            if (message.get('answer_mode')=='live_ai' and message['ai_state']=='pending'
                    and now>=message['_answer_deadline']):
                message.update(ai_state='failed',ai_error='timed_out')
                self._answer_text(message,message['_fallback_text'])
                self._revision += 1
            if unfinished and not message['_native']:
                valid = {}
                for requester, authorize in message['_requesters'].items():
                    try:
                        if authorize():valid[requester] = authorize
                    except Exception:
                        continue  # An unavailable authorization provider fails closed.
                message['_requesters'] = valid
                if not valid:
                    message['state'] = 'cancelled'
                    self._audio.pop(message['id'], None)
                    if self._ticket and self._ticket.message['id'] == message['id']:
                        self._ticket.cancelled.set()
                    self._revision += 1
            if message.get('_coach_owner') is not None and unfinished:
                try:
                    allowed = message['_coach_guard']() is True
                    ready = message['_coach_ready']() is True
                except Exception:
                    allowed = ready = False
                if not allowed or message['state'] == 'playing' and not ready:
                    message['state'] = 'cancelled'
                    self._audio.pop(message['id'], None)
                    if self._ticket and self._ticket.message['id'] == message['id']:
                        self._ticket.cancelled.set()
                    self._revision += 1
        self._queue = [mid for mid in self._queue if mid in self._messages and self._messages[mid]['state'] == 'queued']

    def _public(self, message):
        return copy.deepcopy({k:v for k,v in message.items() if not k.startswith('_')})

    def _publish(self, preset, kind, severity, result, now, requester=None, authorization=None, queued=True,
                 source=None):
        # Superseded routine answers cannot form a spoken backlog.
        for mid in list(self._queue):
            old = self._messages[mid]
            if old['preset'] == preset and (old['severity'] != 'urgent' or severity == 'urgent'):
                old['state'] = 'superseded'
                self._queue.remove(mid)
                self._audio.pop(mid, None)
        while queued and len(self._queue) >= QUEUE_MAX:
            disposable = next((mid for mid in self._queue if self._messages[mid]['severity'] != 'urgent'), None)
            if disposable is None:
                raise access.RadioError('rate_limited', 'Radio work queue is full; retry after the current answer')
            self._messages[disposable]['state'] = 'superseded'
            self._queue.remove(disposable)
            self._audio.pop(disposable, None)
        if severity == 'urgent' and self._ticket is not None and self._ticket.message['severity'] != 'urgent':
            self._ticket.cancelled.set()
            old = self._messages.get(self._ticket.message['id'])
            if old is not None:old['state'] = 'cancelled'
        ttl = URGENT_TTL if severity == 'urgent' else ROUTINE_TTL
        mid = uuid.uuid4().hex
        text = result['answers'][preset]
        if kind == 'fuel':
            fuel = result['fuel']
            text = (('Urgent fuel. ' if severity == 'urgent' else '')
                    + f"Fuel for {fuel['usable_laps']:.1f} laps, {assessment.BOX_CALLS[fuel['box']]}.")
        elif kind == 'pace':
            text = f"Your pace has dropped by {result['pace']['delta_s']:.1f} seconds a lap."
        source = source or ('coach' if kind == 'coach' else 'engineer')
        message = dict(id=mid, version=1, epoch=self._epoch, binding=self._binding,
                       source=source, kind=kind, preset=preset, severity=severity, text=text,
                       evidence=_evidence(result),
                       created_at=self.wall(), expires_at=self.wall()+ttl, state='queued' if queued else 'text_only',
                       audio_state='pending', ai_state='not_requested', _deadline=now+ttl, _created=now,
                       _native=requester is None, _requesters={requester:authorization} if requester is not None else {})
        self._messages[mid] = copy.deepcopy(message)
        if queued:self._queue.append(mid)
        self._queue.sort(key=lambda ident:self._messages[ident]['severity'] != 'urgent')
        while len(self._messages) > HISTORY_MAX:
            expired, _ = self._messages.popitem(last=False)
            if self._ticket is not None and self._ticket.message['id'] == expired:
                self._ticket.cancelled.set()
            self._audio.pop(expired, None)
            if expired in self._queue:self._queue.remove(expired)
        self._revision += 1
        if kind != 'question':
            self._record(self._messages[mid])
        return self._public(message)

    def _record(self, message, event='message'):
        """One journal line in the running recording; the journal never blocks the radio."""
        if self.recording is None:
            return
        try:
            self.recording.journal(dict(event=event, id=message['id'], at=self.wall(), kind=message['kind'],
                                        preset=message['preset'], source=message['source'], severity=message['severity'],
                                        lap=(self._assessment or {}).get('completed_laps'),
                                        session=self._recording_session,
                                        question=message.get('question'), text=message['text']))
        except (OSError, ValueError, TypeError):
            pass  # A full disk or a vanished capture leaves the journal incomplete.

    def cancel_coach(self, blocking=True):
        # Signal the owner before waiting for a reader's grant callback.
        self._coach_cancel.set()
        ticket = self._ticket
        if ticket is not None and ticket.message.get('kind') == 'coach':
            ticket.cancelled.set()
        if not self._lock.acquire(blocking=blocking):
            return
        try:
            for mid, message in self._messages.items():
                if message.get('_coach_owner') is not None and message['state'] in TEXT_STATES:
                    message['state'] = 'cancelled'
                    self._audio.pop(mid, None)
                    if self._ticket and self._ticket.message['id'] == mid:
                        self._ticket.cancelled.set()
            self._queue = [mid for mid in self._queue if self._messages[mid]['state'] == 'queued']
            self._revision += 1
        finally:
            self._lock.release()

    def publish_coach(self, text, evidence, owner, training_epoch, authorize, ready, allow_ai=False,
                      completed_at=None, latest=False):
        """Trusted coordinator entry. Private facts use the existing native owner."""
        if (not isinstance(text, str) or not 0 < len(text) <= 1200
                or not callable(authorize) or authorize() is not True):
            return None
        self.refresh(force=True)
        with self._lock:
            if not self._features['coach'] or not self._live or self._closed:return None
            self.cancel_coach()
            self._coach_cancel = threading.Event()
            result = dict(answers={'coach':text}, fuel={}, pace={}, tyres={}, uncertainties=[])
            remaining = max(0, min(12, completed_at+12-self.wall())) if assessment.number(completed_at) is not None else 0
            fresh = latest is True and remaining > 0
            queued = (fresh and self._voice_enabled and not any(self._messages[mid]['severity']=='urgent' for mid in self._queue))
            public = self._publish('coach', 'coach', 'normal', result, self.clock(), queued=queued)
            message = self._messages[public['id']]
            message.update(evidence=copy.deepcopy(evidence), _coach_owner=copy.deepcopy(owner),
                           _coach_cancel=self._coach_cancel,
                           _coach_epoch=training_epoch, _coach_guard=authorize, _coach_ready=ready,
                           _deadline=self.clock()+remaining, expires_at=self.wall()+remaining,
                           ai_state='pending' if fresh and allow_ai is True else 'not_requested')
            return self._public(message)

    def refresh(self, force=False):
        """One cached assessment for an immutable live revision, regardless of readers."""
        with access._LOCK, self._lock:
            if self._closed:
                return self._state()
            config = self.settings.read()
            # Either AI feature needs the shared live assessment (the coach publishes through it).
            enabled = self.settings.available and any(f['enabled'] for f in config['features'].values())
            now = self.clock()
            if (not force and self._key is not None and config['revision'] == self._key[1]
                    and now-self._read_at < .25):
                self._expire(now)
                return self._state()
            snapshot = self.source() if enabled else {}
            if not enabled:
                self._gridless = False
            self._read_at = now
            if snapshot.get('session_id') is not None:
                self._recording_session = int(radio_recording.session_key(snapshot))
            bound = assessment.binding(snapshot)
            declared = self.session.read(bound)
            key = (bound, config['revision'], declared['revision'], enabled)
            if key != self._key:
                # A desk correction starts a new radio epoch; the driver's own spoken
                # setup keeps it, so its read-back and the race history stay.
                spoken = (self._key is not None and declared['revision'] == self._voice_declared
                          and (key[0], key[1], key[3]) == (self._key[0], self._key[1], self._key[3]))
                if not spoken:
                    self._invalidate()
                self._key = copy.deepcopy(key)
            self._binding, self._enabled = bound, enabled
            self._features = {name: bool(enabled and config['features'][name]['enabled'] is True)
                              for name in access.FEATURES}
            self._voice_enabled = config['voice']['enabled'] and enabled
            self._speech_enabled = config['providers']['speech'] is True
            self._lap_updates = config['announcements']['lap_updates'] is True
            self._race_reports = config['announcements']['race_reports'] is True
            self._setup_question = config['announcements']['setup_question'] is True
            self._pit_interview = config['announcements']['pit_interview'] is True
            if snapshot.get('session_id') != self._pit_session:
                self._pit_reset(snapshot.get('session_id'))
            now = self.clock()
            self._expire(now)
            signature = (key, snapshot.get('revision'), snapshot.get('receipt', {}).get('state'),
                         snapshot.get('replay', {}).get('active'))
            if enabled and signature != self._signature:
                span = self._start_span
                result = assessment.assess(snapshot, declared, config.get('limits'),
                                           span[2] if span and span[0] == snapshot.get('session_id') else None,
                                           self._final, self._race_left(snapshot, declared['setup']))
                self._assessment = result
                if self._live and not result['live']:
                    self._cancel(keep=self._being_spoken())
                    if self._pit_asking():
                        # Without telemetry no answer can be booked; the questions start over with it.
                        self._interview, self._stop_open['asked'] = None, False
                    elif self._final_asking():
                        self._final_due, self._interview = self._interview['lap'], None
                self._live = result['live']
                self._finish_at_session_end(snapshot, result, now)
                self._signature = copy.deepcopy(signature)
                self._revision += 1
                if self._live:
                    self._session_setup(snapshot, declared, result)
                if self._live and self._features['engineer']:
                    # Proactive fuel/pace notices are AI Race Engineer work only.
                    self._announcements(result, now)
                self._gridless = not (self._live and result.get('before_line') and result.get('position'))
            return self._state()

    def _race_left(self, snapshot, setup):
        """What is left of the declared minutes, counted from their entry while the game runs.
        Only a race racecast joined later is measured by it: the first laps are missing there."""
        minutes, clock = setup.get('duration_min'), assessment.number(snapshot.get('race_clock_s'))
        lap = (snapshot.get('current') or {}).get('lap')
        if snapshot.get('replay', {}).get('active') or clock is None or type(lap) is not int:
            return None
        entered = self._entered
        if entered is not None and lap < 1:
            entered = dict(entered, clock=clock)  # still on the grid
        # A new recording renames the session; only a lap counter that fell back is another race.
        if entered is None or entered['minutes'] != minutes or lap < entered['lap'] or clock < entered['clock']:
            entered = dict(minutes=minutes, clock=clock)
        self._entered = dict(entered, lap=lap)
        return minutes*60-(clock-entered['clock']) if minutes else None

    def _finish_at_session_end(self, snapshot, result, now):
        """A crossing that may have ended a race on time was the finish once the car has left the track."""
        held = self._finish_open
        if held is None or snapshot.get('receipt', {}).get('state') != 'menu':
            return
        self._finish_open = None
        if held[0] == result.get('latest_lap_id'):
            self._finish_report(held[1], now)

    def _finish_report(self, result, now):
        # A race on time reports one finish, also when the driver's "final lap" was wrong.
        if result.get('race_minutes') and self._finish_said:
            return
        self._finish_said = True
        text = result['finish_text']
        self._publish_lap(f'Started {self._start_position}, {text}' if self._start_position else text[0].upper()+text[1:], result, now)

    def _session_setup(self, snapshot, declared, result):
        """Keep the race setup with its session: used up by a completed lap, noted in the
        recording once it is confirmed, asked for when several session types are possible."""
        if result.get('completed_laps'):
            self.session.driven()
        if not declared['setup']:
            return
        try:
            view = self.session.library.view()
        except access.RadioError:
            return
        if view['confirmed']:
            if self._confirming():
                self._interview = None  # Answered on the desk or in the Control Center.
            noted = (self.recording and self.recording.target(), snapshot.get('session_id'), declared['setup'])
            if self.recording is not None and noted != self._noted:
                self._noted = copy.deepcopy(noted)
                self.declared(snapshot, declared['setup'])
        elif (self._setup_question and self._voice_enabled and self._speech_enabled and self._features['engineer']
                and self._interview is None and not result.get('completed_laps')
                and snapshot.get('session_id') != self._asked):
            self._asked = snapshot.get('session_id')
            self._interview = dict(kind='confirm', repeated=False, readbacks=[], asked=0, open=False)
            self._confirm_ask()

    def _cancel_fuel_alerts(self):
        for mid, message in self._messages.items():
            if message['kind'] == 'fuel' and message['state'] in ('queued','playing'):
                message['state'] = 'cancelled'
                self._audio.pop(mid, None)
                if mid in self._queue:self._queue.remove(mid)
                if self._ticket is not None and self._ticket.message['id'] == mid:
                    self._ticket.cancelled.set()
                self._revision += 1

    def _announcements(self, result, now):
        fuel = result['fuel']
        current = fuel['current_l']
        if current is not None and self._previous_fuel is not None:
            if current > self._previous_fuel:
                self._refuel_total += current - self._previous_fuel
            elif current < self._previous_fuel:
                self._refuel_total = 0
        rearmed = (self._refuel_total >= 2 or fuel['severity'] == 'normal' and fuel['usable_laps'] is not None
                   and fuel['usable_laps'] > result['limits']['fuel_warning_laps']+.5)
        level = {'normal':0,'warning':1,'urgent':2}[fuel['severity']]
        if rearmed or level < self._fuel_level:
            self._cancel_fuel_alerts()
        if rearmed:
            self._fuel_level, self._refuel_total = 0, 0
        self._previous_fuel = current
        quiet = self._after_stop(result, now)
        pitting = (result.get('pit') or {}).get('visiting') is True
        if pitting:
            self._cancel_fuel_alerts()
        # A warning is part of the lap status; only fuel that ends within the lap cannot wait for it.
        if (level == 2 and not pitting and self._fuel_level < 2 and self._lap_due is None
                and (quiet or fuel['lap_left'] < LAP_STATUS_LEFT)):
            self._fuel_call(result, now)
        pace_key = tuple(result['pace']['recent_ids'])
        # One bad lap (a spin, traffic) is not a trend: the notice needs a repeat.
        if not quiet and result['pace']['state'] == 'slower' and result['pace'].get('repeated') and pace_key != self._pace_key:
            if now - self._pace_at >= PACE_COOLDOWN:
                self._publish('pace', 'pace', 'normal', result, now)
                self._pace_at = now
            self._pace_key = pace_key
        if result.get('before_line') and result.get('position'):
            # A grid first read with its position already there began an unknown time ago.
            if self._gridless and (self._start_span is None or self._start_span[0] != self._binding['session_id']):
                self._start_span = (self._binding['session_id'], now, None)
            # Only a radio that saw the car held on a grid or rolled to the line by GT7 saw a race start.
            if result.get('start_kind') == 'race':
                self._start_seen = True
                self._start_position = result['position']  # GT7 settles the grid place within the first packets
        if result.get('start_kind') == 'pit_exit':
            self._start_seen, self._start_position = False, None
        if (self._race_reports and self._start_seen and not self._start_reported and not result.get('completed_laps')
                and not self._confirming() and result.get('position')
                and (result.get('race_laps') or result.get('race_minutes'))):
            if self._start_due is None:
                self._start_due = now + START_SETTLE_S
            if now >= self._start_due:
                self._start_reported = True
                length = f"{result['race_laps']:g} laps" if result.get('race_laps') else f"{result['race_minutes']:g} minute{'' if result['race_minutes'] == 1 else 's'}"
                self._publish_lap(f"Starting {self._start_position}, {length}. Let's go!", result, now)
        else:
            self._start_due = None
        span = self._start_span
        if span and span[2] is None and span[0] == self._binding['session_id'] and not result.get('before_line'):
            self._start_span = (span[0], span[1], now - span[1] + START_SPAN_SLACK_S)
        # Only a lap completed while listening is news, not one found at start-up.
        lap_id = result.get('latest_lap_id')
        if lap_id != self._lap_key:
            if self._lap_seen and lap_id is not None:
                self._lap_due = (lap_id, now + LAP_POSITION_SETTLE_S)
                self._lap_at = now
            self._lap_seen, self._lap_key, self._finish_open = True, lap_id, None
        self._lap_seen = True  # An empty first read still means later laps are new.
        due = self._lap_due
        if (due is not None and due[0] == lap_id and result.get('race_finish_open')
                and due[1] <= now < due[1] + AFTER_LINE_WAIT_S):
            due = None
        if due is not None and now >= due[1]:
            self._lap_due = None
            if due[0] == lap_id and result.get('race_finish_open') and self._race_reports:
                self._finish_open = (lap_id, result)
            if due[0] == lap_id and result.get('race_final_ask') and (self._lap_updates or self._race_reports):
                self._final_due = lap_id
            if due[0] == lap_id and result.get('race_finished') and self._race_reports:
                self._finish_report(result, now)
            elif quiet:
                self._lap_held = due[0]
            elif due[0] == lap_id:
                self._lap_status(result, now)
        held = self._finish_open
        if held is not None and held[0] == lap_id and not result.get('race_finish_open'):
            self._finish_open = None
            if result.get('race_finished') and self._race_reports:
                self._finish_report(result, now)
        self._time_call(result, now, quiet)
        self._final_question(result, now, lap_id, quiet)
        if quiet:
            self._rank_seen = None
            return
        if self._lap_held is not None:
            held, self._lap_held = self._lap_held, None  # the pit lane visit was no stop
            if held == lap_id:
                self._lap_status(result, now)
        self._position_change(result, now)

    def _time_call(self, result, now, quiet):
        """The time left in a race on time at every full hour and at TIME_MARKS_MIN; one that
        falls into a pit stop follows after it with the time left by then."""
        left, minutes = result.get('race_left_s'), result.get('race_minutes')
        if left is None or not minutes:
            return
        seen = self._time_seen
        # A corrected time jumps over a mark without the race passing it.
        jump = seen is None or seen[0] != minutes or abs(seen[1]-left) > TIME_JUMP_S
        # GT7's lap time can set the clock back a little: no mark is passed twice.
        self._time_seen = (minutes, left if jump else min(left, seen[1]))
        if jump or not self._race_reports:
            self._time_due = None
        elif any(left <= m*60 < seen[1] for m in (*TIME_MARKS_MIN, 60*math.ceil(left/3600))):
            self._time_due = True
        if self._time_due and not quiet:
            self._time_due = None
            if left > 30:
                spoken = dict(result, answers={**result['answers'], 'time': _time_text(left)})
                self._publish('time', 'lap', 'normal', spoken, now)

    def lap_ahead(self):
        """The lap status as it reads now while it waits for the position, else None. A pit
        visit has none: the status after the stop replaces it."""
        self.refresh()
        with self._lock:
            result = self._assessment or {}
            if (self._closed or not self._live or self._lap_due is None or not self._lap_updates
                    or not self._speech_enabled or not self._voice_enabled or not self._audio_output
                    or self._stop_open is not None or (result.get('pit') or {}).get('visiting') is True
                    or result.get('race_finished') or result.get('latest_lap_id') != self._lap_due[0]):
                return None
            return result.get('lap_text')

    def _lap_status(self, result, now):
        if self._lap_updates:
            message = self._publish_lap(result['lap_text'], result, now)
            if message is not None and message['id'] in self._messages:
                self._messages[message['id']]['_lap_at'] = self._lap_at
            self._fuel_said(result)
        else:
            self._fuel_call(result, now)

    def _fuel_call(self, result, now):
        """The fuel warning on its own: urgent, or for a driver without the status after every lap."""
        if result['fuel']['box']:
            self._publish('fuel', 'fuel', result['fuel']['severity'], result, now)
            self._fuel_said(result)

    def _fuel_said(self, result):
        if result['fuel']['severity'] == 'urgent':
            self._fuel_level = 2

    # --- the final lap of a race on time, asked when the clock cannot tell ----------------------

    def _final_asking(self):
        return self._interview is not None and self._interview.get('kind') == 'final'

    def _final_question(self, result, now, lap_id, quiet):
        """Ask once per lap, after any other open question and the status of a pit stop."""
        if self._final_asking():
            if self._interview['lap'] != lap_id or not result.get('race_final_ask'):
                self._interview = None
            elif now >= self._interview['deadline']:
                self._final_retry()
        elif self._final_due is not None and (self._final_due != lap_id or not result.get('race_final_ask')):
            self._final_due = None
        elif self._final_due is not None and self._interview is None and not quiet and not self._stop_closing:
            self._interview = dict(kind='final', lap=lap_id, race_lap=result['completed_laps']+1, repeated=False,
                                   readbacks=[], asked=0, voice=True)
            self._final_due = None
            self._final_ask()

    def _final_ask(self, question=None, again=False):
        interview = self._interview
        spoken = interview['voice'] and self._voice_enabled and self._speech_enabled and self._audio_output
        interview['asked'] += 1
        interview['deadline'] = self.clock() + (PIT_VOICE_ANSWER_S if spoken else PIT_ANSWER_S)
        message = self._say(('Say again. ' if again else '') + 'Final lap?', question, 'interview')
        interview.update(message=message['id'], text='Final lap?')
        return message

    def _final_retry(self):
        """Ask once more, then the clock and GT7's auto drive decide as without a question."""
        if self._interview['repeated']:
            self._interview = None
            return None
        self._interview['repeated'] = True
        return self._final_ask(again=True)

    def _final_reply(self, kind, heard):
        if kind == 'unclear':
            return self._final_retry()
        self._final, self._interview = (self._interview['race_lap'], kind == 'yes'), None
        self._signature = None  # The lap status and the finish depend on the answer.
        return self._say('Copy, final lap.' if kind == 'yes' else 'Copy, not the final lap.', heard, 'interview')

    # --- the status and the compound question after a pit stop (#1660) ---------------------------------

    def _pit_asking(self):
        return self._interview is not None and self._interview.get('kind') == 'pit'

    def _after_stop(self, result, now):
        """True from the pit lane until the status after the stop is out: only an urgent
        fuel warning may speak then, and none in the pit lane itself."""
        pit = result.get('pit') or {}
        visiting, stop = pit.get('visiting') is True, pit.get('stop')
        key = stop['id'] if stop else None
        if key != self._stop_key:
            # A stop found at start-up is history, not news.
            if self._stop_seen and stop:
                self._stop_open = dict(stop=stop, due=now+AFTER_STOP_S, asked=False)
                if self._pit_asking():
                    self._interview = None
            self._stop_key = key
        self._stop_seen = True
        opened = self._stop_open
        if opened is None or result.get('race_finished'):
            self._stop_open = None
            if self._pit_asking():
                self._interview = None
            return visiting
        if visiting or now < opened['due']:
            return True
        if self._pit_asking():
            if now >= self._interview['deadline']:
                self._pit_retry()
        elif self._interview is not None:
            return True  # The setup questions end first.
        elif self._pit_interview and not opened['asked'] and opened['stop']['race'] and opened['stop']['tyres']:
            opened['asked'] = True
            self._interview = dict(kind='pit', repeated=False, readbacks=[], asked=0, voice=True)
            self._pit_ask()
        else:
            self._pit_finish()
        return self._stop_open is not None

    def _pit_ask(self, question=None, again=False):
        interview = self._interview
        spoken = interview['voice'] and self._voice_enabled and self._speech_enabled and self._audio_output
        interview['asked'] += 1
        interview['deadline'] = self.clock() + (PIT_VOICE_ANSWER_S if spoken else PIT_ANSWER_S)
        message = self._say(('Say again. ' if again else '') + PIT_QUESTION, question, 'interview')
        interview.update(message=message['id'], text=PIT_QUESTION)
        return message

    def _pit_retry(self, question=None):
        """Ask once more, then the compound stays unknown."""
        if self._interview['repeated']:
            return self._pit_finish(question)
        self._interview['repeated'] = True
        return self._pit_ask(question, again=True)

    def _pit_unspoken(self):
        """Whether the open question is still to be spoken: a tap asked it while the microphone
        listened for the previous answer, so what was heard does not belong to it."""
        return self._messages.get(self._interview['message'], {}).get('state') in ('queued', 'playing')

    def _pit_reply(self, code, heard, by):
        self._interview['by'] = by
        return self._pit_finish(heard, code)

    def _pit_finish(self, heard=None, code=None):
        """Close the stop with one status; without a clear answer the compound stays unknown."""
        self._stop_closing = True  # the status of this stop comes before any new question
        try:
            return self._pit_close(heard, code)
        finally:
            self._stop_closing = False

    def _pit_close(self, heard, code):
        interview, stop = self._interview if self._pit_asking() else {}, self._stop_open['stop']
        if interview:
            self._interview = None
        self._stop_open = self._lap_held = self._lap_due = None
        self._pit_journal(stop, code, interview.get('by'))
        prefix = self._fitted(stop, code) if interview else ''
        result = self._assessment
        if not self._lap_updates and not (self._pit_interview and stop['race']):
            self._fuel_call(result, self.clock())
            return None
        text = ' '.join(t for t in (prefix, result.get('pit_text')) if t)
        if not text:
            return None
        message = self._publish_lap(text, result, self.clock(), 'pit_status')
        self._fuel_said(result)
        if heard:
            self._messages[message['id']]['question'] = heard.strip()
        return self._public(self._messages[message['id']])

    def _fitted(self, stop, code):
        """Book the new tyres on the lap they were fitted in; the read-back when the compound is known."""
        snapshot = self.source() or {}
        lap = stop['lap'] + (stop['line'] == 'before')
        rows = [*(snapshot.get('laps') or []), snapshot.get('current') or {}]
        lap_id = next((r.get('id') for r in rows if r.get('session_id') == self._pit_session and r.get('lap') == lap), None)
        if code:
            return self._apply(dict(service=code, readback=f'Copy, now on {assessment.COMPOUND_NAMES[code]}.'), lap_id=lap_id)
        try:
            self._voice_declared = self.session.declare(self._binding, lap_id=lap_id, unknown_tyres=True)['revision']
        except access.RadioError:
            pass  # The session just ended: there is nothing to book.
        return ''

    def _pit_journal(self, stop, code, by):
        """The measured stop with the compound the driver named."""
        if self.recording is None:
            return
        try:
            self.recording.journal(dict(event='pit_stop', at=self.wall(), session=self._recording_session, lap=stop['lap'],
                                        measured={k: stop[k] for k in ('entry', 'exit', 'stand_s', 'tyres', 'fuel_l', 'line')},
                                        answers={'compound': code} if code else {}, by=by))
        except (OSError, ValueError, TypeError):
            pass  # A full disk or a vanished capture leaves the journal incomplete.

    def _question(self):
        """The open question with its answers, for the buttons in the panel."""
        if self._final_asking():
            return dict(id=self._interview['message'], text=self._interview['text'],
                        options=[dict(value=v, label=t) for v, t in FINAL_OPTIONS])
        if not self._pit_asking() or self._stop_open is None:
            return None
        return dict(id=self._interview['message'], text=self._interview['text'],
                    options=[dict(value=v, label=t) for v, t in PIT_OPTIONS])

    def answer_question(self, ident, value):
        """A tap on one of the offered answers; the same as saying it."""
        with access._LOCK, self._lock:
            self.refresh(force=True)
            question = self._question()
            if question is None or ident != question['id']:
                raise access.RadioError('conflict', 'That question is no longer open')
            if value not in [o['value'] for o in question['options']]:
                raise access.RadioError('invalid_body', 'Choose one of the offered answers')
            label = next(o['label'] for o in question['options'] if o['value'] == value)
            if ident in self._queue:
                self._queue.remove(ident)
                self._messages[ident]['state'] = 'superseded'
            if self._ticket is not None and self._ticket.message['id'] == ident:
                self._ticket.cancelled.set()
            if self._final_asking():
                return self._final_reply(value, label)
            return self._pit_reply(None if value == 'unknown' else value, label, 'button')

    def _position_change(self, result, now):
        """Names a settled position change within a lap, counted from the last called position."""
        rank = result.get('rank')
        if self._rank_said is None or rank is None:
            self._rank_said = self._rank_said or rank
            self._rank_seen = None
            return
        # In qualifying the rank moves with other drivers' times, not with overtakes.
        if (rank == self._rank_said or self._lap_due is not None or result.get('race_finished')
                or result.get('session') == 'qualifying'):
            self._rank_seen = None
            return
        if self._rank_seen is None or self._rank_seen[0] != rank:
            self._rank_seen = (rank, now)
        if not self._lap_updates or now-self._rank_seen[1] < POSITION_SETTLE_S or now-self._rank_at < POSITION_COOLDOWN:
            return
        change = self._rank_said-rank
        count = abs(change)
        self._publish_lap(f"{'Gained' if change > 0 else 'Lost'} {count} position{'' if count == 1 else 's'}, now P{rank}.",
                          result, now, 'position_change')

    def _publish_lap(self, text, result, now, preset='lap'):
        # A position call has its own preset, so it never supersedes a queued lap update
        # or the answer to a driver's position question.
        spoken = dict(result, answers={**result['answers'], preset: text})
        self._rank_said, self._rank_seen, self._rank_at = result.get('rank') or self._rank_said, None, now
        return self._publish(preset, 'lap', 'normal', spoken, now)

    def _state(self):
        return copy.deepcopy(dict(version=1, revision=self._revision, epoch=self._epoch,
                                  binding=self._binding, enabled=self._enabled and not self._closed,
                                  live=self._live and not self._closed, voice_enabled=self._voice_enabled and not self._closed,
                                  assessment=self._assessment))

    def current_binding(self, binding, epoch):
        """Cached identity/consent only; no callbacks or source/provider I/O."""
        with self._lock:
            return (not self._closed and self._enabled and self._voice_enabled
                    and self._binding == binding and self._epoch == epoch)

    def _text_held(self, message):
        """True while a message's text waits for its audio to start. The native
        supervisor reports whether it can play at all, so paused or muted output,
        speech switched off and a failed synthesis all show the text at once."""
        if message.get('answer_mode')=='live_ai' and message['ai_state']=='pending':
            return True  # The acknowledgement stands in until the answer exists.
        return (self._voice_enabled and self._speech_enabled and self._audio_output
                and message['state'] in ('queued','playing') and not message.get('_audio_started')
                and message['audio_state'] in ('pending','ready')
                and self.clock()-message.get('_answered', message['_created']) < AUDIO_HOLD_S)

    def text_held(self, message_id):
        with self._lock:
            message = self._messages.get(message_id)
            return message is not None and self._text_held(message)

    def set_audio_output(self, available):
        with self._lock:
            self._audio_output = bool(available)

    def ticket_audio_state(self, ticket_id):
        """The playback owner's view: the history hides a message whose text is held."""
        self.refresh()
        with self._lock:
            if self._ticket is None or self._ticket.id != ticket_id:
                return None
            message = self._messages.get(self._ticket.message['id'])
            return None if message is None else message['audio_state']

    def playback_started(self, ticket_id):
        with self._lock:
            if self._ticket is None or self._ticket.id != ticket_id:
                return False
            message = self._messages.get(self._ticket.message['id'])
            if message is not None:
                if message.get('_lap_at') is not None and not message.get('_audio_started'):
                    now = self.clock()
                    LOG.info('lap status spoken %.1f s after the lap was seen (%.1f s of it for speech)',
                             now-message['_lap_at'], now-message['_created'])
                message['_audio_started'] = True
                message['_deadline'] = max(message['_deadline'], self.clock()+PLAYBACK_MAX_S)
            self._revision += 1
            return True

    def history(self, since=None, requester=None):
        """Every view of the profile sees the same messages: one driver per Solo POV
        profile, so coach messages are not filtered by requester."""
        self.refresh()
        with self._lock:
            shown = [m for m in self._messages.values() if not self._text_held(m)]
            changed = since != self._revision or len(shown) != len(self._messages)
            return dict(version=1, revision=self._revision, epoch=self._epoch, binding=copy.deepcopy(self._binding),
                        changed=changed, question=self._question(), messages=[self._public(m) for m in shown] if changed else [])

    def request(self, preset, binding, requester=None, authorization=None):
        with access._LOCK, self._lock:
            self.refresh(force=True)
            if requester is not None and (not callable(authorization) or not authorization()):
                raise access.RadioError('unauthorized', 'Console request authorization was revoked')
            if preset not in assessment.PRESETS:
                raise access.RadioError('invalid_body', 'Choose a supported radio preset')
            if not self._enabled or self._closed:
                raise access.RadioError('feature_disabled', 'Driver radio is not enabled')
            if not self._features['engineer']:
                raise access.RadioError('feature_disabled', access.DISABLED['engineer'])
            if binding != self._binding:
                raise access.RadioError('conflict', 'Radio session changed; reload before requesting')
            now = self.clock()
            duplicate = next((m for m in reversed(self._messages.values())
                              if m['kind']=='requested' and m['preset']==preset and m['epoch']==self._epoch
                              and m['evidence']==_evidence(self._assessment)
                              and now-m['_created']<2
                              and m['state'] not in ('cancelled','expired','superseded')), None)
            if duplicate is not None:
                if requester is None:
                    duplicate['_native'] = True
                elif len(duplicate['_requesters']) < 16 or requester in duplicate['_requesters']:
                    duplicate['_requesters'][requester] = authorization
                else:
                    raise access.RadioError('rate_limited', 'Too many simultaneous radio requesters')
                return self._public(duplicate)
            result = self._assessment or assessment.assess({})
            message = self._publish(preset, 'requested', 'normal', result, now, requester, authorization)
            if not self._live:
                self._messages[message['id']]['state'] = 'text_only'
                self._queue.remove(message['id'])
                message = self._public(self._messages[message['id']])
            return message

    def question(self, text, binding):
        """Internal native entry; no browser route accepts free prompts."""
        with access._LOCK, self._lock:
            self.refresh(force=True)
            if not self._voice_enabled or self._closed:
                raise access.RadioError('feature_disabled', 'Native voice is not enabled')
            if not self._features['engineer']:
                raise access.RadioError('feature_disabled', access.DISABLED['engineer'])
            if binding != self._binding:
                raise access.RadioError('conflict', 'Voice session changed; ask again')
            if isinstance(text, str):
                # What the radio acts on, shown and sent without a misheard wake phrase.
                text = setup_voice.strip_wake(text.strip())
            if setup_voice.interview_start(text):
                return self._interview_begin(text)
            which = setup_voice.setup_command(text)
            if which is not None:
                return self._say(self._use_setup(which), text, 'setup')
            command = setup_voice.plan(text)
            if command is not None:
                return self._declare(command, text)
            result = copy.deepcopy(self._assessment or assessment.assess({}))
            previous = self._conversation[-1]['preset'] if self._conversation else None
            try:
                route, answer = questions.answer(text, result, previous)
            except ValueError as exc:
                raise access.RadioError('invalid_body', 'Use a bounded telemetry question') from exc
            preset = route['preset']
            result['answers'][preset] = answer
            live_answer = (not route['recognized'] and not route['rejected'] and self._live
                           and bool(self.settings.read()['features']['engineer']['agent']))
            if live_answer:
                # The acknowledgement is spoken at once; the answer follows when it is ready.
                self._publish('ack', 'ack', 'normal', dict(result, answers=dict(result['answers'], ack=ACK_TEXT)), self.clock())
            message = self._publish(preset, 'question', 'normal', result, self.clock())
            stored = self._messages[message['id']]
            stored['question'] = text.strip()
            stored['conversation'] = [{k:v for k,v in turn.items() if k!='id'} for turn in self._conversation]
            if live_answer:
                now = self.clock()
                answer_by = math.nextafter(stored['_created']+LIVE_ANSWER_MAX_S,-math.inf)
                stored.update(answer_mode='live_ai',ai_state='pending',_answer_deadline=answer_by,
                    _deadline=max(stored['_deadline'],answer_by+ROUTINE_TTL),
                    expires_at=self.wall()+(answer_by-now)+ROUTINE_TTL,
                    _asof_lap=result.get('completed_laps'),_fallback_text=answer,text=answer)
            if not self._live:
                stored['state'] = 'text_only'
                self._queue.remove(message['id'])
            self._conversation.append(dict(id=message['id'],question=text.strip(),preset=preset,answer=stored['text'][:1200]))
            self._record(stored)
            return self._public(stored)

    def _declare(self, command, text):
        """A spoken race setup or tyre change, read back so a misrecognition is caught."""
        # "Race 12 laps" means the race, also while qualifying runs.
        length = set(command.get('setup', {})) == {'laps', 'duration_min'}
        return self._say(self._apply(command, 'race' if length else None), text, 'setup')

    def _apply(self, command, part=None, lap_id=None):
        """Declare one spoken setting; the read-back, or why it could not be set."""
        try:
            snapshot = self.source() or {}
            if 'service' in command:
                lap_id = lap_id or (snapshot.get('current') or {}).get('id')
                declared = self.session.declare(self._binding, compound=command['service'], lap_id=lap_id)
            else:
                declared = self.session.declare(self._binding, command['setup'], part=part)
        except access.RadioError as exc:
            if exc.code != 'session_unavailable':
                raise
            readback = 'No telemetry session yet. Say it again once you are on track.'
        else:
            self._voice_declared = declared['revision']
            if (command.get('setup') or {}).get('duration_min'):
                self._entered = None  # said again, the same minutes count from now
            readback = command['readback']
            self.declared(snapshot, command.get('setup'), command.get('service'), 'radio voice')
        self.refresh(force=True)
        return readback

    def _say(self, text, question, preset):
        """One fixed radio line, spoken while live, answering `question` when given."""
        result = copy.deepcopy(self._assessment or assessment.assess({}))
        result['answers'][preset] = text
        message = self._publish(preset, 'question', 'normal', result, self.clock(), queued=self._live)
        stored = self._messages[message['id']]
        stored['question'] = question.strip() if isinstance(question, str) and question.strip() else None
        self._record(stored)
        return self._public(stored)

    # --- confirming the setup of a new session (#1667) --------------------------------------

    def _change_setup(self, body):
        """One spoken choice; like a spoken value it keeps the radio session."""
        self.session.library.command(body)
        self._voice_declared = self.session.read(self._binding)['revision']
        self.refresh(force=True)
        return f'Copy, {race_setups.describe(self.session.library.setup())}.'

    def _use_setup(self, which):
        setups = self.session.library.view()['setups']
        if which != 'next' and not 0 < which <= len(setups) or not setups:
            return f'There {"is" if len(setups) == 1 else "are"} {len(setups)} race setup{"" if len(setups) == 1 else "s"}.'
        body = dict(action='next') if which == 'next' else dict(action='use', id=setups[which-1]['id'])
        self._change_setup(body)
        view = self.session.library.view()
        return f"Copy, {view['name']}, {race_setups.describe(self.session.library.setup())}."

    def _confirming(self):
        return self._interview is not None and self._interview.get('kind') == 'confirm'

    def _confirm_ask(self, question=None, again=False):
        view = self.session.library.view()
        self._interview['asked'] += 1
        chosen = f"{view['name']}, " if view['name'] else ''
        text = ('Which session is it?' if self._interview['open']
                else f"{chosen}{race_setups.SPOKEN[view['session']]}, confirm?")
        return self._say(('Say again. ' if again else '') + text, question, 'interview')

    def _confirm_retry(self):
        """One more try, then the last choice stays in use without another word."""
        if self._interview['repeated']:
            self._interview = None
            return None
        self._interview['repeated'] = True
        return self._confirm_ask(again=True)

    def _confirm_answer(self, text):
        kind, value = setup_voice.confirm_reply(text)
        if kind == 'unclear' or kind == 'yes' and self._interview['open']:
            return self._confirm_retry()
        if kind == 'no':
            if self._interview['open']:
                return self._confirm_retry()
            self._interview['open'] = True
            return self._confirm_ask(text)
        if kind == 'setup':
            readback = self._use_setup(value)
            if self.session.library.view()['confirmed']:
                self._interview = None
                return self._say(readback, text, 'interview')
            return self._confirm_ask(text)
        self._interview = None
        body = dict(action='confirm') if kind == 'yes' else dict(action='session', session=value)
        return self._say(self._change_setup(body), text, 'interview')

    # --- session interview (#1088) -------------------------------------------------------

    def _interview_begin(self, text):
        if self._binding is None:
            return self._say('No telemetry session yet. Say it again once you are on track.', text, 'interview')
        self._interview = dict(step=0, repeated=False, readbacks=[], asked=0)
        return self._interview_ask(text)

    def _interview_ask(self, question=None, again=False):
        step = setup_voice.INTERVIEW[self._interview['step']]
        self._interview['asked'] += 1
        return self._say(('Say again. ' if again else '') + setup_voice.QUESTIONS[step], question, 'interview')

    def _interview_end(self, prefix, question=None):
        readbacks = self._interview['readbacks']
        self._interview = None
        summary = setup_voice.interview_summary(readbacks) if readbacks else 'Nothing set.'
        return self._say((prefix + ' ' if prefix else '') + summary, question, 'interview')

    def _interview_next(self, question=None):
        self._interview.update(step=self._interview['step'] + 1, repeated=False)
        if self._interview['step'] >= len(setup_voice.INTERVIEW):
            return self._interview_end('', question)
        return self._interview_ask(question)

    def _interview_retry(self, reason, question=None):
        if self._interview['repeated']:
            return self._interview_end(reason + ' Interview ended.', question)
        self._interview['repeated'] = True
        return self._interview_ask(question, again=True)

    def interview_waiting(self):
        """Whether the next utterance answers an interview question, without a wake phrase."""
        with self._lock:
            return (self._interview is not None and not self._closed and self._interview.get('voice', True)
                    and self._interview['asked'] <= INTERVIEW_MAX_WINDOWS)

    def pit_waiting(self):
        """Whether the open question takes the short answers of a pit stop."""
        with self._lock:
            return self._pit_asking() or self._final_asking()

    def interview_cancel(self, reason):
        """Internal native entry: a wake-free window failed in another way than silence.
        The interview ends at once, so a failing capture never re-opens the microphone."""
        with access._LOCK, self._lock:
            if self._interview is None:
                return None
            if self._closed or self._confirming():
                self._interview = None
                return None
            if self._pit_asking() or self._final_asking():
                # The buttons still answer; the microphone stays closed.
                self._interview.update(voice=False, deadline=self.clock()+PIT_ANSWER_S)
                return None
            return self._interview_end(reason + ' Interview ended.')

    def _interview_guard(self, binding):
        self.refresh(force=True)
        if not self._voice_enabled or self._closed or not self._features['engineer']:
            self._interview = None
            raise access.RadioError('feature_disabled', 'Native voice is not enabled')
        if binding != self._binding:
            self._interview = None
            raise access.RadioError('conflict', 'Voice session changed; ask again')

    def interview_answer(self, text, binding):
        """Internal native entry: the driver's answer to the open interview question."""
        with access._LOCK, self._lock:
            self._interview_guard(binding)
            if self._interview is None:
                return None
            text = setup_voice.strip_wake(text.strip()) if isinstance(text, str) else text
            if self._confirming():
                return self._confirm_answer(text)
            if self._final_asking():
                return None if self._pit_unspoken() else self._final_reply(setup_voice.final_reply(text), text)
            if self._pit_asking():
                if self._pit_unspoken():
                    return None
                code = setup_voice.pit_reply(text)
                return self._pit_reply(code, text, 'voice') if code else self._pit_retry()  # Speech that answers nothing is not kept.
            step = setup_voice.INTERVIEW[self._interview['step']]
            kind, command = setup_voice.interview_reply(step, text)
            if kind == 'stop':
                return self._interview_end('Interview stopped.', text)
            if kind == 'skip':
                return self._interview_next(text)
            if kind == 'unclear':
                # Wake-free speech that answers nothing is not kept (a bystander, the engine).
                return self._interview_retry('No clear answer.')
            readback = self._apply(command)
            if not readback.startswith('Copy, '):
                self._interview = None
                return self._say(readback, text, 'interview')
            self._interview['readbacks'].append(readback)
            return self._interview_next(text)

    def interview_unclear(self, binding):
        """Internal native entry: an answer the recogniser was unsure of (#1101) counts as
        an unclear answer. Like any wake-free speech that answers nothing, it is not kept."""
        with access._LOCK, self._lock:
            self._interview_guard(binding)
            if self._interview is None:
                return None
            if self._confirming():
                return self._confirm_retry()
            if self._final_asking():
                return None if self._pit_unspoken() else self._final_retry()
            if self._pit_asking():
                return None if self._pit_unspoken() else self._pit_retry()
            return self._interview_retry('No clear answer.')

    def not_understood(self, heard, binding):
        """Internal native entry: a wake-gated request the recogniser was unsure of (#1101).
        The driver hears "Say again." and the message shows what was heard."""
        with access._LOCK, self._lock:
            self.refresh(force=True)
            if not self._voice_enabled or self._closed:
                raise access.RadioError('feature_disabled', 'Native voice is not enabled')
            if binding != self._binding:
                raise access.RadioError('conflict', 'Voice session changed; ask again')
            return self._say('Say again.', heard or '(nothing clear)', 'unclear')

    def interview_timeout(self, binding):
        """Internal native entry: no answer inside the window."""
        with access._LOCK, self._lock:
            self._interview_guard(binding)
            if self._interview is None:
                return None
            if self._confirming():
                self._interview = None  # Silence keeps the last choice.
                return None
            if self._final_asking():
                return None if self._pit_unspoken() else self._final_retry()
            if self._pit_asking():
                return None if self._pit_unspoken() else self._pit_retry()
            return self._interview_retry('No answer.')

    def declared(self, snapshot, setup=None, compound=None, source='driver desk'):
        """Fill the recording context from a radio declaration, never overwriting it."""
        if self.recording is None:
            return False
        if compound is not None:
            return self.recording.confirm_service(snapshot, compound, source)
        return self.recording.apply_setup(snapshot, setup or {}, source)

    def refusal(self, feature, binding):
        """Internal native entry: a voice request for a switched-off feature gets the
        feature_disabled hint as text, spoken too while the session is live."""
        with access._LOCK, self._lock:
            self.refresh(force=True)
            if feature not in access.FEATURES:
                raise access.RadioError('invalid_body', 'Unknown radio feature')
            if not self._voice_enabled or self._closed:
                raise access.RadioError('feature_disabled', 'Native voice is not enabled')
            if self._features[feature]:
                raise access.RadioError('conflict', 'The feature is enabled; ask again')
            if binding != self._binding:
                raise access.RadioError('conflict', 'Voice session changed; ask again')
            result = dict(answers={'refusal':access.DISABLED[feature]}, fuel={}, pace={}, tyres={}, uncertainties=[])
            # A hint never evicts queued work: with the queue full it is text only.
            message = self._publish('refusal', 'refusal', 'normal', result, self.clock(),
                                    queued=self._live and len(self._queue) < QUEUE_MAX, source=feature)
            return self._public(self._messages[message['id']])

    def feature_enabled(self, feature):
        """Whether one AI feature is switched on for this profile right now."""
        self.refresh()
        with self._lock:
            return not self._closed and self._features.get(feature) is True

    def hud_text(self, source, now=None):
        """The text of the newest message of one source while it is still valid.

        The newest message decides: once it expired, was superseded, cancelled or
        invalidated, the slot is empty rather than falling back to an older one.
        A switched-off feature has no HUD text, so its refusal hints never reach
        the broadcast picture (switching it on changes the settings revision and
        clears them)."""
        self.refresh()
        with self._lock:
            if self._closed or not self._live or not self._features.get(source):
                return None
            newest = next((m for m in reversed(self._messages.values())
                           if m['source'] == source and not self._text_held(m)), None)
            now = self.wall() if now is None else now
            if (newest is None or newest['epoch'] != self._epoch or newest['binding'] != self._binding
                    or newest['state'] in HUD_GONE or now >= newest['expires_at']
                    or newest.get('answer_mode')=='live_ai' or newest['kind']=='ack'):
                return None
            return newest['text']

    def pending_count(self):
        with self._lock:return len(self._queue)

    def take_playback(self):
        self.refresh(force=True)
        with self._lock:
            if self._closed or not self._live or not self._voice_enabled or self._ticket is not None:
                return None
            self._expire(self.clock())
            if not self._queue:
                return None
            mid = next((mid for mid in self._queue if self._messages[mid].get('_coach_owner') is None
                        or self._messages[mid]['_coach_ready']() is True), None)
            if mid is None:return None
            self._queue.remove(mid)
            message = self._messages[mid]
            message['state'] = 'playing'
            self._ticket = Ticket(uuid.uuid4().hex, self._public(message), threading.Event(), message['_deadline'])
            self._revision += 1
            return self._ticket

    def finish_playback(self, ticket_id, outcome='spoken'):
        with self._lock:
            if self._ticket is None or self._ticket.id != ticket_id or outcome not in ('spoken','text_only','failed'):
                return False
            mid = self._ticket.message['id']
            message = self._messages.get(mid)
            if message is not None:
                if message.get('_audio_started') and (outcome != 'spoken' or self._ticket.cancelled.is_set()):
                    LOG.info('radio message cut off while it was spoken: %s (%s)', message['preset'],
                             message.get('audio_error') or (message['state'] if message['state'] != 'playing' else outcome))
                message['state'] = 'cancelled' if self._ticket.cancelled.is_set() else outcome
            self._audio.pop(mid, None)
            self._ticket = None
            self._revision += 1
            return True

    def attach(self, message_id, epoch, fields):
        """*audio* with *audio_more* is one sentence of several: the next call adds to it."""
        self.refresh(force=True)
        with self._lock:
            message = self._messages.get(message_id)
            text_only_fields=isinstance(fields,dict) and not set(fields)-{'explanation','ai_state','ai_error'}
            eligible_states=TEXT_STATES if text_only_fields else ('queued','playing')
            if (not self._audible(message_id) or epoch != self._epoch or message is None
                    or message['epoch'] != epoch or self.clock() >= message['_deadline']
                    or message['state'] not in eligible_states):
                return False
            if not isinstance(fields, dict) or set(fields)-{'explanation','audio','audio_more','audio_state','ai_state','audio_error','ai_error'}:
                return False
            if 'explanation' in fields and (not isinstance(fields['explanation'],str) or len(fields['explanation'])>600):
                return False
            if any(fields.get(k) not in (None,'pending','ready','unconfigured','failed','not_requested') for k in ('audio_state','ai_state')):
                return False
            if any(fields.get(k) is not None and (not isinstance(fields[k],str) or len(fields[k])>64
                   or not all(c.isascii() and (c.isalnum() or c=='_') for c in fields[k])) for k in ('audio_error','ai_error')):
                return False
            live_answer = message.get('answer_mode')=='live_ai'
            answer_text = None
            if live_answer and ('ai_state' in fields or 'explanation' in fields):
                if message['ai_state']!='pending':return False
                if fields.get('ai_state')=='ready':
                    explanation=fields.get('explanation')
                    if (not isinstance(explanation,str) or not explanation.strip()
                            or len(ANSWER_PREFIX+explanation)>LIVE_ANSWER_MAX_CHARS
                            or self.clock()>=message['_answer_deadline']):return False
                    asof,now_lap=message.get('_asof_lap'),(self._assessment or {}).get('completed_laps')
                    stamp=f'As of lap {asof:g}. ' if asof and now_lap and now_lap!=asof else ''
                    answer_text = stamp+ANSWER_PREFIX+explanation
                elif 'explanation' in fields:return False
                elif fields.get('ai_state') in ('failed','unconfigured','not_requested'):
                    answer_text = message['_fallback_text']
            if 'audio' in fields:
                if live_answer and message['ai_state']=='pending':return False
                if not self._voice_enabled:
                    return False
                if not isinstance(fields['audio'],bytes) or len(fields['audio'])>2*1024*1024:
                    return False
                clips = self._audio.get(message_id, []) if message.get('_audio_more') else []
                self._audio[message_id] = [*clips, fields['audio']]
                message['audio_state'] = 'ready'
            if 'audio_state' in fields:message['_audio_more'] = fields.get('audio_more') is True
            if answer_text is not None:self._answer_text(message,answer_text)
            message.update({k:v for k,v in fields.items() if k not in ('audio','audio_more') and not (live_answer and k=='explanation')})
            self._revision += 1
            return True

    def remaining_for(self, message_id, epoch, kind='audio'):
        self.refresh(force=True)
        with self._lock:
            message=self._messages.get(message_id)
            if (not self._audible(message_id) or epoch!=self._epoch or message is None
                    or message['state'] not in (TEXT_STATES if kind=='ai' else ('queued','playing'))):
                return 0
            return max(0,message['_deadline']-self.clock())

    def provider_current(self, message_id, epoch, kind='audio'):
        """Cancellation only: no locks, grant callbacks or source/settings I/O.

        Admission and attachment perform fresh authorization. A running process
        must remain able to reach its own deadline while those reads are blocked.
        Each coach message retains its own never-reset cancellation event.
        """
        message=self._messages.get(message_id)
        return (self._audible(message_id) and epoch==self._epoch
                and message is not None and message['epoch']==epoch
                and message['state'] in (TEXT_STATES if kind=='ai' else ('queued','playing'))
                and self.clock()<message['_deadline']
                and (kind!='ai' or message.get('answer_mode')!='live_ai'
                     or message['ai_state']=='pending' and self.clock()<message['_answer_deadline'])
                and not (message.get('_coach_cancel') and message['_coach_cancel'].is_set()))

    def coach_attachment(self, owner, training_epoch, message_id):
        """Project only an authorized actor view's exact current private message."""
        with self._lock:
            message=self._messages.get(message_id)
            if (message is None or self._closed or message.get('_coach_owner')!=owner
                    or message.get('_coach_epoch')!=training_epoch or message['epoch']!=self._epoch
                    or message['state'] not in TEXT_STATES or message['_coach_cancel'].is_set()):
                return {}
            return {key:copy.deepcopy(message[key]) for key in ('ai_state','ai_error','explanation') if key in message}

    def enrichment_work(self, kind):
        self.refresh()
        field='audio_state' if kind=='audio' else 'ai_state'
        with self._lock:
            if self._closed or not self._live:return None
            states=TEXT_STATES if kind=='ai' else ('queued','playing')
            pending=[m for m in self._messages.values() if m['state'] in states and m[field]=='pending'
                     and not (kind=='audio' and self._speech_enabled and m.get('answer_mode')=='live_ai'
                              and m['ai_state']=='pending')]
            pending.sort(key=lambda message:message['severity']!='urgent')
            return self._public(pending[0]) if pending else None

    def audio_for(self,ticket_id):
        """The sentences ready so far and whether they are all, or None without any."""
        self.refresh(force=True)
        with self._lock:
            if (not self._voice_enabled or self._ticket is None
                    or self._ticket.id!=ticket_id or self._ticket.cancelled.is_set()
                    or not self._audible(self._ticket.message['id'])):
                return None
            mid = self._ticket.message['id']
            clips = self._audio.get(mid)
            return None if clips is None else (list(clips), not self._messages[mid].get('_audio_more'))

    def close(self):
        with self._lock:
            self._closed = True
            self._interview = None
            self._cancel()
            self._stop.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(2)
