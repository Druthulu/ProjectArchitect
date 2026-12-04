#!/bin/sh
# install.sh -- WSL/Linux/macOS bootstrap: find (or install) a Python 3.12+
# interpreter, then hand off every argument to pa_install.py --root (3.36: it clones
# PA3's source and installs only a signed release).  No other logic lives here; see pa_install.py --help.
#
#   install.sh [--dry-run] [--yes] [--config-dir DIR] [--source URL] ...
set -eu

check_version() {
    "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)' >/dev/null 2>&1
}

py=
for cand in python3 python; do
    if command -v "$cand" >/dev/null 2>&1 && check_version "$cand"; then
        py=$cand
        break
    fi
done

if [ -z "$py" ] && command -v apt-get >/dev/null 2>&1; then
    echo "No Python 3.12+ interpreter found; installing python3 via apt-get..."
    sudo apt-get install -y python3
    if command -v python3 >/dev/null 2>&1 && check_version python3; then
        py=python3
    fi
fi

if [ -z "$py" ]; then
    echo "Could not find or install a Python 3.12+ interpreter." >&2
    echo "Install one, e.g. 'sudo apt-get install -y python3' (Linux) or 'brew install python@3.12' (macOS), then re-run this script." >&2
    exit 1
fi

echo "Using interpreter: $py"
case "$0" in
    */*) here=${0%/*} ;;
    *) here=. ;;
esac

# Parse --config-dir and --source from the arguments
config_dir=""
source_url=""
skip_next=""
for arg in "$@"; do
    if [ -n "$skip_next" ]; then
        case "$skip_next" in
            config-dir) config_dir="$arg" ;;
            source) source_url="$arg" ;;
        esac
        skip_next=""
        continue
    fi
    case "$arg" in
        --config-dir) skip_next="config-dir" ;;
        --source) skip_next="source" ;;
    esac
done
if [ -z "$config_dir" ]; then
    config_dir="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
fi

# 3.36: with git, this script's own installer (the one just downloaded) clones PA3's source, or puts a clone's
# origin back and fetches it, checks the newest release's signature and installs exactly that release; nothing
# from the clone runs first
if command -v git >/dev/null 2>&1; then
    exec "$py" "$here/pa_install.py" --root "$@"
fi
if ! command -v git >/dev/null 2>&1; then
    echo "git not found on PATH; running the local installer without a clone."
fi
exec "$py" "$here/pa_install.py" --root --no-clone "$@"
