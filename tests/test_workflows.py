#!/usr/bin/env python3
"""Stdlib checks that every third-party GitHub Actions step is pinned to a full
commit SHA and that gitleaks is pinned to a version plus checksum rather than
'latest'. A moving tag can be repointed upstream and would then run in CI with
the job's token. (#100)
Run: python3 tests/test_workflows.py"""
import glob, os, re, shutil, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WF_DIR = os.path.join(ROOT, ".github", "workflows")
ACTIONS_DIR = os.path.join(ROOT, ".github", "actions")
APT_ACTION = os.path.join(ACTIONS_DIR, "apt-install", "action.yml")

_USES_RE = re.compile(r"^\s*-?\s*uses:\s*(\S+)")
_SHA_RE = re.compile(r"@[0-9a-f]{40}$")


def _uses_lines():
    """Yield (workflow_basename, line_no, ref) for every `uses:` in the workflows,
    skipping local (./) action references (which are never SHA-pinned)."""
    for path in sorted(glob.glob(os.path.join(WF_DIR, "*.yml"))):
        with open(path, encoding="utf-8") as fh:
            for i, line in enumerate(fh, 1):
                m = _USES_RE.match(line)
                if not m:
                    continue
                ref = m.group(1)
                if ref.startswith("./") or ref.startswith("."):
                    continue
                yield os.path.basename(path), i, ref, line


def t_all_third_party_actions_are_sha_pinned():
    offenders = [f"{base}:{ln} {ref}"
                 for base, ln, ref, _line in _uses_lines()
                 if not _SHA_RE.search(ref)]
    assert not offenders, "un-pinned actions (use a full commit SHA): " + ", ".join(offenders)


def t_pinned_actions_keep_a_version_comment():
    # A SHA is opaque, so the trailing `# vX` comment is how a human and
    # Dependabot track which version it represents.
    missing = [f"{base}:{ln} {ref}"
               for base, ln, ref, line in _uses_lines()
               if _SHA_RE.search(ref) and "#" not in line.split(ref, 1)[1]]
    assert not missing, "SHA-pinned actions missing a '# version' comment: " + ", ".join(missing)


def t_gitleaks_is_pinned_with_checksum():
    with open(os.path.join(WF_DIR, "gitleaks.yml"), encoding="utf-8") as fh:
        text = fh.read()
    assert "releases/latest" not in text, "gitleaks must not install a moving 'latest'"
    assert re.search(r"[0-9a-f]{64}", text), "gitleaks download must be checksum-verified (sha256)"


# An unquoted YAML scalar may not contain ": ": the parser reads the second
# colon as a new mapping key and the whole workflow fails to load.
_SCALAR_RE = re.compile(r"^(\s*)(?:-\s+)?([\w.-]+):[ \t]+(?!$)(.*)$")
_BLOCK_RE = re.compile(r"^(\s*)(?:-\s+)?[\w.-]+:[ \t]*[|>][-+0-9]*\s*$")


def _unquoted_scalars():
    """Yield (basename, line_no, key, value) for plain scalars, skipping block bodies."""
    for path in sorted(glob.glob(os.path.join(WF_DIR, "*.yml"))):
        block_indent = None
        with open(path, encoding="utf-8") as fh:
            for i, raw in enumerate(fh, 1):
                line = raw.rstrip("\n")
                if block_indent is not None:
                    if not line.strip() or len(line) - len(line.lstrip()) > block_indent:
                        continue
                    block_indent = None
                if _BLOCK_RE.match(line):
                    block_indent = len(line) - len(line.lstrip())
                    continue
                m = _SCALAR_RE.match(line)
                if not m:
                    continue
                value = m.group(3).strip()
                if not value or value[0] in "\"'#|>&*[{":
                    continue
                yield os.path.basename(path), i, m.group(2), value


def t_workflow_downloads_retry_transient_server_errors():
    # #1097: one GitHub 504 on the pinned gitleaks download failed a required check.
    # The checksum still guards the artifact, so a bounded retry is safe.
    found = 0
    paths = sorted(glob.glob(os.path.join(WF_DIR, "*.yml")) + glob.glob(os.path.join(ACTIONS_DIR, "*", "action.yml")))
    for path in paths:
        name = os.path.relpath(path, ROOT)
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                if re.search(r"(^|[\s;|&(])curl\s", line):
                    found += 1
                    assert "--retry" in line and "--retry-all-errors" in line, (name, line.strip())
    assert found, "no curl download found: update this guard"


def t_plain_scalars_have_no_bare_colon():
    offenders = [f"{base}:{ln} {key}: {val}"
                 for base, ln, key, val in _unquoted_scalars()
                 if ": " in val.split(" #")[0]]
    assert not offenders, ("an unquoted value containing ': ' breaks the YAML parser "
                           "and the workflow never runs; quote it or reword: "
                           + "; ".join(offenders))


def _workflow_steps(base):
    """Step bodies of one workflow, split on the step-level `- name:` / `- uses:` lines."""
    with open(os.path.join(WF_DIR, base), encoding="utf-8") as fh:
        return re.split(r"\n(?=      - (?:name|uses):)", fh.read())[1:]


def t_workflows_run_apt_only_through_the_shared_action():
    for base in sorted(os.listdir(WF_DIR)):
        if not base.endswith(".yml"):
            continue
        with open(os.path.join(WF_DIR, base), encoding="utf-8") as fh:
            for i, line in enumerate(fh, 1):
                assert not re.search(r"\bapt(-get)?\s+(update|install)\b", line), (
                    f"{base}:{i} runs apt directly and would use the runner's regional mirror; "
                    "use ./.github/actions/apt-install")


def t_the_apt_action_skips_the_regional_mirror_and_bounds_every_download():
    with open(APT_ACTION, encoding="utf-8") as fh:
        text = fh.read()
    mirrors = re.findall(r"https?://[\w.-]+\.ubuntu\.com/ubuntu/", text)
    assert mirrors[:2] == ["https://archive.ubuntu.com/ubuntu/", "http://azure.archive.ubuntu.com/ubuntu/"], (
        "first the primary Ubuntu archive, then one other official mirror: " + repr(mirrors))
    assert "ec2" not in text, "the throttled AWS regional mirror must not be in the path"
    network = [ln for ln in text.splitlines() if re.search(r"apt-get .*(\bupdate\b|--download-only)", ln)]
    assert len(network) == 2 and all("timeout --kill-after" in ln for ln in network), (
        "apt update and the download each run under coreutils timeout: " + repr(network))
    assert "install -y --no-download" in text, "the install itself must only use the downloaded cache"
    apt = [ln for ln in text.splitlines() if re.search(r"\bapt-get\b", ln)]
    assert len(apt) == 3 and all('"${opts[@]}"' in ln for ln in apt), (
        "every apt-get call reads the same sources: " + repr(apt))
    assert 'opts+=(-o "Dir::Etc::sourceparts=$parts")' in text and 'mirror+file:$mirrors" "$f"' in text, (
        "only the Ubuntu sources go into the update, so a failing third-party source cannot fail it")
    assert "::error::" in text, "a failed download must say so instead of being cancelled"


def t_every_apt_install_step_has_a_step_timeout():
    for base in ("ci.yml", "event-sim.yml"):
        steps = [body for body in _workflow_steps(base) if "uses: ./.github/actions/apt-install" in body]
        assert any(re.search(r"^\s+packages:\s*ffmpeg\s*$", body, re.M) for body in steps), (
            f"{base} installs ffmpeg through ./.github/actions/apt-install")
    for base in sorted(os.listdir(WF_DIR)):
        if base.endswith(".yml"):
            for body in _workflow_steps(base):
                if "uses: ./.github/actions/apt-install" in body:
                    m = re.search(r"^\s+timeout-minutes:\s*(\d+)\s*$", body, re.M)
                    assert m and int(m.group(1)) >= 10, (
                        f"{base}: an apt-install step needs timeout-minutes >= 10, above the action's own limits")


def _preview_step(name):
    with open(os.path.join(WF_DIR, "preview.yml"), encoding="utf-8") as fh:
        text = fh.read()
    start = text.index("- name: " + name)
    end = text.find("\n      - name: ", start + 1)
    return text[start:end if end > 0 else len(text)]


def t_preview_publish_only_touches_preview_tags():
    step = _preview_step("(Re)create the rolling pre-release")
    guard = step.find('case "$TAG" in preview-*)')
    assert guard >= 0, "the publish step must refuse a tag outside preview-*"
    assert guard < step.index("gh release delete"), "the guard must run before any delete"


def t_preview_publish_waits_for_every_build():
    with open(os.path.join(WF_DIR, "preview.yml"), encoding="utf-8") as fh:
        text = fh.read()
    job = text[text.index("\n  publish:"):text.index("\n  comment:")]
    cond = next(line for line in job.splitlines() if line.strip().startswith("if:"))
    assert "needs.build.result == 'success'" in cond, \
        "a failed matrix build must keep the old pre-release, whose assets the PR comment links"


def t_preview_comment_lists_the_sender_assets():
    step = _preview_step("Post/refresh the download-links comment")
    for asset in ("racecast-sender-windows.exe", "racecast-sender-macos", "racecast-sender.py"):
        assert asset in step, f"the PR comment must link {asset}"


def t_a_preview_carries_the_stamped_sender_script():
    stamp = _preview_step("Add the driver sender script (one copy, from the Linux x86-64 job)")
    assert "if: matrix.os == 'ubuntu-latest'" in stamp, f"one build job stamps the script: {stamp}"
    assert 'python tools/stamp-sender.py --version "${{ needs.meta.outputs.version }}" --out racecast-sender.py' \
        in stamp, "the script names the preview version, so a sender can update to it"
    with open(os.path.join(WF_DIR, "preview.yml"), encoding="utf-8") as fh:
        wf = fh.read()
    assert "${{ matrix.os == 'ubuntu-latest' && 'racecast-sender.py' || '' }}" in wf, \
        "the build artifact carries the script to the publish job"


def t_ci_runs_the_film_stage_page_with_playwright_and_ffmpeg_required():
    steps = _workflow_steps("ci.yml")
    names = [re.match(r"\s*- (?:name|uses):\s*(.*)", b).group(1) for b in steps]
    stage = next((i for i, b in enumerate(steps) if "run: python tests/test_event_video.py" in b), None)
    assert stage is not None, "a CI step runs tests/test_event_video.py after the Playwright install"
    assert 'EVENT_VIDEO_REQUIRE_STAGE: "1"' in steps[stage], "a missing Playwright or ffmpeg fails that step"
    playwright = next(i for i, n in enumerate(names) if n.startswith("Install Playwright"))
    ffmpeg = [i for i, b in enumerate(steps) if re.search(r"^\s+packages:\s*ffmpeg\s*$", b, re.M)]
    assert playwright < stage and any(playwright < i < stage for i in ffmpeg), \
        f"Playwright and ffmpeg install in the same job before the stage step: {names[playwright:stage + 1]}"


def t_the_release_carries_every_file_the_setup_page_downloads():
    with open(os.path.join(WF_DIR, "release.yml"), encoding="utf-8") as fh:
        release = fh.read()
    with open(os.path.join(ROOT, "src", "docs", "slides", "sender-setup.html"), encoding="utf-8") as fh:
        page = fh.read()
    linked = set(re.findall(r"release \+ '([\w.-]+)'", page))
    assert linked == {"racecast-sender.py", "racecast-sender-windows.exe", "racecast-sender-macos"}, linked
    uploads = re.findall(r'gh release upload "\$\{\{ github.ref_name \}\}" stamped/racecast-sender.py', release)
    assert len(uploads) == 1, "one release step uploads the sender script"
    assert 'python tools/stamp-sender.py --version "${{ github.ref_name }}" --out stamped/racecast-sender.py' \
        in release, "the uploaded script carries the release version"
    step = release[release.rindex("- name:", 0, release.index(uploads[0])):release.index(uploads[0])]
    assert "if: matrix.os == 'ubuntu-latest'" in step, f"only one matrix job uploads the script: {step}"
    for asset in ("racecast-sender-windows.exe", "racecast-sender-macos"):
        assert "sender_asset: " + asset in release, f"the release uploads {asset}"


def _job(base, name):
    with open(os.path.join(WF_DIR, base), encoding="utf-8") as fh:
        m = re.search(r"^  %s:\n((?:    .*\n|\n)+)" % re.escape(name), fh.read(), re.M)
    assert m, f"{base} has no job {name}"
    return m.group(1)


def t_ci_plays_every_bundled_scenario_and_needs_them_to_pass():
    folder = os.path.join(ROOT, "tools", "event-sim", "scenarios")
    bundled = sorted(f[:-5] for f in os.listdir(folder) if f.endswith(".toml"))
    job = _job("ci.yml", "event-sim")
    played = sorted(s for line in re.findall(r"^            scenarios: (.+)$", job, re.M) for s in line.split())
    whole = set()
    for name in bundled:
        with open(os.path.join(folder, name + ".toml"), encoding="utf-8") as fh:
            whole |= set(re.findall(r'^\[part\]\nof = "([\w.-]+)"$', fh.read(), re.M))
    assert whole == {"full"}, f"only full is played as its parts: {whole}"
    assert played == sorted(set(bundled) - whole), f"each scenario runs in exactly one shard: {played} != {bundled}"
    assert "--no-skips" in job, "a skipped step fails the gate"
    assert re.search(r"^    needs: \[.*\bevent-sim\b.*\bmain-tested\b.*\]", _job("ci.yml", "ci-ok"), re.M), \
        "ci-ok, the required check, waits for both"


MAIN_RUN = "&event=push&branch=main"


def t_the_release_pr_waits_for_a_green_main():
    job = _job("ci.yml", "main-tested")
    assert "if: needs.scope.outputs.release_only == 'true'" in job, "it runs for the release PR only"
    assert MAIN_RUN in job, "a pull request's green run skips macOS and ARM64, so only main's own run counts"
    assert "pull_request.base.sha" in job, "it asks for the main commit the release ships"


def t_a_tag_is_built_only_after_ci_passed_on_main_for_its_commit():
    gate = _job("release.yml", "ci-gate")
    assert MAIN_RUN in gate, "a pull request's green run skips macOS and ARM64, so only main's own run counts"
    assert "merge-base --is-ancestor" in gate, gate
    assert "CHANGELOG\\.md|version\\.txt|\\.release-please-manifest\\.json" in gate, "a release commit is judged by its parent"
    assert "needs: [create-release, ci-gate]" in _job("release.yml", "build"), "no build before the gate"
    assert "needs:" not in _job("release.yml", "create-release"), "the release turns into a draft at once, gate or not"


def t_release_please_finds_its_notes_file_and_never_runs_twice_at_once():
    with open(os.path.join(WF_DIR, "release-please.yml"), encoding="utf-8") as fh:
        text = fh.read()
    heal = text.find("run: python3 tools/release_notes_heal.py")
    assert 0 < heal < text.find("uses: googleapis/release-please-action"), \
        "the notes file must be back before release-please reads it"
    assert re.search(r"^concurrency:\n  group: release-please\n  cancel-in-progress: false$", text, re.M), \
        "a parallel or cancelled run can leave the notes branch without its file"


def t_macos_runs_after_the_merge_not_on_a_pull_request():
    for name in ("test", "native-package"):
        os_line = next(ln for ln in _job("ci.yml", name).splitlines() if ln.strip().startswith("os:"))
        on_pr, _, otherwise = os_line.partition("github.event_name == 'pull_request' &&")[2].partition("||")
        assert "macos-latest" not in on_pr and "windows-latest" in on_pr, f"{name}: a PR waits for no macOS runner: {os_line}"
        assert "macos-latest" in otherwise, f"{name}: main still runs on macOS, main-tested holds the release for it: {os_line}"


def t_windows_runs_the_suite_in_two_halves_and_every_other_system_runs_it_whole():
    job = _job("ci.yml", "test")
    assert re.search(r"^        half: \[1, 2\]$", job, re.M), "both halves are in the matrix"
    for name in ("ubuntu-latest", "macos-latest", "ubuntu-24.04-arm"):
        assert re.search(rf"- os: {re.escape(name)}\n\s+half: 2\n", job), f"{name} has no second half"
    assert not re.search(r"- os: windows-latest\n\s+half:", job), "Windows runs both halves"
    assert "run: python tools/run-tests.py ${{ runner.os == 'Windows' && format('--part {0}/2', matrix.half) || '' }}" in job, \
        "only Windows runs a part"


def t_the_guests_desk_page_is_checked_where_a_browser_and_deno_are_installed():
    job = _job("ci.yml", "visual")
    step = re.search(r'PUBLIC_DESK_REQUIRE_BROWSER: "1"\n\s+run: python tests/test_public_desk_page\.py', job)
    assert step, "the visual job runs the page and fails instead of skipping"
    assert 0 < job.find("denoland/setup-deno@") < step.start(), "deno runs the Worker"


def t_linux_arm64_is_tested_on_main_not_on_a_pull_request():
    job = _job("ci.yml", "test")
    os_line = next(ln for ln in job.splitlines() if ln.strip().startswith("os:"))
    on_pr, _, otherwise = os_line.partition("github.event_name == 'pull_request' &&")[2].partition("||")
    assert "ubuntu-24.04-arm" in otherwise, f"main tests the system of the ARM64 binary: {os_line}"
    assert "ubuntu-24.04-arm" not in on_pr, f"a PR starts no ARM64 test: {os_line}"
    assert re.search(r'- os: ubuntu-24\.04-arm\n\s+python-version: "3\.13"', job), "ARM64 runs the ship version only"
    assert re.search(r"^    needs: \[.*\btest\b.*\]", _job("ci.yml", "ci-ok"), re.M), "ci-ok waits for the test jobs"


def t_the_binary_builds_leave_the_test_suite_to_ci_and_keep_their_smoke_test():
    for base in ("release.yml", "preview.yml"):
        job = _job(base, "build")
        assert "run-tests" not in job, f"{base}: CI ran the suite for this commit, the build does not repeat it"
        assert "run: python tools/build-binary.py --version" in job and "--skip-smoke" not in job, \
            f"{base}: the build smoke-tests its binary"


def t_the_preview_builds_get_their_unacquired_jobs_rerun_too():
    with open(os.path.join(WF_DIR, "rerun-unacquired.yml"), encoding="utf-8") as fh:
        text = fh.read()
    assert re.search(r"workflows: \[CI, Preview\]", text), "the preview's macOS build waits for a runner as well"
    with open(os.path.join(WF_DIR, "preview.yml"), encoding="utf-8") as fh:
        assert re.search(r"^name: Preview$", fh.read(), re.M), "workflow_run names the preview workflow by its name"


def t_a_release_is_public_only_with_all_its_files():
    with open(os.path.join(WF_DIR, "release.yml"), encoding="utf-8") as fh:
        release = fh.read()
    assert "--draft=true" in _job("release.yml", "create-release"), "a release without files is a draft"
    publish = _job("release.yml", "publish")
    assert "needs: build" in publish and "--draft=false" in publish, publish
    files = re.search(r"FILES: >-\n((?:            .*\n)+)", publish).group(1).split()
    built = re.findall(r"^\s+(?:- )?(?:asset|sender_asset): (\S+)$", release, re.M)
    assert sorted(files) == sorted(built + ["racecast-sender.py"]), f"publish checks every uploaded file: {files}"


def _ci_ok_script():
    with open(os.path.join(WF_DIR, "ci.yml"), encoding="utf-8") as fh:
        lines = fh.read().split("\n")
    job = lines.index("  ci-ok:")
    start = next(i for i in range(job, len(lines)) if lines[i].strip() == "run: |") + 1
    indent = len(lines[start]) - len(lines[start].lstrip())
    body = []
    for line in lines[start:]:
        if line.strip() and len(line) - len(line.lstrip()) < indent:
            break
        body.append(line[indent:])
    return "\n".join(body)


def _bash():
    """Git's bash on Windows, where a bare `bash` can be the WSL launcher in System32."""
    if os.name != "nt":
        return "bash"
    git = shutil.which("git")
    assert git, "Git for Windows is on PATH in CI"
    folder = os.path.dirname(git)
    for _ in range(3):
        folder = os.path.dirname(folder)
        bash = os.path.join(folder, "bin", "bash.exe")
        if os.path.isfile(bash):
            return bash
    raise AssertionError(f"no Git bash above {git}")


def t_ci_ok_passes_only_when_every_job_succeeded_or_was_skipped():
    script = _ci_ok_script()
    bash = _bash()

    def passes(results):
        return subprocess.run([bash, "-e", "-c", script], env=dict(os.environ, RESULTS=results),
                              capture_output=True).returncode == 0
    assert passes("success skipped success"), "a job skipped on purpose keeps ci-ok green"
    assert not passes(""), "no job result is no evidence"
    for bad in ("failure", "cancelled", "abandoned", "neutral"):
        assert not passes(f"success {bad} success"), \
            f"ci-ok must fail on a needed job whose result is {bad!r}, not only on failure and cancelled"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
