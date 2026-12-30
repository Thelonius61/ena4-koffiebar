# ENA4 koffiebar | versie: automatisch-v4.4-public.1
import io
import base64
import json
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import APP_VERSION, Controller, Handler, JuraSession, Problem, configured_origin, load_web_password, safe_status, validate_recipe

READY = {"active_alerts": ["coffee_ready"], "info": ["coffee_ready"], "errors": [], "process": [], "blocked_products": []}


class FakeRunner:
    def __init__(self):
        self.calls = []
        self.status = READY.copy()
        self.brew_reply = "@tp"
        self.cleaning_reply = "@tg:24"
        self.cleaning_timeout = False
        self.timeout = False

    def __call__(self, argv, **kwargs):
        self.calls.append(argv)
        command = next((name for name in ("brew", "brews", "percent", "counters", "clean") if name in argv), "status")
        if command == "brew" and self.timeout:
            raise subprocess.TimeoutExpired(argv, 20)
        if command == 'clean' and self.cleaning_timeout:
            raise TimeoutError('private-auth-value')
        value = self.cleaning_reply if command == 'clean' else self.brew_reply if command == "brew" else {"total": 90, "by_name": {"espresso": 20, "coffee": 70}} if command == "brews" else {"cleaning": 42, "filter_change": 10, "descale": 0, "raw_hex": "private"} if command in ("percent", "counters") else self.status
        return SimpleNamespace(returncode=0, stdout=json.dumps({"name": command, "value": value}), stderr="private-auth-value")


class FakeSession:
    def __init__(self, ctrl):
        self.ctrl = ctrl

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def status(self):
        return self.ctrl.execute("status")

    def maintenance_read(self, command):
        return self.ctrl.execute(command)

    def counters(self):
        return self.ctrl.execute('brews')

    def start_cleaning(self):
        return self.ctrl.execute('clean', destructive=True)

    def brew(self, recipe):
        args=[recipe["product"],f"water={recipe['water']}"]
        if recipe['strength'] is not None:args.append(f"strength={recipe['strength']}")
        args.append(f"temp={recipe['temperature']}")
        return self.ctrl.execute("brew",*args,destructive=True)


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.pause_patch = patch('server.BREWING_PAUSED', False)
        self.pause_patch.start()
        self.addCleanup(self.pause_patch.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "state.db"
        self.runner = FakeRunner()
        self.ctrl = Controller("/fake/jura-connect", state_path=self.path, runner=self.runner)
        self.ctrl.session_factory = lambda: FakeSession(self.ctrl)

    def tearDown(self):
        self.ctrl.db.close()
        self.temp.cleanup()

    def recipe(self, request_id="request-test-00001"):
        return {"request_id": request_id, "product": "espresso", "water": 25, "strength": "mild", "temperature": "high"}

    def test_brew_uses_exact_validated_cli_arguments(self):
        body, code = self.ctrl.brew(self.recipe())
        self.assertEqual(code, 200)
        self.assertEqual(body["outcome"], "sent")
        self.assertEqual(len(self.runner.calls), 2)
        brew = self.runner.calls[-1]
        self.assertEqual(brew[-5:], ["brew", "espresso", "water=25", "strength=mild", "temp=high"])
        self.assertIn("--allow-destructive-commands", brew)
        self.assertNotIn("--allow-destructive-commands", self.runner.calls[0])
        self.assertNotIn("private-auth-value", json.dumps(body))

    def test_duplicate_request_is_never_sent_twice(self):
        first = self.ctrl.brew(self.recipe())
        self.assertEqual(self.ctrl.brew(self.recipe()), first)
        self.assertEqual(len(self.runner.calls), 2)

    def test_restart_preserves_duplicate_and_cooldown(self):
        self.ctrl.brew(self.recipe())
        other = Controller("/fake/jura-connect", state_path=self.path, runner=self.runner)
        other.session_factory = lambda: FakeSession(other)
        try:
            other.brew(self.recipe())
            with self.assertRaises(Problem):
                other.brew(self.recipe("request-test-00002"))
            self.assertEqual(len(self.runner.calls), 2)
        finally:
            other.db.close()

    def test_lost_reply_is_unknown_and_never_retried(self):
        self.runner.timeout = True
        body, code = self.ctrl.brew(self.recipe())
        self.assertEqual(code, 503)
        self.assertEqual(body["outcome"], "unknown")
        self.ctrl.brew(self.recipe())
        self.assertEqual(len(self.runner.calls), 2)

    def test_non_success_reply_is_not_claimed_as_sent(self):
        self.runner.brew_reply = "@tp:01"
        body, code = self.ctrl.brew(self.recipe())
        self.assertEqual((code, body["outcome"]), (503, "unknown"))

    def test_bad_values_and_arbitrary_commands_rejected_before_io(self):
        for field, value in [("water", True), ("water", 12), ("water", 241), ("water", 26), ("water", "25"), ("product", "hotwater_portion"), ("product", "clean"), ("product", []), ("temperature", "85"), ("strength", "mild; echo secret")]:
            with self.subTest(field=field, value=value):
                r = self.recipe(); r[field] = value
                with self.assertRaises(Problem):
                    self.ctrl.brew(r)
        self.assertEqual(self.runner.calls, [])

    def test_native_double_products_send_one_request_without_strength_override(self):
        for product,water in [('2x_espresso',40),('2x_coffee',70)]:
            with self.subTest(product=product):
                self.ctrl.db.execute('DELETE FROM jobs');self.ctrl.db.commit();self.runner.calls.clear()
                recipe={**self.recipe(),'product':product,'water':water,'strength':None}
                first=self.ctrl.brew(recipe)
                self.assertEqual(first[1],200)
                self.assertEqual(self.ctrl.brew(recipe),first)
                self.assertEqual(len(self.runner.calls),2)
                self.assertEqual(self.runner.calls[-1][-4:],['brew',product,f'water={water}','temp=high'])
                self.assertFalse(any(arg.startswith('strength=') for arg in self.runner.calls[-1]))

    def test_double_strength_is_not_silently_ignored(self):
        for product in ('2x_espresso','2x_coffee'):
            for strength in ('mild','normal','strong',1):
                with self.subTest(product=product,strength=strength),self.assertRaises(Problem):
                    self.ctrl.brew({**self.recipe(),'product':product,'strength':strength})
        with self.assertRaises(Problem):self.ctrl.brew({**self.recipe(),'strength':None})
        self.assertEqual(self.runner.calls,[])

    def test_blocked_busy_or_missing_status_prevents_brew(self):
        for update in [{"errors": ["tray_missing"]}, {"info": []}, {"process": ["cleaning_alert"]}, {"blocked_products": ["espresso"]}]:
            self.runner.status = {**READY, **update}
            body, code = self.ctrl.brew(self.recipe())
            self.assertEqual(code, 409)
            self.assertEqual(body["outcome"], "not_sent")
        self.assertFalse(any("brew" in call for call in self.runner.calls))

    def test_parallel_requests_refused(self):
        self.ctrl.lock.acquire()
        try:
            with self.assertRaises(Problem) as e:
                self.ctrl.brew(self.recipe())
            self.assertEqual(e.exception.status, 409)
            self.assertEqual(self.runner.calls, [])
        finally:
            self.ctrl.lock.release()

    def test_only_status_and_counter_fields_are_returned(self):
        self.runner.status = {**READY, "auth_hash": "private-auth-value"}
        self.assertNotIn("auth_hash", self.ctrl.status()["status"])
        self.assertEqual(self.ctrl.counters()["total"], 90)

    def test_demo_makes_no_client_calls(self):
        self.ctrl.demo = True
        self.assertTrue(self.ctrl.status()["demo"])
        self.assertEqual(self.ctrl.counters()["total"], 0)
        self.assertTrue(self.ctrl.brew(self.recipe())[0]["demo"])
        self.ctrl.session_factory = None
        self.assertTrue(self.ctrl.maintenance()["demo"])
        self.assertEqual(self.runner.calls, [])

    def test_maintenance_reads_never_reset_or_clean(self):
        result = self.ctrl.maintenance()
        self.assertEqual(result["percent"]["cleaning"], 42)
        self.assertNotIn("raw_hex", result["counters"])
        self.assertEqual([call[-1] for call in self.runner.calls], ["percent", "counters"])
        self.assertFalse(any("--allow-destructive-commands" in call for call in self.runner.calls))

    def test_native_counter_session_returns_synthetic_values_without_subprocess(self):
        calls=[]
        class Session:
            def __enter__(self):calls.append('connect');return self
            def counters(self):
                calls.append('counters')
                return {'total':150,'by_name':{'espresso':10,'coffee':80,'powderproduct':1,
                        '2x_espresso':40,'2x_coffee':19},'by_code':{'03':80},'auth_hash':'private'}
            def __exit__(self,*_):calls.append('close')
        self.ctrl.session_factory=Session
        data=self.ctrl.counters()
        self.assertEqual(data['total'],150)
        self.assertEqual(data['by_name']['coffee'],80)
        self.assertNotIn('auth_hash',data)
        self.assertNotIn('by_code',data)
        self.assertEqual(calls,['connect','counters','close'])
        self.assertEqual(self.runner.calls,[])

    def test_native_counter_failure_closes_and_preserves_privacy(self):
        calls=[]
        class Session:
            def __enter__(self):return self
            def counters(self):raise TimeoutError('private-auth-value')
            def __exit__(self,*_):calls.append('close')
        self.ctrl.session_factory=Session
        with self.assertRaises(Problem) as failure:self.ctrl.counters()
        self.assertIn('bereidingstellers uitlezen',str(failure.exception))
        self.assertNotIn('private-auth-value',str(failure.exception))
        self.assertEqual(calls,['close'])
        self.assertFalse(self.ctrl.lock.locked())

    def test_full_refresh_uses_exactly_one_connection_for_every_read(self):
        calls=[]
        class Session:
            def __enter__(self):calls.append('connect');return self
            def status(self):calls.append('status');return READY
            def counters(self):
                calls.append('brews')
                return {'total':150,'by_name':{'espresso':10,'coffee':80,'powderproduct':1,
                        '2x_espresso':40,'2x_coffee':19},'by_code':{'03':80},'auth_hash':'private'}
            def maintenance_read(self,command):
                calls.append(command)
                return ({'cleaning':35,'filter_change':15,'descale':255,'raw_hex':'230FFF'}
                        if command=='percent' else {'cleaning':8,'filter_change':3,'descale':2,'coffee_rinse':65535})
            def __exit__(self,*_):calls.append('close')
        def factory():calls.append('factory');return Session()
        self.ctrl.session_factory=factory
        data=self.ctrl.snapshot()
        self.assertEqual(calls,['factory','connect','status','brews','percent','counters','close'])
        self.assertEqual(data['counters']['total'],150)
        self.assertEqual(data['maintenance']['percent'],{'cleaning':35,'filter_change':15})
        self.assertEqual(data['maintenance']['counters']['cleaning'],8)
        self.assertNotIn('private',json.dumps(data))
        self.assertNotIn('raw_hex',json.dumps(data))
        self.assertEqual(self.runner.calls,[])
        self.assertEqual(self.ctrl.db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0],0)
        self.assertEqual(self.ctrl.db.execute('SELECT COUNT(*) FROM cleaning_jobs').fetchone()[0],0)

    def test_full_refresh_failure_closes_once_and_does_not_reconnect(self):
        calls=[]
        class Session:
            def __enter__(self):calls.append('connect');return self
            def status(self):calls.append('status');return READY
            def counters(self):calls.append('brews');raise TimeoutError('private-auth-value')
            def __exit__(self,*_):calls.append('close')
        self.ctrl.session_factory=Session
        with self.assertRaises(Problem) as failure:self.ctrl.snapshot()
        self.assertIn('bereidingstellers uitlezen',str(failure.exception))
        self.assertNotIn('private-auth-value',str(failure.exception))
        self.assertEqual(calls,['connect','status','brews','close'])
        self.assertFalse(self.ctrl.lock.locked())

    def test_full_refresh_obeys_lock_and_demo_has_no_machine_io(self):
        self.ctrl.lock.acquire()
        try:
            with self.assertRaises(Problem):self.ctrl.snapshot()
        finally:self.ctrl.lock.release()
        self.ctrl.demo=True;self.ctrl.session_factory=None
        data=self.ctrl.snapshot()
        self.assertTrue(data['demo'])
        self.assertEqual(data['counters']['total'],0)
        self.assertEqual(self.runner.calls,[])

    def test_maintenance_synthetic_results_and_single_connection(self):
        calls = []
        class Session:
            def __enter__(self):
                calls.append('connect')
                return self
            def maintenance_read(self, command):
                calls.append(command)
                return ({'cleaning':35, 'filter_change':15, 'descale':255, 'raw_hex':'230FFF'}
                        if command == 'percent' else {'cleaning':8, 'filter_change':3,
                        'descale':2, 'coffee_rinse':65535, 'raw_hex':'000800030002FFFF0000FFFF'})
            def __exit__(self, *_):
                calls.append('close')
        self.ctrl.session_factory = Session
        result = self.ctrl.maintenance()
        self.assertEqual(result['percent'], {'cleaning':35, 'filter_change':15})
        self.assertEqual(result['counters']['cleaning'], 8)
        self.assertEqual(result['counters']['filter_change'], 3)
        self.assertEqual(result['counters']['descale'], 2)
        self.assertEqual(result['errors'], {})
        self.assertNotIn('raw_hex', json.dumps(result))
        self.assertEqual(calls, ['connect','percent','counters','close'])
        self.assertEqual(self.runner.calls, [])

    def test_partial_maintenance_keeps_successful_bank_and_hides_exception_text(self):
        for failed in ('percent', 'counters'):
            with self.subTest(failed=failed):
                class Session(FakeSession):
                    def maintenance_read(self, command):
                        if command == failed:
                            raise TimeoutError('private-auth-value')
                        return {'cleaning':8}
                self.ctrl.session_factory = lambda: Session(self.ctrl)
                result = self.ctrl.maintenance()
                successful = 'counters' if failed == 'percent' else 'percent'
                self.assertEqual(result[successful], {'cleaning':8})
                self.assertEqual(result[failed], {})
                self.assertIn(failed, result['errors'])
                self.assertNotIn('private-auth-value', json.dumps(result))
                self.assertFalse(self.ctrl.lock.locked())

    def test_maintenance_total_failure_is_specific_and_unlocks(self):
        class Session(FakeSession):
            def maintenance_read(self, command):
                raise TimeoutError('private-auth-value')
        self.ctrl.session_factory = lambda: Session(self.ctrl)
        with self.assertRaises(Problem) as failure:
            self.ctrl.maintenance()
        self.assertIn('Indicatoren:', str(failure.exception))
        self.assertIn('Tellers:', str(failure.exception))
        self.assertNotIn('private-auth-value', str(failure.exception))
        self.assertFalse(self.ctrl.lock.locked())

    def test_maintenance_connection_failure_hides_private_details(self):
        def fail():
            raise RuntimeError('private-auth-value')
        self.ctrl.session_factory = fail
        with self.assertRaises(Problem) as failure:
            self.ctrl.maintenance()
        self.assertIn('onderhoudsverbinding', str(failure.exception))
        self.assertNotIn('private-auth-value', str(failure.exception))
        self.assertFalse(self.ctrl.lock.locked())

    def test_connection_failure_is_distinct_from_unknown_brew(self):
        def fail():
            raise TimeoutError("private-auth-value")
        self.ctrl.session_factory = fail
        body, code = self.ctrl.brew(self.recipe())
        self.assertEqual(code, 503)
        self.assertEqual(body["outcome"], "not_sent")
        self.assertNotIn("private-auth-value", json.dumps(body))
        self.assertEqual(self.ctrl.remaining(), 0)
        self.assertEqual(self.ctrl.db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 0)

    def test_volume_pause_prevents_all_machine_io(self):
        with patch('server.BREWING_PAUSED', True):
            with self.assertRaises(Problem):
                self.ctrl.brew(self.recipe())
        self.assertEqual(self.runner.calls, [])

    def test_test_mode_accepts_only_exact_70ml_recipe_once(self):
        self.ctrl.test_mode = True
        recipe = {**self.recipe(), 'product':'coffee','water':70,'strength':'normal','temperature':'normal'}
        with patch('server.BREWING_PAUSED', True):
            for change in ({'water':100},{'strength':'strong'},{'temperature':'high'},{'product':'espresso'}):
                with self.assertRaises(Problem):
                    self.ctrl.brew({**recipe,**change})
            self.assertEqual(self.runner.calls, [])
            first = self.ctrl.brew(recipe)
            self.assertEqual(first[1], 200)
            self.assertEqual(self.ctrl.brew(recipe), first)
            with self.assertRaises(Problem):
                self.ctrl.brew({**recipe,'request_id':'request-test-00002'})
        self.assertEqual(len(self.runner.calls), 2)
        self.assertFalse(self.ctrl.status()['test_available'])

    def test_test_mode_unknown_result_consumes_single_test(self):
        self.ctrl.test_mode = True
        self.runner.timeout = True
        recipe = {**self.recipe(), 'product':'coffee','water':70,'strength':'normal','temperature':'normal'}
        with patch('server.BREWING_PAUSED', True):
            self.assertEqual(self.ctrl.brew(recipe)[0]['outcome'], 'unknown')
            with self.assertRaises(Problem):
                self.ctrl.brew({**recipe,'request_id':'request-test-00002'})
        self.assertEqual(len(self.runner.calls), 2)

    def test_status_and_brew_share_one_session(self):
        created = []
        calls = []
        class OneSession:
            def __enter__(self):
                calls.append("connect")
                return self
            def status(self):
                calls.append("status")
                return READY
            def brew(self, recipe):
                calls.append("brew")
                return "@tp"
            def __exit__(self, *_):
                calls.append("close")
        def factory():
            session = OneSession()
            created.append(session)
            return session
        self.ctrl.session_factory = factory
        self.assertEqual(self.ctrl.brew(self.recipe())[1], 200)
        self.assertEqual(len(created), 1)
        self.assertEqual(calls, ["connect", "status", "brew", "close"])

    def test_diagnostic_stores_requested_recipe_without_credentials(self):
        self.ctrl.brew(self.recipe())
        self.ctrl.save_trace(self.recipe()["request_id"], {"accepted": True, "progress": []})
        result = self.ctrl.last_brew()
        self.assertEqual(result["requested"]["water"], 25)
        self.assertTrue(result["trace"]["accepted"])
        self.assertNotIn("auth_hash", json.dumps(result))


class CleaningTests(unittest.TestCase):
    setUp=ControllerTests.setUp
    tearDown=ControllerTests.tearDown
    recipe=ControllerTests.recipe
    def request(self, request_id='cleaning-request-0001'):
        return {'request_id':request_id,'confirmation':'start-cleaning'}

    def test_cleaning_preflight_and_single_start(self):
        body,code=self.ctrl.start_cleaning(self.request())
        self.assertEqual((code,body['outcome'],body['accepted'],body['completed']),(200,'sent',True,False))
        self.assertEqual([call[-1] for call in self.runner.calls],['status','clean'])
        self.assertEqual(self.ctrl.db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0],0)
        self.assertEqual(self.ctrl.last_cleaning()['result'],body)
        self.assertNotIn('private-auth-value',json.dumps(body))

    def test_cleaning_requires_exact_confirmation_and_identifier(self):
        for data in ({}, {'request_id':'short','confirmation':'start-cleaning'},
                     {'request_id':'cleaning-request-0001','confirmation':True},
                     {**self.request(),'reset':True}, {**self.request(),'confirmation':'descale'}):
            with self.subTest(data=data),self.assertRaises(Problem) as e:
                self.ctrl.start_cleaning(data)
            self.assertEqual(e.exception.status,400)
        self.assertEqual(self.runner.calls,[])

    def test_cleaning_duplicate_survives_restart(self):
        first=self.ctrl.start_cleaning(self.request())
        self.assertEqual(self.ctrl.start_cleaning(self.request()),first)
        other=Controller('/fake/jura-connect',state_path=self.path,runner=self.runner)
        other.session_factory=lambda:FakeSession(other)
        try:
            self.assertEqual(other.start_cleaning(self.request()),first)
            with self.assertRaises(Problem):
                other.start_cleaning(self.request('cleaning-request-0002'))
            with self.assertRaises(Problem):
                other.brew(self.recipe())
        finally:
            other.db.close()
        self.assertEqual([call[-1] for call in self.runner.calls],['status','clean'])

    def test_cleaning_start_is_recorded_before_machine_call(self):
        outer=self
        class Session(FakeSession):
            def start_cleaning(self):
                row=outer.ctrl.db.execute('SELECT sent,body FROM cleaning_jobs').fetchone()
                outer.assertIsNotNone(row[0]);outer.assertIsNone(row[1])
                return '@tg:24'
        self.ctrl.session_factory=lambda:Session(self.ctrl)
        self.assertEqual(self.ctrl.start_cleaning(self.request())[1],200)

    def test_cleaning_timeout_is_unknown_and_never_resent(self):
        self.runner.cleaning_timeout=True
        first=self.ctrl.start_cleaning(self.request())
        self.assertEqual((first[1],first[0]['outcome']),(503,'unknown'))
        self.assertFalse(first[0]['completed'])
        self.assertNotIn('private-auth-value',json.dumps(first))
        self.assertEqual(self.ctrl.start_cleaning(self.request()),first)
        self.assertEqual(len(self.runner.calls),2)

    def test_cleaning_unacknowledged_start_is_unknown(self):
        self.runner.cleaning_reply='@an:error'
        body,code=self.ctrl.start_cleaning(self.request())
        self.assertEqual((code,body['outcome']),(503,'unknown'))
        self.assertFalse(body['completed'])

    def test_cleaning_rejects_busy_machine_before_actuation(self):
        self.runner.status={**READY,'process':['cleaning']}
        body,code=self.ctrl.start_cleaning(self.request())
        self.assertEqual((code,body['outcome']),(409,'not_sent'))
        self.assertEqual([call[-1] for call in self.runner.calls],['status'])
        self.assertFalse(self.ctrl.last_cleaning()['available'])

    def test_cleaning_connection_failure_does_not_send(self):
        def fail():
            raise RuntimeError('private-auth-value')
        self.ctrl.session_factory=fail
        body,code=self.ctrl.start_cleaning(self.request())
        self.assertEqual((code,body['outcome']),(503,'not_sent'))
        self.assertNotIn('private-auth-value',json.dumps(body))
        self.assertFalse(self.ctrl.last_cleaning()['available'])

    def test_cleaning_obeys_global_lock_and_brew_cooldown(self):
        self.ctrl.lock.acquire()
        try:
            with self.assertRaises(Problem):self.ctrl.start_cleaning(self.request())
        finally:
            self.ctrl.lock.release()
        self.assertEqual(self.runner.calls,[])
        self.ctrl.brew(self.recipe())
        with self.assertRaises(Problem):self.ctrl.start_cleaning(self.request())
        self.assertEqual(len(self.runner.calls),2)

    def test_cleaning_pending_after_restart_is_unknown_without_resend(self):
        self.ctrl.db.execute('INSERT INTO cleaning_jobs(id,created,sent) VALUES(?,?,?)',('cleaning-request-0001',1,1))
        self.ctrl.db.commit()
        self.assertEqual(self.ctrl.last_cleaning()['result']['outcome'],'unknown')
        body,code=self.ctrl.start_cleaning(self.request())
        self.assertEqual((code,body['outcome']),(409,'unknown'))
        self.assertEqual(self.runner.calls,[])

    def test_cleaning_demo_has_no_machine_io(self):
        self.ctrl.demo=True;self.ctrl.session_factory=None
        body,code=self.ctrl.start_cleaning(self.request())
        self.assertEqual(code,200)
        self.assertTrue(body['demo'])
        self.assertFalse(body['completed'])
        self.assertEqual(self.runner.calls,[])

    def test_cleaning_is_disabled_in_coffee_test_mode(self):
        self.ctrl.test_mode=True
        with self.assertRaises(Problem):self.ctrl.start_cleaning(self.request())
        self.assertEqual(self.runner.calls,[])


class SessionAdapterTests(unittest.TestCase):
    def test_double_profile_recipe_and_completion_use_native_product(self):
        from jura_connect import JuraClient,load_profile,ProductProgress
        profile=load_profile('EF1013')
        offline=JuraClient('127.0.0.1',profile=profile)
        for product,code,water,temp in [('2x_espresso','31',40,'high'),('2x_coffee','36',70,'normal')]:
            with self.subTest(product=product):
                calls=[];seen=[]
                definition=offline.resolve_product(product)
                self.assertEqual(definition.code,int(code,16))
                self.assertNotIn('coffee_strength',{p.kind for p in definition.params})
                def progress(*,timeout):
                    self.assertEqual(timeout,240)
                    for raw in ['@TV:3E02','@TV:3E02','@TV:3E'+code]:
                        seen.append(raw);yield ProductProgress.parse(raw,profile)
                def run(client,name,args,**kwargs):
                    calls.append((name,args))
                    self.assertTrue(kwargs['allow_destructive'])
                    return SimpleNamespace(value='@tp')
                session=JuraSession('unused')
                session.client=SimpleNamespace(resolve_product=offline.resolve_product,iter_progress=progress)
                with patch('jura_connect.run_named',side_effect=run):
                    self.assertEqual(session.brew({'product':product,'water':water,'strength':None,'temperature':temp}),'@tp')
                self.assertEqual(calls,[('brew',[product,f'water={water}',f'temp={temp}'])])
                self.assertTrue(session.trace['recipe_hex'].startswith(code))
                self.assertEqual(session.trace['recipe_hex'],definition.build_recipe_hex({'water_amount':water,'temperature':temp}))
                self.assertTrue(session.trace['completion_received'])
                self.assertEqual(len(seen),3)

    def test_single_completion_frames_do_not_complete_double_or_trigger_retry(self):
        from jura_connect import JuraClient,load_profile,ProductProgress
        profile=load_profile('EF1013');offline=JuraClient('127.0.0.1',profile=profile)
        session=JuraSession('unused')
        session.client=SimpleNamespace(resolve_product=offline.resolve_product,
            iter_progress=lambda **kwargs:iter([ProductProgress.parse('@TV:3E02',profile)]*3))
        with patch('jura_connect.run_named',return_value=SimpleNamespace(value='@tp')) as run:
            session.brew({'product':'2x_espresso','water':40,'strength':None,'temperature':'high'})
        self.assertEqual(run.call_count,1)
        self.assertFalse(session.trace['completion_received'])

    def test_counter_adapter_uses_existing_client_and_per_page_timeout(self):
        calls=[]
        def read_product_counters(*,timeout_per_page):
            calls.append(timeout_per_page)
            return SimpleNamespace(to_dict=lambda:{'total':150,'by_name':{'coffee':80}})
        session=JuraSession('unused')
        session.client=SimpleNamespace(read_product_counters=read_product_counters)
        self.assertEqual(session.counters(),{'total':150,'by_name':{'coffee':80}})
        self.assertEqual(calls,[6])

    def test_cleaning_adapter_starts_only_the_declared_process(self):
        calls=[]
        def start(*, timeout):
            calls.append(('start',timeout))
            return '@tg:24'
        def process_runner(name):
            calls.append(('process',name))
            return SimpleNamespace(start=start)
        session=JuraSession('unused')
        session.client=SimpleNamespace(process_runner=process_runner)
        self.assertEqual(session.start_cleaning(),'@tg:24')
        self.assertEqual(calls,[('process','cleaning'),('start',8)])

    def test_maintenance_adapter_uses_existing_client_and_read_only_methods(self):
        calls = []
        session = JuraSession('unused')
        def percent(*, timeout):
            calls.append(('percent', timeout))
            return SimpleNamespace(to_dict=lambda:{'cleaning':35})
        def counters(*, timeout):
            calls.append(('counters', timeout))
            return SimpleNamespace(to_dict=lambda:{'cleaning':8})
        session.client = SimpleNamespace(read_maintenance_percent=percent, read_maintenance_counter=counters)
        self.assertEqual(session.maintenance_read('percent'), {'cleaning':35})
        self.assertEqual(session.maintenance_read('counters'), {'cleaning':8})
        self.assertEqual(calls, [('percent',6), ('counters',6)])

    def test_library_adapter_reuses_connected_client(self):
        calls = []
        clients = []
        class Client:
            def __init__(self, address, **kwargs):
                self.address = address
                clients.append(self)
            def connect(self, **kwargs):
                calls.append('connect')
                return SimpleNamespace(state='CORRECT')
            def read_status(self, **kwargs):
                calls.append('status')
                return SimpleNamespace(to_dict=lambda: READY)
            def resolve_product(self, product):
                return SimpleNamespace(build_recipe_hex=lambda overrides:'02000105000002000100000000000000')
            def follow_progress(self, *, timeout, on_progress):
                calls.append('progress')
                self_test.assertEqual(timeout, 120)
                update = SimpleNamespace(is_complete=True, product='espresso', to_dict=lambda:{'state_code':'3E','product':'espresso','quantity':None,'actual':None,'maximum':None,'percent':None,'complete':True})
                on_progress(update)
                return [update]
            def close(self):
                calls.append('close')
        creds = SimpleNamespace(address='192.0.2.20', conn_id='test', auth_hash='placeholder', pin=None)
        def run_named(client, name, args, **kwargs):
            self.assertIs(client, clients[0])
            self.assertEqual(name, 'brew')
            self.assertEqual(args, ['espresso', 'water=25', 'strength=mild', 'temp=high'])
            self.assertTrue(kwargs['allow_destructive'])
            calls.append('brew')
            return SimpleNamespace(value='@tp')
        module = SimpleNamespace(CredentialStore=lambda: SimpleNamespace(get=lambda name: creds),
                                 JuraClient=Client, load_profile=lambda code: code, run_named=run_named)
        recipe = {'product':'espresso', 'water':25, 'strength':'mild', 'temperature':'high'}
        self_test = self
        with patch.dict(sys.modules, {'jura_connect':module}):
            with JuraSession('ENA4') as session:
                self.assertEqual(session.status(), READY)
                self.assertEqual(session.brew(recipe), '@tp')
                self.assertTrue(session.trace['completion_received'])
        self.assertEqual(len(clients), 1)
        self.assertEqual(calls, ['connect','status','brew','progress','close'])

    def test_failed_progress_listening_does_not_retry_brew(self):
        calls = []
        def listen(**kwargs):
            calls.append('listen')
            raise TimeoutError('private exception text')
        client = SimpleNamespace(resolve_product=lambda name:SimpleNamespace(build_recipe_hex=lambda overrides:'02000105000002000100000000000000'),follow_progress=listen)
        def run_named(*args, **kwargs):
            calls.append('brew')
            return SimpleNamespace(value='@tp')
        session = JuraSession('unused')
        session.client = client
        recipe = {'product':'espresso','water':25,'strength':'mild','temperature':'high'}
        with patch.dict(sys.modules, {'jura_connect':SimpleNamespace(run_named=run_named)}):
            self.assertEqual(session.brew(recipe), '@tp')
        self.assertTrue(session.trace['accepted'])
        self.assertFalse(session.trace['completion_received'])
        self.assertEqual(calls, ['brew','listen'])
        self.assertNotIn('private exception text', json.dumps(session.trace))


class OriginTests(unittest.TestCase):
    def check_headers(self, headers, mutation=True):
        fake = SimpleNamespace(headers=headers, server=SimpleNamespace(server_port=8765, token="token"), path="/api/brew")
        Handler.authorized(fake, mutation)

    def test_local_request_allowed(self):
        self.check_headers({"Host": "127.0.0.1:8765", "Origin": "http://127.0.0.1:8765", "X-ENA4-Token": "token"})

    def test_other_websites_and_missing_token_rejected(self):
        baseline = {"Host": "127.0.0.1:8765", "Origin": "http://127.0.0.1:8765", "X-ENA4-Token": "token"}
        for changes in [{"Host": "evil.example:8765"}, {"Origin": "https://evil.example"}, {"X-ENA4-Token": ""}, {"Sec-Fetch-Site": "cross-site"}]:
            with self.subTest(changes=changes), self.assertRaises(Problem):
                self.check_headers({**baseline, **changes})
        with self.assertRaises(Problem):
            self.check_headers({"Host": "127.0.0.1:8765", "X-ENA4-Token": "token"})


class RouteTests(unittest.TestCase):
    """Exercise real request handling without opening a network socket."""
    class CaptureHandler(Handler):
        def send_response(self, code, message=None):
            self.code = code
            self.response_headers = {}

        def send_header(self, key, value):
            self.response_headers[key] = value

        def end_headers(self):
            pass

    def setUp(self):
        self.ctrl = Controller("unused", state_path=":memory:", demo=True)

    def tearDown(self):
        self.ctrl.db.close()

    def handle(self, path, body=None, token="token"):
        h = object.__new__(self.CaptureHandler)
        h.server = SimpleNamespace(server_port=8765, token="token", controller=self.ctrl)
        h.path = path
        h.headers = {"Host": "127.0.0.1:8765", "Origin": "http://127.0.0.1:8765", "X-ENA4-Token": token, "Content-Type": "application/json"}
        raw = json.dumps(body).encode() if body is not None else b""
        h.headers["Content-Length"] = str(len(raw))
        h.rfile, h.wfile = io.BytesIO(raw), io.BytesIO()
        h.do_POST() if body is not None else h.do_GET()
        return h.code, h.wfile.getvalue(), h.response_headers

    def test_home_injects_token_and_keeps_csp(self):
        code, raw, headers = self.handle("/")
        self.assertEqual(code, 200)
        self.assertIn(b'name="ena4-token" content="token"', raw)
        self.assertNotIn(b"__ENA4_TOKEN__", raw)
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])

    def test_cannot_read_private_files(self):
        for path in ("/requests.sqlite3", "/server.py", "/../credentials.json"):
            self.assertEqual(self.handle(path)[0], 404)

    def test_api_status_is_read_only(self):
        code, raw, _ = self.handle("/api/status")
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(raw)["status"]["ready"])
        self.assertEqual(self.ctrl.db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 0)
        self.assertEqual(self.handle("/api/status", token="wrong")[0], 403)

    def test_healthcheck_never_contacts_jura(self):
        code, raw, _ = self.handle('/healthz', token='wrong')
        self.assertEqual((code, json.loads(raw)), (200, {'ok':True}))
        self.assertEqual(self.ctrl.db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0],0)

    def test_page_version_comes_from_the_running_server(self):
        code,raw,_=self.handle('/')
        self.assertEqual(code,200)
        self.assertIn(APP_VERSION.encode(),raw)
        self.assertNotIn(b'__ENA4_VERSION__',raw)

    def test_snapshot_route_is_read_only_and_authenticated(self):
        self.assertEqual(self.handle('/api/snapshot',token='wrong')[0],403)
        code,raw,_=self.handle('/api/snapshot')
        self.assertEqual(code,200)
        data=json.loads(raw)
        self.assertEqual(data['counters']['total'],0)
        self.assertIn('maintenance',data)
        self.assertEqual(self.ctrl.db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0],0)
        self.assertEqual(self.ctrl.db.execute('SELECT COUNT(*) FROM cleaning_jobs').fetchone()[0],0)

    def test_browser_refresh_cannot_use_separate_machine_read_endpoints(self):
        script=(Path(__file__).resolve().parents[1]/'app.js').read_text()
        self.assertIn("api('snapshot')",script)
        for endpoint in ('status','counters','maintenance'):
            self.assertNotRegex(script,r"api\(['\"]"+endpoint+r"['\"]")

    def test_browser_request_ids_do_not_require_a_secure_context_only_api(self):
        script=(Path(__file__).resolve().parents[1]/'app.js').read_text()
        self.assertNotIn('crypto.randomUUID(',script)
        self.assertIn('crypto.getRandomValues(',script)

    def test_only_brew_route_can_actuate(self):
        recipe = {"request_id": "route-request-0001", "product": "espresso", "water": 25, "strength": "mild", "temperature": "high"}
        self.assertEqual(self.handle("/api/clean", recipe)[0], 404)
        self.assertEqual(self.handle("/api/brew", recipe)[0], 200)
        self.assertEqual(self.handle("/api/brew", recipe)[0], 200)
        self.assertEqual(self.ctrl.db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 1)

    def test_cleaning_requires_authenticated_post_and_explicit_confirmation(self):
        request={'request_id':'route-cleaning-0001','confirmation':'start-cleaning'}
        self.assertEqual(self.handle('/api/start-cleaning')[0],404)
        self.assertEqual(self.handle('/api/start-cleaning',request,token='wrong')[0],403)
        self.assertEqual(self.handle('/api/start-cleaning',{'request_id':'route-cleaning-0001'})[0],400)
        self.assertEqual(self.ctrl.db.execute('SELECT COUNT(*) FROM cleaning_jobs').fetchone()[0],0)
        code,raw,_=self.handle('/api/start-cleaning',request)
        self.assertEqual(code,200)
        self.assertFalse(json.loads(raw)['completed'])
        self.assertEqual(self.handle('/api/start-cleaning',request)[1],raw)
        code,raw,_=self.handle('/api/last-cleaning')
        self.assertEqual(code,200)
        self.assertTrue(json.loads(raw)['available'])
        self.assertEqual(self.ctrl.db.execute('SELECT COUNT(*) FROM cleaning_jobs').fetchone()[0],1)


class NasAuthTests(unittest.TestCase):
    def check_headers(self, password='unit-test-password', auth=None, origin='http://192.0.2.10:8765', host='192.0.2.10:8765'):
        headers={'Host':host,'Origin':origin,'X-ENA4-Token':'token'}
        if auth is not None:
            headers['Authorization']='Basic '+base64.b64encode(auth.encode()).decode()
        server=SimpleNamespace(server_port=8765,token='token',public_origin='http://192.0.2.10:8765',web_password=password)
        Handler.authorized(SimpleNamespace(headers=headers,server=server,path='/api/brew'),True)

    def test_nas_host_requires_correct_auth(self):
        self.check_headers(auth='ena4:unit-test-password')
        for value in (None,'ena4:wrong','admin:unit-test-password'):
            with self.subTest(value=value),self.assertRaises(Problem) as e:
                self.check_headers(auth=value)
            self.assertEqual(e.exception.status,401)

    def test_password_does_not_allow_a_different_origin(self):
        with self.assertRaises(Problem) as e:
            self.check_headers(auth='ena4:unit-test-password',origin='http://evil.example')
        self.assertEqual(e.exception.status,403)

    def test_reverse_proxy_exact_https_origin(self):
        headers={'Host':'coffee.example.test','Origin':'https://coffee.example.test','X-ENA4-Token':'token','Authorization':'Basic '+base64.b64encode(b'ena4:unit-test-password').decode()}
        server=SimpleNamespace(server_port=8765,token='token',public_origin='https://coffee.example.test',web_password='unit-test-password')
        Handler.authorized(SimpleNamespace(headers=headers,server=server,path='/api/brew'),True)

    def test_origin_configuration_rejects_paths_credentials_and_placeholders(self):
        self.assertEqual(configured_origin('http://192.0.2.10:8765/'),'http://192.0.2.10:8765')
        for value in ('ftp://host','http://name:password@host','http://host/path','http://host:99999','http://host/?x=1','http://VUL_HET_IP_VAN_JE_NAS_IN:8765'):
            with self.subTest(value=value),self.assertRaises(ValueError):
                configured_origin(value)

    def test_web_password_is_persistent_and_private(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'web-password'
            password=load_web_password(path)
            self.assertGreaterEqual(len(password),24)
            self.assertEqual(load_web_password(path),password)
            self.assertEqual(path.stat().st_mode & 0o777,0o600)

    def test_new_data_directory_and_existing_database(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'requests.sqlite3'
            db=sqlite3.connect(path)
            db.execute('CREATE TABLE jobs (id TEXT PRIMARY KEY, created REAL, sent REAL, body TEXT, code INTEGER)')
            db.execute('INSERT INTO jobs VALUES(?,?,?,?,?)',('old',1,1,'{}',200));db.commit();db.close()
            controller=Controller('unused',state_path=path,demo=True)
            try:
                self.assertIsNone(controller.last_brew()['requested'])
                self.assertIsNone(controller.last_brew()['trace'])
            finally:
                controller.db.close()


if __name__ == "__main__":
    unittest.main()
