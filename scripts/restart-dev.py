import json
import re
import subprocess
import time
import urllib.request
from pathlib import Path

root = Path(__file__).resolve().parent.parent
url = "http://127.0.0.1:26760"
try:
    html = urllib.request.urlopen(url).read().decode()
    token = json.loads(re.search(r'window.DSANY_TOKEN=("[^"]+")', html)[1])
    urllib.request.urlopen(
        urllib.request.Request(
            url + "/api/quit",
            data=b"{}",
            headers={"X-DSAny-Token": token, "Content-Type": "application/json"},
        )
    )
    for _ in range(50):
        time.sleep(0.1)
        try:
            urllib.request.urlopen(url + "/api/health", timeout=0.2)
        except OSError:
            break
except OSError:
    pass
subprocess.Popen(
    [str(root / ".venv/Scripts/pythonw.exe"), str(root / "launch.py"), "--no-browser"],
    cwd=root,
    creationflags=0x08000000,
)
print("Development service restarting")
