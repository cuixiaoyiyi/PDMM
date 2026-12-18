"""Read-only verification of a single captured platform-Fragment handoff. Python 3.10+."""
from pathlib import Path
from datetime import datetime
from hashlib import sha256
import json, xml.etree.ElementTree as ET

HERE=Path(__file__).resolve().parent
EXPECTED=[
    "handoff same=true blue=true",
    "same_reference same=true blue=true",
    "cleared same=true blue=false",
    "copied same=false blue=true",
    "null_argument same=false blue=false",
    "null_return created=true consumed=false",
]
def check(ok,reason):
    if not ok: raise ValueError(reason)
def verify():
    frozen=json.loads((HERE/'frozen.json').read_bytes())
    obs=json.loads((HERE/'observation.json').read_bytes())
    names={'AndroidManifest.xml','BlueActivity.java','protocol.md','run.py'}
    check(set(frozen['source_sha256'])==names,'source inventory mismatch')
    for name,h in frozen['source_sha256'].items():
        if name == "run.py":  # Hash only. Local emulator launcher is not distributed.
            continue
        check(sha256((HERE/name).read_bytes()).hexdigest()==h,'source changed '+name)
    check(frozen['apk_sha256']==obs['apk_sha256'],'different application builds')
    check(datetime.fromisoformat(frozen['frozen_at'])<=datetime.fromisoformat(obs['start'])<=
          datetime.fromisoformat(obs['end']),'protocol was not frozen before recording')
    check(frozen['api']==obs['api']==30 and frozen['target']==obs['target']==29,'unexpected platform')
    manifest=ET.parse(HERE/'AndroidManifest.xml').getroot()
    check(manifest.get('package')=='local.viewcheck.dec16','package mismatch')
    check(manifest.find('uses-sdk').get('{http://schemas.android.com/apk/res/android}targetSdkVersion')=='29','target SDK')
    check(not frozen['permissions'] and not any(x.tag.startswith('uses-permission') for x in manifest),'unexpected permission')
    check(obs['events']==EXPECTED,'observed control results differ from the protocol')
    print('\n'.join(obs['events']))
    print('PASS one API 30 platform observation, six expected Boolean records')
if __name__=='__main__': verify()
