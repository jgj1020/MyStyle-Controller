import copy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import controller
import ledger
import watchdog
from datetime import datetime,timezone,timedelta


class ControllerRegressions(unittest.TestCase):
    def policy(self):
        return json.loads((controller.ROOT/'control.json').read_text(encoding='utf-8'))

    def fixture(self,root):
        result=subprocess.run(['git','init','-b','history',str(root)],capture_output=True)
        if result.returncode:raise RuntimeError(result.stderr.decode('utf-8','replace'))
        ledger.command(root,'remote','add','origin',ledger.URL)
        ledger.command(root,'config','user.name','Fixture')
        ledger.command(root,'config','user.email','fixture@example.invalid')

    def test_original_scope_is_fixed(self):
        policy=self.policy()
        self.assertIs(controller.check_policy(policy),policy)
        for key,value in [('source_repository','someone/fork'),('source_branch','main'),('ledger_branch','main')]:
            with self.assertRaises(ValueError):controller.check_policy({**policy,key:value})
        run={'event':'schedule','status':'completed','conclusion':'success','head_branch':'controller',
             'path':'.github/workflows/clock.yml','head_repository':{'full_name':ledger.REPOSITORY}}
        self.assertTrue(controller.scheduled_clock_provenance(run))
        for change in ({'event':'push'},{'event':'workflow_dispatch'},{'head_branch':'other'},{'head_repository':{'full_name':'a/fork'}}):
            self.assertFalse(controller.scheduled_clock_provenance({**run,**change}))

    def test_all_publication_gates_are_required(self):
        policy={**self.policy(),'enabled':True,'publish_enabled':True,'owner_policy_confirmed':True}
        self.assertTrue(controller.can_publish(policy,True,True))
        for key in ('enabled','publish_enabled','owner_policy_confirmed'):
            self.assertFalse(controller.can_publish({**policy,key:False},True,True))
            self.assertFalse(controller.can_publish({**policy,key:'false'},True,True))
        self.assertFalse(controller.can_publish(policy,False,True))
        self.assertFalse(controller.can_publish(policy,True,False))

    def test_default_is_read_only(self):
        self.assertFalse(controller.can_publish(self.policy(),True,True))
        self.assertFalse(controller.mode_allows_publication('checkpoint-recovery-probe'))
        self.assertFalse(controller.mode_allows_publication('alert-probe'))

    def test_unapproved_source_tree_never_executes(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(controller.subprocess,'run'),patch.object(ledger,'command',return_value='bad-tree'):
            with self.assertRaises(PermissionError):controller.prepare_source(Path(tmp),self.policy())

    def test_private_repository_rejected_before_scan(self):
        with patch.object(controller,'gh',return_value=json.dumps({'full_name':ledger.REPOSITORY,'visibility':'private'})):
            with self.assertRaises(PermissionError):controller.assert_public()

    def test_no_raw_authentication_in_errors(self):
        self.assertNotIn('ghp_12345678901234567890',ledger.sanitize('token=ghp_12345678901234567890'))
        self.assertNotIn('password-value',ledger.sanitize('password=password-value'))

    def test_poll_timestamp_does_not_change_checkpoint_identity(self):
        a={'body':{'last_poll_at':'first','state':{'remote_heads':{'team':'same'}}}}
        b=copy.deepcopy(a)
        b['body']['last_poll_at']='later'
        self.assertEqual(ledger.checkpoint_key(a),ledger.checkpoint_key(b))
        b['body']['state']['remote_heads']['team']='new'
        self.assertNotEqual(ledger.checkpoint_key(a),ledger.checkpoint_key(b))

    def test_path_allowlist_excludes_source_and_traversal(self):
        for path in ['controller.py','../checkpoint.json','events/../../evil.json','README.md','.github/workflows/controller.yml']:
            self.assertFalse(ledger.allowed(path))
        self.assertTrue(ledger.allowed('events/'+'a'*64+'.json'))
        self.assertTrue(ledger.allowed('checkpoint.json'))

    def test_no_change_does_not_create_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.fixture(root)
            ledger.append(root,{'status':'first'})
            head=ledger.commit(root,'first',push=False)
            self.assertIsNone(ledger.commit(root,'no change',push=False))
            self.assertEqual(head,ledger.command(root,'rev-parse','HEAD'))

    def test_immutable_events_chain_and_expiry_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.fixture(root)
            cp={'body':{'last_poll_at':'first','state':{},'schedule':{}},'sha256':'fixture'}
            ledger.append(root,{'status':'first'},cp)
            original=(root/'checkpoint.json').read_bytes()
            ledger.commit(root,'first',push=False)
            ledger.append(root,{'status':'second'})
            ledger.commit(root,'second',push=False)
            self.assertEqual(ledger.verify_chain(root),2)
            # The cache/artifact can vanish; the canonical Git checkpoint stays byte-identical.
            self.assertEqual((root/'checkpoint.json').read_bytes(),original)
            (root/'checkpoint.json').unlink()
            recovered,reason=ledger.recover_checkpoint(root,lambda p:json.loads(p.read_text(encoding='utf-8')))
            self.assertEqual(reason,'recovered-immutable-git-checkpoint')
            self.assertEqual(recovered.read_bytes(),original)

    def test_tampered_event_is_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.fixture(root)
            identity=ledger.append(root,{'status':'first'})
            (root/'events'/f'{identity}.json').write_text('{}',encoding='utf-8')
            with self.assertRaises(ValueError):ledger.verify_chain(root)

    def test_ledger_writes_cannot_target_original_or_main(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.fixture(root)
            ledger.command(root,'remote','set-url','origin','https://github.com/parksunsu0113/MyStyle.git')
            with self.assertRaises(RuntimeError):ledger.append(root,{'status':'bad'})

    def test_notification_without_channel_is_explicitly_unverified(self):
        with patch.object(controller.os,'environ',{**controller.os.environ,'MYSTYLE_ALERT_WEBHOOK':''}),patch('builtins.print'):
            self.assertIn('unverified',controller.notify({'status':'failure'}))

    def test_notification_endpoint_is_not_arbitrary(self):
        with patch.object(controller.os,'environ',{**controller.os.environ,'MYSTYLE_ALERT_WEBHOOK':'http://localhost/token'}),patch('builtins.print'):
            with self.assertRaises(PermissionError):controller.notify({'status':'failure'})

    def test_paused_controller_never_clones_or_writes(self):
        with patch.object(controller,'assert_public'),patch.object(controller,'live_policy',return_value={**self.policy(),'enabled':False}),patch.object(ledger,'open_ledger',side_effect=AssertionError('must not write')):
            self.assertEqual(controller.run(),0)

    def test_watchdog_detects_failure_staleness_and_health(self):
        now=datetime.now(timezone.utc)
        run={'id':10,'conclusion':'success','updated_at':now.isoformat()}
        self.assertIsNone(watchdog.failure_reason(run,now,25))
        self.assertIn('failed',watchdog.failure_reason({**run,'conclusion':'failure'},now,25))
        self.assertIn('stale',watchdog.failure_reason(run,now+timedelta(minutes=26),25))
        event={'workflow_run':{**run,'head_branch':'controller','head_repository':{'full_name':ledger.REPOSITORY},'event':'schedule'}}
        self.assertEqual(watchdog.triggered_run(event)['id'],10)
        event['workflow_run']['head_branch']='other'
        with self.assertRaises(ValueError):watchdog.triggered_run(event)

    def test_pending_publication_resumes_without_redispatch_or_losing_approved_sha(self):
        policy={**self.policy(),'enabled':True,'publish_enabled':True,'owner_policy_confirmed':True}
        before='a'*40
        run={'status':'in_progress','head_branch':controller.BRANCH,'event':'workflow_dispatch','head_sha':before}
        calls=[]
        def fake(*args,**kwargs):
            calls.append(args)
            if args[0]=='workflow':return 'https://github.com/parksunsu0113/MyStyle/actions/runs/123'
            if args[-1].endswith('/jobs'):return json.dumps({'jobs':[{'name':'controller-publication / publish','conclusion':'success'}]})
            return json.dumps(run)
        env={**controller.os.environ,'MYSTYLE_DISPATCH_TOKEN':'fixture','MYSTYLE_PUBLISH_ENABLED':'true'}
        with patch.object(controller,'live_policy',return_value=policy),patch.object(controller,'gh',side_effect=fake),patch.object(controller.time,'sleep'),patch.object(controller.os,'environ',env):
            pending=controller.dispatch_and_observe(before)
            self.assertEqual(pending['source_head'],before)
            run.update(status='completed',conclusion='success',html_url='https://github.com/parksunsu0113/MyStyle/actions/runs/123')
            resumed=controller.dispatch_and_observe('b'*40,previous=pending)
        self.assertEqual(sum(args[0]=='workflow' for args in calls),1)
        self.assertEqual(resumed['source_head'],before)


if __name__=='__main__':unittest.main()
