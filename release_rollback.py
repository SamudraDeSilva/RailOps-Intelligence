"""Verified code-only rollback of the last One Click upgrade (offline administrator tool)."""
import json, os, shutil, tempfile, hashlib
from pathlib import Path

def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def safe(root,relative):
    p=Path(relative)
    if p.is_absolute() or not p.parts or p.parts[0] in ('data','.env') or '..' in p.parts:raise ValueError('Unsafe rollback path')
    result=root/p
    if not result.resolve().is_relative_to(root.resolve()):raise ValueError('Unsafe rollback destination')
    return result

def rollback(runtime,store):
    runtime,store=Path(runtime),Path(store)
    stamp=runtime/'.payload-version'
    current=stamp.read_text().strip()
    found=[]
    for p in store.glob('code-backup-*/rollback-manifest.json'):
        try:
            m=json.loads(p.read_text());
            if m['to']==current:found.append((p.stat().st_mtime,p,m))
        except (OSError,ValueError,KeyError):continue
    if not found:raise ValueError('No matching pre-upgrade rollback snapshot exists. Fresh installations cannot roll back.')
    _,manifest,meta=max(found,key=lambda x:x[0]);backup=manifest.parent
    prior_stamp=backup/'.payload-version'
    if not prior_stamp.is_file() or prior_stamp.read_text().strip()!=meta['from']:
        raise ValueError('Rollback source stamp does not match')

    records=meta['files']
    if not records or records[-1]['path']!='.payload-version':raise ValueError('Incomplete rollback manifest')
    if len({r['path'] for r in records})!=len(records):raise ValueError('Duplicate manifest path')
    for r in records:
        dst=safe(runtime,r['path'])
        if not dst.is_file() or digest(dst)!=r['after']:raise ValueError('Installed files changed since upgrade; manual review required')
        if r['before'] is not None:
            src=safe(backup,r['path'])
            if not src.is_file() or digest(src)!=r['before']:raise ValueError('Rollback backup checksum mismatch')
    # Keep a second copy of the current code before any file is replaced.
    undo=Path(tempfile.mkdtemp(dir=store,prefix='rollback-undo-'))
    for r in records:
        dst=safe(runtime,r['path']);cp=safe(undo,r['path']);cp.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(dst,cp)
    done=[]
    try:
        for r in records:
            dst=safe(runtime,r['path']);done.append(r)
            if r['before'] is None:dst.unlink()
            else:
                src=safe(backup,r['path']);temp=dst.with_name(dst.name+'.rollback-tmp');shutil.copy2(src,temp);os.replace(temp,dst)
    except Exception:
        for r in reversed(done):shutil.copy2(safe(undo,r['path']),safe(runtime,r['path']))
        raise
    return meta['from']
