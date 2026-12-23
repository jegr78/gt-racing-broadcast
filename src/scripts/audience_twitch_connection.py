"""Relay-owned Twitch authorization and demanded metrics with private credentials."""

from copy import deepcopy
from pathlib import Path
import threading
import time

from audience_admin import UserError
from audience_connections import StorageError
from audience_twitch_storage import CredentialFiles
from audience_widgets import MetricCache, Sample, Store, normalize, wanted_metrics
from audience_twitch_device import Attempt
from audience_twitch_refresh import Rotation
import audience_twitch as tw
import broadcast_chat
import twitch_title

METRICS = ("viewers", "subscriptions", "followers")
METRIC_ERROR = (
    "Twitch metric request failed; check metric availability and permissions"
)


def refresh_lead(pair):
    """Seconds before local expiry to rotate a ready token pair proactively.

    Five minutes for normal multi-hour Twitch tokens, a tenth of the issued
    lifetime for unusually short ones, so a fresh token never rotates at once."""
    return min(300, pair["expires"] / 10)


def selection(value):
    if not isinstance(value, dict):
        raise ValueError("Invalid saved Twitch selection")
    client = tw.client_id(value.get("clientId"))
    target = value.get("target")
    if not isinstance(target, dict):
        raise ValueError("Invalid saved Twitch target")
    target = tw.channel_snapshot(
        {
            "data": [
                {
                    "id": target.get("id"),
                    "login": target.get("login"),
                    "display_name": target.get("title"),
                }
            ]
        },
        {"id": target.get("id")},
    )
    return client, target


def credentials(pair, account):
    return {
        "phase": "ready",
        "pair": dict(pair),
        "account": {
            key: deepcopy(account[key])
            for key in ("id", "login", "scopes", "expires", "expiresAtWall")
        },
    }


class Service:
    def __init__(
        self,
        profile,
        runtime,
        cache=None,
        *,
        definitions=None,
        fetch=tw.request,
        clock=time.time,
        monotonic=time.monotonic,
    ):
        self.owner = Path(profile).name
        self.profile_env = Path(profile) / "profile.env"
        self.files = CredentialFiles(
            Path(profile) / "audience-twitch.json",
            Path(runtime) / "audience-twitch.json",
            self.owner,
        )
        self.cache = cache if cache is not None else MetricCache()
        self.definitions = definitions or (
            lambda: Store(Path(profile) / "audience.json").read()["widgets"]
        )
        self.fetch, self.clock, self.monotonic = fetch, clock, monotonic
        self.lock, self.work = threading.RLock(), threading.Lock()
        self.stop, self.wake = threading.Event(), threading.Event()
        self.thread = None
        self.generation = 0
        self.setup = self.rotation = None
        self.client, self.target = "", None
        self.pair = self.account = None
        self.connection_id = None
        self.ready = False
        # trusted: the held access token was validated by this process and not
        # rejected since; only then may it serve metrics during a rotation.
        self.trusted = False
        # resume: the saved credentials are mid-refresh from an earlier process.
        self.resume = False
        self.error = self.storage_error = ""
        self.phase = "disconnected"
        self.stream_state = "unknown"
        self.validation_due = self.retry_due = 0
        self.due = {metric: 0 for metric in METRICS}
        self.backoff = {metric: 0 for metric in METRICS}
        self.metric_failed = set()
        public = self.files.read_public()
        if public and public.get("target") is not None:
            try:
                self.client, self.target = selection(public)
                if public.get("enabled") is True:
                    # Tokens never travel with a profile, so only a new device
                    # approval on this machine can authorize these targets.
                    self.error = tw.reauthorize(
                        "Twitch is not authorized on this machine for these "
                        "imported or unpaired targets"
                    )
            except ValueError:
                self.error = "Saved Twitch target is invalid; select it again"
        loaded = self.files.load()
        if loaded:
            try:
                client, target = selection(loaded[0])
                private = loaded[1]
                # "refreshing" with its pair: a restart interrupted a rotation;
                # resume it with the same refresh token. An old-format staged
                # file without a pair cannot be resumed (fails below).
                if private.get("phase") not in ("ready", "refreshing"):
                    raise ValueError("Unknown saved phase")
                raw = private.get("pair", {})
                pair = tw.token_snapshot({
                    "access_token": raw.get("access"),
                    "refresh_token": raw.get("refresh"),
                    "expires_in": raw.get("expires"),
                    "token_type": "bearer",
                })
                raw = private.get("account", {})
                account = tw.validation_snapshot(
                    {
                        "client_id": client,
                        "user_id": raw.get("id"),
                        "login": raw.get("login"),
                        "scopes": raw.get("scopes"),
                        "expires_in": raw.get("expires"),
                    },
                    client,
                )
                wall = raw.get("expiresAtWall")
                if (
                    isinstance(wall, bool)
                    or not isinstance(wall, (int, float))
                    or not 0 < wall < 1e12
                ):
                    raise ValueError("Invalid saved expiry")
                account.update(
                    expiresAtWall=wall,
                    expiresAtMono=self.monotonic() + max(0, wall - self.clock()),
                )
                self.client, self.target, self.pair, self.account = (
                    client,
                    target,
                    pair,
                    account,
                )
                self.connection_id = loaded[0]["connectionId"]
                self.phase, self.error = "validating", ""
                if private["phase"] == "refreshing":
                    self.resume, self.phase = True, "refreshing"
                    self.error = "Resuming an interrupted Twitch token refresh"
            except (ValueError, TypeError, AttributeError):
                # No usable token pair survived (old staged format or damaged
                # file): nothing is left to refresh, Twitch needs a new grant.
                self.error = tw.reauthorize(
                    "Saved Twitch authorization is incomplete or interrupted"
                )
                self.phase = "reconnect"

    def _invalidate(self, reason, metrics=METRICS):
        for metric in metrics:
            self.cache.publish(
                "twitch", metric, Sample(availability="unavailable", reason=reason)
            )

    def _remaining(self, account):
        """Seconds until the earliest of the monotonic and wall-clock deadlines.

        CLOCK_MONOTONIC stops during system sleep on macOS/Linux, so after a
        wake a token can look valid by monotonic time although it expired by
        the wall clock. A wall-clock jump can only make expiry earlier."""
        return min(
            account["expiresAtMono"] - self.monotonic(),
            account["expiresAtWall"] - self.clock(),
        )

    def _expire_authorization(self):
        if self.ready and self.account and self._remaining(self.account) <= 0:
            self.ready, self.phase = False, "validating"
            self._invalidate("Twitch authorization expired; waiting for validation")

    def sample(self, metric):
        if metric not in METRICS:
            raise ValueError("Unsupported Twitch metric")
        with self.lock:
            self._expire_authorization()
            return self.cache.read("twitch", metric)

    def _permissions(self):
        return {
            "viewers": self.ready,
            "subscriptions": bool(
                self.ready
                and self.target
                and self.account
                and self.target["id"] == self.account["id"]
                and tw.SCOPE in self.account["scopes"]
            ),
            "followers": self.ready,
            "title": bool(
                self.ready
                and self.target
                and self.account
                and self.target["id"] == self.account["id"]
                and tw.TITLE_SCOPE in self.account["scopes"]
            ),
        }

    def set_title(self, title, channel):
        """Set the stream title of the connected channel. "" or the reason it did not
        work; `channel` is the Channel tab's Twitch entry, which must be the same one."""
        with self.lock:
            self._expire_authorization()
            if not self.ready:
                return tw.reauthorize("Twitch is not connected") if self.pair is None else (
                    "the Twitch authorization is being renewed"
                )
            if not self._permissions()["title"]:
                return tw.reauthorize(
                    "the Twitch approval does not allow changing the title of this channel"
                )
            wanted = (broadcast_chat.twitch_login(channel) or "").lower()
            if wanted != self.target["login"]:
                return "Twitch is connected to %s, the Channel tab names %s" % (
                    self.target["login"], wanted or "no Twitch channel")
            generation = self.generation
            client, access, ident = self.client, self.pair["access"], self.target["id"]
        try:
            self.fetch("title", client, access=access, channel=ident, title=title)
        except tw.APIError as error:
            if error.code == "auth":
                with self.lock:
                    if self._current(generation):
                        self.validation_due = 0  # the worker validates, then refreshes
                        self.wake.set()
                return "Twitch rejected the authorization; racecast renews it"
            if error.code == "permission":
                return "Twitch does not allow this account to change the title"
            return str(error)
        except ValueError:
            return "Twitch does not accept this title"
        return ""

    def status(self):
        with self.lock:
            self._expire_authorization()
            return {
                "provider": "twitch",
                "profile": self.owner,
                "connected": self.ready,
                "phase": self.phase,
                "clientId": self.client,
                "target": deepcopy(self.target),
                "account": {
                    k: deepcopy(self.account[k]) for k in ("id", "login", "scopes")
                }
                if self.account
                else None,
                "permissions": self._permissions(),
                "streamState": self.stream_state,
                "error": self.storage_error
                or self.error
                or (METRIC_ERROR if self.metric_failed else ""),
                "metrics": {
                    metric: normalize(
                        {"source": "twitch", "metric": metric, "mode": "total"},
                        self.sample(metric),
                        now=self.clock(),
                    )
                    for metric in METRICS
                },
                "setup": self.setup.status() if self.setup else {"phase": "idle"},
            }

    def command(self, body):
        if not isinstance(body, dict) or body.get("expectedProfile") != self.owner:
            raise UserError("Active profile changed; reopen Twitch settings")
        with self.lock:
            if self.stop.is_set():
                raise UserError("Twitch service is stopping")
            action = body.get("action")
            if action == "verify":
                candidate = Attempt(
                    body.get("clientId"),
                    body.get("channel"),
                    fetch=self.fetch,
                    clock=self.clock,
                    monotonic=self.monotonic,
                    lock=self.lock,
                    scopes=tw.SCOPE + " " + tw.TITLE_SCOPE
                    if twitch_title.enabled(self.profile_env)
                    else None,
                )
                if self.setup:
                    self.setup.cancel()
                self.setup = candidate
                self.wake.set()
                return {"ok": True, "attempt": candidate.attempt}
            if action == "cancel":
                if self.setup:
                    self.setup.cancel()
                self.setup = None
            elif action == "activate":
                if not self.setup or body.get("attempt") != self.setup.attempt:
                    raise UserError("Verify this Twitch selection before activation")
                pair, account, target = self.setup.approved()
                client = self.setup.client
                try:
                    activated = self.files.activate(
                        {"clientId": client, "target": target},
                        credentials(pair, account),
                    )
                except StorageError as error:
                    self.storage_error = str(error)
                    raise
                self._cancel_active()
                self.connection_id = activated["connectionId"]
                self.pair, self.account, self.target, self.client = (
                    pair,
                    account,
                    target,
                    client,
                )
                self.ready = self.trusted = True
                self.phase = "ready"
                self.validation_due = self.monotonic() + min(
                    3600, max(1, self._remaining(account))
                )
                self.setup.cancel()
                self.setup = None
                self.error = self.storage_error = ""
                self._invalidate("Waiting for Twitch metrics")
                self.wake.set()
            elif action == "disconnect":
                self._cancel_active()
                if self.setup:
                    self.setup.cancel()
                self.setup = None
                self.phase = "disconnected"
                self.error = ""
                self._invalidate("Twitch disconnected")
                try:
                    self.files.disconnect()
                except StorageError as error:
                    self.storage_error = str(error)
                    raise
                self.storage_error = ""
            else:
                raise UserError("Unsupported Twitch connection action")
            return {"ok": True}

    def _cancel_active(self):
        self.generation += 1
        if self.rotation:
            self.rotation.cancel()
        self.rotation = None
        self.pair = self.account = None
        self.ready = self.trusted = self.resume = False
        self.due = {metric: 0 for metric in METRICS}
        self.backoff = {metric: 0 for metric in METRICS}
        self.metric_failed = set()
        self.retry_due = self.validation_due = 0
        self.stream_state = "unknown"

    def _current(self, generation):
        return generation == self.generation and not self.stop.is_set()

    def _reconnect(self, reason):
        self._cancel_active()
        self.phase, self.error = "reconnect", reason
        self._invalidate(reason)

    def _new_rotation(self, proactive=False, staged=False):
        client, target = self.client, deepcopy(self.target)
        deadline = [0]

        def stage():
            self.files.stage_refresh(self.connection_id)

        def exchange(token):
            started = self.monotonic()
            pair = tw.token_snapshot(self.fetch("refresh", client, refresh=token))
            deadline[0] = started + pair["expires"]
            return pair

        def validate(pair):
            started = self.monotonic()
            account = tw.validation_snapshot(
                self.fetch("validate", client, access=pair["access"]), client
            )
            limit = min(deadline[0], started + account["expires"])
            if limit <= self.monotonic():
                raise tw.APIError("auth", "Refreshed Twitch authorization expired")
            return {
                **account,
                "expiresAtMono": limit,
                "expiresAtWall": self.clock() + limit - self.monotonic(),
            }

        def persist(pair, account):
            if self._remaining(account) <= 0:
                raise tw.APIError("auth", "Rotated authorization expired before saving")
            activated = self.files.activate(
                {"clientId": client, "target": target}, credentials(pair, account)
            )
            self.connection_id = activated["connectionId"]

        self.rotation = Rotation(
            self.pair,
            self.account,
            stage=stage,
            exchange=exchange,
            validate=validate,
            persist=persist,
            lock=self.lock,
            staged=staged,
        )
        self.ready = False
        self.phase = "refreshing"
        if not proactive:
            self._invalidate("Refreshing Twitch authorization")
        # A routine rollover keeps the cached samples: the shared stale hold
        # bridges the pause, so widgets on air do not blank for a token swap.

    def _maintain(self):
        with self.lock:
            self._expire_authorization()
            if self.stop.is_set() or self.monotonic() < self.retry_due:
                return
            rotation, generation = self.rotation, self.generation
            if rotation is None:
                if self.pair is None:
                    return
                remaining = self._remaining(self.account)
                if self.resume:
                    # A restart interrupted a refresh: finish it without asking.
                    self.resume = False
                    self._new_rotation(staged=True)
                elif remaining <= 0 or (
                    self.ready and remaining <= refresh_lead(self.pair)
                ):
                    # Routine rollover, or a token that expired locally (also
                    # by wall clock after a sleep): validating it is pointless.
                    self._new_rotation(proactive=self.ready)
                elif self.monotonic() < self.validation_due:
                    return
                rotation = self.rotation
                if rotation is None:
                    pair, client, owner = (
                        deepcopy(self.pair),
                        self.client,
                        self.account["id"],
                    )
        if rotation:
            self._step(rotation, generation)
            return
        started = self.monotonic()
        failure = None
        try:
            account = tw.validation_snapshot(
                self.fetch("validate", client, access=pair["access"]), client
            )
            if account["id"] != owner:
                raise tw.IdentityError("Account changed")
            limit = started + account["expires"]
            if limit <= self.monotonic():
                raise tw.APIError(
                    "temporary", "Twitch validation expired in transit", True, 5
                )
            account.update(
                expiresAtMono=limit,
                expiresAtWall=self.clock() + limit - self.monotonic(),
            )
        except tw.APIError as error:
            failure = error
        except tw.IdentityError:
            failure = tw.APIError("identity", "Twitch authorization changed account")
        except Exception:
            # Malformed validation body: ambiguous, so validate again later.
            failure = tw.APIError("temporary", "Invalid Twitch validation", True, 60)
        with self.lock:
            if not self._current(generation):
                return
            if failure:
                if failure.code == "identity":
                    # The token now belongs to another account or client: only
                    # a new device approval can select the right one.
                    self._reconnect(
                        tw.reauthorize(
                            "The Twitch authorization changed account or application"
                        )
                    )
                    return
                if failure.code == "auth":
                    # Twitch rejected the access token, before or after its
                    # local expiry (revoked or re-issued, or the clock drifted).
                    # Its refresh token may still be good: refresh first; only a
                    # rejected refresh needs the producer (see Rotation).
                    self.trusted = False
                    self._new_rotation()
                    rotation = self.rotation
                else:
                    expired = self._remaining(self.account) <= 0
                    self.error = "Could not validate Twitch authorization; retrying"
                    self.retry_due = self.monotonic() + max(
                        5, min(900, failure.retry_after or 60)
                    )
                    if expired or not self.ready:
                        self.ready = False
                        self._invalidate(self.error)
                    else:
                        for metric in METRICS:
                            self.cache.fail("twitch", metric, self.error)
                    return
            else:
                self.account = account
                self.ready = self.trusted = True
                self.phase = "ready"
                self.validation_due = self.monotonic() + min(
                    3600, max(1, self._remaining(account))
                )
                self.error = ""
                if not self._permissions()["subscriptions"]:
                    self._invalidate(
                        "Subscription permission or broadcaster ownership is missing",
                        ("subscriptions",),
                    )
                return
        self._step(rotation, generation)

    def _step(self, rotation, generation):
        rotation.step()
        with self.lock:
            if not self._current(generation) or self.rotation is not rotation:
                return
            current = rotation.current()
            state = rotation.status()
            if state["phase"] == "ready" and current:
                self.pair, self.account = current
                self.rotation = None
                self.error = self.storage_error = ""
                if self._remaining(self.account) <= 0:
                    # Expired before it could be used (for example a sleep
                    # mid-rotation); its refresh token is saved and unspent.
                    self.ready = self.trusted = False
                    self._new_rotation()
                    return
                self.ready = self.trusted = True
                self.phase = "ready"
                self.validation_due = self.monotonic() + min(
                    3600, max(1, self._remaining(self.account))
                )
                self.due = {metric: 0 for metric in METRICS}
            elif state["phase"] == "reconnect":
                self._reconnect(state["error"])
            else:
                self.phase, self.error = state["phase"], state["error"]
                if state["phase"] == "storage_error":
                    self.storage_error = state["error"]
                if current and self.trusted and self._remaining(self.account) > 0:
                    # While the rotation still holds a pair (its exchange waits
                    # for a retry), the validated access token keeps serving.
                    self.ready = True
                self.retry_due = self.monotonic() + max(
                    5, min(900, state["retryAfter"])
                )

    def _poll(self, metric, generation, client, pair, target):
        failure = None
        try:
            payload = self.fetch(
                metric, client, access=pair["access"], channel=target["id"]
            )
            observed, wall = self.monotonic(), self.clock()
            if metric == "viewers":
                state, value = tw.stream_snapshot(payload, target["id"])
            elif metric == "followers":
                state, value = None, tw.followers_snapshot(payload)
            else:
                state, value = None, tw.subscriptions_snapshot(payload, target["id"])
        except tw.APIError as error:
            failure = error
        except Exception:
            failure = tw.APIError(
                "temporary", "Invalid Twitch metric response", True, 60
            )
        with self.lock:
            self._expire_authorization()
            if not self._current(generation) or not self.ready:
                return False
            if failure:
                if failure.code == "auth":
                    self.trusted = False
                    if self.rotation is not None:
                        # A refresh is already under way; stop using this token.
                        self.ready = False
                        self._invalidate("Refreshing Twitch authorization")
                    else:
                        self._invalidate(
                            "Twitch authorization needs validation", (metric,)
                        )
                        self.validation_due = 0
                elif failure.transient:
                    # Helix rate limits are one bucket per client/token, so a 429
                    # pauses every metric; other transient failures (5xx, invalid
                    # body) only back off the endpoint that failed.
                    until = self.monotonic() + max(30, min(900, failure.retry_after))
                    for name in METRICS if failure.code == "rate_limit" else (metric,):
                        self.backoff[name] = max(self.backoff[name], until)
                    self.cache.fail(
                        "twitch", metric, "Twitch metric temporarily unavailable"
                    )
                else:
                    self._invalidate(
                        "Twitch metric permission is unavailable", (metric,)
                    )
                self.metric_failed.add(metric)
                return failure.code == "auth"
            self.metric_failed.discard(metric)
            if state is not None:
                self.stream_state = state
            self.cache.publish(
                "twitch",
                metric,
                Sample(
                    value=value,
                    availability="available" if value is not None else "unavailable",
                    last_success=wall,
                    identity="twitch:channel:" + target["id"] + ":" + metric,
                    age_seconds=max(0, self.monotonic() - observed),
                    reason=""
                    if value is not None
                    else "Twitch stream is offline or the count is unavailable",
                ),
            )
        return False

    def _claim(self, metric, cadence, wanted):
        """Reserve one due metric request, or None when it must not run now."""
        with self.lock:
            self._expire_authorization()
            now = self.monotonic()
            if (
                self.stop.is_set()
                or not self.ready
                or metric not in wanted
                or not self._permissions()[metric]
                or now < max(self.backoff[metric], self.due[metric])
            ):
                return None
            self.due[metric] = now + cadence
            return (
                self.generation,
                self.client,
                deepcopy(self.pair),
                deepcopy(self.target),
            )

    def tick(self):
        if not self.work.acquire(blocking=False):
            return
        try:
            with self.lock:
                setup = self.setup
            if setup:
                setup.step()
            self._maintain()
            try:
                wanted = wanted_metrics(self.definitions(), "twitch")
            except Exception:
                wanted = set()
            for metric, cadence in (
                ("viewers", 30),
                ("subscriptions", 60),
                ("followers", 60),
            ):
                claim = self._claim(metric, cadence, wanted)
                if claim is None or not self._poll(metric, *claim):
                    continue
                # Twitch rejected the access token: validate, refresh if needed,
                # and retry the rejected call once with the refreshed token (a
                # completed rotation resets the schedule; otherwise no claim).
                self._maintain()
                claim = self._claim(metric, cadence, wanted)
                if claim is None or self._poll(metric, *claim):
                    break
        finally:
            self.work.release()

    def start(self):
        with self.lock:
            if self.thread is not None or self.stop.is_set():
                return
            self.thread = threading.Thread(
                target=self._run, name="audience-twitch", daemon=True
            )
            self.thread.start()

    def _run(self):
        while not self.stop.is_set():
            self.wake.clear()
            self.tick()
            self.wake.wait(1)

    def close(self):
        with self.lock:
            self._cancel_active()
            if self.setup:
                self.setup.cancel()
            self.setup = None
            self.stop.set()
            self.wake.set()
        if self.thread and self.thread is not threading.current_thread():
            self.thread.join(1)
