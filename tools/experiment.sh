#!/bin/sh
set -eu
repo=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd -P)
cd "$repo"
case "${1-}" in
  worktree|core)
    name=${2:?Choose a unique experiment name}
    case "$name" in ''|*[!a-zA-Z0-9_-]*) echo 'Use letters, numbers, - or _' >&2; exit 2;; esac
    ref=${3:-stable-0.1.0}
    sha=$(git rev-parse --verify "$ref^{commit}")
    if [ "$1" = worktree ]; then
      dest="$HOME/.codex/worktrees/$name/Build-Everything"
      test ! -e "$dest"
      git worktree add -b "experiment/$name" "$dest" "$sha"
    else
      dest="$repo/.build/experiments/$name"
      test ! -e "$dest"
      git clone --no-local --no-checkout "$repo" "$dest"
      git -C "$dest" remote remove origin
      git -C "$dest" switch -c "experiment/$name" "$sha"
    fi
    git -C "$dest" rev-parse --git-path be-base | (cd "$dest" && read -r file && printf '%s\n' "$sha" > "$file")
    printf '%s\n' "$dest"
    ;;
  rollback)
    marker=$(git rev-parse --git-path be-base)
    if ! test -f "$marker"; then echo 'Not an experiment checkout' >&2; exit 2; fi
    if test -n "$(git status --porcelain)"; then echo 'Save experiment changes in a local commit first' >&2; exit 2; fi
    git switch --detach "$(cat "$marker")"
    ;;
  *) echo 'Usage: tools/experiment.sh worktree|core NAME [REF]  or  tools/experiment.sh rollback' >&2; exit 2;;
esac
