"""运行期设置（战后好友申请）的持久化与非法值兜底。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from agent.infra.runtime_settings import (
    DEFAULT_FRIEND_REQUEST,
    DEFAULT_REGION,
    DEFAULT_UPDATE_CHANNEL,
    FRIEND_REQUEST_APPLY,
    FRIEND_REQUEST_REJECT,
    REGION_JP,
    RuntimeSettings,
    RuntimeSettingsStore,
    UPDATE_CHANNEL_CANARY,
    UPDATE_CHANNEL_STABLE,
)


class TestRuntimeSettingsStore(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "runtime.json"
        self.store = RuntimeSettingsStore(self.path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_missing_file_uses_default_reject(self):
        settings = self.store.load()
        self.assertEqual(settings.friend_request, FRIEND_REQUEST_REJECT)
        self.assertEqual(DEFAULT_FRIEND_REQUEST, FRIEND_REQUEST_REJECT)

    def test_save_and_load_apply(self):
        self.store.set_friend_request(FRIEND_REQUEST_APPLY)
        self.assertEqual(self.store.load().friend_request, FRIEND_REQUEST_APPLY)
        self.assertTrue(self.path.exists())

    def test_invalid_value_falls_back_to_reject(self):
        self.store.save(RuntimeSettings(friend_request="whatever"))
        self.assertEqual(self.store.load().friend_request, FRIEND_REQUEST_REJECT)

    def test_update_channel_defaults_stable(self):
        self.assertEqual(self.store.load().update_channel, UPDATE_CHANNEL_STABLE)
        self.assertEqual(DEFAULT_UPDATE_CHANNEL, UPDATE_CHANNEL_STABLE)

    def test_update_channel_persists(self):
        self.store.set_friend_request(FRIEND_REQUEST_APPLY)
        self.store.set_update_channel(UPDATE_CHANNEL_CANARY)
        settings = self.store.load()
        self.assertEqual(settings.update_channel, UPDATE_CHANNEL_CANARY)
        self.assertEqual(settings.friend_request, FRIEND_REQUEST_APPLY)

    def test_invalid_update_channel_falls_back(self):
        self.store.save(RuntimeSettings(update_channel="nightly"))
        self.assertEqual(self.store.load().update_channel, UPDATE_CHANNEL_STABLE)

    def test_corrupt_file_falls_back_to_default(self):
        self.path.write_text("{not json", encoding="utf-8")
        self.assertEqual(self.store.load().friend_request, FRIEND_REQUEST_REJECT)

    def test_region_defaults_cn(self):
        self.assertEqual(self.store.load().region, DEFAULT_REGION)
        self.assertEqual(DEFAULT_REGION, "cn")

    def test_region_persists_without_clobbering_others(self):
        self.store.set_friend_request(FRIEND_REQUEST_APPLY)
        self.store.set_region(REGION_JP)
        settings = self.store.load()
        self.assertEqual(settings.region, REGION_JP)
        self.assertEqual(settings.friend_request, FRIEND_REQUEST_APPLY)
        self.store.set_update_channel(UPDATE_CHANNEL_CANARY)
        settings = self.store.load()
        self.assertEqual(settings.region, REGION_JP)
        self.assertEqual(settings.update_channel, UPDATE_CHANNEL_CANARY)

    def test_invalid_region_falls_back(self):
        self.store.save(RuntimeSettings(region="eu"))
        self.assertEqual(self.store.load().region, DEFAULT_REGION)


if __name__ == "__main__":
    unittest.main()
