"""Public standard-runner observer. Only an owner-approved Secret can dispatch writes."""
import argparse
import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.request import Request, urlopen

import ledger

ROOT=Path(__file__).resolve().parent
SOURCE='parksunsu0113/MyStyle'
BRANCH='장경준선배'


def gh(*args, dispatch=False):
    env=dict(os.environ)
    if dispatch:
        token=env.get('MYSTYLE_DISPATCH_TOKEN')
        if not token:raise PermissionError('MYSTYLE_DISPATCH_TOKEN Secret missing')
        env['GH_TOKEN']=token
    result=subprocess.run(['gh',*args],capture_output=True,encoding='utf-8',timeout=60,env=env)
    if result.returncode:raise RuntimeError('GitHub API refused operation; credentials and response not logged')
    return result.stdout


def check_policy(policy):
    if policy.get('schema')!=1 or policy.get('controller_repository')!=ledger.REPOSITORY or policy.get('source_repository')!=SOURCE or policy.get('source_branch')!=BRANCH or policy.get('ledger_branch')!=ledger.BRANCH:
        raise ValueError('Fixed controller/source/branch scope mismatch')
    return policy


def live_policy():
    response=json.loads(gh('api',f'repos/{ledger.REPOSITORY}/contents/control.json?ref=controller'))
    return check_policy(json.loads(base64.b64decode(response['content'])))


def can_publish(policy, secret_present, variable_enabled):
    return all(policy.get(k) is True for k in ('enabled','publish_enabled','owner_policy_confirmed')) and bool(secret_present and variable_enabled)


def mode_allows_publication(mode):
    return mode in {'auto','full'}


def scheduled_clock_provenance(run):
    return (run.get('event')=='schedule' and run.get('status')=='completed' and run.get('conclusion')=='success'
            and run.get('head_branch')=='controller' and run.get('path')=='.github/workflows/clock.yml'
            and run.get('head_repository',{}).get('full_name')==ledger.REPOSITORY)


def assert_public():
    for repo in (ledger.REPOSITORY,SOURCE):
        data=json.loads(gh('api','repos/'+repo))
        if data.get('full_name')!=repo or data.get('visibility')!='public':raise PermissionError('Only public standard-runner repositories allowed')


def prepare_source(work,policy):
    source=work/'source'
    subprocess.run(['git','-c','credential.helper=','clone','--single-branch','--branch',BRANCH,f'https://github.com/{SOURCE}.git',str(source)],capture_output=True,check=True,timeout=120)
    for directory,key in [('scripts','trusted_scripts_tree'),('tests','trusted_tests_tree'),('.github','trusted_workflows_tree')]:
        if ledger.command(source,'rev-parse','HEAD:'+directory)!=policy[key]:raise PermissionError('Unreviewed trusted '+directory+' tree; stopped before executing source code')
    ledger.command(source,'config','remote.origin.pushurl','DISABLED_BY_MYSTYLE')
    return source


def notify(event):
    # The workflow's error annotations and failure status always exist. Email/web
    # delivery depends on the user's GitHub notification preferences.
    print('::error title=MyStyle Controller::'+ledger.sanitize(event.get('reason',event.get('status','failure'))).replace('\n',' '))
    endpoint=os.environ.get('MYSTYLE_ALERT_WEBHOOK','')
    if not endpoint:return 'github-actions-only; email/web receipt unverified'
    if not endpoint.startswith(('https://hooks.slack.com/services/','https://discord.com/api/webhooks/')):
        raise PermissionError('Unapproved notification endpoint')
    data=json.dumps({'text':'MyStyle automation: '+ledger.sanitize(event),'content':'MyStyle automation: '+ledger.sanitize(event)}).encode()
    with urlopen(Request(endpoint,data=data,headers={'Content-Type':'application/json'}),timeout=15) as response:
        if not 200<=response.status<300:raise RuntimeError('Notification endpoint did not acknowledge')
    return 'webhook-http-acknowledged; recipient receipt unverified'


def dispatch_and_observe(source_head,source=None,previous=None):
    policy=live_policy()
    if not can_publish(policy,bool(os.environ.get('MYSTYLE_DISPATCH_TOKEN')),os.environ.get('MYSTYLE_PUBLISH_ENABLED')=='true'):
        return {'status':'blocked-owner-or-secret','verified':False}
    if previous and previous.get('status')=='workflow-still-running' and previous.get('run_id'):
        run_id=str(previous['run_id'])
        source_head=previous.get('source_head',source_head)
    elif previous and previous.get('status')=='dispatch-requested-run-id-unavailable' and previous.get('source_head')==source_head:
        return previous # Never dispatch the same unknown request indefinitely.
    else:
        text=gh('workflow','run','control-center.yml','--repo',SOURCE,'--ref',BRANCH,'-f','controller_mode=true','-f','expected_sha='+source_head,'-f','publish_results=true',dispatch=True)
        match=re.search(r'actions/runs/(\d+)',text)
        if not match:return {'status':'dispatch-requested-run-id-unavailable','source_head':source_head,'verified':False}
        run_id=match[1]
    for _ in range(10):
        run=json.loads(gh('api',f'repos/{SOURCE}/actions/runs/{run_id}',dispatch=True))
        if run.get('head_branch')!=BRANCH or run.get('event')!='workflow_dispatch' or run.get('head_sha')!=source_head:raise RuntimeError('Unexpected dispatched execution scope/source')
        if run['status']=='completed':
            if run['conclusion']!='success':raise RuntimeError('Original workflow failed: '+str(run_id))
            jobs=json.loads(gh('api',f'repos/{SOURCE}/actions/runs/{run_id}/jobs',dispatch=True))['jobs']
            publish=next((j for j in jobs if j['name']=='publish' or j['name'].endswith('/ publish')), {})
            result={'status':'workflow-success' if publish.get('conclusion')=='success' else 'blocked-original-owner-variable',
                    'run_id':int(run_id),'run_url':run['html_url'],'source_head':source_head,
                    'publish_job':publish.get('conclusion'),'verified':False}
            if publish.get('conclusion')=='success' and source:
                import control as c
                import publisher
                c.git(source,'fetch','--no-tags','origin',f'refs/heads/{BRANCH}:refs/remotes/origin/{BRANCH}')
                after=c.git(source,'rev-parse','refs/remotes/origin/'+BRANCH).strip()
                paths=list(filter(None,c.git(source,'diff','--name-only','-z',source_head,after).split('\0')))
                if any(not publisher.allowed(p) and p!='docs/evidence/published-runs.json' for p in paths):
                    raise RuntimeError('Original changed outside managed publication paths; manual review required')
                result.update(published_sha=after,changed_files=paths,verified=bool(paths),status='published-verified' if paths else 'publication-no-change')
            return result
        time.sleep(4)
    return {'status':'workflow-still-running','run_id':int(run_id),'source_head':source_head,'verified':False}


def run(mode='auto'):
    assert_public()
    policy=live_policy()
    if policy.get('enabled') is not True:
        print(json.dumps({'status':'paused','remote_write':False}))
        return 0
    work=ROOT/'work'/('run-'+os.environ.get('GITHUB_RUN_ID',str(time.time_ns()))+'-'+os.environ.get('GITHUB_RUN_ATTEMPT','1'))
    work.mkdir(parents=True,exist_ok=False)
    history=ledger.open_ledger(work/'history')
    if (history/'status.json').exists():ledger.verify_chain(history)
    run_url=f'https://github.com/{ledger.REPOSITORY}/actions/runs/{os.environ.get("GITHUB_RUN_ID", "local")}'
    event={'at':datetime.now(timezone.utc).isoformat(),'run_url':run_url,'trigger':os.environ.get('GITHUB_EVENT_NAME','local'),
           'clock_run_id':os.environ.get('MYSTYLE_CLOCK_RUN_ID','')}
    try:
        clock={}
        clock_id=os.environ.get('MYSTYLE_CLOCK_RUN_ID','')
        if clock_id:
            if not clock_id.isdigit():raise ValueError('Invalid parent Clock run identifier')
            clock_run=json.loads(gh('api',f'repos/{ledger.REPOSITORY}/actions/runs/{clock_id}'))
            clock={'run_id':int(clock_id),'url':clock_run.get('html_url'),'event':clock_run.get('event'),
                   'scheduled_verified':scheduled_clock_provenance(clock_run)}
            event['clock_provenance']=clock
        if mode=='alert-probe':raise RuntimeError('Explicit operator alert delivery probe; no original write')
        source=prepare_source(work,policy)
        sys.path.insert(0,str(source/'scripts'))
        import control as c
        import operations as ops
        from persistence import journal
        c.guard(source)
        if mode=='checkpoint-recovery-probe' and (history/'checkpoint.json').exists():
            # Only the disposable runner checkout loses its latest pointer. Remote
            # history and immutable snapshots remain untouched and must recover it.
            (history/'checkpoint.json').unlink()
        checkpoint_path,recovery=ledger.recover_checkpoint(history,ops.read_checkpoint)
        restored_from_git=checkpoint_path is not None
        if restored_from_git:
            target=source/ops.CHECKPOINT
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(checkpoint_path.read_bytes())
        config=c.configuration(source)
        signature=ops.source_signature(source)
        saved=ops.load_checkpoint(source)
        subprocess.run(['npm','ci','--prefix',str(source/'scripts/tooling'),'--ignore-scripts','--no-audit','--no-fund'],check=True,capture_output=True,timeout=120)
        if saved.get('source_signature')!=signature:
            result=subprocess.run(['python3',str(source/'scripts/control.py'),'verify'],cwd=source,capture_output=True,encoding='utf-8',timeout=300)
            if result.returncode:raise RuntimeError('Trusted source regression verification failed')
            tests=c.load(source)['tests']
            if tests['count']<policy['minimum_source_tests']:raise RuntimeError('Existing regression suite missing')
        if live_policy().get('enabled') is not True:return 0
        # Parser is installed before the first operations scan; teammate installs never run.
        result=ops.tick(source,config,force_full=mode=='full')
        checkpoint=json.loads((source/ops.CHECKPOINT).read_text(encoding='utf-8'))
        previous=json.loads((history/'status.json').read_text(encoding='utf-8')) if (history/'status.json').exists() else {}
        observed=result['status']!='no-change' or not previous.get('checkpoint_key') or previous.get('health')=='failed' or recovery=='recovered-immutable-git-checkpoint'
        first_scheduled=clock.get('scheduled_verified') and not previous.get('scheduled_clock_verified')
        observed=observed or first_scheduled
        publication={'status':'not-needed','verified':False}
        if mode_allows_publication(mode) and (result['report_changed'] or previous.get('publication',{}).get('status')=='workflow-still-running'):
            publication=dispatch_and_observe(c.git(source,'rev-parse','HEAD').strip(),source,previous.get('publication'))
        # Do not record every unchanged poll as a Git commit.
        pub_changed=publication.get('status') not in {'not-needed',previous.get('publication',{}).get('status')}
        if observed or pub_changed:
            event.update(status='observed',result=result,publication=publication,source_head=c.git(source,'rev-parse','HEAD').strip(),checkpoint_recovery=recovery)
            ledger.append(history,event,checkpoint,{'health':'healthy','health_scope':'worker execution; clock and publication verification are separate',
                           'scheduled_clock_verified':bool(previous.get('scheduled_clock_verified') or clock.get('scheduled_verified')),
                           'scheduled_clock_proof':clock if first_scheduled else previous.get('scheduled_clock_proof'),
                           'failure':None,'last_observation':event['at'],'last_result':result,'publication':publication,'mode':'read-only' if not publication.get('verified') else 'owner-approved-publication'})
            ledger.commit(history,'observe MyStyle '+result['mode'])
        print(json.dumps({'result':result,'publication':publication,'history_commit_created':bool(observed or pub_changed),
                          'checkpoint_restored_from_git':restored_from_git,'temporary_artifacts_used':False,'run_url':run_url},ensure_ascii=False,indent=2))
        if result['status']=='retry-exhausted':raise RuntimeError('Source retry budget exhausted; operator action required')
        if os.environ.get('GITHUB_STEP_SUMMARY'):
            with open(os.environ['GITHUB_STEP_SUMMARY'],'a',encoding='utf-8') as f:f.write('## MyStyle Controller\n\n```json\n'+json.dumps({'result':result,'publication':publication},ensure_ascii=False,indent=2)+'\n```\n')
        return 0
    except Exception as error:
        event.update(status='failed',error_type=type(error).__name__,reason=ledger.sanitize(error))
        checkpoint=None
        candidates=list(work.glob('source/.control/operations-checkpoint.json'))
        if candidates:
            try:checkpoint=json.loads(candidates[0].read_text(encoding='utf-8'))
            except ValueError:pass
        ledger.append(history,event,checkpoint,{'health':'failed','last_failure':event['at'],'failure':event})
        ledger.commit(history,'record Controller failure')
        try:event['notification']=notify(event)
        except Exception as notification_error:print('::error::Notification delivery failed: '+ledger.sanitize(notification_error))
        print(json.dumps(event,ensure_ascii=False))
        return 1


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--mode',choices=['auto','full','alert-probe','checkpoint-recovery-probe'],default='auto')
    args=parser.parse_args()
    raise SystemExit(run(args.mode))
