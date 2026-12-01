"""界桩标识领域服务：界桩可作为巡护路线的途经点。
新桩的现场确认通过调查点复核单办理：关联了复核单的界桩，
须复核单采用该新桩为本轮参照后才能登记确认。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class MarkerService(BaseModuleService):
    MODULE = "marker"
    ENTITY = "界桩"
    OPERATION_TERM = "登记界桩"
    ACTION_HOLD = None
    LIST_FIELDS = ["界桩编号", "经纬度", "设置日期", "维护状态", "到场签认", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["界桩编号", "经纬度", "设置日期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记界桩": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action == "登记界桩":
            marker = store.find(self.MODULE, entry_id)
            if marker is not None:
                code = str(marker.get("界桩编号") or "").strip()
                linked = [
                    row for row in store.rows("survey_review")
                    if str(row.get("关联新桩编号") or "").strip() == code
                    and row.get("status") != "已撤回"
                ]
                adopted = any(
                    row.get("status") == "已确认" and str(row.get("本轮参照") or "") == "新桩"
                    for row in linked
                )
                if linked and not adopted:
                    return None, "该界桩已关联调查点复核单，请先在复核单完成现场确认（采用新桩）"
        return super()._run_action(entry_id, action)

    def add_to_route(self, marker_id: int, route_id: int) -> bool:
        """将界桩添加为巡护路线的途经点。"""
        marker = store.find(self.MODULE, marker_id)
        route = store.find("patrol_route", route_id)
        if marker is None or route is None:
            return False
        store.link_marker_to_route(marker_id, route_id)
        return True
