"""Append-only Git ledger on this controller's history branch. No Actions storage."""
import hashlib
import json
from pathlib import Path
import re
import subprocess

REPOSITORY = 'jgj1020/MyStyle-Controller'
URL = f'https://github.com/{REPOSITORY}.git'
BRANCH = 'history'


def canonical(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2)+'\n').encode('utf-8')


def sha(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def sanitize(value):
    text=str(value)
    text=re.sub(r'(?:gh[pousr]_[A-Za-z0-9_]{16,}|github_pat_[A-Za-z0-9_]+)', '[REDACTED]', text)
    text=re.sub(r'(?i)((?:authorization|token|password|secret)\s*[:=]\s*)[^\s,;]+',r'\1[REDACTED]',text)
    return text[:1500]


def command(root, *args):
    p=subprocess.run(['git','-c','core.hooksPath=/dev/null','-C',str(root),*args],capture_output=True,timeout=90)
    if p.returncode:
        raise RuntimeError('Ledger git '+args[0]+' failed; no force/rebase used')
    return p.stdout.decode('utf-8').strip()


def allowed(path):
    return path in {'checkpoint.json','status.json','health.md'} or bool(re.fullmatch(r'(?:events|checkpoints)/[0-9a-f]{64}\.json',path))


def checkpoint_key(envelope):
    body=dict(envelope['body'])
    body.pop('last_poll_at',None)
    return sha(body)


def open_ledger(root):
    root=Path(root)
    if root.exists():
        raise RuntimeError('Fresh ledger checkout required; preserve existing directory')
    refs=subprocess.run(['git','-c','credential.helper=','ls-remote','--heads',URL,'refs/heads/'+BRANCH],capture_output=True,timeout=60)
    if refs.returncode:raise RuntimeError('Cannot observe ledger ref')
    if refs.stdout.strip():
        subprocess.run(['git','-c','credential.helper=','clone','--single-branch','--branch',BRANCH,URL,str(root)],check=True,capture_output=True,timeout=90)
    else:
        root.mkdir(parents=True)
        command(root,'init','-b',BRANCH)
        command(root,'remote','add','origin',URL)
    command(root,'config','user.name','MyStyle Controller')
    command(root,'config','user.email','mystyle-controller@users.noreply.github.com')
    return root


def guard(root):
    if command(root,'branch','--show-current')!=BRANCH or command(root,'remote','get-url','origin')!=URL:
        raise RuntimeError('Controller ledger scope mismatch')


def append(root, event, checkpoint=None, status=None):
    guard(root)
    previous={}
    if (root/'status.json').exists():previous=json.loads((root/'status.json').read_text(encoding='utf-8'))
    event={**event,'previous_event':previous.get('last_event')}
    if checkpoint is not None:event['checkpoint_key']=checkpoint_key(checkpoint)
    identity=sha(event)
    event_path=root/'events'/f'{identity}.json'
    event_path.parent.mkdir(parents=True,exist_ok=True)
    if event_path.exists() and event_path.read_bytes()!=canonical(event):raise RuntimeError('Immutable event collision')
    event_path.write_bytes(canonical(event))
    current={**previous,**(status or {}),'last_event':identity}
    if checkpoint is not None:
        digest=checkpoint_key(checkpoint)
        path=root/'checkpoints'/f'{digest}.json'
        path.parent.mkdir(parents=True,exist_ok=True)
        # Canonical body keeps the first observed bytes for each equivalent checkpoint.
        if not path.exists():path.write_bytes(canonical(checkpoint))
        (root/'checkpoint.json').write_bytes(path.read_bytes())
        current['checkpoint_key']=digest
    (root/'status.json').write_bytes(canonical(current))
    (root/'health.md').write_text('# MyStyle Controller health\n\n```json\n'+json.dumps(current,ensure_ascii=False,indent=2)+'\n```\n',encoding='utf-8')
    return identity


def commit(root, message, push=True):
    guard(root)
    paths=filter(None,command(root,'ls-files','--modified','--others','--exclude-standard','-z').split('\0'))
    paths=sorted(set(paths))
    if not paths:return None
    if not all(allowed(p) for p in paths):raise RuntimeError('Ledger path outside allowlist')
    command(root,'add','--',*paths)
    command(root,'diff','--cached','--check')
    command(root,'commit','-m',message+' [skip ci]')
    head=command(root,'rev-parse','HEAD')
    if push:
        command(root,'-c','credential.helper=','-c','credential.helper=!gh auth git-credential','push',URL,'HEAD:refs/heads/'+BRANCH)
    return head


def verify_chain(root):
    current=json.loads((root/'status.json').read_text(encoding='utf-8'))['last_event']
    visited=set()
    while current:
        if current in visited:raise ValueError('Ledger cycle')
        visited.add(current)
        event=json.loads((root/'events'/f'{current}.json').read_text(encoding='utf-8'))
        if sha(event)!=current:raise ValueError('Ledger event hash mismatch')
        current=event['previous_event']
    return len(visited)


def recover_checkpoint(root,validator):
    current=root/'checkpoint.json'
    try:
        validator(current)
        return current,'current-git-checkpoint'
    except (ValueError,KeyError,OSError):pass
    status=json.loads((root/'status.json').read_text(encoding='utf-8')) if (root/'status.json').exists() else {}
    identity=status.get('last_event')
    while identity:
        event=json.loads((root/'events'/f'{identity}.json').read_text(encoding='utf-8'))
        if sha(event)!=identity:raise ValueError('Cannot recover through unverified ledger history')
        if event.get('checkpoint_key'):
            candidate=root/'checkpoints'/f'{event["checkpoint_key"]}.json'
            try:
                validator(candidate)
                return candidate,'recovered-immutable-git-checkpoint'
            except (ValueError,KeyError,OSError):pass
        identity=event.get('previous_event')
    return None,'bootstrap-from-published-original-git'
