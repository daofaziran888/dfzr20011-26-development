"""业务测试：覆盖巡护→采样→事件→整改全链路，以及离线同步逻辑。"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def fresh_store():
    """创建独立测试 Store 实例"""
    db_path = tempfile.mktemp(suffix=f"_{unittest.TestCase.id.__name__}.sqlite3")
    db_file = Path(db_path)
    db_file.unlink(missing_ok=True)
    os.environ["WORKBENCH_DB"] = db_path

    # 重载 store 单例
    import app.store as sm
    sm.store.path = Path(db_path)
    sm.store.__init__()
    return sm.store


def teardown_store():
    """清理测试数据库"""
    db_path = os.environ.get("WORKBENCH_DB", "")
    if db_path:
        Path(db_path).unlink(missing_ok=True)


from app.store import store
from app.services.patrol_route import PatrolRouteService
from app.services.water_sample import WaterSampleService
from app.services.species import SpeciesService
from app.services.pollution import PollutionService
from app.services.photo import PhotoService
from app.services.marker import MarkerService
from app.services.report import ReportService
from app.services.offline_sync import OfflineSyncService
from app.services.baseline import BaselineService
from app.services.survey_review import SurveyReviewService


class TestPatrolToDispatchChain(unittest.TestCase):
    """测试：巡护路线发布→自动生成任务单"""

    @classmethod
    def setUpClass(cls):
        cls._db_path = tempfile.mktemp(suffix="_patrol.sqlite3")
        Path(cls._db_path).unlink(missing_ok=True)
        os.environ["WORKBENCH_DB"] = cls._db_path
        import app.store as sm
        sm.store.path = Path(cls._db_path)
        sm.store.__init__()
        cls.patrol = PatrolRouteService()

    @classmethod
    def tearDownClass(cls):
        Path(cls._db_path).unlink(missing_ok=True)

    def test_01_patrol_route_has_5_seeds(self):
        """巡护路线应有5条种子数据"""
        rows = store.rows("patrol_route")
        self.assertEqual(len(rows), 5)

    def test_02_publish_route_generates_dispatch(self):
        """发布路线时自动生成任务派发单"""
        before = len(store.rows("dispatch"))
        with store.edit("patrol_route"):
            for r in store.rows("patrol_route"):
                if r["id"] == 3:
                    r["status"] = "待确认"
        entry, msg = self.patrol.run_action(3, "发布路线")
        self.assertIsNotNone(entry)
        self.assertIn("已自动生成任务派发单", msg)
        after = len(store.rows("dispatch"))
        self.assertGreater(after, before)

    def test_03_route_detail_includes_related_data(self):
        """路线详情包含关联的水样、物种和界桩途经点"""
        detail = self.patrol.get_route_detail(1)
        self.assertIsNotNone(detail)
        self.assertIn("route", detail)
        self.assertIn("samples", detail)
        self.assertIn("species", detail)
        self.assertIn("waypoints", detail)


class TestWaterSampleSpeciesChain(unittest.TestCase):
    """测试：水质采样关联巡护路线，物种观察关联同一路线"""

    @classmethod
    def setUpClass(cls):
        cls._db_path = tempfile.mktemp(suffix="_water.sqlite3")
        Path(cls._db_path).unlink(missing_ok=True)
        os.environ["WORKBENCH_DB"] = cls._db_path
        import app.store as sm
        sm.store.path = Path(cls._db_path)
        sm.store.__init__()
        cls.water = WaterSampleService()
        cls.species = SpeciesService()

    @classmethod
    def tearDownClass(cls):
        Path(cls._db_path).unlink(missing_ok=True)

    def test_04_create_sample_linked_to_route(self):
        """创建水质采样并关联巡护路线"""
        values = {
            "采样点": "测试采样点A", "pH值": "7.0", "溶解氧": "6.0mg/L",
            "浊度值": "10NTU", "登记编号": "WATE-T001",
            "负责人": "测试员", "生效版本": "v1.0", "备注说明": "测试关联",
        }
        entry, missing = self.water.create_with_route(values, route_id=1)
        self.assertIsNotNone(entry)
        self.assertEqual(missing, [])
        route_samples = store.get_route_samples(1)
        self.assertTrue(any(s["id"] == entry["id"] for s in route_samples))

    def test_05_create_species_linked_to_same_route(self):
        """同一巡护路线创建物种观察"""
        values = {
            "物种名称": "测试鱼类", "个体数量": 5, "观察生境": "浅水区",
            "行为描述": "游动", "登记编号": "SPEC-T001",
            "负责人": "测试员", "生效版本": "v1.0", "备注说明": "测试",
        }
        entry, missing = self.species.create_with_route(values, route_id=1)
        self.assertIsNotNone(entry)
        self.assertEqual(missing, [])
        route_species = store.get_route_species(1)
        self.assertGreaterEqual(len(route_species), 1)


class TestPollutionRectifyChain(unittest.TestCase):
    """测试：污染事件→整改督办→简报汇总"""

    @classmethod
    def setUpClass(cls):
        cls._db_path = tempfile.mktemp(suffix="_pollution.sqlite3")
        Path(cls._db_path).unlink(missing_ok=True)
        os.environ["WORKBENCH_DB"] = cls._db_path
        import app.store as sm
        sm.store.path = Path(cls._db_path)
        sm.store.__init__()
        cls.pollution = PollutionService()

    @classmethod
    def tearDownClass(cls):
        Path(cls._db_path).unlink(missing_ok=True)

    def test_06_report_pollution_creates_rectify(self):
        """上报污染事件时自动生成整改督办单"""
        with store.edit("pollution"):
            for r in store.rows("pollution"):
                if r["id"] == 3:
                    r["status"] = "待确认"
        before_rectify = len(store.rows("rectify"))
        entry, msg = self.pollution.run_action(3, "上报事件")
        self.assertIsNotNone(entry)
        self.assertIn("已自动生成整改督办单", msg)
        after_rectify = len(store.rows("rectify"))
        self.assertGreater(after_rectify, before_rectify)

    def test_07_pollution_has_rectifications(self):
        """确认污染事件关联的整改单"""
        rectifications = self.pollution.get_rectifications(1)
        self.assertIsInstance(rectifications, list)

    def test_08_generate_report_from_pollutions(self):
        """从污染事件和整改数据生成月度简报"""
        report_svc = ReportService()
        entry, missing = report_svc.generate_from_pollutions(
            "2026年10月", "淮河入河口", "王河长"
        )
        self.assertIsNotNone(entry)
        self.assertEqual(missing, [])
        self.assertIn("10月", entry["简报周期"])


class TestPhotoLinkage(unittest.TestCase):
    """测试：现场影像绑定到采样和岸线记录"""

    @classmethod
    def setUpClass(cls):
        cls._db_path = tempfile.mktemp(suffix="_photo.sqlite3")
        Path(cls._db_path).unlink(missing_ok=True)
        os.environ["WORKBENCH_DB"] = cls._db_path
        import app.store as sm
        sm.store.path = Path(cls._db_path)
        sm.store.__init__()
        cls.photo = PhotoService()

    @classmethod
    def tearDownClass(cls):
        Path(cls._db_path).unlink(missing_ok=True)

    def test_09_link_photo_to_sample(self):
        """影像绑定到水质采样记录"""
        result = self.photo.link_to_sample(1, 1)
        self.assertTrue(result)
        photos = store.get_sample_photos(1)
        self.assertTrue(any(p["id"] == 1 for p in photos))

    def test_10_link_photo_to_bankline(self):
        """影像绑定到岸线变化记录"""
        result = self.photo.link_to_bankline(2, 2)
        self.assertTrue(result)


class TestMarkerWaypoint(unittest.TestCase):
    """测试：界桩作为巡护路线途经点"""

    @classmethod
    def setUpClass(cls):
        cls._db_path = tempfile.mktemp(suffix="_marker.sqlite3")
        Path(cls._db_path).unlink(missing_ok=True)
        os.environ["WORKBENCH_DB"] = cls._db_path
        import app.store as sm
        sm.store.path = Path(cls._db_path)
        sm.store.__init__()
        cls.marker = MarkerService()

    @classmethod
    def tearDownClass(cls):
        Path(cls._db_path).unlink(missing_ok=True)

    def test_11_add_marker_as_waypoint(self):
        """界桩添加为巡护路线途经点"""
        result = self.marker.add_to_route(1, 1)
        self.assertTrue(result)
        waypoints = store.get_route_waypoints(1)
        self.assertTrue(any(w["id"] == 1 for w in waypoints))

    def test_12_add_marker_to_route_fails_for_nonexistent(self):
        """不存在的界桩添加失败"""
        result = self.marker.add_to_route(999, 1)
        self.assertFalse(result)


class TestOfflineSync(unittest.TestCase):
    """测试：离线同步批量回传"""

    @classmethod
    def setUpClass(cls):
        cls._db_path = tempfile.mktemp(suffix="_sync.sqlite3")
        Path(cls._db_path).unlink(missing_ok=True)
        os.environ["WORKBENCH_DB"] = cls._db_path
        import app.store as sm
        sm.store.path = Path(cls._db_path)
        sm.store.__init__()
        cls.sync = OfflineSyncService()

    @classmethod
    def tearDownClass(cls):
        Path(cls._db_path).unlink(missing_ok=True)

    def test_13_receive_offline_sample_batch(self):
        """接收离线批量水质采样数据"""
        before = len(store.rows("water_sample"))
        batch = [
            {
                "_module": "water_sample", "_route_id": 1,
                "采样点": "离线采样点1", "pH值": "7.1", "溶解氧": "5.8mg/L",
                "浊度值": "15NTU", "登记编号": "WATE-O1",
                "负责人": "离线端", "生效版本": "v1.0", "备注说明": "离线回传",
            },
            {
                "_module": "water_sample", "_route_id": 1,
                "采样点": "离线采样点2", "pH值": "6.9", "溶解氧": "4.5mg/L",
                "浊度值": "22NTU", "登记编号": "WATE-O2",
                "负责人": "离线端", "生效版本": "v1.0", "备注说明": "离线回传",
            },
        ]
        result = self.sync.receive_offline_batch(batch)
        self.assertEqual(result["received"], 2)
        self.assertEqual(result["synced"], 2)
        self.assertEqual(result["failed"], 0)
        after = len(store.rows("water_sample"))
        self.assertEqual(after, before + 2)

    def test_14_offline_sync_with_invalid_module(self):
        """离线同步未知模块应报错"""
        batch = [{"_module": "nonexistent_module", "field": "value"}]
        result = self.sync.receive_offline_batch(batch)
        self.assertEqual(result["synced"], 0)
        self.assertEqual(result["failed"], 1)

    def test_15_offline_sync_records_log(self):
        """离线同步后生成同步日志"""
        before = len(store.rows("offline_sync"))
        batch = [{
            "_module": "weather",
            "观测时间": "2026-11-28", "气温": "15°C",
            "风速": "3级", "降雨量": "0mm",
            "登记编号": "WEAT-O1", "负责人": "离线端",
            "生效版本": "v1.0", "备注说明": "离线回传",
        }]
        self.sync.receive_offline_batch(batch)
        after = len(store.rows("offline_sync"))
        self.assertGreater(after, before)

    def test_16_offline_sync_species_with_route(self):
        """离线同步物种观察并关联巡护路线"""
        batch = [{
            "_module": "species", "_route_id": 2,
            "物种名称": "测试候鸟", "个体数量": 12,
            "观察生境": "湿地", "行为描述": "迁徙停歇",
            "登记编号": "SPEC-O1", "负责人": "离线端",
            "生效版本": "v1.0", "备注说明": "离线回传",
        }]
        result = self.sync.receive_offline_batch(batch)
        self.assertEqual(result["synced"], 1)
        route_species = store.get_route_species(2)
        self.assertGreater(len(route_species), 0)


class TestSurveyReviewWorkflow(unittest.TestCase):
    """测试：调查点复核单——三种无参照原因分别处理、唯一有效参照、同址核验与留待下轮"""

    @classmethod
    def setUpClass(cls):
        cls._db_path = tempfile.mktemp(suffix="_review.sqlite3")
        Path(cls._db_path).unlink(missing_ok=True)
        os.environ["WORKBENCH_DB"] = cls._db_path
        import app.store as sm
        sm.store.path = Path(cls._db_path)
        sm.store.__init__()
        cls.review = SurveyReviewService()
        cls.marker = MarkerService()

    @classmethod
    def tearDownClass(cls):
        Path(cls._db_path).unlink(missing_ok=True)

    def test_01_review_seeds_ready(self):
        """复核单种子数据就绪，迟到新桩带有自己的到场签认"""
        rows = store.rows("survey_review")
        self.assertEqual(len(rows), 4)
        marker = SurveyReviewService.find_marker("MARK-LZH-002")
        self.assertIsNotNone(marker)
        self.assertEqual(marker["到场签认"], "王河长")

    def test_02_reason_actions_are_distinct(self):
        """暂无底图不能当作没有桩：确认无桩被拒绝并给出各自的可继续动作"""
        entry, msg = self.review.run_action(1, "确认无桩")
        self.assertIsNone(entry)
        self.assertIn("没有缓存底图不等于没有桩", msg)
        entry, msg = self.review.run_action(2, "确认无桩")
        self.assertIsNone(entry)
        self.assertIn("定位失败不等于没有桩", msg)

    def test_03_manual_record_needs_evidence_location_people(self):
        """暂无底图的手工记录补录：证据、地点、人员、签认缺一不可"""
        entry, missing = self.review.create_entry({
            "调查点名称": "测试点M", "调查范围": "测试调查区", "无参照原因": "暂无底图",
        })
        self.assertIsNotNone(entry)
        entry, msg = self.review.run_action(entry["id"], "补录手工位置")
        self.assertIsNone(entry)
        self.assertIn("手工位置", msg)
        self.assertIn("采集证据", msg)
        with store.edit("survey_review"):
            row = store.find("survey_review", 5)
            row.update({
                "手工位置": "N32°35'52\" E117°18'05\"",
                "采集证据": "现场照片2张",
                "采集人员": "张巡护",
                "到场签认": "李监测",
            })
        entry, msg = self.review.run_action(5, "补录手工位置")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["status"], "待确认")
        self.assertIn("证据、地点和人员", msg)

    def test_04_relocate_after_permission_on(self):
        """定位失败（定位权限关闭）：重新定位前须先采集到位置"""
        entry, msg = self.review.run_action(2, "重新定位")
        self.assertIsNone(entry)
        self.assertIn("开启定位权限", msg)
        with store.edit("survey_review"):
            store.find("survey_review", 2)["手工位置"] = "N32°37'31\" E117°16'20\""
        entry, msg = self.review.run_action(2, "重新定位")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["status"], "待确认")

    def test_05_confirm_no_stake_is_terminal(self):
        """现场确实找不到界桩：经到场签认确认无桩，本轮参照记为无"""
        entry, msg = self.review.run_action(3, "确认无桩")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["status"], "已确认")
        self.assertEqual(entry["本轮参照"], "无")
        entry, msg = self.review.run_action(3, "采用手工位置")
        self.assertIsNone(entry)
        self.assertIn("只能产出一个有效参照", msg)

    def test_06_reference_detail_then_adopt_manual_and_defer(self):
        """手工位置与新桩都具备现场签认：查看候选后采用手工位置，新桩留待下轮"""
        detail = self.review.reference_detail(1)
        self.assertEqual(len(detail["candidates"]), 2)
        self.assertTrue(all(c["可用"] for c in detail["candidates"]))
        self.assertIn("采用手工位置", detail["available_actions"])
        self.assertIn("采用新桩", detail["available_actions"])
        self.assertEqual(detail["采集证据"], "现场照片3张、手绘方位图1份")
        self.assertEqual(detail["采集人员"], "张巡护")
        entry, msg = self.review.run_action(1, "采用手工位置")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["本轮参照"], "手工位置")
        self.assertIn("留待下一轮补查", msg)
        entry, msg = self.review.run_action(1, "采用新桩")
        self.assertIsNone(entry)
        self.assertIn("只能产出一个有效参照", msg)
        entry, msg = self.review.run_action(1, "留待下轮")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["下轮补查"], "新桩")
        entry, msg = self.review.run_action(1, "留待下轮")
        self.assertIsNone(entry)
        self.assertIn("已留待下一轮补查", msg)

    def test_07_adopt_marker_requires_onsite_signoff(self):
        """采用新桩：新桩须已回传且具备自己的现场到场签认"""
        entry, missing = self.review.create_entry({
            "调查点名称": "测试点N", "调查范围": "测试调查区", "无参照原因": "现场无原桩",
            "关联新桩编号": "MARK-SHH-001", "采集人员": "赵巡护", "到场签认": "李监测",
        })
        self.assertIsNotNone(entry)
        rid = entry["id"]
        self.review.run_action(rid, "提交确认")
        entry, msg = self.review.run_action(rid, "采用新桩")
        self.assertIsNone(entry)
        self.assertIn("缺少现场到场签认", msg)
        with store.edit("survey_review"):
            store.find("survey_review", rid)["关联新桩编号"] = "MARK-NONE-999"
        entry, msg = self.review.run_action(rid, "采用新桩")
        self.assertIsNone(entry)
        self.assertIn("尚未登记回传", msg)

    def test_08_verify_same_site_then_no_defer(self):
        """核验同址后两处视为同一地点：不再留待下轮补查"""
        entry, missing = self.review.create_entry({
            "调查点名称": "测试点P", "调查范围": "龙子湖水生植被调查区", "无参照原因": "暂无底图",
            "手工位置": "N32°35'52\" E117°18'05\"", "采集证据": "照片1张",
            "采集人员": "张巡护", "到场签认": "李监测", "关联新桩编号": "MARK-LZH-002",
        })
        self.assertIsNotNone(entry)
        rid = entry["id"]
        self.review.run_action(rid, "提交确认")
        entry, msg = self.review.run_action(rid, "核验同址")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["同址核验"], "已核验")
        entry, msg = self.review.run_action(rid, "采用新桩")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["本轮参照"], "新桩")
        entry, msg = self.review.run_action(rid, "留待下轮")
        self.assertIsNone(entry)
        self.assertIn("同一地点", msg)

    def test_09_marker_confirm_gated_by_review(self):
        """界桩标识使用调查点复核单进行现场确认：复核单采用新桩后才能登记界桩"""
        entry, msg = self.marker.run_action(5, "登记界桩")
        self.assertIsNotNone(entry, "已有复核单采用该新桩，界桩可登记确认")
        self.assertEqual(entry["status"], "已确认")

    def test_10_marker_confirm_blocked_when_review_pending(self):
        """复核单未确认新桩前，关联界桩不能登记确认"""
        entry, missing = self.review.create_entry({
            "调查点名称": "测试点Q", "调查范围": "测试调查区", "无参照原因": "现场无原桩",
            "关联新桩编号": "MARK-LZH-001", "采集人员": "赵巡护", "到场签认": "李监测",
        })
        self.assertIsNotNone(entry)
        entry, msg = self.marker.run_action(4, "登记界桩")
        self.assertIsNone(entry)
        self.assertIn("调查点复核单", msg)


class TestBaselineReviewLink(unittest.TestCase):
    """测试：本底调查无参照反馈入口与据明确参照办理调查"""

    @classmethod
    def setUpClass(cls):
        cls._db_path = tempfile.mktemp(suffix="_baseline.sqlite3")
        Path(cls._db_path).unlink(missing_ok=True)
        os.environ["WORKBENCH_DB"] = cls._db_path
        import app.store as sm
        sm.store.path = Path(cls._db_path)
        sm.store.__init__()
        cls.baseline = BaselineService()
        cls.review = SurveyReviewService()
        cls.sync = OfflineSyncService()

    @classmethod
    def tearDownClass(cls):
        Path(cls._db_path).unlink(missing_ok=True)

    def test_01_create_review_from_baseline(self):
        """无参照反馈入口：从调查记录发起复核单并关联"""
        entry, missing = self.baseline.create_review(1, {
            "调查点名称": "淠河上段X点", "无参照原因": "暂无底图",
            "手工位置": "N32°38'00\" E117°15'40\"", "采集证据": "照片2张",
            "采集人员": "张巡护", "到场签认": "李监测",
        })
        self.assertEqual(missing, [])
        self.assertIsNotNone(entry)
        self.assertEqual(entry["调查范围"], "淠河上段水生生物")
        reviews = self.baseline.linked_reviews(1)
        self.assertTrue(any(r["id"] == entry["id"] for r in reviews))

    def test_02_baseline_confirm_blocked_until_reference_ready(self):
        """复核单未产出明确参照前，调查记录不能登记确认"""
        entry, msg = self.baseline.run_action(1, "登记调查")
        self.assertIsNone(entry)
        self.assertIn("尚未产出明确参照", msg)

    def test_03_review_confirmed_then_baseline_proceeds(self):
        """复核单确认参照后，巡护员从调查切换回来可办理调查"""
        reviews = self.baseline.linked_reviews(1)
        rid = reviews[0]["id"]
        entry, msg = self.review.run_action(rid, "补录手工位置")
        self.assertIsNotNone(entry)
        entry, msg = self.review.run_action(rid, "采用手工位置")
        self.assertIsNotNone(entry)
        entry, msg = self.baseline.run_action(1, "登记调查")
        self.assertIsNotNone(entry, msg)
        self.assertEqual(entry["status"], "已确认")

    def test_04_confirmed_reference_query(self):
        """调查记录可查到本轮明确参照及采集证据"""
        result = self.baseline.confirmed_reference(1)
        self.assertIsNotNone(result["reference"])
        self.assertEqual(result["reference"]["本轮参照"], "手工位置")
        self.assertEqual(result["reference"]["采集证据"], "照片2张")
        self.assertIn("明确参照", result["message"])

    def test_05_link_existing_review_to_baseline(self):
        """离线带回的复核单可补关联到调查记录"""
        ok, msg = self.baseline.link_review(2, 1)
        self.assertTrue(ok)
        result = self.baseline.confirmed_reference(2)
        self.assertIsNone(result["reference"])
        self.assertTrue(any(p["复核单号"] == "REV-0001" for p in result["pending_reviews"]))

    def test_06_offline_sync_accepts_survey_review(self):
        """离线队列回传的复核单（无缓存时手工记录）可同步入库"""
        before = len(store.rows("survey_review"))
        batch = [{
            "_module": "survey_review",
            "调查点名称": "离线带回点", "调查范围": "淠河上段水生生物调查区",
            "无参照原因": "暂无底图", "手工位置": "N32°38'05\" E117°15'44\"",
            "采集证据": "照片1张", "采集人员": "张巡护", "到场签认": "李监测",
            "登记编号": "REV-O1", "负责人": "张巡护",
            "生效版本": "v1.0", "备注说明": "离线回传",
        }]
        result = self.sync.receive_offline_batch(batch)
        self.assertEqual(result["synced"], 1)
        self.assertEqual(len(store.rows("survey_review")), before + 1)


if __name__ == "__main__":
    unittest.main()