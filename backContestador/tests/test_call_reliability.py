import asyncio
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from flask_jwt_extended import create_access_token

from app import create_app
from app.extensions import db
from app.models import Business, BusinessUser, CallLog, Customer, User
from app.models.business import BusinessSetting
from app.models.enums import BusinessRole, CallStatus
from app.services import gemini_live
from app.services.twilio_voice import TwilioVoiceAdapter
from app.services.voice_realtime import close_stale_calls
from app.services.voice_runtime import VoiceRuntimeConfig
from app.utils import rate_limit

TWILIO_NUMBER = "+15550001111"
HUMAN_NUMBER = "+526860000000"
CALLER = "+526861112222"


class DbTestCase(unittest.TestCase):
    def setUp(self):
        rate_limit._BUCKETS.clear()
        self.app = create_app("testing")
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()
        self.client = self.app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def make_business(self, *, human=None, blocked=False, voice_enabled=True):
        business = Business(
            name="Tacos Prueba",
            twilio_phone_number=TWILIO_NUMBER,
            human_transfer_number=human,
            is_blocked=blocked,
        )
        db.session.add(business)
        db.session.flush()
        db.session.add(BusinessSetting(business_id=business.id, voice_enabled=voice_enabled))
        db.session.commit()
        return business

    def call(self, sid="CA1"):
        return self.client.post(
            "/voice/incoming",
            data={"From": CALLER, "To": TWILIO_NUMBER, "CallSid": sid},
        )

    def only_call_log(self):
        logs = CallLog.query.all()
        self.assertEqual(len(logs), 1)
        return logs[0]


class StreamTwimlTests(DbTestCase):
    def twiml(self, business):
        runtime = VoiceRuntimeConfig.from_app_config(self.app.config)
        adapter = TwilioVoiceAdapter(runtime=runtime, secret_key="k")
        call_log = SimpleNamespace(id=1, provider_call_sid="CA1", to_number=TWILIO_NUMBER)
        return adapter.build_stream_twiml(call_log, fallback_number=adapter.fallback_number(business))

    def test_dials_human_after_stream_when_configured(self):
        xml = self.twiml(SimpleNamespace(human_transfer_number=HUMAN_NUMBER, twilio_phone_number=TWILIO_NUMBER))
        after_stream = xml.split("</Connect>", 1)[1]
        self.assertIn(f"<Dial>{HUMAN_NUMBER}</Dial>", after_stream)
        self.assertIn("<Say", after_stream)
        self.assertNotIn("<Hangup", after_stream)

    def test_says_and_hangs_up_without_human(self):
        xml = self.twiml(SimpleNamespace(human_transfer_number=None, twilio_phone_number=TWILIO_NUMBER))
        after_stream = xml.split("</Connect>", 1)[1]
        self.assertIn("<Say", after_stream)
        self.assertIn("<Hangup", after_stream)
        self.assertNotIn("<Dial", after_stream)

    def test_never_dials_its_own_twilio_number(self):
        business = SimpleNamespace(human_transfer_number=TWILIO_NUMBER, twilio_phone_number=TWILIO_NUMBER)
        self.assertIsNone(TwilioVoiceAdapter.fallback_number(business))


class InboundCallTests(DbTestCase):
    def test_normal_call_streams_with_fallback(self):
        self.make_business(human=HUMAN_NUMBER)
        response = self.call()
        xml = response.get_data(as_text=True)
        self.assertIn("<Stream", xml)
        self.assertIn(f"<Dial>{HUMAN_NUMBER}</Dial>", xml)
        log = self.only_call_log()
        self.assertEqual(log.session_state, "connecting")
        self.assertEqual(log.error_flags, [])

    def test_voice_off_transfers_and_is_logged(self):
        self.make_business(human=HUMAN_NUMBER, voice_enabled=False)
        xml = self.call().get_data(as_text=True)
        self.assertIn(f"<Dial>{HUMAN_NUMBER}</Dial>", xml)
        self.assertNotIn("<Stream", xml)
        log = self.only_call_log()
        self.assertEqual(log.status, CallStatus.FAILED)
        self.assertTrue(log.transfer_requested)
        self.assertEqual([item.flag for item in log.error_flags], ["rejected:voice_off"])

    def test_runtime_not_ready_without_human_hangs_up_and_is_logged(self):
        self.app.config["GEMINI_API_KEY"] = ""
        self.make_business()
        xml = self.call().get_data(as_text=True)
        self.assertIn("<Hangup", xml)
        log = self.only_call_log()
        self.assertEqual(log.status, CallStatus.FAILED)
        self.assertFalse(log.transfer_requested)
        self.assertEqual([item.flag for item in log.error_flags], ["rejected:runtime"])

    def test_blocked_business_transfers_to_human(self):
        self.make_business(human=HUMAN_NUMBER, blocked=True)
        xml = self.call().get_data(as_text=True)
        self.assertIn(f"<Dial>{HUMAN_NUMBER}</Dial>", xml)
        self.assertEqual([item.flag for item in self.only_call_log().error_flags], ["rejected:blocked"])

    def test_blocked_business_hangs_up_when_transfer_disabled(self):
        self.app.config["BLOCKED_BUSINESS_TRANSFER"] = False
        self.make_business(human=HUMAN_NUMBER, blocked=True)
        xml = self.call().get_data(as_text=True)
        self.assertNotIn("<Dial", xml)
        self.assertIn("<Hangup", xml)
        self.assertEqual(self.only_call_log().status, CallStatus.FAILED)

    def test_blocked_caller_is_rejected_and_logged(self):
        business = self.make_business(human=HUMAN_NUMBER)
        db.session.add(Customer(business_id=business.id, phone_number=CALLER, is_blocked=True))
        db.session.commit()
        xml = self.call().get_data(as_text=True)
        self.assertIn("<Reject", xml)
        self.assertNotIn("<Stream", xml)
        self.assertEqual([item.flag for item in self.only_call_log().error_flags], ["rejected:blocked_caller"])

    def test_unknown_number_is_rejected_without_log(self):
        xml = self.call().get_data(as_text=True)
        self.assertIn("<Hangup", xml)
        self.assertEqual(CallLog.query.count(), 0)


class StaleCallTests(DbTestCase):
    def add_call(self, business, *, minutes_ago, state):
        start = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
        item = CallLog(
            business_id=business.id,
            phone_number=CALLER,
            start_time=start,
            status=CallStatus.INCOMPLETE,
            session_state=state,
            draft_cart={},
        )
        db.session.add(item)
        db.session.commit()
        return item

    def test_closes_only_old_open_calls(self):
        business = self.make_business()
        stuck = self.add_call(business, minutes_ago=60 * 24 * 90, state="active")
        connecting = self.add_call(business, minutes_ago=20, state="connecting")
        live = self.add_call(business, minutes_ago=5, state="active")
        finished = self.add_call(business, minutes_ago=60, state="ended")

        self.assertEqual(close_stale_calls(15), 2)
        for item in (stuck, connecting):
            db.session.refresh(item)
            self.assertEqual(item.session_state, "ended")
            self.assertEqual(item.status, CallStatus.DROPPED)
            self.assertIsNotNone(item.end_time)
            self.assertGreaterEqual(item.duration_seconds, 0)
            self.assertIn("stale_call_closed", [flag.flag for flag in item.error_flags])
        db.session.refresh(live)
        db.session.refresh(finished)
        self.assertEqual(live.session_state, "active")
        self.assertEqual(finished.status, CallStatus.INCOMPLETE)
        self.assertEqual(close_stale_calls(15), 0)

    def test_cli_command(self):
        business = self.make_business()
        self.add_call(business, minutes_ago=30, state="active")
        result = self.app.test_cli_runner().invoke(args=["close-stale-calls"])
        self.assertIn("Llamadas cerradas: 1", result.output)


class LoginLimitTests(DbTestCase):
    def setUp(self):
        super().setUp()
        user = User(name="Dueño", email="dueno@example.test", is_active=True)
        user.set_password("correcta123")
        db.session.add(user)
        db.session.commit()

    def login(self, password, email="dueno@example.test"):
        return self.client.post("/api/v1/auth/login", json={"email": email, "password": password})

    def test_blocks_after_repeated_failures(self):
        for _ in range(10):
            self.assertEqual(self.login("mala").status_code, 401)
        self.assertEqual(self.login("correcta123").status_code, 429)
        # Other accounts from the same IP are not locked out.
        self.assertEqual(self.login("x", email="otro@example.test").status_code, 401)

    def test_success_resets_counter(self):
        for _ in range(9):
            self.login("mala")
        self.assertEqual(self.login("correcta123").status_code, 200)
        for _ in range(9):
            self.assertEqual(self.login("mala").status_code, 401)

    def test_register_closed_by_default(self):
        response = self.client.post("/api/v1/auth/register", json={})
        self.assertEqual(response.status_code, 403)


class CustomerBlockEndpointTests(DbTestCase):
    def test_manager_blocks_and_unblocks_caller(self):
        business = self.make_business()
        user = User(name="Gerente", email="gerente@example.test", is_active=True)
        user.set_password("correcta123")
        customer = Customer(business_id=business.id, phone_number=CALLER)
        db.session.add_all([user, customer])
        db.session.flush()
        db.session.add(BusinessUser(business_id=business.id, user_id=user.id, role=BusinessRole.MANAGER))
        db.session.commit()
        headers = {
            "Authorization": f"Bearer {create_access_token(identity=str(user.id))}",
            "X-Business-Id": str(business.id),
        }
        url = f"/api/v1/customers/{customer.id}/block"
        self.assertEqual(self.client.put(url, json={"blocked": "si"}, headers=headers).status_code, 400)
        response = self.client.put(url, json={"blocked": True}, headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["data"]["is_blocked"])
        self.assertTrue(db.session.get(Customer, customer.id).is_blocked)
        self.client.put(url, json={"blocked": False}, headers=headers)
        self.assertFalse(db.session.get(Customer, customer.id).is_blocked)


class GeminiConnectRetryTests(unittest.TestCase):
    def test_transient_classification(self):
        self.assertTrue(gemini_live.is_transient_connect_error(ConnectionResetError()))
        self.assertTrue(gemini_live.is_transient_connect_error(SimpleNamespace(code=429)))
        self.assertTrue(gemini_live.is_transient_connect_error(SimpleNamespace(code=503)))
        self.assertTrue(gemini_live.is_transient_connect_error(SimpleNamespace(rcvd=SimpleNamespace(code=1011))))
        self.assertFalse(gemini_live.is_transient_connect_error(SimpleNamespace(code=400)))
        self.assertFalse(gemini_live.is_transient_connect_error(ValueError("bad config")))

    def provider(self):
        runtime = VoiceRuntimeConfig.from_app_config({"GEMINI_CONNECT_RETRIES": 2})
        return gemini_live.GeminiLiveProvider(runtime=runtime, system_prompt="x", function_declarations=[])

    def fake_client(self, failures):
        attempts = []

        class Connection:
            async def __aenter__(self):
                attempts.append(1)
                if len(attempts) <= len(failures):
                    raise failures[len(attempts) - 1]
                return "session"

            async def __aexit__(self, *exc):
                return False

        live = SimpleNamespace(connect=lambda **_: Connection())
        return SimpleNamespace(aio=SimpleNamespace(live=live)), attempts

    def open(self, failures):
        from contextlib import AsyncExitStack

        client, attempts = self.fake_client(failures)

        async def run():
            async with AsyncExitStack() as stack:
                return await self.provider()._open_with_retry(stack, client)

        original_sleep = gemini_live.asyncio.sleep

        async def no_sleep(_):
            return None

        gemini_live.asyncio.sleep = no_sleep
        try:
            return asyncio.run(run()), attempts
        finally:
            gemini_live.asyncio.sleep = original_sleep

    def test_retries_transient_errors(self):
        session, attempts = self.open([ConnectionResetError(), ConnectionResetError()])
        self.assertEqual(session, "session")
        self.assertEqual(len(attempts), 3)

    def test_gives_up_after_retries(self):
        with self.assertRaises(ConnectionResetError):
            self.open([ConnectionResetError()] * 3)

    def test_does_not_retry_permanent_errors(self):
        with self.assertRaises(ValueError):
            self.open([ValueError("bad model")])


if __name__ == "__main__":
    unittest.main()
