"""Bounded companion recovery; does not modify the supplied collector or browser logic."""
import os, sys, subprocess, time, logging, urllib.error
from pathlib import Path
from collector_start import verify_pairing, URL
from pilot_storage import logger

ROOT=Path(__file__).resolve().parent
DELAYS=(5,15,45)

def supervise(env=None, *, launch=None, verify=verify_pairing, sleep=time.sleep, clock=time.monotonic, log=None):
    env=os.environ.copy() if env is None else env.copy()
    stop=Path(env['OI_COLLECTOR_STOP_FILE']) if env.get('OI_COLLECTOR_STOP_FILE') else None
    if stop is None:raise RuntimeError('Supervisor needs an explicit stop flag')
    log=log or logger(ROOT/'data'/'logs'/'collector')
    launch=launch or (lambda:subprocess.Popen([sys.executable,'-m','collector.agent'],cwd=ROOT,env=env,stdin=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0) if os.name=='nt' else 0))
    failures=0
    while not stop.exists():
        began=clock();p=launch()
        while True:
            try:code=p.wait(timeout=1);break
            except subprocess.TimeoutExpired:
                if stop.exists():
                    try:p.wait(timeout=22)
                    except subprocess.TimeoutExpired:
                        p.terminate()
                        try:p.wait(timeout=4)
                        except subprocess.TimeoutExpired:p.kill();p.wait(timeout=3)
                    return 0
        if stop.exists() or code==0:return 0
        if clock()-began>=900:failures=0
        log.warning('collector_exit code=%s attempt=%s',code,failures+1)
        # Automatic recovery only for the approved local companion. Never change monitoring state.
        if env.get('OI_WEB_URL','').rstrip('/')!=URL or not env.get('OI_BRIDGE_TOKEN'):return code
        while failures<len(DELAYS):
            delay=DELAYS[failures];failures+=1
            for _ in range(delay):
                if stop.exists():return 0
                sleep(1)
            if stop.exists():return 0
            try:
                commands=verify(URL,env['OI_BRIDGE_TOKEN'])
            except urllib.error.HTTPError as e:
                if e.code in (401,403):log.warning('collector_recovery_refused reason=authorization');return code
                continue
            except (OSError,ValueError):continue
            if not commands.get('running'):log.info('collector_recovery_skipped reason=monitoring_disabled');return 0
            log.info('collector_recovery_attempt number=%s',failures);break
        else:log.error('collector_recovery_exhausted');return code
    return 0

if __name__=='__main__':sys.exit(supervise())
