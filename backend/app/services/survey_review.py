"""调查点复核单领域服务：处理本底调查中未取得参照的调查点。

三种无参照原因各自对应可继续动作，不能都当作没有桩：
- 暂无底图（没有缓存）→ 补录手工位置：手工记录带回后补录，证据、地点、人员与到场签认缺一不可；
- 定位失败（定位权限关闭）→ 重新定位：开启定位权限后重新采集位置；
- 现场无原桩（确实找不到界桩）→ 确认无桩：经他人到场签认后确认本轮无参照。

同一复核单只能产出一个有效参照：手工位置与新桩都具备现场签认时，
本轮采用其中一处，另一处可留待下一轮补查；新桩编号与原手填位置
尚未核验同址时，不能直接当成同一地点。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store

REASONS = ["暂无底图", "定位失败", "现场无原桩"]
REASON_ACTION = {"暂无底图": "补录手工位置", "定位失败": "重新定位", "现场无原桩": "确认无桩"}
REASON_HINT = {
    "暂无底图": "没有缓存底图不等于没有桩，请补录手工位置并附采集证据、地点与人员",
    "定位失败": "定位失败不等于没有桩，请开启定位权限后重新定位",
    "现场无原桩": "现场确实找不到界桩，可经到场签认后确认无桩",
}


class SurveyReviewService(BaseModuleService):
    MODULE = "survey_review"
    ENTITY = "复核单"
    OPERATION_TERM = "登记复核"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "调查点名称", "调查范围", "无参照原因", "手工位置", "采集证据", "采集人员",
        "到场签认", "关联新桩编号", "本轮参照", "下轮补查", "同址核验",
        "登记编号", "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["调查点名称", "调查范围", "无参照原因"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {
        "补录手工位置": "待确认",
        "重新定位": "待确认",
        "确认无桩": "已确认",
        "提交确认": "待确认",
        "采用手工位置": "已确认",
        "采用新桩": "已确认",
        "核验同址": "待确认",
        "留待下轮": "已确认",
        "撤回记录": "已撤回",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    # ── 登记 ──

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        reason = str(values.get("无参照原因") or "").strip()
        if reason and reason not in REASONS:
            return None, [f"无参照原因须为：{'、'.join(REASONS)}"]
        entry, missing = super()._create_entry(values)
        if entry is not None:
            entry["本轮参照"] = str(entry.get("本轮参照") or "")
            entry["下轮补查"] = str(entry.get("下轮补查") or "")
            entry["同址核验"] = str(entry.get("同址核验") or "") or "未核验"
            if not str(entry.get("登记编号") or "").strip():
                entry["登记编号"] = f"REV-{entry['id']:04d}"
            if not str(entry.get("生效版本") or "").strip():
                entry["生效版本"] = "v1.0"
        return entry, missing

    # ── 动作流转 ──

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action in REASON_ACTION.values():
            return self._reason_follow_up(entry, action)
        if action in ("采用手工位置", "采用新桩"):
            return self._adopt_reference(entry, action)
        if action == "核验同址":
            return self._verify_same_site(entry)
        if action == "留待下轮":
            return self._defer_candidate(entry)
        return super()._run_action(entry_id, action)

    def _reason_follow_up(self, entry: dict[str, Any], action: str) -> tuple[dict[str, Any] | None, str]:
        """按无参照原因给出各自的可继续动作，不能都当作没有桩。"""
        reason = str(entry.get("无参照原因") or "").strip()
        if REASON_ACTION.get(reason) != action:
            return None, f"无参照原因为「{reason}」：{REASON_HINT.get(reason, '请按原因选择可继续动作')}"
        if str(entry.get("本轮参照") or "").strip():
            return None, f"本复核单已产出有效参照（{entry['本轮参照']}），不能再执行{action}"
        if entry.get("status") not in ("草稿", "待确认"):
            return None, f"复核单当前状态为{entry.get('status')}，不能执行{action}"
        if action == "补录手工位置":
            missing = [f for f in ("手工位置", "采集证据", "采集人员", "到场签认")
                       if not str(entry.get(f) or "").strip()]
            if missing:
                return None, f"手工记录需补齐{'、'.join(missing)}，带回的证据、地点和人员缺一不可"
            entry["status"] = "待确认"
            entry["pending"] = True
            return entry, "手工位置已补录，采集时的证据、地点和人员已归档，可办理参照确认"
        if action == "重新定位":
            if not str(entry.get("手工位置") or "").strip():
                return None, "请开启定位权限后重新采集位置，再执行重新定位"
            entry["status"] = "待确认"
            entry["pending"] = True
            return entry, "已重新定位并更新位置，可办理参照确认"
        # 确认无桩
        missing = [f for f in ("采集人员", "到场签认") if not str(entry.get(f) or "").strip()]
        if missing:
            return None, f"确认无桩需补齐{'、'.join(missing)}，现场确认须由另一名现场人员签认"
        entry["本轮参照"] = "无"
        entry["status"] = "已确认"
        entry["pending"] = False
        return entry, "已确认现场无原桩，本轮参照记为无"

    def _adopt_reference(self, entry: dict[str, Any], action: str) -> tuple[dict[str, Any] | None, str]:
        """采用本轮唯一有效参照：手工位置或新桩二选一。"""
        if entry.get("status") == "已撤回":
            return None, "复核单已撤回，不能采用参照"
        if str(entry.get("本轮参照") or "").strip():
            return None, f"同一复核单只能产出一个有效参照，本轮已采用{entry['本轮参照']}"
        if entry.get("status") != "待确认":
            return None, "请先按无参照原因处理（补录手工位置/重新定位/提交确认），再采用参照"
        if action == "采用手工位置":
            if not str(entry.get("手工位置") or "").strip():
                return None, "缺少手工位置，不能采用"
            if not str(entry.get("到场签认") or "").strip():
                return None, "手工位置缺少现场到场签认，不能采用"
            entry["本轮参照"] = "手工位置"
        else:
            code = str(entry.get("关联新桩编号") or "").strip()
            if not code:
                return None, "缺少关联新桩编号，不能采用新桩"
            marker = self.find_marker(code)
            if marker is None:
                return None, f"新桩 {code} 尚未登记回传，不能直接当成同一地点的参照"
            if not str(marker.get("到场签认") or "").strip():
                return None, f"新桩 {code} 缺少现场到场签认，不能采用"
            entry["本轮参照"] = "新桩"
            store.link_review_marker(entry["id"], marker["id"])
        entry["status"] = "已确认"
        entry["pending"] = False
        message = f"本轮参照已采用{entry['本轮参照']}"
        other = self._other_candidate(entry)
        if other and str(entry.get("同址核验") or "") != "已核验":
            message += f"，另一处（{other}）可留待下一轮补查"
        return entry, message

    def _verify_same_site(self, entry: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        """核验新桩编号与原手填位置是否同一地点；未核验前不能当成同一地点。"""
        if entry.get("status") == "已撤回":
            return None, "复核单已撤回，不能核验"
        if str(entry.get("同址核验") or "") == "已核验":
            return None, "新桩与手填位置已核验为同一地点"
        candidates = self._candidates(entry)
        if "手工位置" not in candidates or "新桩" not in candidates:
            return None, "需同时具备手工位置与已回传的关联新桩，才能核验同一地点"
        if not str(entry.get("到场签认") or "").strip():
            return None, "手工位置缺少到场签认，不能核验同址"
        marker = self.find_marker(str(entry.get("关联新桩编号") or ""))
        if marker is None or not str(marker.get("到场签认") or "").strip():
            return None, "新桩缺少现场到场签认，不能核验同址"
        entry["同址核验"] = "已核验"
        message = "已核验：新桩编号与原手填位置为同一地点，无需留待下轮补查"
        if str(entry.get("下轮补查") or "").strip():
            entry["下轮补查"] = ""
            message += "，原留待下轮补查已取消"
        return entry, message

    def _defer_candidate(self, entry: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        """本轮采用一处后，另一处留待下一轮补查。"""
        current = str(entry.get("本轮参照") or "").strip()
        if not current:
            return None, "请先采用本轮参照，再决定另一处是否留待下轮补查"
        if current == "无":
            return None, "本轮已确认无参照，没有可留待下轮的候选"
        if str(entry.get("下轮补查") or "").strip():
            return None, f"另一处（{entry['下轮补查']}）已留待下一轮补查"
        if str(entry.get("同址核验") or "") == "已核验":
            return None, "新桩与手填位置已核验为同一地点，无需留待下轮补查"
        other = self._other_candidate(entry)
        if other is None:
            return None, "没有另一处候选参照可留待下轮"
        entry["下轮补查"] = other
        return entry, f"另一处（{other}）已留待下一轮补查，本轮仍使用{current}"

    # ── 参照确认查询 ──

    def reference_detail(self, review_id: int) -> dict[str, Any] | None:
        """调查参照确认视图：候选参照及签认、本轮采用、下轮补查与采集时的证据、地点、人员。"""
        review = store.find(self.MODULE, review_id)
        if review is None:
            return None
        candidates: list[dict[str, Any]] = []
        manual = str(review.get("手工位置") or "").strip()
        if manual:
            sign = str(review.get("到场签认") or "").strip()
            candidates.append({
                "type": "手工位置",
                "位置": manual,
                "签认": sign,
                "可用": bool(sign),
                "说明": "无底图时手工记录带回" if review.get("无参照原因") == "暂无底图" else "",
            })
        code = str(review.get("关联新桩编号") or "").strip()
        if code:
            marker = self.find_marker(code)
            if marker is None:
                candidates.append({
                    "type": "新桩", "界桩编号": code, "位置": "", "签认": "",
                    "可用": False, "说明": "新桩记录尚未回传",
                })
            else:
                sign = str(marker.get("到场签认") or "").strip()
                candidates.append({
                    "type": "新桩",
                    "界桩编号": code,
                    "位置": str(marker.get("经纬度") or ""),
                    "签认": sign,
                    "可用": bool(sign),
                    "说明": "迟到回传的新桩记录",
                })
        return {
            "review_id": review["id"],
            "调查点名称": review.get("调查点名称", ""),
            "调查范围": review.get("调查范围", ""),
            "无参照原因": review.get("无参照原因", ""),
            "status": review.get("status", ""),
            "candidates": candidates,
            "本轮参照": str(review.get("本轮参照") or ""),
            "下轮补查": str(review.get("下轮补查") or ""),
            "同址核验": str(review.get("同址核验") or "") or "未核验",
            "手工位置": str(review.get("手工位置") or ""),
            "采集证据": str(review.get("采集证据") or ""),
            "采集人员": str(review.get("采集人员") or ""),
            "到场签认": str(review.get("到场签认") or ""),
            "available_actions": self.next_actions(review),
        }

    def next_actions(self, review: dict[str, Any]) -> list[str]:
        """按当前状态与原因计算可继续动作，供移动端参照确认面板展示。"""
        if review.get("status") == "已撤回":
            return []
        actions: list[str] = []
        current = str(review.get("本轮参照") or "").strip()
        reason = str(review.get("无参照原因") or "").strip()
        if not current:
            if review.get("status") == "草稿":
                follow = REASON_ACTION.get(reason)
                if follow:
                    actions.append(follow)
                actions.append("提交确认")
            elif review.get("status") == "待确认":
                candidates = self._candidates(review)
                if "手工位置" in candidates and str(review.get("到场签认") or "").strip():
                    actions.append("采用手工位置")
                marker = self.find_marker(str(review.get("关联新桩编号") or ""))
                if marker is not None and str(marker.get("到场签认") or "").strip():
                    actions.append("采用新桩")
                if ("手工位置" in candidates and "新桩" in candidates
                        and str(review.get("同址核验") or "") != "已核验"):
                    actions.append("核验同址")
            actions.append("撤回记录")
            return actions
        if (current != "无" and not str(review.get("下轮补查") or "").strip()
                and str(review.get("同址核验") or "") != "已核验"
                and self._other_candidate(review)):
            actions.append("留待下轮")
        if str(review.get("同址核验") or "") != "已核验":
            candidates = self._candidates(review)
            if "手工位置" in candidates and "新桩" in candidates:
                actions.append("核验同址")
        return actions

    # ── 候选与界桩查找 ──

    @staticmethod
    def find_marker(code: str) -> dict[str, Any] | None:
        code = str(code or "").strip()
        if not code:
            return None
        return next(
            (m for m in store.rows("marker") if str(m.get("界桩编号") or "").strip() == code),
            None,
        )

    def _candidates(self, entry: dict[str, Any]) -> list[str]:
        candidates = []
        if str(entry.get("手工位置") or "").strip():
            candidates.append("手工位置")
        if self.find_marker(str(entry.get("关联新桩编号") or "")) is not None:
            candidates.append("新桩")
        return candidates

    def _other_candidate(self, entry: dict[str, Any]) -> str | None:
        current = str(entry.get("本轮参照") or "").strip()
        for candidate in self._candidates(entry):
            if candidate != current:
                return candidate
        return None
