"""Independent workflow-completion and stale-clock checks, with durable alert dedup."""
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import time
import controller as ctl
import ledger


def failure_reason(run,now,stale_minutes):
    if not run:return 'No successful Controller run has been observed'
    if run.get('conclusion') not in {'success','skipped'}:
        return 'Controller run failed: '+str(run.get('id'))
    stamp=datetime.fromisoformat(run['updated_at'].replace('Z','+00:00'))
    if (now-stamp).total_seconds()>stale_minutes*60:return 'Controller clock is stale beyond the configured threshold'
    return None


def triggered_run(payload):
    run=payload.get('workflow_run',{})
    if run.get('head_branch')!='controller' or run.get('head_repository',{}).get('full_name')!=ledger.REPOSITORY or run.get('event') not in {'schedule','workflow_dispatch','push'}:
        raise ValueError('Unexpected watchdog trigger scope')
    return run


def main():
    ctl.assert_public()
    policy=ctl.live_policy()
    if not policy['enabled']:return 0
    data=json.loads(ctl.gh('api',f'repos/{ledger.REPOSITORY}/actions/workflows/controller.yml/runs?branch=controller&per_page=10'))
    completed=[r for r in data.get('workflow_runs',[]) if r['status']=='completed']
    latest=completed[0] if completed else None
    if os.environ.get('GITHUB_EVENT_NAME')=='workflow_run':
        latest=triggered_run(json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_text(encoding='utf-8')))
    now=datetime.now(timezone.utc)
    reason=failure_reason(latest,now,policy['stale_after_minutes'])
    if not reason:return 0
    work=ctl.ROOT/'work'/('watchdog-'+str(time.time_ns()))
    work.mkdir(parents=True)
    history=ledger.open_ledger(work/'history')
    previous=json.loads((history/'status.json').read_text(encoding='utf-8')) if (history/'status.json').exists() else {}
    key=str(latest['id']) if latest else 'no-run'
    key+=':'+reason
    if previous.get('last_alert_key')==key:return 0
    event={'at':now.isoformat(),'status':'watchdog-alert','reason':reason,'controller_run':latest.get('html_url') if latest else None,
           'watchdog_run':f'https://github.com/{ledger.REPOSITORY}/actions/runs/{os.environ.get("GITHUB_RUN_ID","local")}'}
    ledger.append(history,event,status={'last_alert_key':key,'last_alert':event})
    ledger.commit(history,'record watchdog alert')
    ctl.notify(event)
    return 1


if __name__=='__main__':raise SystemExit(main())
