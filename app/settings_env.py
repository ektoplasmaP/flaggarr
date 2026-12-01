#!/usr/bin/env python3
# settings_env.py - prints the scripts' environment as shell export lines, so the
# .sh scripts can read it:  eval "$(python3 /app/settings_env.py)"
# It is ui.script_env(), the same environment the page hands a job it starts, so a
# script run from a shell and the same script run from the page see the same
# settings: languages and rules, paths and tags, and the connections.
import shlex

import ui

for k, v in ui.script_env().items():
    if k.isidentifier():
        print("export %s=%s" % (k, shlex.quote(str(v))))
