"""A bounded recoverable player entrypoint reusing the native-safe session.

A currently ineligible own-unit cancellation and a wrong decision revision
for an otherwise valid unitless action are handled locally. All other choices
and native failures use the base session unchanged. Local rejects count.
"""
import re
import time

import player_session as base

# These actions do not take unit identity in the base session. Unlisted
# operations retain the original fail-closed revision behavior.
REVISION_RECOVERY_OPERATIONS = frozenset((
    "time.pause", "time.advance", "time.wait", "research.start", "research.replace", "research.close_screen", "research.assign_scientist", "focus.select",
    "construction.queue", "production.create", "production.assign", "production.set_mio", "events.choose", "events.dismiss_popup",
    "politics.select_law", "politics.appoint_advisor", "politics.select_idea", "politics.replace_idea",
    "officer_corps.unlock_grand_doctrine", "officer_corps.unlock_sub_doctrine",
    "military.template_update", "military.train", "military.deploy",
    "military.army_create_all", "military.army_split_half", "military.leader_promote", "military.leader_recruit",
    "military.army_group_create", "military.army_group_assign", "military.army_group_leader_assign",
    "military.army_leader_options", "military.army_leader_assign",
    "military.frontline_options", "military.frontline_create", "military.frontline_delete",
    "military.offensive_options", "military.offensive_create", "military.offensive_delete",
    "military.plan_enable", "military.plan_disable", "military.army_training",
    "diplomacy.justification_options", "diplomacy.justify_state", "diplomacy.cancel_justification",
    "diplomacy.declaration_options", "diplomacy.declare_war",
    "diplomacy.improve_relations", "diplomacy.stop_improving", "diplomacy.request_military_access",
    "trade.import", "trade.modify", "trade.cancel", "supply.set_motorization", "decisions.describe", "decisions.select",
    "peace.select_take_state", "peace.select_puppet", "peace.select_action", "peace.submit", "peace.done", "peace.pass",
    "politics.change_subject_autonomy", "politics.release_nation",
    "military.naval_invasion_create", "military.paradrop_create",
    "military.activate_ability", "military.cancel_training", "military.template_duplicate", "military.leader_learn_trait",
    "production.swap_variant", "production.set_conversion", "production.create_naval", "production.assign_dockyards",
    "air.deploy_wing",
    "construction.queue_province", "construction.build_railway",
    "diplomacy.faction_action", "diplomacy.send_volunteers", "diplomacy.recall_volunteers", "diplomacy.send_lend_lease",
    "market.sell",
    "equipment.designer_observe", "equipment.create_variant",
    "occupation.observe", "occupation.set_law", "occupation.set_garrison_template",
    "mio.observe", "mio.unlock_trait", "mio.set_policy", "research.start_special_project",
    "intelligence.observe", "intelligence.create_agency", "intelligence.upgrade_agency",
    "intelligence.recruit_operative", "intelligence.start_operation",
    "intelligence.set_decryption", "intelligence.activate_decryption", "intelligence.become_spymaster",
    "campaign.save", "campaign.load",
))


from batch_helpers import validate_batch_list
from decision_feedback import RECOVERABLE_CATALOG_REASONS, build_rejection_feedback


class RecoverablePlayerSession(base.PlayerSession):
    def __init__(self, *args, enforce_setup_alerts=True, **kwargs):
        self.enforce_setup_alerts = bool(enforce_setup_alerts)
        super().__init__(*args, **kwargs)
        if self.enforce_setup_alerts and isinstance(self.state, dict):
            self.state["enforce_setup_alerts"] = True
        self.record["local_rejections"] = []
        self.persist()

    def refresh_full(self):
        super().refresh_full()
        if self.enforce_setup_alerts and isinstance(self.state, dict):
            self.state["enforce_setup_alerts"] = True

    def _enrich_rejection(self, state, decision, info):
        feedback = build_rejection_feedback(state, decision, info["reason"])
        info.update(feedback)
        return info

    @staticmethod
    def _cancel_illegal_unit(state, decision):
        if not isinstance(decision, dict):
            return None
        if decision.get("operation") != "military.cancel" or decision.get("parameter") or decision.get("secondary"):
            return None
        unit = decision.get("unit")
        if not isinstance(unit, str) or not re.fullmatch(r"[0-9a-f]{16}", unit) or not int(unit, 16):
            return None
        units = (state.get("military") or {}).get("units") or []
        matches = [u for u in units if isinstance(u, dict) and u.get("id") == unit]
        if len(matches) != 1:
            return None
        cancel = matches[0].get("cancel")
        if not isinstance(cancel, dict) or cancel.get("available") is not True or cancel.get("legal") is not False:
            return None
        return unit

    def _check_single_decision_rejection(self, decision):
        if not isinstance(decision, dict):
            return None
        if type(decision.get("world")) is not int or type(decision.get("action_revision")) is not int:
            return None
        reason = decision.get("reason")
        if not isinstance(reason, str) or not 0 < len(reason) <= 2000:
            return None
        snapshot = self.state["snapshot"]
        if decision["world"] != snapshot["world"]["incarnation"]:
            return None
        if decision["action_revision"] != snapshot["action_revision"]:
            # Correct only for validation; never dispatch or replay this copy.
            # Unit-bearing commands stay on the original fail-closed path.
            if "unit" in decision or decision.get("operation") not in REVISION_RECOVERY_OPERATIONS:
                return None
            checked = dict(decision, action_revision=snapshot["action_revision"])
            try:
                operation, parameter, _ = base.validate_decision(self.state, checked)
            except (ValueError, KeyError, TypeError):
                return None
            if operation == "campaign.load" and not self.allow_campaign_load:
                return None
            max_hours = self.record["limits"].get("hours")
            if operation in ("time.advance", "time.wait") and max_hours is not None and self.record["charged_hours"] + parameter > max_hours:
                return None
            return self._enrich_rejection(self.state, decision, {
                "reason": "DECISION_REVISION_MISMATCH",
                "operation": operation,
                "expected_action_revision": snapshot["action_revision"],
            })
        try:
            operation, parameter, secondary = base.validate_decision(self.state, decision)
        except ValueError as error:
            code = str(error)
            if code in RECOVERABLE_CATALOG_REASONS and code != "DECISION_CONTEXT_MISMATCH":
                return self._enrich_rejection(self.state, decision, {
                    "reason": code,
                    "operation": decision.get("operation"),
                })
            return None  # Let the original session report fail-closed errors.
        except (KeyError, TypeError):
            return None
        illegal_u = self._cancel_illegal_unit(self.state, decision)
        if illegal_u is None:
            return None
        return self._enrich_rejection(self.state, decision, {"reason": "CANCEL_NOT_CURRENTLY_LEGAL", "unit": illegal_u})

    def _known_local_rejection(self, message, checkpoint_queries):
        if checkpoint_queries is not None or not isinstance(message, dict):
            return None
        if set(message) - {"turn", "decision", "batch", "stop"} or "stop" in message:
            return None
        if sum(k in message for k in ("decision", "batch")) != 1:
            return None
        turn = message.get("turn")
        if type(turn) is not int or turn != self.record["actions"] + 1:
            return None
        if self.limit_reason() or (self.deadline is not None and self.deadline - time.monotonic() < 130):
            return None
        if "batch" in message:
            snap = self.state["snapshot"]
            batch = message.get("batch")
            try:
                validate_batch_list(self, batch, snap["world"]["incarnation"], snap["action_revision"])
            except ValueError as error:
                code = str(error)
                if code == "DECISION_CONTEXT_MISMATCH" and isinstance(batch, list) and batch:
                    return self._check_single_decision_rejection(batch[0])
                if code in RECOVERABLE_CATALOG_REASONS:
                    return self._enrich_rejection(self.state, batch[0] if isinstance(batch, list) and batch else {}, {"reason": code})
                return None
            return self._check_single_decision_rejection(batch[0])
        return self._check_single_decision_rejection(message.get("decision"))

    def _record_local_rejection(self, turn, message_payload, decision_obj, fresh, info):
        step = {"turn": turn, "decision": decision_obj, "status": "locally_rejected",
                "reason": info["reason"], "before_raw": fresh["state"]["date"]["raw"]}
        self.record["actions"] += 1
        self.record["steps"].append(step)
        self.record["local_rejections"].append(info)
        self.write("decision-%04d.json" % turn, message_payload)
        self.save_state()
        self.persist()
        return self.limit_reason()

    def step(self, message, *, _checkpoint_queries=None):
        self.last_stale_context = None
        rejection = self._known_local_rejection(message, _checkpoint_queries)
        if rejection is None:
            def _recover_substep(idx, working_state, decision, error, completed_count, batch_len):
                code = str(error)
                if code not in RECOVERABLE_CATALOG_REASONS:
                    raise error
                info = dict(
                    turn=self.record["actions"] + 1,
                    reason=code,
                    operation=decision.get("operation"),
                    batch_index=idx,
                    completed_in_batch=completed_count,
                    skipped_remaining=batch_len - idx - 1,
                )
                self._enrich_rejection(working_state, decision, info)
                return self._record_local_rejection(
                    self.record["actions"] + 1,
                    dict(turn=self.record["actions"] + 1, batch_index=idx, decision=decision),
                    decision,
                    self.state["snapshot"],
                    info,
                )

            def _check_substep(working_state, working_decision):
                if self._cancel_illegal_unit(working_state, working_decision) is not None:
                    raise ValueError("CANCEL_NOT_CURRENTLY_LEGAL")

            res = super().step(
                message,
                _checkpoint_queries=_checkpoint_queries,
                _recover_substep=_recover_substep if isinstance(message, dict) and "batch" in message else None,
                _check_substep=_check_substep if isinstance(message, dict) and "batch" in message else None,
            )
            if self.enforce_setup_alerts and isinstance(self.state, dict):
                self.state["enforce_setup_alerts"] = True
            return res
        fresh = base.observe(self.pid)
        if self.pin(fresh) != self.identity:
            raise ValueError("SESSION_WORLD_CHANGED")
        if not fresh.get("time", {}).get("paused"):
            raise ValueError("EXTERNAL_UNPAUSE")
        if fresh["action_revision"] != self.state["snapshot"]["action_revision"]:
            self._record_stale_context(fresh, caught_local_rejection=rejection)
            raise ValueError("OBSERVATION_STALE_NO_RESEND")
        turn = message["turn"]
        info = dict(turn=turn, **rejection)
        dec_obj = message["batch"][0] if "batch" in message else message["decision"]
        return self._record_local_rejection(turn, message, dec_obj, fresh, info)

    def event(self):
        event = super().event()
        if self.record["steps"] and self.record["steps"][-1].get("status") == "locally_rejected":
            event["previous_rejection"] = self.record["local_rejections"][-1]
        return event

    def finish(self, reason):
        result = super().finish(reason)
        if self.record["steps"] and self.record["steps"][-1].get("status") == "locally_rejected":
            result["previous_rejection"] = self.record["local_rejections"][-1]
        return result


def main():
    # The base main resolves this constructor at runtime. Scope replacement to
    # this invocation, leaving its CLI, parser and native implementation intact.
    original = base.PlayerSession
    try:
        base.PlayerSession = RecoverablePlayerSession
        return base.main()
    finally:
        base.PlayerSession = original


if __name__ == "__main__":
    raise SystemExit(main())
