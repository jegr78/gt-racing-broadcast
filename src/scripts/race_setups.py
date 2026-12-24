"""Named race setups of one profile, each with practice, qualifying and race (#1667).

The library keeps the setups and the working copy the AI Race Engineer uses. The relay,
the Control Center and the CLI share its file, so no GT7 session start clears a value."""
import copy
import os
import threading
import time
import uuid

import driver_radio_access as access
import gt7_context

FILE = 'race-setups.json'
SESSIONS = ('practice', 'qualifying', 'race')
SPOKEN = dict(practice='practice session', qualifying='qualifying', race='race')
MAX_SETUPS = 50
MAX_NAME = 40
_require = access._require


def _values(value):
    """The declarations of one part; the session type is the part itself."""
    _require(isinstance(value, dict) and 'session' not in value)
    return access.validate_setup(value)


def _parts(value):
    _require(isinstance(value, dict) and not set(value) - set(SESSIONS))
    return {kind: _values(value[kind]) for kind in SESSIONS if kind in value}


def _part(current):
    """Until a session type is chosen, values belong to the race."""
    return current['session'] or 'race'


def _name(value):
    _require(isinstance(value, str), message='Give the setup a name')
    value = ' '.join(value.split())
    _require(0 < len(value) <= MAX_NAME and value.isprintable(),
             message=f'A setup name has 1 to {MAX_NAME} characters')
    return value


def _empty():
    return dict(version=1, revision=0, setups=[],
                current=dict(setup=None, session=None, parts={}, confirmed=False))


def _valid(doc):
    _require(isinstance(doc, dict) and doc.get('version') == 1 and type(doc.get('revision')) is int
             and isinstance(doc.get('setups'), list) and len(doc['setups']) <= MAX_SETUPS
             and isinstance(doc.get('current'), dict))
    setups = []
    for row in doc['setups']:
        _require(isinstance(row, dict) and isinstance(row.get('id'), str) and 0 < len(row['id']) <= 64)
        setups.append(dict(id=row['id'], name=_name(row.get('name')), parts=_parts(row.get('parts'))))
    ids = [row['id'] for row in setups]
    current = doc['current']
    _require(len(set(ids)) == len(ids) and current.get('setup') in (None, *ids)
             and current.get('session') in (None, *SESSIONS) and type(current.get('confirmed')) is bool)
    return dict(version=1, revision=doc['revision'], setups=setups,
                current=dict(setup=current['setup'], session=current['session'],
                             parts=_parts(current.get('parts')), confirmed=current['confirmed']))


def describe(setup):
    """The session type and its length for a spoken line: 'race, 12 laps'."""
    parts = [SPOKEN[setup['session']]] if setup.get('session') else []
    for field, unit in (('laps', 'lap'), ('duration_min', 'minute')):
        if setup.get(field):
            parts.append(f"{setup[field]:g} {unit}{'' if setup[field] == 1 else 's'}")
    return ', '.join(parts) or 'no race setup'


def needs_confirmation(current):
    """Only a choice between several session types can be wrong."""
    return len(current['parts']) > 1 and not current['confirmed']


class Library:
    """The setups of one profile. Without a path it lives in memory only."""

    def __init__(self, path=None):
        self.path = str(path) if path else None
        self._lock = threading.RLock()
        self._doc, self._stamp = _empty(), None

    @classmethod
    def for_profile(cls, runtime):
        return cls(os.path.join(os.path.abspath(runtime), FILE))

    def _file_stamp(self):
        try:
            info = os.stat(self.path)
        except FileNotFoundError:
            return None
        return info.st_mtime_ns, info.st_size

    def _read(self):
        if self.path is None:
            return self._doc
        try:
            stamp = self._file_stamp()
            if stamp is None:
                self._doc = _empty()
            elif stamp != self._stamp:
                self._doc = _valid(gt7_context._load(self.path))
            self._stamp = stamp
            return self._doc
        except (OSError, ValueError, TypeError, RecursionError) as exc:
            self._stamp = None
            raise access.RadioError('settings_unavailable', 'Race setups are unreadable; repair locally') from exc

    def _change(self, change, expected=None):
        """Apply `change(doc)` to the newest document and store it when it differs."""
        def run():
            old = self._read()
            _require(expected is None or type(expected) is int and expected == old['revision'],
                     'conflict', 'Race setups changed; reload before saving')
            doc = copy.deepcopy(old)
            change(doc)
            if doc != old:
                doc['revision'] += 1
                doc = _valid(doc)
                if self.path is not None:
                    gt7_context._atomic(self.path, doc)
                    self._stamp = self._file_stamp()
                self._doc = doc
            return self.view()
        with self._lock:
            if self.path is None:
                return run()
            try:
                with gt7_context._file_lock(self.path):
                    return run()
            except gt7_context.Conflict as exc:
                raise access.RadioError('conflict', 'Race setups are busy; retry') from exc
            except OSError as exc:
                raise access.RadioError('settings_unavailable', 'Race setups could not be stored') from exc

    def view(self):
        """Every setup, plus the working copy with its state."""
        with self._lock:
            doc = self._read()
            current = doc['current']
            stored = next((s for s in doc['setups'] if s['id'] == current['setup']), None)
            return copy.deepcopy(dict(
                version=1, revision=doc['revision'], setups=doc['setups'], selected=current['setup'],
                name=stored['name'] if stored else None, session=current['session'], parts=current['parts'],
                confirmed=not needs_confirmation(current),
                changed=current['parts'] != (stored['parts'] if stored else {})))

    def setup(self):
        """The declarations in use, in the shape the radio assesses."""
        with self._lock:
            current = self._read()['current']
            values = copy.deepcopy(current['parts'].get(_part(current), {}))
            return dict(values, session=current['session']) if current['session'] else values

    # --- changes ---------------------------------------------------------------------------

    @staticmethod
    def _row(doc, ident):
        row = next((s for s in doc['setups'] if s['id'] == ident), None)
        _require(row is not None, message='This race setup no longer exists')
        return row

    @staticmethod
    def _free_name(doc, value, ident=None):
        value = _name(value)
        _require(all(s['id'] == ident or s['name'].casefold() != value.casefold() for s in doc['setups']),
                 message='Another race setup has this name')
        return value

    @staticmethod
    def _choose(current, kind):
        _require(kind in SESSIONS, message='Choose practice, qualifying or race')
        current['parts'].setdefault(kind, {})
        current.update(session=kind, confirmed=True)

    def _use(self, doc, row, kind=None):
        current = doc['current']
        parts = copy.deepcopy(row['parts'])
        kept = current['session'] if current['session'] in parts else next(iter(parts), None)
        current.update(setup=row['id'], parts=parts, session=kept, confirmed=False)
        if kind is not None:
            self._choose(current, kind)

    def _create(self, doc, name, parts):
        _require(len(doc['setups']) < MAX_SETUPS, message=f'At most {MAX_SETUPS} race setups; delete one first')
        row = dict(id=uuid.uuid4().hex, name=self._free_name(doc, name), parts=copy.deepcopy(parts))
        doc['setups'].append(row)
        return row

    def command(self, body):
        """One validated change from the desk, the Control Center or the CLI."""
        _require(isinstance(body, dict) and isinstance(body.get('action'), str))
        action = body['action']
        fields = dict(create={'name'}, copy={'id', 'name'}, rename={'id', 'name'}, delete={'id'}, save={'values'},
                      use={'id', 'session'}, session={'session'}, confirm=set(), edit={'values'},
                      drop_part={'session'}, next=set()).get(action)
        _require(fields is not None and not set(body) - fields - {'action', 'expected'}, message='Unknown race setup command')
        return self._change(lambda doc: getattr(self, '_do_' + action)(doc, body), body.get('expected'))

    def _do_create(self, doc, body):
        self._use(doc, self._create(doc, body.get('name'), {'race': {}}), 'race')

    def _do_copy(self, doc, body):
        self._use(doc, self._create(doc, body.get('name'), self._row(doc, body.get('id'))['parts']))

    def _do_rename(self, doc, body):
        row = self._row(doc, body.get('id'))
        row['name'] = self._free_name(doc, body.get('name'), row['id'])

    def _do_delete(self, doc, body):
        row = self._row(doc, body.get('id'))
        doc['setups'].remove(row)
        if doc['current']['setup'] == row['id']:
            doc['current'] = _empty()['current']

    def _do_save(self, doc, body):
        current = doc['current']
        if 'values' in body:
            self._do_edit(doc, body)
        _require(current['setup'] is not None, message='Choose or create a race setup first')
        self._row(doc, current['setup'])['parts'] = copy.deepcopy(current['parts'])

    def _do_use(self, doc, body):
        self._use(doc, self._row(doc, body.get('id')), body.get('session'))

    def _do_next(self, doc, _body):
        _require(doc['setups'], message='No race setup is stored')
        ids = [s['id'] for s in doc['setups']]
        index = ids.index(doc['current']['setup']) + 1 if doc['current']['setup'] in ids else 0
        self._use(doc, doc['setups'][index % len(ids)])

    def _do_session(self, doc, body):
        self._choose(doc['current'], body.get('session'))

    def _do_drop_part(self, doc, body):
        current = doc['current']
        _require(body.get('session') in current['parts'], message='The setup has no such part')
        del current['parts'][body['session']]
        if current['session'] == body['session']:
            current.update(session=next((k for k in SESSIONS if k in current['parts']), None), confirmed=False)

    def _do_confirm(self, doc, _body):
        _require(doc['current']['session'] is not None, message='Choose practice, qualifying or race first')
        doc['current']['confirmed'] = True

    def _do_edit(self, doc, body):
        current = doc['current']
        current['parts'][_part(current)] = _values(body.get('values'))

    def declare(self, changes, part=None):
        """Spoken values on top of the ones in use, or of the named part; a session type
        switches the part first."""
        def change(doc):
            current, values = doc['current'], dict(changes)
            if values.get('session'):
                self._choose(current, values.pop('session'))
            kind = part or _part(current)
            current['parts'][kind] = _values(access.merge_setup(current['parts'].get(kind, {}), values))
        return self._change(change)

    def new_session(self):
        """The last choice stays in use until the driver confirms it."""
        def change(doc):
            doc['current']['confirmed'] = False
        return self._change(change)

    def event_start(self):
        """The chosen setup as stored, unconfirmed; values of no setup are gone."""
        def change(doc):
            row = next((s for s in doc['setups'] if s['id'] == doc['current']['setup']), None)
            kind = doc['current']['session']
            doc['current'] = _empty()['current']
            if row is not None:
                doc['current']['session'] = kind
                self._use(doc, row)
        return self._change(change)


class Session:
    """The setup in use bound to the telemetry session, plus its confirmed tyre change."""

    def __init__(self, library=None, prefill=None):
        self.library = library or Library()
        self._lock = threading.RLock()
        self._prefill = prefill  # what the recording context declares (#1079)
        self._declared = {}      # its values, used while the library has none
        self._binding = None
        self._revision = 0
        self._setup = {}
        self._service = None
        self._driven = False

    def _library_setup(self):
        try:
            return self.library.setup()
        except access.RadioError:
            return {}  # An unreadable library never stops live telemetry.

    def _context(self):
        try:
            return access.validate_setup(self._prefill() or {}) if callable(self._prefill) else {}
        except (access.RadioError, OSError, ValueError, TypeError):
            return {}  # An unreadable or invalid context leaves the setup undeclared.

    def _bind(self, binding):
        old, self._binding = self._binding, copy.deepcopy(binding)
        self._service = None
        if old is not None:
            self._revision += 1
        if binding is None:
            return
        same = old is not None and all(old.get(k) == binding.get(k) for k in ('generation', 'session_id'))
        context = self._context()
        if same:
            # Someone edited the recording context of this session: the newest values count.
            changes = {k: v for k, v in context.items() if self._declared.get(k) != v}
            if changes and self._library_setup():
                if changes.get('laps') is not None:
                    changes['duration_min'] = None
                elif changes.get('duration_min') is not None:
                    changes['laps'] = None
                self.library.declare(changes)
        elif self._driven:
            self._driven = False
            try:
                self.library.new_session()
            except access.RadioError:
                pass  # Unreadable setups are reported where they are managed.
        self._declared = context

    def read(self, binding):
        with self._lock:
            rebound = binding != self._binding
            if rebound:
                self._bind(binding)
            setup = self._library_setup() or (dict(self._declared) if binding is not None else {})
            if setup != self._setup:
                self._setup = setup
                self._revision += 0 if rebound else 1
            return copy.deepcopy(dict(version=1, binding=self._binding, revision=self._revision,
                                      setup=self._setup, service=self._service))

    def driven(self):
        """A completed lap uses up the confirmation: the next session asks again."""
        self._driven = True

    def declare(self, binding, changes=None, compound=None, lap_id=None, part=None, unknown_tyres=False):
        """A spoken setup change or tyre change, no revision check: the voice command
        itself is the newest intent."""
        with self._lock:
            before = self.read(binding)['revision']
            if compound is not None or unknown_tyres:
                self._confirm(binding, compound, lap_id, unknown_tyres)
            else:
                self._adopt()
                self.library.declare(changes, part)
            return self._changed(binding, before)

    def _adopt(self):
        """The first own value keeps what the recording context declared."""
        if self._declared and self._binding is not None and not self._library_setup():
            self.library.declare(self._declared)

    def _changed(self, binding, before):
        result = self.read(binding)
        if result['revision'] == before:
            self._revision += 1
            result = self.read(binding)
        return result

    def _confirm(self, binding, compound, lap_id, unknown=False):
        _require(binding is not None, 'session_unavailable', 'No active telemetry session')
        _require(compound in gt7_context.COMPOUNDS or unknown and compound is None)
        fitted = list((self._service or {}).get('fitted', []))
        self._service = dict(compound=compound, lap_id=lap_id, confirmed_at=time.time(),
                             revision=self._revision + 1, fitted=(fitted + ([compound] if compound else []))[-32:])

    def update(self, binding, body, service=False, lap_id=None):
        with self._lock:
            before = self.read(binding)['revision']
            field = 'compound' if service else 'setup'
            _require(isinstance(body, dict) and set(body) == {'binding', 'expected', field})
            _require(type(body['expected']) is int and body['expected'] == before and body['binding'] == binding,
                     'conflict', 'Radio session or setup changed; reload')
            if service:
                self._confirm(binding, body['compound'], lap_id)
            else:
                setup = access.validate_setup(body['setup'])
                if setup.get('session'):
                    self.library.command(dict(action='session', session=setup['session']))
                self.library.command(dict(action='edit', values={k: v for k, v in setup.items() if k != 'session'}))
            return self._changed(binding, before)
