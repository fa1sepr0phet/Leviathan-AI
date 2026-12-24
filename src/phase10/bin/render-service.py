import json
import os
from pathlib import Path
import subprocess
import sys
from localhttp import Handler,serve
D=Path(__file__).resolve().parents[1]
P=Path('@ROOT@')
sys.path.insert(0,str(P/'bin'))
from platformlib import namespace
A=P/'runtime/acceptance'
class Render(Handler):
    def do_POST(self):
        try:
            if self.path!='/render':
                raise ValueError()
            data=self.read_body(1_600_000)
            program=D/'bin/render-page.py'
            cmd=namespace([A/'qa-venv',A/'browsers',P/'runtime/python-3.12.12',program])
            r=subprocess.run(cmd+['--remount-ro','/',str(A/'qa-venv/bin/python'),str(program)],input=data,
                capture_output=True,timeout=11,env={'PATH':'/usr/bin:/bin','HOME':'/tmp','LANG':'C.UTF-8',
                'PLAYWRIGHT_BROWSERS_PATH':str(A/'browsers'),'PYTHONDONTWRITEBYTECODE':'1',
                'PLAYWRIGHT_HOST_PLATFORM_OVERRIDE':'ubuntu24.04-x64'})
            if r.returncode:
                raise ValueError()
            self.respond(json.loads(r.stdout))
        except Exception:
            self.respond({'error':'Rendering unavailable'},400)
serve(D/'ipc/render/browser.sock',Render)
