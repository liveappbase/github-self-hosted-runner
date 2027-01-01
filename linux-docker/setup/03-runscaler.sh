#!/usr/bin/env bash
# 03-runscaler.sh — runscaler as RS_USER: the binary (both checksums; a fresh host's only: ONE DOOR, below),
# runner-start, pool-ready, validate-class, the user unit, and ONE named config. Runs AS RS_USER, never root
# (linux-docker/README.md; needs this release's linux-docker/ as ~/build):
#   ssh RS_USER@<host> 'bash -s -- MODE' < linux-docker/setup/03-runscaler.sh
# The set names, groups and labels are the host config's (host.conf.example):
#   MODE real [DIGEST] every set: MAIN_SET   (group GROUP, labels self-hosted + MAIN_LABEL), the small lane
#                      SMALL_SET             (same group, labels self-hosted + SMALL_LABEL, 1 runner, its own
#                      cpu/memory: SMALL_CPU/SMALL_MEMORY) and each EXTRA<n>_SET (THE EXTRA SETS, below)
#   MODE real DIGEST --image-only   real, from a person's `pool-image.sh up` (NO EXPOSURE BEFORE THE COMPARE, below)
#   MODE render DIGEST STAGED   real's sets, for an image switch of the updater (below); it installs nothing
#   MODE stage VERSION RULE     real's sets and config.toml's image with runscaler VERSION, from `pool-image.sh
#                               runscaler` (THE STAGE, below)
#   MODE preview HOST_CONF POOL_ENV OUT   the render of a host config and pool.env not yet installed (THE PREVIEW)
# (The one-off modes `probe` and `c1` of the first install are cut, with the five host-config keys only they read.)
# THE IMAGE: DIGEST (sha256:<64 hex>) is an image of the local registry. With none, the image the installed config.toml
# RUNS NOW (image_of, pool-image.sh's own function), so a `03 real` after a change of pool.env's numbers, or after a
# release that changes an installed file, keeps the running image; RUN_USER's ~/run/image.ref (the full 02-d1.sh run's)
# is read only when there is no config.toml (a fresh host), and as hostile (PLAN D1): runner-release.sh's rr_read, one
# open that never follows a symlink and never blocks. A REJECTED image is refused in every mode, before anything.
# REJECTED: ~/.local/state/runner-updater/rejected (the folder of the updater lock, runner-release.sh's RR_LOCK), which
# the updater writes: one `sha256:<64 hex>` per line. No file, or an empty one, rejects nothing; any other content (a
# blank line, a CR, other text, not a regular file) REFUSES: a list that cannot be read is never read as "none".
# real: it installs the files above from ~/build, renders ~/.config/runner/config.real.new.toml (a .toml NAME:
# runscaler takes the config type from the extension) and runs the refusal controls on throwaway copies. Only when
# the token is in does it validate the render with runscaler's own strict `validate` and THEN install it as
# config.real.toml and config.toml. No token: no CONFIG is installed ("03 STOPPED", exit 3; runner-start, pool-ready,
# validate-class, the unit, and on a fresh host the binary are). A validate that is not PASS: config.toml is not
# touched. It does not start or restart runscaler (a running pool is fine: validate takes no lock). A config that
# registers a NEW set is rendered only with the unit stopped (a crash restart must not register it before the
# operator's go).
# THE START'S SECOND: real ends only in a later second than config.toml's new mtime (it writes the file anew, also with
# the same bytes), so a start right after it counts: the updater reads whole seconds, and a runscaler that started in
# the install's own second is, to it, not one on this config. The stage does not wait: pool-image.sh does, before its
# restart. A clock set back meanwhile ends the wait after 10 s: FAIL, with config.toml installed; with --image-only a
# WARN, because pool-image.sh up waits too.
# THE RUNSCALERS (runscaler 0.12 bump, slice H2a; the H2 plan's M-2; runscaler 0.22 bump H3, D1): the two this
# release knows, in ONE block (below): PINNED (v0.23.0-liveapp.4: TGZ_SHA, its release tarball's sha256,
# ~/build/dl/runner-linux-amd64.tar.gz of Install step 4; BIN_SHA, its `runner`'s) and WAY-BACK (v0.23.0-liveapp.3, the release
# before: WAYBACK_TGZ_SHA, WAYBACK_BIN_SHA). pool-image.sh reads BIN_SHA and WAYBACK_BIN_SHA from this file as data.
# A version is a tag (TAGRE): upstream's N.N.N (ysya/runscaler) or our fork's N.N.N-liveapp.N (liveappbase/runscaler,
# the D81 docker plan's A5, which moves today's pin to WAY-BACK). THE RUNSCALERS' FORM: a version that is not a tag, a
# sha256 that is not 64 hex (a pin A5 has not filled) or an ADVERTISING word that is not one: every mode refuses.
# ONE DOOR (the H2 plan's M-1, R-8): ~/bin/runner is written only by a rename of ~/bin/runner.new, which holds a
# VERSION's `runner` from its download (dl_of: Install step 4's file for the pinned one, the way back's own name), the
# tarball by its TGZ_SHA, the `runner` in it by its BIN_SHA and again once it is ~/bin/runner.new (a cut leaves no
# partial binary under the name; any exit before the rename removes runner.new, and the next run removes one a SIGKILL
# left). Two renames: real's, ONLY on a fresh host (no ~/bin/runner; the pinned one), and THE STAGE's. On a host with
# one, real leaves it as it is and validates with it. real and render REFUSE, before anything changes, a ~/bin/runner
# that is neither the pinned runscaler (BIN_SHA) nor the way-back one (WAYBACK_BIN_SHA), by sha256, naming
# `pool-image.sh runscaler`, the one step that changes it: an image switch (a person's up, the updater's switch) runs
# on v0.23.0-liveapp.4, or after a way back on v0.23.0-liveapp.3.
# THE STAGE (runscaler 0.12 bump, slice H2b-1; the H2 plan's M-3 (c) and (d), R-1, R-2): `stage VERSION RULE`, run by
# `pool-image.sh runscaler` under its lock, after its preconditions (it restarts runscaler itself, after this). VERSION
# is PINNED or WAYBACK (else usage, or REFUSE). In order: config.toml must name ONE image (the image the render names:
# no DIGEST, no image.ref); a ~/bin/runner.new, and a DEST.new of THE PUBLISH, a cut left are removed; the render
# (config.real.new.toml) is compared with config.toml BEFORE ANYTHING IS INSTALLED, by RULE: `content`,
# runner-release.sh's rr_same_config (comment lines and THE LOG-FILE LINE aside, the image lines equal: THE CONFIG
# COMPARE), or `bytes`, byte for byte (a config.toml installed after runscaler started: only this step's own render goes
# on, R-1); any other difference REFUSES with nothing installed (the render stays as config.real.new.toml for a person
# to compare, as real's). Then this release's runner-start, pool-ready, validate-class and unit (THE PUBLISH), each
# from ~/build and as published checked against its PIN (pool-image.sh's PINS: each starts with either runscaler),
# VERSION's `runner` into ~/bin/runner.new, and its `version` line; real's refusal controls; the token; runscaler's
# strict control and the
# validate of the render by `runner-start validate --staged` (THE STAGED BINARY: the selector makes runner-start hash
# and run ~/bin/runner.new). PASS only: config.real.toml and config.toml (each one rename) only when the render is not
# config.toml already (else config.toml keeps its mtime), THEN the rename of runner.new over ~/bin/runner. Every pair
# a restart can meet starts: the old binary and the old config; the old binary and the render (it has the line, which
# every runscaler since v0.10 needs); the new binary and the render. The INSTALLED binary may be any (unknown too): the
# stage replaces it.
# THE PUBLISH (slice H2b-1 review r1, Codex F1): real and the stage install each of runner-start, pool-ready,
# validate-class and the unit as DEST.new in DEST's own folder, check it (the stage: its PIN; real: its ~/build source,
# byte for byte), then rename it over DEST: the live file is never written in place, so a cut inside a copy (a power
# cut, a SIGKILL) leaves the file before or the one after, never a partial one (an empty unit file reads as masked
# after a reboot, and a partial runner-start starts nothing). Any exit before a rename removes that DEST.new (the
# trap: PUBS); one a SIGKILL left is removed by the next stage from its start, or by the next real's install.
# NO EXPOSURE BEFORE THE COMPARE (the H2 plan's H2-7): `real DIGEST --image-only` (a person's `pool-image.sh up`)
# REFUSES, after its validate and before it installs config.real.toml or config.toml, a render that differs from
# config.toml in more than the runner-image lines (runner-release.sh's rr_same_but_image, THE CONFIG COMPARE: comment
# lines and THE LOG-FILE LINE aside): a value of the host config or of pool.env that is not the one the pool runs
# never reaches config.toml, so no crash restart can run it. A bare `real` (Install step 9, a change of pool.env's
# numbers) installs what it renders.
# RUNSCALER'S LOG: the render's top-level `log-file` names LOGF, RS_USER's ~/.config/runner/runner.log, built from the
# host config's RS_USER as runner-start builds it: the runner.log the updater (runner-facts.sh's log_pos) and
# pool-image.sh's restart-cut scan read. runscaler v0.10 and later, with no log-file key, write their log elsewhere
# (~/.local/state/runner/runner.log), and the runner.log the readers read stays and never grows: a quiet log that looks
# healthy. runner-start runs a config only when its log-file is LOGF (H3 D2: a config with no log-file key under no
# runscaler).
# render DIGEST STAGED: renders real's sets with that image into STAGED (a .toml file in ~/.config/runner, other than
# config.toml and config.real.toml) and validates it. It INSTALLS NOTHING and runs none of real's refusal controls: it
# refuses when a file real installs is not, as installed, the one this release pins (each one's PIN is read from ONE
# copy, the PINS of ~/build/setup/pool-image.sh; runscaler's binary is one of the two THE RUNSCALERS names: ONE DOOR,
# above), when the render's sets are not
# config.toml's (an image switch never changes them), and with no token. Exit: 0 PASS (STAGED is the validated render);
# 4 API-ONLY (STAGED kept: the window's tries decide, plan D5); 1 anything else, with NOTHING staged (a STAGED from
# before is removed too, also when the host config refuses: the cleanup is set before it is read); 2 usage.
# THE VALIDATE: `runner-start validate`, its stdout AND stderr (runner-start refuses on stderr), is classified by the ONE
# VALIDATE RULE (~/bin/validate-class): it prints the whole output, then `VALIDATE <class>`. real installs only on PASS.
# WHILE A WINDOW IS THERE (S2b-3c-1 r3 FOLD, Opus r3 F8): real and render REFUSE, before anything else after the host
# config, while the updater's window journal ~/.local/state/runner-updater/window is there (open, or closed and not yet
# applied: `runner-updater status` says which), naming that status line; nothing changes (a STAGED that is there is the
# window's, and is left). A person's `03 real` of new numbers would otherwise complete a switch the window left waiting,
# and the next pass would read it as a hand change. The one exception: render run BY the window, the updater's child,
# which holds the updater lock on fd 9 (runner-release.sh's rr_held). Then 03 closes fd 9, so no child of it
# (runner-start, runscaler's validate) can keep the updater lock.
# NUMBERS: ~/.config/runner/pool.env (0600; CONCURRENT CPU MEMORY MAX SMALL_CPU SMALL_MEMORY, whole numbers), written
# once the pool's size is measured. real and render REFUSE without it. An env var of the same name that disagrees with
# what is used is refused: change the record, not the call. SMALL_MAX (optional, absent: 1) is the small lane's
# max-runners.
# THE EXTRA SETS (the D81 docker plan, A1): EXTRA<n>_SET and EXTRA<n>_LABEL in the host config (n = 1..9), and
# EXTRA<n>_MAX, EXTRA<n>_CPU, EXTRA<n>_MEMORY in pool.env: a set beyond MAIN_SET and SMALL_SET, with its own cpu and
# memory, rendered between the main set and the small lane (which stays the last set). All its keys or none; a set name
# once. With none, the render is byte for byte the two sets'. CONCURRENT is its own key: never above the sum of every
# set's max-runners, and below it only when the runscaler the render is for (the stage's VERSION, else ~/bin/runner,
# else the pinned one) is in ADVERTISING (THE RUNSCALERS): one that tells GitHub only the slots a set can get now.
# THE DOCKER SET (A2): an extra set the host config marks EXTRA<n>_DOCKER=yes (that value only) gives each job a daemon
# of its own: its [scaleset.docker], and no other table, gets daemon-mode "dind", dind-image (EXTRA<n>_DIND_DIGEST, a
# digest), dind-cpu, dind-memory and dind-pids-limit (pool.env's EXTRA<n>_DIND_CPU, _DIND_MEMORY, _DIND_PIDS, each
# needed) and dind-no-new-privileges true; with EXTRA<n>_DIND_CAPS=CAP:CAP... also dind-capabilities and
# dind-seccomp-profile; with EXTRA<n>_DIND_CAPS=privileged neither (a privileged daemon).
# THE SECCOMP PROFILE: the dind daemon's own, DIND_PROFILE (below; not 02-d1.sh's PROFILE, which is D1's daemon's):
# 02-d1.sh's userns-min plus the key calls as ENOSYS (B1 night 3: inner runc skips its session keyring on ENOSYS), as
# RS_USER's own copy in ~/build/config (the fork runs as RS_USER and opens it). Before it renders, 03 refuses when that
# file is not a regular file of RS_USER's, writable by RS_USER only and readable, or its sha256 is not DIND_PROFILE_SHA.
# runner-start pins the same sha256 and checks the file at each start (~/build changes with every release install).
# THE SLOTS (A2): the host config's DVITEST=on|off renders [slots]: the broker socket, dvitest, the off file in
# RS_USER's ~/.config/runner, lease-max-min 90, and the largest slot of any set (a Docker set's: its runner and its
# daemon). No DVITEST line: no [slots]. A Docker set or DVITEST needs a runscaler in ADVERTISING (the release with both).
# THE PREVIEW (the D81 docker plan, C2): `preview HOST_CONF POOL_ENV OUT` renders real's sets from HOST_CONF and
# POOL_ENV (each root's or the caller's, writable by its owner only; HOST_CONF's RS_USER is the caller) into OUT, a .toml
# file outside ~/.config/runner (its folder compared RESOLVED, at the arguments and again at the write: R/./, R/../runner/,
# a symlinked folder into R and a folder below R are all R's), for the runscaler this release pins (BIN_SHA): budget-check reads it before the root
# change installs the host config. It installs nothing, runs no validate and no control, asks D1 nothing and needs no
# token, and writes OUT only when the render is whole. The window, the installed files and ~/bin/runner are not read.
# NUMBERS are pool.env's own: no N_* variable 03 inherits is read as one.
# THE ARGUMENTS, and the cleanup, come before the host config (and so before `set -e`): a usage error changes nothing,
# and from here on nothing is staged unless this run stages it: at any exit but a render's PASS or API-ONLY, STAGED (one
# from before too) is removed, also when the host config refuses.
R=$HOME/.config/runner
TAGRE='^[0-9]+\.[0-9]+\.[0-9]+(-liveapp\.[0-9]+)?$'   # a runscaler's tag (THE RUNSCALERS): upstream's, or our fork's
outside_r() {   # outside_r OUT: OUT with its folder RESOLVED (realpath: no ., .. or symlink left), when that folder is
  # neither $R nor below it (THE PREVIEW); rc 1 otherwise, or when the folder is not there
  local d r; d=$(realpath -e -- "${1%/*}" 2> /dev/null) && [ -d "$d" ] && r=$(realpath -m -- "$R") || return 1
  [[ $d != "$r" && $d != "$r"/* ]] && echo "$d/${1##*/}"
}
usage() { echo "usage: 03-runscaler.sh real [DIGEST [--image-only]] | render DIGEST STAGED | stage VERSION content|bytes | preview HOST_CONF POOL_ENV OUT (DIGEST: sha256:<64 hex>; STAGED: a .toml file in $R, not config.toml or config.MODE.toml; VERSION: N.N.N or N.N.N-liveapp.N; OUT: a .toml file outside $R)"; exit 2; }
MODE=${1-} DIGEST= STAGED= ONLY= NEWBIN= VERSION= RULE= PHOST= PPOOL= POUT=
PUBS=()   # THE PUBLISH (the header): the DEST.new files any exit removes
case $MODE:$# in
  real:1) ;;
  real:2) DIGEST=$2 ;;
  real:3) DIGEST=$2; [ "$3" = --image-only ] || usage; ONLY=1 ;;
  render:3) DIGEST=$2 STAGED=$3
    case ${STAGED##*/} in config.toml|config.probe.toml|config.real.toml|config.c1.toml) usage ;; esac
    [[ ${STAGED%/*} == "$R" && ${STAGED##*/} =~ ^[A-Za-z0-9][A-Za-z0-9._-]*\.toml$ ]] || usage ;;
  stage:3) VERSION=$2 RULE=$3; [[ $VERSION =~ $TAGRE && $RULE =~ ^(content|bytes)$ ]] || usage ;;
  preview:4) PHOST=$2 PPOOL=$3 POUT=$4   # THE PREVIEW (the header)
    [[ $PHOST == /* && $PPOOL == /* && $POUT == /* && ${POUT##*/} =~ ^[A-Za-z0-9][A-Za-z0-9._-]*\.toml$ ]] || usage
    POUT=$(outside_r "$POUT") || usage ;;
  *) usage ;;
esac
[ -z "$DIGEST" ] || [[ $DIGEST =~ ^sha256:[0-9a-f]{64}$ ]] || usage
tmp=$(mktemp -d) || exit 1
kept=0
trap 'rm -rf "${tmp:?}"; [ -z "$NEWBIN" ] || rm -f -- "$NEWBIN"; [ "${#PUBS[@]}" = 0 ] || rm -f -- "${PUBS[@]}"; [ -z "$STAGED" ] || [ "$kept" = 1 ] || rm -f -- "$STAGED"' EXIT
set -euo pipefail
# THE HOST CONFIG: every value of this host (users, ports, addresses, names) is in HOST_CONF, root's file, never in
# this script; linux-docker/host.conf.example names each key. Absent, not root's, writable by another user, a line that
# is not KEY=value, any key twice (read or not) or a key missing: REFUSE on stderr, exit 1, before anything else runs.
HOST_CONF=/etc/liveapp-ci/host.conf
HOST_OWNERS=root   # who may own HOST_CONF: only 03's preview, after this block, widens it
host_conf() {   # host_conf SCRIPT KEY...: each named KEY's line in HOST_CONF sets that variable
  local me=$1 l k o seen=" "; shift
  o=$(stat -c '%a %U' "$HOST_CONF" 2>/dev/null) || { echo "$me: REFUSE no host config $HOST_CONF (linux-docker/README.md)" >&2; exit 1; }
  [[ $o =~ ^[0-7][0145][0145]\ $HOST_OWNERS$ ]] || { echo "$me: REFUSE $HOST_CONF must be $HOST_OWNERS's and writable by its owner only: [$o]" >&2; exit 1; }
  while IFS= read -r l || [ -n "$l" ]; do
    case $l in ''|'#'*) continue ;; esac
    [[ $l =~ ^([A-Z][A-Z0-9_]*)=([A-Za-z0-9][A-Za-z0-9._:/-]*)$ ]] || { echo "$me: REFUSE $HOST_CONF: want KEY=value, got [$l]" >&2; exit 1; }
    k=${BASH_REMATCH[1]}; [[ $seen != *" $k "* ]] || { echo "$me: REFUSE $HOST_CONF names $k twice" >&2; exit 1; }
    seen="$seen$k "; [[ " $* " == *" $k "* ]] || continue
    printf -v "$k" %s "${BASH_REMATCH[2]}"
  done < "$HOST_CONF"
  for k in "$@"; do [[ $seen == *" $k "* ]] || { echo "$me: REFUSE $HOST_CONF lacks $k (linux-docker/host.conf.example)" >&2; exit 1; }; done
}
if [ "$MODE" = preview ]; then HOST_CONF=$PHOST HOST_OWNERS="(root|$(id -un))"; fi   # THE PREVIEW (the header)
host_conf 03-runscaler.sh RUN_USER RS_USER REGISTRY_PORT RS_HEALTH_PORT IMAGE_NAME ORG_URL TOKEN_ENV TOKEN_FILE GROUP MAIN_SET MAIN_LABEL SMALL_SET SMALL_LABEL
[ "$MODE" != preview ] || [ "$RS_USER" = "$(id -un)" ] || { echo "03-runscaler.sh: REFUSE $HOST_CONF names RS_USER=$RS_USER, and this is $(id -un): preview renders the caller's own config" >&2; exit 1; }
host_opt() {   # host_opt KEY...: each named KEY that HOST_CONF has sets that variable (host_conf has checked the file)
  local l
  while IFS= read -r l || [ -n "$l" ]; do
    if [[ $l =~ ^([A-Z][A-Z0-9_]*)=([A-Za-z0-9][A-Za-z0-9._:/-]*)$ ]] && [[ " $* " == *" ${BASH_REMATCH[1]} "* ]]; then
      printf -v "${BASH_REMATCH[1]}" %s "${BASH_REMATCH[2]}"
    fi
  done < "$HOST_CONF"
}
OPT=DVITEST; for n in 1 2 3 4 5 6 7 8 9; do OPT+=" EXTRA${n}_SET EXTRA${n}_LABEL EXTRA${n}_DOCKER EXTRA${n}_DIND_DIGEST EXTRA${n}_DIND_CAPS"; done
for k in $OPT; do printf -v "$k" %s ''; done
# shellcheck disable=SC2086
host_opt $OPT
cd ~
B=$HOME/build; POOL=$R/pool.env; [ "$MODE" != preview ] || POOL=$PPOOL
D1=unix:///home/${RUN_USER}/run/docker.sock
LOGF=/home/${RS_USER}/.config/runner/runner.log   # RUNSCALER'S LOG (the header): what the render's log-file names
# THE RUNSCALERS (the header): PINNED, then WAY-BACK
PINNED=0.23.0-liveapp.4
TGZ_SHA=7b987f97449e3b78ba31f666b64f011e567d72494244630e2d3e92dc3d07b4af
BIN_SHA=fa5db38cd7ed7d8728ba06fa42d8c2d5f90dbea119b1d63efc433a4d165fccc0
WAYBACK=0.23.0-liveapp.3
WAYBACK_TGZ_SHA=17474de96336bfbfd4339acec61065ed3ffb7a530e52ec40ac84ab695282fad1
WAYBACK_BIN_SHA=a15f9007503cf5a70f9f6132398a137c906ecbb19440070df8a975a6e1d52109
# ADVERTISING: the runscalers (their `runner`'s sha256) that tell GitHub only the slots a set can get now, so the sets'
# max-runners may add up to more than `concurrent` (THE EXTRA SETS, the header). Our fork's releases do (from
# v0.23.0-liveapp.3); upstream's do not.
ADVERTISING="fa5db38cd7ed7d8728ba06fa42d8c2d5f90dbea119b1d63efc433a4d165fccc0 a15f9007503cf5a70f9f6132398a137c906ecbb19440070df8a975a6e1d52109"
# NARROW_DIND: the runscalers (their `runner`'s sha256) that can start a capability-list daemon (EXTRA<n>_DIND_CAPS=CAP:...:
# the fresh-cgroup entrypoint, our fork from v0.23.0-liveapp.4). An older one starts it only privileged: a list there
# would fail every Docker job, so a render for it with a list is refused (the way back: privileged first; README).
NARROW_DIND="fa5db38cd7ed7d8728ba06fa42d8c2d5f90dbea119b1d63efc433a4d165fccc0"
RB=$HOME/bin/runner   # ONE DOOR (the header)
dl_of() {   # dl_of VERSION: its download (THE RUNSCALERS, ONE DOOR): the pinned one's is Install step 4's file
  if [ "$1" = "$PINNED" ]; then echo "$B/dl/runner-linux-amd64.tar.gz"; else echo "$B/dl/runner-v$1-linux-amd64.tar.gz"; fi
}
BIN=$BIN_SHA TGZ=$TGZ_SHA DL=$(dl_of "$PINNED")   # what a binary install reads: real's the pinned one, THE STAGE's VERSION's
VSEL=   # runner-start validate's selector: --staged in THE STAGE (the header), so it runs ~/bin/runner.new
NOTCH="config.toml NOT changed"   # what a refusal after the render leaves
KEYS="CONCURRENT CPU MEMORY MAX SMALL_CPU SMALL_MEMORY"
PIMG=$B/setup/pool-image.sh   # its PINS are the ONE copy of the pins: render compares the installed files with them
REJECTED=$HOME/.local/state/runner-updater/rejected
IMGRE='^localhost:'"${REGISTRY_PORT}"'/'"${IMAGE_NAME}"'@sha256:[0-9a-f]{64}$'   # the image reference a config names
# What real installs from ~/build: SOURCE (in ~/build) DEST (in $HOME) MODE. render compares each DEST with SOURCE's PIN.
INSTALLS="bin/runner-start bin/runner-start 755
bin/pool-ready bin/pool-ready 755
bin/validate-class bin/validate-class 755
config/runscaler.service .config/systemd/user/runscaler.service 644"
publishes() {   # THE PUBLISH (the header): from here on every exit removes the four DEST.new (one a cut left too)
  local s d m
  PUBS=()
  while read -r s d m; do PUBS+=("$HOME/$d.new"); done <<< "$INSTALLS"
}
say() { printf '\n== %s\n' "$*"; }
ok() { echo "OK   $*"; }
die() { echo "FAIL $*"; exit 1; }
# THE RUNSCALERS' FORM (the header): a pin A5 has not filled refuses every mode, before anything changes
for k in PINNED WAYBACK; do [[ ${!k} =~ $TAGRE ]] || die "03's $k=[${!k}] is not a runscaler tag N.N.N or N.N.N-liveapp.N: fill the pin at A5 (the D81 docker plan): nothing changed"; done
for k in TGZ_SHA BIN_SHA WAYBACK_TGZ_SHA WAYBACK_BIN_SHA; do [[ ${!k} =~ ^[0-9a-f]{64}$ ]] || die "03's $k=[${!k}] is not a sha256 (64 hex): fill the pin at A5 (the release's tarball and its runner): nothing changed"; done
[[ $NARROW_DIND =~ ^([0-9a-f]{64}( [0-9a-f]{64})*)?$ ]] || die "03's NARROW_DIND=\"$NARROW_DIND\" is not sha256s (64 hex) apart by one space: nothing changed"
[[ $ADVERTISING =~ ^([0-9a-f]{64}( [0-9a-f]{64})*)?$ ]] || die "03's ADVERTISING=\"$ADVERTISING\" is not sha256s (64 hex) apart by one space: fill the pin at A5: nothing changed"
[ "$PINNED" != "$WAYBACK" ] || die "03's PINNED and WAYBACK are both $PINNED: fill the pin at A5 (WAYBACK is the pin before): nothing changed"
sha() { [ "$(sha256sum "$1" | cut -d' ' -f1)" = "$2" ] || die "sha256 $1"; }
image_of() {   # image_of FILE: the ONE runner-image all its sets name (one line per set); empty (and rc 1) when the sets
  # disagree or name none
  local imgs n; imgs=$(sed -n 's/^runner-image = "\(.*\)"$/\1/p' "$1" 2> /dev/null | sort -u)
  n=$(grep -c '^name = ' "$1" 2> /dev/null) || n=0
  [ "$n" -ge 2 ] && [ "$(grep -c '^runner-image = ' "$1" 2> /dev/null)" = "$n" ] && [ "$(printf '%s\n' "$imgs" | grep -c .)" = 1 ] \
    && [[ $imgs =~ $IMGRE ]] && echo "$imgs"
}
rejected() {   # rejected DIGEST: 0 = REJECTED lists it; 1 = it does not (no file, or an empty one). Any other content
  # REFUSES here (the header). The file is read ONCE, into a private copy.
  local n rc=0
  [ -e "$REJECTED" ] || [ -L "$REJECTED" ] || return 1
  { [ -f "$REJECTED" ] && [ -r "$REJECTED" ] && cat -- "$REJECTED" > "$tmp/rejected"; } \
    || die "cannot read the rejected digests $REJECTED (not a readable file): nothing changed"
  n=$(LC_ALL=C grep -c -v -x -E 'sha256:[0-9a-f]{64}' "$tmp/rejected") || rc=$?
  case $rc in
    0) die "$REJECTED holds $n line(s) that are not sha256:<64 hex>: the rejected digests cannot be read, and are never read as none; nothing changed" ;;
    1) ;;
    *) die "cannot read the rejected digests $REJECTED: nothing changed" ;;
  esac
  rc=0; n=$(LC_ALL=C grep -c -x -F -- "$1" "$tmp/rejected") || rc=$?
  case $rc in 0) return 0 ;; 1) return 1 ;; *) die "cannot read the rejected digests $REJECTED: nothing changed" ;; esac
}
read_pins() {   # the PINS block of pool-image.sh, as data: one "PATH HEX" line per `$B/PATH=HEX` line (its `$S03=HEX`
  # line pins this file); rc 1 when the block is absent, unclosed, or holds a line of another shape
  local l inb=0 end=0 out= re_b='^\$B/([A-Za-z0-9._/-]+)=([0-9a-f]{64})$' re_s='^\$S03=[0-9a-f]{64}$'
  { [ -f "$PIMG" ] && [ -r "$PIMG" ]; } || return 1
  while IFS= read -r l || [ -n "$l" ]; do
    if [ "$inb" = 0 ]; then [[ $l == 'PINS="'* ]] || continue; inb=1 l=${l#PINS=\"}; fi
    [[ $l != *\" ]] || { end=1; l=${l%\"}; }
    if [[ $l =~ $re_b ]]; then out+="${BASH_REMATCH[1]} ${BASH_REMATCH[2]}"$'\n'
    elif ! [[ $l =~ $re_s ]]; then return 1; fi
    [ "$end" = 0 ] || break
  done < "$PIMG"
  { [ "$end" = 1 ] && [ -n "$out" ]; } || return 1
  printf '%s' "$out"
}
WINDOW=$HOME/.local/state/runner-updater/window   # WHILE A WINDOW IS THERE (the header)
if [ "$MODE" != preview ] && { [ -e "$WINDOW" ] || [ -L "$WINDOW" ]; }; then
  # shellcheck source=runner-release.sh
  . "$B/setup/runner-release.sh" || { kept=1; die "cannot read $B/setup/runner-release.sh (~/build: this release's linux-docker/); nothing changed"; }
  if [ "$MODE" != render ] || ! rr_held; then
    kept=1   # a STAGED that is there is the window's: left as it is
    die "REFUSE 03 $MODE while the updater's window journal $WINDOW is there (a switch or a rollback the updater has not ended or applied): run \`runner-updater status\`, and run 03 again once it shows no window journal; nothing changed"
  fi
fi
exec 9>&-   # no child of 03 holds the updater lock (the header)
say "the numbers"
[ -e "$POOL" ] || die "no $POOL: the pool's numbers are not recorded, so '$MODE' is not rendered (README Install step 6 writes them)"
[ "$(stat -c '%a %U' "$POOL")" = "600 $(id -un)" ] || die "$POOL is not 0600 and owned by $(id -un)"
seen=" "
for v in "${!N_@}"; do unset "$v"; done   # NUMBERS are pool.env's own (the header): none inherited
while IFS= read -r line || [ -n "$line" ]; do
  case $line in ''|'#'*) continue ;; esac
  [[ $line =~ ^(CONCURRENT|CPU|MEMORY|MAX|SMALL_CPU|SMALL_MEMORY|SMALL_MAX|EXTRA[1-9]_(MAX|CPU|MEMORY|DIND_CPU|DIND_MEMORY|DIND_PIDS))=([1-9][0-9]*)$ ]] || die "$POOL: want KEY=whole number for $KEYS (and SMALL_MAX, EXTRA<n>_MAX, _CPU, _MEMORY), got [$line]"
  k=${BASH_REMATCH[1]}; [[ $seen != *" $k "* ]] || die "$POOL names $k twice"
  printf -v "N_$k" %s "${BASH_REMATCH[3]}"; seen="$seen$k "
done < "$POOL"
for k in $KEYS; do [[ $seen == *" $k "* ]] || die "$POOL lacks $k"; done
N_SMALL_MAX=${N_SMALL_MAX:-1}
src="$POOL (B4's record)"
for k in $KEYS; do
  n=N_$k; e=${!k:-}; [ -z "$e" ] || [ "$e" = "${!n}" ] || die "env $k=$e disagrees with $src ($k=${!n}): change the record, not the call"
done
# THE EXTRA SETS (the header): EXTRA<n>_SET and _LABEL in the host config, _MAX, _CPU and _MEMORY in pool.env, all or
# none; a set name once.
EXTRAS=(); SUM=$((N_MAX + N_SMALL_MAX)); names=" ${MAIN_SET} ${SMALL_SET} "
SLOT_CPU=$N_CPU SLOT_MEM=$N_MEMORY   # THE SLOTS (the header): the largest slot of any set
[ "$N_SMALL_CPU" -le "$SLOT_CPU" ] || SLOT_CPU=$N_SMALL_CPU; [ "$N_SMALL_MEMORY" -le "$SLOT_MEM" ] || SLOT_MEM=$N_SMALL_MEMORY
DOCKERS=0 PROFILED=0
for n in 1 2 3 4 5 6 7 8 9; do
  s=EXTRA${n}_SET l=EXTRA${n}_LABEL dk=EXTRA${n}_DOCKER dg=EXTRA${n}_DIND_DIGEST dc=EXTRA${n}_DIND_CAPS
  have=; for k in MAX CPU MEMORY DIND_CPU DIND_MEMORY DIND_PIDS; do v=N_EXTRA${n}_$k; [ -z "${!v:-}" ] || have+=" EXTRA${n}_$k"; done
  for k in "$dk" "$dg" "$dc"; do [ -z "${!k}" ] || have+=" $k"; done
  if [ -z "${!s}" ] && [ -z "${!l}" ] && [ -z "$have" ]; then continue; fi
  [ -n "${!s}" ] || die "EXTRA${n}: there is${have}, and the host config ($HOST_CONF) has no EXTRA${n}_SET"
  [ -n "${!l}" ] || die "EXTRA${n}: the host config ($HOST_CONF) has EXTRA${n}_SET and no EXTRA${n}_LABEL"
  # THE DOCKER SET (the header): EXTRA<n>_DOCKER=yes, nothing else
  case ${!dk} in
    yes) [[ ${!dg} =~ ^sha256:[0-9a-f]{64}$ ]] || die "EXTRA${n}: a Docker set needs EXTRA${n}_DIND_DIGEST=sha256:<64 hex> in the host config (the daemon image by digest: a tag floats), got [${!dg}]"
         if [ "${!dc}" = privileged ]; then :
         elif [[ ${!dc} =~ ^[A-Z][A-Z0-9_]*(:[A-Z][A-Z0-9_]*)*$ ]] && [ "$(tr ':' '\n' <<< "${!dc}" | sort | uniq -d)" = "" ]; then PROFILED=1
         else die "EXTRA${n}: a Docker set needs EXTRA${n}_DIND_CAPS in the host config: the daemon's capabilities (CAP:CAP..., each once) or privileged, got [${!dc}]"; fi
         for k in DIND_CPU DIND_MEMORY DIND_PIDS; do v=N_EXTRA${n}_$k; [ -n "${!v:-}" ] || die "EXTRA${n} (${!s}): a Docker set needs EXTRA${n}_$k in $src (0 would be unlimited)"; done
         DOCKERS=$((DOCKERS + 1)) ;;
    '') for k in DIND_CPU DIND_MEMORY DIND_PIDS; do v=N_EXTRA${n}_$k; [ -z "${!v:-}" ] || die "$src: EXTRA${n}_$k is for a Docker set, and EXTRA${n} is not one"; done
        for k in "$dg" "$dc"; do [ -z "${!k}" ] || die "the host config's $k is for a Docker set, and EXTRA${n} is not one (EXTRA${n}_DOCKER=yes marks one)"; done ;;
    *) die "the host config's EXTRA${n}_DOCKER=${!dk}: only EXTRA${n}_DOCKER=yes marks a Docker set" ;;
  esac
  for k in MAX CPU MEMORY; do v=N_EXTRA${n}_$k; [ -n "${!v:-}" ] || die "EXTRA${n} (${!s}): $src lacks EXTRA${n}_$k"; done
  [[ $names != *" ${!s} "* ]] || die "EXTRA${n}: the set name ${!s} is named twice"
  names+="${!s} "; EXTRAS+=("$n"); v=N_EXTRA${n}_MAX; SUM=$((SUM + ${!v}))
  c=N_EXTRA${n}_CPU g=N_EXTRA${n}_MEMORY dc=N_EXTRA${n}_DIND_CPU dg=N_EXTRA${n}_DIND_MEMORY
  c=$(( ${!c} + ${!dc:-0} )) g=$(( ${!g} + ${!dg:-0} ))   # a Docker set's slot: its runner and its daemon
  [ "$c" -le "$SLOT_CPU" ] || SLOT_CPU=$c; [ "$g" -le "$SLOT_MEM" ] || SLOT_MEM=$g
done
case $DVITEST in ''|on|off) ;; *) die "the host config's DVITEST=$DVITEST: want on or off (or no DVITEST line: no slots)" ;; esac
[ -z "$DVITEST" ] || ok "slots: dvitest $DVITEST, the largest slot $SLOT_CPU cpus and $SLOT_MEM MiB"
PROFILE=   # THE SECCOMP PROFILE (the header): DIND_PROFILE, RS_USER's own copy, by DIND_PROFILE_SHA
DIND_PROFILE=seccomp-dind-v29.9.0.json
DIND_PROFILE_SHA=aa9743c09d591700b812fe67f72c87ad982cd6df5d89234cc1301e75bf523ebb
if [ "$PROFILED" = 1 ]; then
  psha=$DIND_PROFILE_SHA
  PROFILE=/home/${RS_USER}/build/config/$DIND_PROFILE
  { [ -f "$PROFILE" ] && ! [ -L "$PROFILE" ] && [ -r "$PROFILE" ] && [[ $(stat -c '%U %a' "$PROFILE") =~ ^${RS_USER}\ [0-7][0145][0145]$ ]]; } \
    || die "the Docker set's seccomp profile $PROFILE is not a regular file of ${RS_USER}'s, writable by ${RS_USER} only, that ${RS_USER} can read (the fork opens it as ${RS_USER}; ~/build is this release's linux-docker/); nothing changed"
  [ "$(sha256sum < "$PROFILE" | cut -d' ' -f1)" = "$psha" ] || die "the seccomp profile $PROFILE: its sha256 is not DIND_PROFILE_SHA ($psha): ~/build is not this release's linux-docker/; nothing changed"
  ok "the Docker set's seccomp profile $PROFILE (sha256 = DIND_PROFILE_SHA)"
fi
# CONCURRENT is its own key (process-wide): at most the sum of the sets' max-runners; below it only with an ADVERTISING
# runscaler (checked once the runscaler is known, below).
[ "$N_CONCURRENT" -le "$SUM" ] || die "$src: CONCURRENT=$N_CONCURRENT is above the sum of the sets' max-runners ($SUM)"
ok "concurrent=$N_CONCURRENT cpu=$N_CPU memory=$N_MEMORY max-runners=$N_MAX small-lane cpu=$N_SMALL_CPU memory=$N_SMALL_MEMORY from $src"
for n in "${EXTRAS[@]}"; do v=EXTRA${n}_SET; m=N_EXTRA${n}_MAX c=N_EXTRA${n}_CPU g=N_EXTRA${n}_MEMORY dk=EXTRA${n}_DOCKER dc=EXTRA${n}_DIND_CAPS
  w=; [ "${!dk}" != yes ] || w=", a Docker set (its daemon: ${!dc/#privileged/privileged, no capability list})"
  ok "extra set ${!v}: max-runners=${!m} cpu=${!c} memory=${!g}$w"; done
[ "$N_SMALL_MAX" = 1 ] || ok "small-lane max-runners=$N_SMALL_MAX"

say "(d) ${RS_USER} reaches D1 through the shared socket; the image"
if [ "$MODE" != preview ]; then   # THE PREVIEW asks D1 nothing
  v=$(docker -H "$D1" version --format '{{.Server.Version}}' 2>&1) && ok "D1 answers ${RS_USER}: Docker $v" || die "D1 refuses ${RS_USER}: $v"
fi
if [ -n "$DIGEST" ]; then
  IMAGE=localhost:${REGISTRY_PORT}/${IMAGE_NAME}@$DIGEST; from="the argument"
elif [ -e "$R/config.toml" ] || [ -L "$R/config.toml" ]; then
  IMAGE=$(image_of "$R/config.toml") || die "config.toml does not name ONE runner image for every set, so there is no image it runs now to render: read $R/config.toml, or name the image (DIGEST); nothing changed"
  from="the image config.toml runs now"
elif [ "$MODE" = stage ]; then
  die "there is no config.toml: the runscaler step changes the runscaler of a host that runs one; a fresh host gets runscaler v$PINNED from 03 real (Install step 9); nothing changed"
else
  # RUN_USER's file, so read as hostile: runner-release.sh's rr_read (one open, no symlink, never blocks)
  # shellcheck source=runner-release.sh
  . "$B/setup/runner-release.sh" || die "cannot read $B/setup/runner-release.sh (~/build: this release's linux-docker/)"
  rr_read "/home/${RUN_USER}/run/image.ref" 1024 > "$tmp/image.ref" \
    || die "no config.toml and no image.ref from B2: /home/${RUN_USER}/run/image.ref: $RR_WHY"
  IMAGE=$(cat -- "$tmp/image.ref")
  from="image.ref: there is no config.toml yet"
fi
[[ $IMAGE =~ $IMGRE ]] && ok "image $IMAGE ($from)" || die "the image is not one strict digest reference: [$IMAGE]"
if rejected "${IMAGE#*@}"; then die "the image $IMAGE is rejected (listed in $REJECTED): nothing changed"; fi
ok "not a rejected image"

say "runscaler: ~/bin/runner (ONE DOOR: 03 installs one on a fresh host, and in THE STAGE)"
if [ "$MODE" = preview ]; then   # THE PREVIEW (the header)
  ok "preview: the render is for runscaler v$PINNED, the one this release pins; $RB is not read"
elif [ "$MODE" = stage ]; then   # THE STAGE (the header)
  case $VERSION in
    "$PINNED") BIN=$BIN_SHA TGZ=$TGZ_SHA ;;
    "$WAYBACK") BIN=$WAYBACK_BIN_SHA TGZ=$WAYBACK_TGZ_SHA ;;
    *) die "runscaler v$VERSION is neither v$PINNED (the one this release pins) nor v$WAYBACK (the way back): nothing changed" ;;
  esac
  DL=$(dl_of "$VERSION") VSEL=--staged NOTCH="config.toml and $RB NOT changed"
  NEWBIN=$RB.new   # from here on every exit before the rename removes it (the trap): one a cut left too
  publishes
  got=$(sha256sum < "$RB" 2> /dev/null) || got=none
  case ${got%% *} in
    "$BIN_SHA") was="runscaler v$PINNED" ;;
    "$WAYBACK_BIN_SHA") was="runscaler v$WAYBACK" ;;
    none) was="none" ;;
    *) was="a runscaler this release does not know (sha256 ${got:0:12})" ;;
  esac
  ok "$RB is $was; this stage puts runscaler v$VERSION in its place (from $DL)"
elif [ -e "$RB" ] || [ -L "$RB" ]; then
  got=$(sha256sum < "$RB" 2> /dev/null) || got=
  case ${got%% *} in
    "$BIN_SHA") ok "$RB is runscaler v$PINNED, the one this release pins: kept as it is" ;;
    "$WAYBACK_BIN_SHA") ok "$RB is runscaler v$WAYBACK, the way back: kept as it is" ;;
    *) what="nothing changed"; [ "$MODE" != render ] || what="nothing staged"
       die "$RB (sha256 ${got:0:12}) is neither runscaler v$PINNED (BIN_SHA) nor v$WAYBACK (WAYBACK_BIN_SHA), the two this release knows: 03 never replaces a runscaler that is there, and only pool-image.sh runscaler changes it; $what" ;;
  esac
elif [ "$MODE" = render ]; then
  die "there is no $RB, so the render cannot be validated: install this release first (03 real); nothing staged"
else
  ok "no $RB: a fresh host, so this run installs runscaler v$PINNED"
fi

runs=$BIN_SHA   # the runscaler this render is for (THE EXTRA SETS, the header)
if [ "$MODE" = stage ]; then runs=$BIN; elif [ "$MODE" != preview ] && { [ -e "$RB" ] || [ -L "$RB" ]; }; then runs=${got%% *}; fi
if [ "$DOCKERS" != 0 ] || [ -n "$DVITEST" ]; then   # THE DOCKER SET and THE SLOTS (the header): the fork's keys
  [[ " $ADVERTISING " == *" $runs "* ]] || die "a Docker set or DVITEST needs a runscaler in 03's ADVERTISING list (the release with daemon-mode dind's privileges and the slot pool), and this render is for sha256 ${runs:0:12}; nothing changed"
fi
if [ "$PROFILED" = 1 ]; then   # THE DOCKER SET with a capability list: a runscaler that can start that daemon
  [[ " $NARROW_DIND " == *" $runs "* ]] || die "a Docker set with a capability list (EXTRA<n>_DIND_CAPS=CAP:...) needs a runscaler in 03's NARROW_DIND list (one that starts that daemon), and this render is for sha256 ${runs:0:12}: mark the set privileged first (README, \"A Docker set's daemon\"); nothing changed"
fi
if [ "$N_CONCURRENT" -lt "$SUM" ]; then   # THE EXTRA SETS (the header): below the sum only with an ADVERTISING runscaler
  [[ " $ADVERTISING " == *" $runs "* ]] || die "$src: CONCURRENT=$N_CONCURRENT is below the sum of the sets' max-runners ($SUM), and the runscaler this render is for (sha256 ${runs:0:12}) tells GitHub its max-runners whatever is free: jobs would wait here while another home is free; nothing changed"
  ok "concurrent=$N_CONCURRENT is below the sum of max-runners ($SUM): the runscaler (sha256 ${runs:0:12}) advertises only the free slots"
fi
if [ "$MODE" = render ]; then
  say "render installs nothing: the installed files must be the ones this release pins (pool-image.sh's PINS), runscaler one of the two it knows"
  pins=$(read_pins) || die "$PIMG: no PINS block of \$S03=HEX and \$B/PATH=HEX lines, so the pins cannot be read; nothing staged"
  while read -r s d m; do
    pin=
    while read -r p h; do [ "$p" != "$s" ] || pin=$h; done <<< "$pins"
    [ -n "$pin" ] || die "$PIMG's PINS name no $s, which real installs: nothing staged"
    got=$(sha256sum < "$HOME/$d" 2> /dev/null) || got=
    [ "${got%% *}" = "$pin" ] || die "$HOME/$d is not the $s this release pins (pool-image.sh's PINS): install this release first (pool-image.sh up, or 03 real); nothing staged"
  done <<< "$INSTALLS"
  ok "$(while read -r s d m; do printf '%s ' "${d##*/}"; done <<< "$INSTALLS")are the pinned ones; runscaler is one of the two this release knows"
fi
pinned() {   # FILE SOURCE: FILE's sha256 is SOURCE's PIN (THE STAGE, R-2), else REFUSE
  local s h got pin=
  while read -r s h; do [ "$s" != "$2" ] || pin=$h; done <<< "$pins"
  got=$(sha256sum < "$1" 2> /dev/null) || got=
  { [ -n "$pin" ] && [ "${got%% *}" = "$pin" ]; } || die "$1 is not the $2 this release pins (pool-image.sh's PINS): install this release's files (README Install step 3); $NOTCH"
}
installs() {   # real's (before its render) and THE STAGE's (after its compare): this release's runner-start, pool-ready,
  # validate-class and the unit, each by THE PUBLISH (THE STAGE: each ~/build source and each DEST.new its PIN; real:
  # each DEST.new its source); a binary into ~/bin/runner.new on a fresh host (real, then renamed at once) and in THE
  # STAGE (renamed after config.toml)
  say "runner-start, pool-ready, validate-class, the unit; runscaler v${VERSION:-$PINNED} on a fresh host, or in the stage"
  install -d -m 700 "$HOME/bin" "$R"; install -d -m 755 "$HOME/.config/systemd/user"
  if [ "$MODE" = stage ]; then
    pins=$(read_pins) || die "$PIMG: no PINS block of \$S03=HEX and \$B/PATH=HEX lines, so the pins cannot be read; $NOTCH"
  fi
  publishes
  while read -r s d m; do   # THE PUBLISH (the header): DEST.new, checked, then one rename over DEST
    [ "$MODE" != stage ] || pinned "$B/$s" "$s"
    rm -f -- "$HOME/$d.new"
    install -m "$m" "$B/$s" "$HOME/$d.new"
    if [ "$MODE" = stage ]; then
      pinned "$HOME/$d.new" "$s"
    else
      cmp -s -- "$B/$s" "$HOME/$d.new" || die "$HOME/$d.new is not $B/$s byte for byte (THE PUBLISH): $HOME/$d NOT changed, config.toml NOT changed"
    fi
    mv -f "$HOME/$d.new" "$HOME/$d"
  done <<< "$INSTALLS"
  systemctl --user daemon-reload
  if [ "$MODE" = stage ] || { ! [ -e "$RB" ] && ! [ -L "$RB" ]; }; then   # ONE DOOR (the header): through runner.new
    sha "$DL" "$TGZ"
    tar -xzf "$DL" -C "$tmp" runner; sha "$tmp/runner" "$BIN"
    NEWBIN=$RB.new
    install -m 755 "$tmp/runner" "$NEWBIN"; sha "$NEWBIN" "$BIN"
    if [ "$MODE" != stage ]; then
      mv -f "$NEWBIN" "$RB"; NEWBIN=
      ok "installed runscaler v$PINNED as $RB"
    fi
  fi
  ver=$("${NEWBIN:-$RB}" version 2>&1) || die "runner version: $ver"; ok "${ver%%$'\n'*} (${NEWBIN:-$RB})"
}
[ "$MODE" != real ] || installs

umask 077
NEW=$R/config.real.new.toml; [ "$MODE" != render ] || NEW=$STAGED   # THE STAGE renders real's sets
[ "$MODE" != preview ] || NEW=$tmp/preview.toml   # THE PREVIEW: into OUT once whole
say "render ${NEW##*/}"
header() { cat <<T
# runscaler v${PINNED} config, MODE real, rendered by 03-runscaler.sh. 0600.
# Numbers from $src.
log-level = "info"
# log-file: the runner.log the updater reads; runner-start refuses any other.
log-file = "$LOGF"
concurrent = $N_CONCURRENT
health-address = "127.0.0.1"
health-port = ${RS_HEALTH_PORT}
drain-timeout = "70m"
provider = "docker"
# disable-update: the default (true), as on the Mac. Rebuild the image within 30 days of each runner release (§9 R4).

[docker]
socket = "/home/${RUN_USER}/run/docker.sock"
dind = false
network = "runners"
cpu = $N_CPU
memory = $N_MEMORY
pids-limit = 8192
T
[ -z "$DVITEST" ] || cat <<T

[slots]
socket = "/run/ci-slots/broker.sock"
dvitest = "$DVITEST"
off-file = "/home/${RS_USER}/.config/runner/dvitest-off"
lease-max-min = 90
slot-cpus = $HS_CPU
slot-memory-mib = $HS_MEM
T
}
set_() { cat <<T

[[scaleset]]
url = "${ORG_URL}"
name = "$1"
token = "env:${TOKEN_ENV}"
runner-group = "$2"
labels = $3
max-runners = $4
runner-image = "$IMAGE"
T
}
small() { set_ ${SMALL_SET} ${GROUP} '["self-hosted", "'"${SMALL_LABEL}"'"]' "$N_SMALL_MAX"; cat <<T

[scaleset.docker]
cpu = $N_SMALL_CPU
memory = $N_SMALL_MEMORY
T
}
extra() {   # extra N: THE EXTRA SETS (the header), its own cpu and memory
  local s=EXTRA${1}_SET l=EXTRA${1}_LABEL m=N_EXTRA${1}_MAX c=N_EXTRA${1}_CPU g=N_EXTRA${1}_MEMORY
  set_ "${!s}" ${GROUP} '["self-hosted", "'"${!l}"'"]' "${!m}"; cat <<T

[scaleset.docker]
cpu = ${!c}
memory = ${!g}
T
  local dk=EXTRA${1}_DOCKER dg=EXTRA${1}_DIND_DIGEST dc=EXTRA${1}_DIND_CAPS
  local cc=N_EXTRA${1}_DIND_CPU cm=N_EXTRA${1}_DIND_MEMORY cp=N_EXTRA${1}_DIND_PIDS
  [ "${!dk}" = yes ] || return 0
  printf 'daemon-mode = "dind"\ndind-image = "docker@%s"\ndind-cpu = %s\ndind-memory = %s\ndind-pids-limit = %s\n' \
    "${!dg}" "${!cc}" "${!cm}" "${!cp}"
  if [ "${!dc}" != privileged ]; then
    printf 'dind-capabilities = [%s]\ndind-seccomp-profile = "%s"\n' "$(tr ':' '\n' <<< "${!dc}" | sed 's/.*/"&"/' | paste -sd, - | sed 's/,/, /g')" "$PROFILE"
  fi
  printf 'dind-no-new-privileges = true\n'
}
render() {   # $1 = yes: the extra sets and the small lane, LAST (the real render); no: the main set alone (the controls'
  # base, below), whose [slots] then names the main set's slot: runner-start wants the largest slot of the sets there
  local n HS_CPU=$SLOT_CPU HS_MEM=$SLOT_MEM
  [ "$1" = yes ] || HS_CPU=$N_CPU HS_MEM=$N_MEMORY
  header
  set_ ${MAIN_SET} ${GROUP} '["self-hosted", "'"${MAIN_LABEL}"'"]' "$N_MAX"; [ "$1" = no ] && return
  for n in "${EXTRAS[@]}"; do extra "$n"; done
  small
}
render yes > "$NEW"
first=$(grep -m1 -E '^name = ' "$NEW" | cut -d'"' -f2)
sets_of() { grep -E '^name = ' "$1" 2>/dev/null | cut -d'"' -f2 | sort | paste -sd' ' -; }
ok "rendered $NEW (sets: $(sets_of "$NEW"))"
if [ "$MODE" = preview ]; then   # THE PREVIEW (the header)
  o=$(outside_r "$POUT") || die "$POUT's folder is now $R or below it (a folder swapped for a symlink): nothing written"
  cp -f -- "$NEW" "$o.new.$$" && mv -f -- "$o.new.$$" "$o" || { rm -f -- "$o.new.$$"; die "cannot write $o"; }
  POUT=$o
  echo; echo "03 PREVIEW: $POUT is the render of $HOST_CONF and $POOL for runscaler v$PINNED, sha256 $(sha256sum < "$POUT" | cut -c1-64). Nothing was installed."
  exit 0
fi
if [ "$MODE" = stage ]; then   # THE STAGE's compare (the header), before anything is installed
  say "the render against config.toml ($RULE), before anything is installed"
  if [ "$RULE" = bytes ]; then
    cmp -s -- "$R/config.toml" "$NEW" || die "config.toml was installed after runscaler started, and it is not this step's render (byte for byte): a config no restart has run yet (a hand edit, or 03 real with other values): compare $NEW (this step's render) with $R/config.toml, then restart runscaler at idle on the config you want first; nothing installed"
    ok "config.toml is this step's render, byte for byte: a config runscaler has not started yet goes live with this step's restart"
  else
    # shellcheck source=runner-release.sh
    . "$B/setup/runner-release.sh" || die "cannot read $B/setup/runner-release.sh (~/build: this release's linux-docker/): nothing changed"
    rr_same_config "$R/config.toml" "$NEW" || die "the render differs from config.toml in more than its comment lines and the log-file line (THE CONFIG COMPARE, the image lines too): a value of the host config or of pool.env is not the one the pool runs, and this step changes runscaler only: compare $NEW (this step's render) with $R/config.toml; nothing installed"
    ok "the render differs from config.toml in its comment lines and the log-file line at most"
  fi
  installs
fi
if [ "$MODE" = render ]; then
  [ "$(sets_of "$R/config.toml")" = "$(sets_of "$NEW")" ] || die "the render's sets [$(sets_of "$NEW")] are not config.toml's [$(sets_of "$R/config.toml")]: an image switch never changes the sets; nothing staged"
  ok "the same sets as config.toml"
else
# A render that changes the SET LIST installs only with the unit inactive (or failed) AND disabled: `activating`
# (auto-restart between retries) would register it at the next retry, and an enabled unit at the next boot — both
# without the operator's go. The same set list (a rebuild) installs in any state.
st=$(systemctl --user is-active runscaler 2>/dev/null || true); en=$(systemctl --user is-enabled runscaler 2>/dev/null || true)
if [ "$(sets_of "$R/config.toml")" = "$(sets_of "$NEW")" ]; then
  ok "the same sets as the installed config: installing this render changes no registration (unit $st, $en)"
else
  case $st in inactive|failed) ;; *) die "this render changes the sets [$(sets_of "$R/config.toml")] -> [$(sets_of "$NEW")] and the unit is $st: at idle, systemctl --user disable --now runscaler first" ;; esac
  [ "$en" = disabled ] || die "this render changes the sets and the unit is $en: a boot would register them; systemctl --user disable --now runscaler first"
  ok "the unit is $st and $en: the new sets register only at the [OUTWARD] enable --now"
fi

say "controls: runner-start refuses each bad config (throwaway copies of the render; they hold with a token present)"
t2=$tmp/c.toml
# The controls below APPEND tables, which TOML gives to the LAST [[scaleset]]. The small lane is last and has its own
# [scaleset.docker], so a second one would not parse and every control would refuse for that reason instead
# (measured). They run on the render WITHOUT the small lane (CB); the small lane's own table has controls after them.
CB=$tmp/base.toml; render no > "$CB"
refuses() { local want=$1; out=$(RUNNER_START_CONFIG=$t2 "$HOME/bin/runner-start" validate ${VSEL:+"$VSEL"} 2>&1 || true)
  case $out in *"$want"*) ok "refused: $want" ;; *) die "runner-start did not refuse ($want): $out" ;; esac; }
add() { cp "$CB" "$t2"; printf '%b' "$1" >> "$t2"; }   # appended tables belong to the LAST [[scaleset]]
sed 's/'"${TOKEN_ENV}"'/RUNNER_TOKEN_NOFILE/' "$CB" > "$t2"; refuses "token file missing or empty: $R/token-nofile"
sed 's/^dind = false$/dind = true/' "$CB" > "$t2"; refuses "docker.dind resolves to True"
add '\n[scaleset.docker]\ndind = "true"\n'; refuses "docker.dind resolves to 'true'"
add "\n[scaleset.docker]\ndind = 'true'\n"; refuses "docker.dind resolves to 'true'"
add '\n[scaleset.docker]\ndind = 1\n'; refuses "docker.dind resolves to 1"
add '\n[scaleset.docker]\nDinD = true\n'; refuses "docker.dind resolves to True"
add '\n[scaleset.docker]\n"dind" = true\n'; refuses "docker.dind resolves to True"
add '\n[[scaleset]]\nname = "x"\ntoken = "env:'"${TOKEN_ENV}"'"\ndocker.dind = true\n'; refuses "'x': docker.dind resolves to True"
# no dind under [docker], false in ONE set only -> the other set resolves the builtin true
{ sed '/^dind = false$/d' "$CB"; printf '\n[[scaleset]]\nname = "y"\ntoken = "env:'"${TOKEN_ENV}"'"\n\n[scaleset.docker]\ndind = false\n'; } > "$t2"
refuses "scaleset[0] '$first': docker.dind resolves to True"
add '\n[scaleset.docker]\ndind = false\nDIND = false\n'; refuses "spelled twice"
add "\n[scaleset.docker]\nsocket = \"/run/user/$(id -u)/docker.sock\"\n"; refuses "docker.socket resolves to"
# keys viper resolves differently from a TOML parser, and keys the render never writes
top() { awk -v line="$1" '{print} /^provider = "docker"$/{print line}' "$CB" > "$t2"; }   # a TOP-LEVEL key
top '"docker.dind" = true'; refuses "'docker.dind' is not a plain ASCII key"
top '"docker.socket" = "/var/run/docker.sock"'; refuses "'docker.socket' is not a plain ASCII key"
add '\n[scaleset.docker]\n"dİnd" = true\n'; refuses "'dİnd' is not a plain ASCII key"
add '\n[scaleset.docker]\nshared-volume = "/s"\n'; refuses "docker.shared-volume is not one the render writes"
add '\n[scaleset.docker]\ncache-volumes = ["a:/b"]\n'; refuses "docker.cache-volumes is not one the render writes"
cp "$NEW" "$tmp/c.toml.new"; out=$(RUNNER_START_CONFIG=$tmp/c.toml.new "$HOME/bin/runner-start" validate ${VSEL:+"$VSEL"} 2>&1 || true)
case $out in *"must end in .toml"*) ok "refused: a config name that does not end in .toml" ;; *) die "runner-start did not refuse a .toml.new name: $out" ;; esac
# the small lane's OWN [scaleset.docker]: the real render ends inside it, so a line appended lands there
LAST=$(( ${#EXTRAS[@]} + 1 ))   # the small lane's index
{ cat "$NEW"; printf 'dind = true\n'; } > "$t2"; refuses "scaleset[$LAST] '${SMALL_SET}': docker.dind resolves to True"
{ cat "$NEW"; printf 'shared-volume = "/s"\n'; } > "$t2"; refuses "scaleset[$LAST].docker.shared-volume is not one the render writes"
fi   # ---- end of real's set check and controls

if [ ! -s "$R/${TOKEN_FILE}" ]; then
  [ "$MODE" != render ] || die "no token ($R/${TOKEN_FILE}), so the render cannot be validated: nothing staged"
  [ "$MODE" != stage ] || die "no token ($R/${TOKEN_FILE}), so the render cannot be validated: $NOTCH"
  echo; echo "03 STOPPED ($MODE): no token yet, so the render is NOT validated and NOT installed (config.toml unchanged)."
  echo "Put the token in (README Install step 8), then run 03 $MODE again."; exit 3
fi
classify() {   # classify FILE: runner-start validate of FILE, its stdout AND stderr into $tmp/validate.out (a REFUSE line
  # is on stderr); prints the ONE VALIDATE RULE's class
  local rc=0
  RUNNER_START_CONFIG=$1 "$HOME/bin/runner-start" validate ${VSEL:+"$VSEL"} > "$tmp/validate.out" 2>&1 < /dev/null || rc=$?
  "$HOME/bin/validate-class" "$rc" "$tmp/validate.out"
}
if [ "$MODE" != render ]; then
say "runscaler's own strict validate: its control first, then the render"
# The control must pass runner-start's guard (an unknown KEY no longer does) and fail runscaler's own check:
# log-level must be debug/info/warn/error (config.go ValidateGlobal), checked before any Docker or GitHub call.
sed 's/^log-level = "info"$/log-level = "liveapp-bogus"/' "$NEW" > "$t2"
cls=$(classify "$t2") || die "validate-class could not classify the control's validate"
out=$(cat "$tmp/validate.out")
[ "$cls" = NON-API ] || die "control: validate of log-level = liveapp-bogus is $cls, not NON-API (its pass proves nothing): $out"
case $out in *"log-level must be"*) ok "control: runscaler's validate refuses a bad log-level (NON-API)" ;; *) die "control: validate failed for another reason: ${out:0:400}" ;; esac
else
say "runscaler's own strict validate of the render"
fi
cls=$(classify "$NEW") || die "validate-class could not classify the validate: $NOTCH"
echo "-- runner-start validate $NEW (stdout and stderr):"
cat "$tmp/validate.out"
echo "VALIDATE $cls"
if [ "$MODE" = render ]; then
  case $cls in
    PASS) kept=1; echo; echo "03 STAGED (render): $STAGED names $IMAGE, validate PASS, sha256 $(sha256sum < "$STAGED" | cut -c1-64). Nothing was installed."; exit 0 ;;
    API-ONLY) kept=1; echo; echo "03 STAGED (render): $STAGED names $IMAGE, validate API-ONLY (only the GitHub API part failed: the caller's tries decide), sha256 $(sha256sum < "$STAGED" | cut -c1-64). Nothing was installed."; exit 4 ;;
    *) die "validate $cls: nothing staged" ;;
  esac
fi
[ "$cls" = PASS ] || die "validate $cls, $NOTCH"
if [ -n "$ONLY" ]; then   # NO EXPOSURE BEFORE THE COMPARE (the header): before config.real.toml or config.toml is installed
  # shellcheck source=runner-release.sh
  . "$B/setup/runner-release.sh" || die "cannot read $B/setup/runner-release.sh (~/build: this release's linux-docker/): config.toml NOT changed"
  rr_same_but_image "$R/config.toml" "$NEW" || die "the render differs from config.toml in more than the runner-image lines (its comment lines and the log-file line aside): a value of the host config or of pool.env is not the one the pool runs, and --image-only (a person's up) changes the image only: compare $NEW with $R/config.toml; config.toml NOT changed"
  ok "the render differs from config.toml in the image alone (--image-only)"
fi
vsha=$(sha256sum < "$NEW")
ok "validate passed: $NEW"
if [ "$MODE" = stage ] && cmp -s -- "$NEW" "$R/config.toml"; then   # THE STAGE: config.toml keeps its mtime
  rm -f -- "$NEW"
  ok "config.toml already is this render: not installed again"
else
  before=$( (sha256sum "$R/config.toml" 2>/dev/null || echo none) | cut -c1-12)
  mv -f "$NEW" "$R/config.real.toml"
  cp -f "$R/config.real.toml" "$R/config.toml.tmp"
  [ "$(sha256sum < "$R/config.toml.tmp")" = "$vsha" ] || die "the copy is not the file that was validated: $NOTCH"
  mv -f "$R/config.toml.tmp" "$R/config.toml"
  ok "installed: config.toml = config.real.toml (sha256 $before -> $(sha256sum "$R/config.toml" | cut -c1-12))"
fi
if [ "$MODE" = stage ]; then   # THE STAGE (the header): the binary after config.toml
  sha "$NEWBIN" "$BIN"
  mv -f "$NEWBIN" "$RB"; NEWBIN=
  ok "renamed $RB.new over $RB: runscaler v$VERSION"
  echo; echo "03 DONE (stage): $RB is runscaler v$VERSION and config.toml is this release's render; the unit was NOT restarted (pool-image.sh runscaler restarts it)"
  exit 0
fi
m=$(stat -c %Y "$R/config.toml")   # THE START'S SECOND (the header)
past() { [ "$(date +%s)" -gt "$m" ]; }
for ((i = 0; i < 50; i++)); do ! past || break; sleep 0.2; done
if ! past; then
  w="config.toml is installed, but the clock was set back: it is not past the install's time ($(date -u -d "@$m" +'%Y-%m-%d %H:%M:%S') UTC) after 10 s"
  [ -n "$ONLY" ] || die "$w. Do not start or restart runscaler yet: check the clock (timedatectl), then run 03 real again"
  echo "WARN $w"
fi
echo; echo "03 DONE ($MODE) — the unit was NOT restarted: restart it yourself, at idle"
