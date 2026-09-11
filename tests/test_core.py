import json
import sys
import tempfile
import unittest
from pathlib import Path

BWIKI_ARCHIVE = Path(__file__).parents[1] / "legacy" / "bwiki"
sys.path.insert(0, str(BWIKI_ARCHIVE))

from eldenring_crawler.core import (
    CrawlStore,
    ApiClient,
    RunLimitReached,
    _add_manifest_page,
    clean_wikitext,
    content_filename,
    response_has_block_marker,
    status_report,
    title_is_allowed,
)


class CleanerTests(unittest.TestCase):
    def test_removes_media_but_keeps_link_labels_and_table_values(self) -> None:
        source = """
== 武器 ==
[[文件:Sword.png|64px|图标]]
[[长剑|长剑说明]]<ref>来源</ref>
{| class="wikitable"
|-
! 攻击力 !! 重量
|-
| 110 || 3.5
|}
{{信息框|名称=长剑|图片=Sword.png|类型=直剑}}
[[分类:武器]]
"""
        cleaned = clean_wikitext(source)
        self.assertIn("武器", cleaned)
        self.assertIn("长剑说明", cleaned)
        self.assertIn("110 | 3.5", cleaned)
        self.assertIn("长剑", cleaned)
        self.assertIn("直剑", cleaned)
        self.assertNotIn("Sword.png", cleaned)
        self.assertNotIn("来源", cleaned)
        self.assertNotIn("分类", cleaned)

    def test_block_markers_are_detected(self) -> None:
        self.assertTrue(response_has_block_marker("请求已被站点的安全策略拦截。".encode()))
        self.assertTrue(response_has_block_marker(b"Restricted Access by EdgeOne"))
        self.assertFalse(response_has_block_marker(b'{"query": {"pages": []}}'))


class ScopeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = {
            "excluded_titles": ["联机匹配"],
            "excluded_prefixes": ["文件:", "特殊:", "User:"],
        }

    def test_scope_filter(self) -> None:
        self.assertTrue(title_is_allowed("武器一览", self.config))
        self.assertFalse(title_is_allowed("联机匹配", self.config))
        self.assertFalse(title_is_allowed("文件:Weapon.png", self.config))
        self.assertFalse(title_is_allowed("特殊:最近更改", self.config))

    def test_content_filename_is_stable(self) -> None:
        self.assertEqual(content_filename(42, "长剑"), "42.json")
        self.assertEqual(content_filename(None, "长剑"), content_filename(None, "长剑"))

    def test_fixed_page_is_added_without_link_expansion(self) -> None:
        manifest = {"pages": {}}
        _add_manifest_page(manifest, "流浪骑士", "职业", "fixed_pages")
        record = manifest["pages"]["流浪骑士"]
        self.assertEqual(record["sections"], ["职业"])
        self.assertEqual(record["discovered_from"], ["fixed_pages"])
        self.assertEqual(record["status"], "pending")

    def test_pilot_request_policy_is_conservative(self) -> None:
        config_path = BWIKI_ARCHIVE / "scope.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        policy = config["request_policy"]
        self.assertEqual(policy["batch_size"], 1)
        self.assertEqual(policy["link_page_size"], 100)
        self.assertGreaterEqual(policy["delay_seconds"], 60)
        self.assertLessEqual(policy["max_requests_per_run"], 20)

    def test_request_budget_is_a_normal_pause(self) -> None:
        config_path = BWIKI_ARCHIVE / "scope.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        client = ApiClient(config)
        client.request_count = client.policy.max_requests_per_run
        with self.assertRaises(RunLimitReached):
            client._request_bytes(client.api_url + "?action=query")


class StoreTests(unittest.TestCase):
    def test_request_count_is_recorded_once_per_run(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = CrawlStore(Path(directory))
            store.record_run_requests(7)
            store.record_run_requests(3)
            state = store.state()
            self.assertEqual(state["last_run_requests"], 3)
            self.assertEqual(state["requests_total"], 10)

    def test_status_sums_unique_pages_and_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = CrawlStore(Path(directory))
            manifest = store.manifest()
            manifest["pages"] = {
                "长剑": {
                    "status": "fetched",
                    "sections": ["物品"],
                    "source_bytes": 100,
                    "cleaned_bytes": 60,
                },
                "恶兆": {
                    "status": "pending",
                    "sections": ["生物", "攻略"],
                },
            }
            store.save_manifest(manifest)
            report = status_report(store)
            self.assertEqual(report["pages_total"], 2)
            self.assertEqual(report["section_counts"]["生物"], 1)
            self.assertEqual(report["section_counts"]["攻略"], 1)
            self.assertEqual(report["source_bytes"], 100)
            self.assertEqual(report["cleaned_bytes"], 60)


if __name__ == "__main__":
    unittest.main()
