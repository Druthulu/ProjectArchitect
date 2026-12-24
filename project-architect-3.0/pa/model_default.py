"""The developer's own default model, kept through a ``/model`` the mod runs (3.37.1).

An update that moves Claude's starting model runs ``/model <new>`` in the open session. Claude Code also saves that name
as the default for every project (``model`` in the user settings), which is not PA3's to change: the mod reads the value
before (``get``) and puts it back after (``set``).

``pa_ledger.py model-default get``         prints ``{"model": <value or null>}``
``pa_ledger.py model-default set <json>``  sets ``model`` to the JSON value, null removes the key; every other key kept

Only the user settings' ``model`` key is ever written, and only when it differs. A file that does not parse is left alone.
"""

import json
import os
import sys

from . import fsutil, paths


def _path():
    return os.path.join(paths.config_dir(), "settings.json")


def _load():
    try:
        with open(_path(), "r", encoding="utf-8") as fh:
            doc = json.load(fh)
    except FileNotFoundError:
        return {}
    return doc if isinstance(doc, dict) else None


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        doc = _load()
        if doc is None:
            raise ValueError("not a JSON object")
        if args == ["get"]:
            sys.stdout.write(json.dumps({"model": doc.get("model")}) + "\n")
            return 0
        if len(args) == 2 and args[0] == "set":
            want = json.loads(args[1])
            if want is not None and not isinstance(want, str):
                raise ValueError("a model is a string or null")
            if doc.get("model") != want:
                if want is None:
                    doc.pop("model", None)
                else:
                    doc["model"] = want
                from .install.settings_merge import render
                fsutil.atomic_write_text(_path(), render(doc))
            sys.stdout.write("OK\n")
            return 0
    except (OSError, ValueError) as exc:
        sys.stdout.write("refused: %s\n" % exc)
        return 1
    sys.stdout.write("usage: pa_ledger.py model-default get | set <json>\n")
    return 2
