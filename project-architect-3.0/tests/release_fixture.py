"""3.36: signed release tags for test fixtures.

PA3 installs only a ``vX.Y.Z`` tag signed by a pinned key (pa/release.py). A fixture upstream signs its releases
with a throwaway ed25519 key made once per test process; the fixture home's developer file
(``<config dir>/pa3-developer.json``) names the fixture upstream as the source and adds the key's signer line, as
the developer's own file names his dev repo. Nothing here touches the real ``~/.claude``.
"""

import json
import os
import shutil
import subprocess
import tempfile

_KEY = {}
SHA = "a" * 64      # a hash no archive has (3.36.8: a client rebuilds the archive; :func:`sign` signs the real one)


def _git(cwd, *args):
    return subprocess.run(["git", "-C", cwd] + list(args), capture_output=True, text=True, check=True)


def key():
    """``(private key path, allowed-signers line)`` of this process's throwaway signing key."""
    if not _KEY:
        d = tempfile.mkdtemp(prefix="pa3-testkey-")
        path = os.path.join(d, "key")
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "pa3-test", "-f", path],
                       check=True, capture_output=True)
        with open(path + ".pub", encoding="utf-8") as fh:
            pub = " ".join(fh.read().split()[:2])
        _KEY.update(path=path.replace("\\", "/"), line='pa3-test namespaces="git" %s' % pub, dir=d)
    return _KEY["path"], _KEY["line"]


def archive(repo, version, rev="HEAD"):
    """3.36.8: the release archive's hash of ``rev`` (pa.release, as every client rebuilds it)."""
    from pa import release
    return release.archive_sha256(repo, rev, version)


def message(version, verdict="clean (0/70)", sha=SHA):
    return ("Project Architect 3.0, version %s\n\narchive-sha256: %s\n"
            "virustotal: https://www.virustotal.com/gui/file/%s %s\n" % (version, sha, sha, verdict))


def sign(repo, version, rev="HEAD", msg=None):
    """A signed release tag ``v<version>`` on ``rev`` in ``repo``, its message the release lines."""
    path, _ = key()
    fd, mfile = tempfile.mkstemp(prefix="pa3-tagmsg-")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(msg if msg is not None else message(version, sha=archive(repo, version, rev)))
    try:
        _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "gpg.format=ssh",
             "-c", "user.signingkey=%s" % path, "tag", "-s", "-f", "v%s" % version, "-F", mfile, rev)
    finally:
        os.remove(mfile)


def unsigned(repo, version, rev="HEAD"):
    """An annotated, unsigned tag ``v<version>`` (a release a client must refuse)."""
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "tag", "-a", "-f", "v%s" % version,
         "-m", message(version), rev)


def trust(config_dir, source):
    """The fixture home's developer file: ``source`` as PA3's source, the throwaway key as a signer."""
    _, line = key()
    os.makedirs(config_dir, exist_ok=True)
    with open(os.path.join(config_dir, "pa3-developer.json"), "w", encoding="utf-8") as fh:
        json.dump({"source": source.replace("\\", "/"), "signers": [line]}, fh)


def cleanup():
    if _KEY.get("dir"):
        shutil.rmtree(_KEY["dir"], ignore_errors=True)
        _KEY.clear()
