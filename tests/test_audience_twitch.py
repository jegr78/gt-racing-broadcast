"""Explicit Twitch targets, OAuth metadata and metric semantics stay independent."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/scripts"))
import audience_twitch as tw

CLIENT = "fixtureclientid"
CHANNEL = "12345"
ACCESS = "fixture-access-token-one"
REFRESH = "fixture-refresh/%+=token"
DEVICE = "fixture-device-private-code"
USER_CODE = "ABCDEFGH"


def rejects(fn, *args, **kw):
    try:
        fn(*args, **kw)
    except ValueError:
        return  # Invalid metadata must fail before publication.
    raise AssertionError("Invalid provider metadata was accepted")


def t_channel_selection_is_local_explicit_and_canonical():
    assert tw.channel_target(" Racing_League ") == {"login": "racing_league"}
    assert tw.channel_target("https://www.twitch.tv/Racing_League") == {
        "login": "racing_league"
    }
    assert tw.channel_target("twitch.tv/racing_league") == {"login": "racing_league"}
    assert tw.channel_target(CHANNEL) == {"id": CHANNEL}
    assert tw.channel_target("@12345") == {"login": "12345"}
    for value in (
        "https://evil.invalid/racing",
        "https://twitch.tv.evil.invalid/racing",
        "https://user@twitch.tv/racing",
        "https://twitch.tv:443/racing",
        "https://twitch.tv/popout/racing",
        "file:///tmp/racing",
        True,
        "",
    ):
        rejects(tw.channel_target, value)
    payload = {
        "data": [
            {"id": CHANNEL, "login": "racing_league", "display_name": "Racing League"}
        ]
    }
    assert tw.channel_snapshot(payload, {"login": "racing_league"}) == {
        "id": CHANNEL,
        "login": "racing_league",
        "title": "Racing League",
    }
    rejects(tw.channel_snapshot, payload, {"login": "other"})
    rejects(tw.channel_snapshot, {"data": []}, {"login": "racing_league"})


def t_current_live_viewers_distinguish_offline_missing_and_real_zero():
    row = {"user_id": CHANNEL, "type": "live", "viewer_count": 0}
    assert tw.stream_snapshot({"data": [row]}, CHANNEL) == ("live", 0)
    assert tw.stream_snapshot({"data": []}, CHANNEL) == ("offline", None)
    for value in (None, True, -1, "not a count", 1.5, float("nan")):
        assert (
            tw.stream_snapshot({"data": [{**row, "viewer_count": value}]}, CHANNEL)[1]
            is None
        )
    rejects(tw.stream_snapshot, {"data": [{**row, "user_id": "999"}]}, CHANNEL)


def t_active_subscriptions_use_total_rather_than_page_length_or_points():
    payload = {
        "data": [{"broadcaster_id": CHANNEL, "user_id": "777"}],
        "total": 761,
        "points": 2400,
        "pagination": {"cursor": "next"},
    }
    assert tw.subscriptions_snapshot(payload, CHANNEL) == 761
    assert (
        tw.subscriptions_snapshot({"data": [], "total": 0, "points": 0}, CHANNEL) == 0
    )
    assert tw.subscriptions_snapshot({"data": [], "points": 750}, CHANNEL) is None
    for total in (True, -1, 1.5, float("inf")):
        assert tw.subscriptions_snapshot({"data": [], "total": total}, CHANNEL) is None
    rejects(
        tw.subscriptions_snapshot,
        {**payload, "data": [{"broadcaster_id": "999"}]},
        CHANNEL,
    )


def t_validated_identity_and_granted_scopes_are_authoritative():
    data = {
        "client_id": CLIENT,
        "user_id": CHANNEL,
        "login": "racing_league",
        "scopes": ["channel:read:subscriptions"],
        "expires_in": 3600,
    }
    result = tw.validation_snapshot(data, CLIENT)
    assert result and result["id"] == CHANNEL and result["login"] == "racing_league"
    assert (
        result["scopes"] == ["channel:read:subscriptions"] and result["expires"] == 3600
    )
    assert tw.validation_snapshot({**data, "scopes": []}, CLIENT)["scopes"] == []
    for changes in (
        {"client_id": "other"},
        {"user_id": None},
        {"login": None},
        {"scopes": {}},
        {"expires_in": True},
        {"expires_in": 0},
    ):
        rejects(tw.validation_snapshot, {**data, **changes}, CLIENT)


def t_device_approval_exposes_only_the_validated_public_code_and_official_uri():
    url = "https://www.twitch.tv/activate?public=true&device-code=" + USER_CODE
    data = {
        "device_code": DEVICE,
        "user_code": USER_CODE,
        "verification_uri": url,
        "expires_in": 1800,
        "interval": 5,
    }
    parsed = tw.device_snapshot(data)
    assert parsed and parsed["uri"] == url and parsed["user"] == USER_CODE
    short = "https://www.twitch.tv/activate?device-code=" + USER_CODE
    parsed = tw.device_snapshot({**data, "verification_uri": short})
    assert parsed["uri"] == short, "Twitch also answers without public=true"
    assert (
        parsed["device"] == DEVICE
        and parsed["expires"] == 1800
        and parsed["interval"] == 5
    )
    for uri in (
        "https://evil.invalid/activate",
        "https://www.twitch.tv.evil.invalid/activate",
        "https://user@www.twitch.tv/activate",
        "https://www.twitch.tv:443/activate",
        "https://www.twitch.tv/activate?public=true&device-code=" + DEVICE,
        "https://www.twitch.tv/activate?device-code=" + DEVICE,
        "https://www.twitch.tv/activate?public=true",
        "https://www.twitch.tv/activate?public=false&device-code=" + USER_CODE,
        url + "&extra=one",
        url + "#fragment",
    ):
        rejects(tw.device_snapshot, {**data, "verification_uri": uri})
    for changes in (
        {"interval": 0},
        {"expires_in": True},
        {"expires_in": 0},
        {"user_code": DEVICE},
    ):
        rejects(tw.device_snapshot, {**data, **changes})


def t_complete_opaque_token_pair_is_required_before_any_activation():
    data = {
        "access_token": ACCESS,
        "refresh_token": REFRESH,
        "expires_in": 14400,
        "token_type": "bearer",
        "scope": ["channel:read:subscriptions"],
    }
    result = tw.token_snapshot(data)
    assert (
        result
        and result["access"] == ACCESS
        and result["refresh"] == REFRESH
        and result["expires"] == 14400
    )
    for changes in (
        {"access_token": ""},
        {"refresh_token": None},
        {"access_token": "secret\r\ninjected"},
        {"expires_in": True},
        {"expires_in": 0},
        {"token_type": "wrong"},
    ):
        rejects(tw.token_snapshot, {**data, **changes})


def t_request_plans_fix_destinations_keep_credentials_out_of_urls_and_minimize_scope():
    from urllib.parse import parse_qs

    plan = tw.request_plan("device", CLIENT)
    assert plan and plan["url"] == "https://id.twitch.tv/oauth2/device", plan
    assert plan["allow_redirects"] is False and plan["timeout"] == 5
    assert parse_qs(plan["data"].decode()) == {
        "client_id": [CLIENT],
        "scopes": [tw.SCOPE],
    }
    plan = tw.request_plan("exchange", CLIENT, device=DEVICE)
    assert DEVICE not in plan["url"]
    fields = parse_qs(plan["data"].decode())
    assert fields["device_code"] == [DEVICE] and fields["scopes"] == [tw.SCOPE]
    assert fields["grant_type"] == ["urn:ietf:params:oauth:grant-type:device_code"]
    plan = tw.request_plan("device", CLIENT, scopes=tw.SCOPE + " " + tw.TITLE_SCOPE)
    assert parse_qs(plan["data"].decode())["scopes"] == [tw.SCOPE + " " + tw.TITLE_SCOPE]
    plan = tw.request_plan("title", CLIENT, access=ACCESS, channel=CHANNEL, title="Größe \U0001f3c1")
    assert plan["method"] == "PATCH" and ACCESS not in plan["url"]
    assert plan["url"] == "https://api.twitch.tv/helix/channels?broadcaster_id=" + CHANNEL
    assert json.loads(plan["data"]) == {"title": "Größe \U0001f3c1"}
    assert plan["headers"]["Content-Type"] == "application/json"
    for bad in ("", " ", "x" * 141, None):
        rejects(tw.request_plan, "title", CLIENT, access=ACCESS, channel=CHANNEL, title=bad)
    plan = tw.request_plan("refresh", CLIENT, refresh=REFRESH)
    assert REFRESH not in plan["url"]
    assert parse_qs(plan["data"].decode()) == {
        "client_id": [CLIENT],
        "grant_type": ["refresh_token"],
        "refresh_token": [REFRESH],
    }
    plan = tw.request_plan("validate", CLIENT, access=ACCESS)
    assert (
        plan["headers"]["Authorization"] == "OAuth " + ACCESS
        and ACCESS not in plan["url"]
    )
    plan = tw.request_plan("viewers", CLIENT, access=ACCESS, channel=CHANNEL)
    assert plan["url"] == "https://api.twitch.tv/helix/streams?user_id=" + CHANNEL
    assert plan["headers"]["Authorization"] == "Bearer " + ACCESS
    assert plan["headers"]["Client-Id"] == CLIENT and plan["data"] is None
    plan = tw.request_plan("subscriptions", CLIENT, access=ACCESS, channel=CHANNEL)
    assert plan["url"].endswith("subscriptions?broadcaster_id=" + CHANNEL + "&first=1")
    plan = tw.request_plan("followers", CLIENT, access=ACCESS, channel=CHANNEL)
    assert plan["url"] == ("https://api.twitch.tv/helix/channels/followers?broadcaster_id="
                           + CHANNEL + "&first=1")
    # Twitch lists no follower without the moderator scope, only the total.
    assert tw.followers_snapshot({"total": 0, "data": []}) == 0
    for bad in ({"data": []}, {"total": -1, "data": []}, {"total": "5", "data": []}):
        assert tw.followers_snapshot(bad) is None, bad
    for operation, values in (
        ("https://evil.invalid", {}),
        ("viewers", {"access": ACCESS, "channel": "https://evil.invalid"}),
        ("user", {"access": ACCESS, "target": {"id": CHANNEL, "login": "other"}}),
    ):
        try:
            tw.request_plan(operation, CLIENT, **values)
        except ValueError:
            pass  # Unsafe plans must fail before the transport can issue them.
        else:
            raise AssertionError("Unsafe Twitch request plan accepted")


def t_oauth_and_helix_errors_are_safe_and_rate_limits_have_bounded_delays():
    secret = "fixture-private-error-token"
    cases = [
        (
            "exchange",
            400,
            {"error": "Bad Request", "message": "authorization_pending"},
            "pending",
        ),
        ("exchange", 400, {"message": "slow_down"}, "slow_down"),
        ("refresh", 400, {"message": "Invalid refresh token"}, "auth"),
        ("validate", 401, {"message": secret}, "auth"),
        ("subscriptions", 403, {"message": secret}, "permission"),
        ("device", 400, {"message": secret}, "setup"),
        ("viewers", 503, {"message": secret}, "temporary"),
    ]
    for operation, status, payload, code in cases:
        error = tw.failure(operation, status, payload, {})
        assert error.code == code, (operation, error.code)
        assert secret not in str(error) and "Invalid refresh token" not in str(error)
    for headers, expected in (
        ({"Retry-After": "17"}, 17),
        ({"Ratelimit-Reset": "1030"}, 30),
        ({"Retry-After": "-4"}, 1),
        ({"Retry-After": "999999"}, 900),
        ({"Ratelimit-Reset": "not a time"}, 60),
    ):
        error = tw.failure("viewers", 429, {"message": secret}, headers, now=1000)
        assert (
            error.code == "rate_limit"
            and error.transient
            and error.retry_after == expected
        ), (headers, error.retry_after)


def t_retry_header_dates_are_aware_bounded_and_safe_on_platform_errors():
    from unittest.mock import patch

    for value in ("Thu, 01 Jan 1970 00:16:50", "9" * 5000):
        error = tw.failure("viewers", 429, {}, {"Retry-After": value}, now=1000)
        assert error.retry_after == 60, (
            "Malformed Retry-After date or size was accepted"
        )
    with patch.object(
        tw, "parsedate_to_datetime", side_effect=OSError("fixture-private-time-error")
    ):
        error = tw.failure(
            "viewers",
            429,
            {},
            {"Retry-After": "Thu, 01 Jan 1970 00:16:50 GMT"},
            now=1000,
        )
        assert error.code == "rate_limit" and error.retry_after == 60
        assert "fixture-private" not in str(error)


if __name__ == "__main__":
    for name, fn in tuple(globals().items()):
        if name.startswith("t_"):
            fn()
            print("PASS", name)
