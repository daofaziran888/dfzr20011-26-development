"""本底调查领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。
新增无参照反馈入口：未取得参照的调查点可发起调查点复核单，
复核单未产出明确参照前，调查记录不能登记确认。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.survey_review import SurveyReviewService
from app.store import store


class BaselineService(BaseModuleService):
    MODULE = "baseline"
    ENTITY = "调查记录"
    OPERATION_TERM = "登记调查"
    ACTION_HOLD = None
    LIST_FIELDS = ["调查区域", "调查方法", "调查人员", "调查日期", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["调查区域", "调查方法", "调查人员"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记调查": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action == "登记调查":
            blocker = self._pending_review(entry_id)
            if blocker is not None:
                return None, (
                    f"调查点复核单 {blocker.get('登记编号', blocker['id'])} 尚未产出明确参照，"
                    "请先在调查点复核单完成参照确认，再办理调查"
                )
        return super()._run_action(entry_id, action)

    # ── 无参照反馈入口 ──

    def create_review(self, baseline_id: int, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        """从调查记录发起调查点复核单，并建立关联。"""
        baseline = store.find(self.MODULE, baseline_id)
        if baseline is None:
            return None, [f"调查记录 {baseline_id} 不存在或已归档"]
        values = dict(values)
        if not str(values.get("调查范围") or "").strip():
            values["调查范围"] = baseline.get("调查区域", "")
        if not str(values.get("负责人") or "").strip():
            values["负责人"] = baseline.get("负责人", "")
        entry, missing = SurveyReviewService().create_entry(values)
        if entry is not None:
            store.link_baseline_review(baseline_id, entry["id"])
        return entry, missing

    def link_review(self, baseline_id: int, review_id: int) -> tuple[bool, str]:
        """把已回传的复核单关联到调查记录（离线带回后补关联）。"""
        if store.find(self.MODULE, baseline_id) is None:
            return False, f"调查记录 {baseline_id} 不存在或已归档"
        if store.find("survey_review", review_id) is None:
            return False, f"复核单 {review_id} 不存在或已归档"
        store.link_baseline_review(baseline_id, review_id)
        return True, "复核单已关联到调查记录"

    def linked_reviews(self, baseline_id: int) -> list[dict[str, Any]]:
        """调查记录关联的调查点复核单。"""
        return store.get_baseline_reviews(baseline_id)

    def _pending_review(self, baseline_id: int) -> dict[str, Any] | None:
        for review in store.get_baseline_reviews(baseline_id):
            if review.get("status") == "已撤回":
                continue
            if not (review.get("status") == "已确认" and str(review.get("本轮参照") or "").strip()):
                return review
        return None

    def confirmed_reference(self, baseline_id: int) -> dict[str, Any] | None:
        """巡护员从调查切换回来时查看的明确参照。"""
        baseline = store.find(self.MODULE, baseline_id)
        if baseline is None:
            return None
        reviews = [r for r in store.get_baseline_reviews(baseline_id) if r.get("status") != "已撤回"]
        confirmed = [r for r in reviews
                     if r.get("status") == "已确认" and str(r.get("本轮参照") or "").strip()]
        pending = [r for r in reviews if r not in confirmed]
        reference = None
        if confirmed:
            review = confirmed[-1]
            adopted = str(review.get("本轮参照") or "")
            position = ""
            if adopted == "手工位置":
                position = str(review.get("手工位置") or "")
            elif adopted == "新桩":
                marker = SurveyReviewService.find_marker(str(review.get("关联新桩编号") or ""))
                position = str(marker.get("经纬度") or "") if marker else ""
            reference = {
                "review_id": review["id"],
                "复核单号": review.get("登记编号", ""),
                "调查点名称": review.get("调查点名称", ""),
                "本轮参照": adopted,
                "位置": position,
                "关联新桩编号": str(review.get("关联新桩编号") or ""),
                "采集证据": str(review.get("采集证据") or ""),
                "采集人员": str(review.get("采集人员") or ""),
                "到场签认": str(review.get("到场签认") or ""),
                "下轮补查": str(review.get("下轮补查") or ""),
            }
        return {
            "baseline_id": baseline_id,
            "调查区域": baseline.get("调查区域", ""),
            "reference": reference,
            "pending_reviews": [
                {"review_id": r["id"], "复核单号": r.get("登记编号", ""), "status": r.get("status", "")}
                for r in pending
            ],
            "message": "可据明确参照办理调查" if reference else "尚无已确认的参照，请先在调查点复核单完成参照确认",
        }
