"""Versioned watched-unit-unavailable receipt and session handoff fixtures."""
import copy
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import act
import player_session as ps

UNIT = '0000000100000033'
ATTENTION = {'research_idle': True, 'focus_idle': True, 'required_events': True,
             'units': [{'unit': UNIT, 'combat': False, 'organization_below_raw': None}]}
CATALOG = {'unit_unavailable_reason_available': True}
RESULT = {'code': 'ATTENTION_REQUIRED', 'before_raw': 100, 'after_raw': 102}


def detail(mask=32, unit=UNIT):
    return {'config_version': 1, 'reason_mask': mask, 'unit': unit, 'hour_checks': 2, 'initial_stop': False}


class WaitUnavailableTests(unittest.TestCase):
    def test_receipt_accepts_advertised_watch(self):
        self.assertEqual(act.validate_wait_receipt(detail(), RESULT, 24, ATTENTION, CATALOG)['reason_mask'], 32)

    def test_global_reason_can_coexist(self):
        self.assertEqual(act.validate_wait_receipt(detail(33), RESULT, 24, ATTENTION, CATALOG)['reason_mask'], 33)

    def test_missing_capability_rejected(self):
        with self.assertRaisesRegex(ValueError, 'NOT_SUPPORTED'):
            act.validate_wait_receipt(detail(), RESULT, 24, ATTENTION, {})

    def test_other_unit_rejected(self):
        with self.assertRaisesRegex(ValueError, 'INVALID_WAIT_UNIT'):
            act.validate_wait_receipt(detail(unit='0000000200000033'), RESULT, 24, ATTENTION, CATALOG)

    def test_mixed_unit_reasons_rejected(self):
        with self.assertRaisesRegex(ValueError, 'NOT_SUPPORTED'):
            act.validate_wait_receipt(detail(40), RESULT, 24, ATTENTION, CATALOG)

    def test_territory_lost_bit_rejected_without_capability(self):
        with self.assertRaisesRegex(ValueError, 'TERRITORY_LOST_REASON_NOT_SUPPORTED'):
            act.validate_wait_receipt(detail(64), RESULT, 24, ATTENTION, CATALOG)

    def test_unknown_bit_rejected(self):
        with self.assertRaisesRegex(ValueError, 'INVALID_WAIT_RECEIPT'):
            act.validate_wait_receipt(detail(128), RESULT, 24, ATTENTION, CATALOG)

    def test_ok_cannot_claim_missing(self):
        with self.assertRaises(ValueError):
            act.validate_wait_receipt(detail(), {**RESULT, 'code': 'OK'}, 24, ATTENTION, CATALOG)

    def test_unwatched_zero_id_rejected(self):
        with self.assertRaisesRegex(ValueError, 'INVALID_WAIT_UNIT'):
            act.validate_wait_receipt(detail(unit='0000000000000000'), RESULT, 24, ATTENTION, CATALOG)

    def test_previous_unit_reason_still_supported(self):
        self.assertEqual(act.validate_wait_receipt(detail(8), RESULT, 24, ATTENTION, {})['reason_mask'], 8)

    def test_session_hands_missing_to_model_once(self):
        snap = {'session': {'id': 'fixture', 'pid': 7}, 'world': {'incarnation': 1}, 'action_revision': 4,
                'mode': 'singleplayer', 'time': {'paused': True}, 'state': {'date': {'raw': 100}}}
        after_snap = copy.deepcopy(snap)
        after_snap['state']['date']['raw'] = 102
        after = {'snapshot': after_snap, 'military': {'scope': 'own_country_owned_and_controlled_land_divisions', 'units': []}}
        session = ps.PlayerSession.__new__(ps.PlayerSession)
        session.host = Path('.')
        session.pid = 7
        session.allow_campaign_load = False
        session.state = {'snapshot': snap}
        session.identity = session.pin(snap)
        session.deadline = time.monotonic() + 300
        session.record = {'limits': {'actions': 5, 'hours': 100, 'seconds': 300}, 'actions': 0,
                          'charged_hours': 0, 'observed_hours': 0, 'steps': []}
        session.write = lambda *args: None
        session.persist = lambda: None
        session.save_state = lambda: None
        receipt = {'status': 'completed', 'code': 'ATTENTION_REQUIRED', 'paused': True, 'world': 1,
                   'before_raw': 100, 'after_raw': 102, 'wait': detail()}
        message = {'turn': 1, 'decision': {'operation': 'time.wait', 'parameter': 24, 'secondary': 0,
                                           'world': 1, 'action_revision': 4, 'attention': ATTENTION, 'reason': 'fixture'}}
        with patch.object(ps, 'validate_decision', return_value=('time.wait', 24, 0)), \
             patch.object(ps, 'observe', return_value=copy.deepcopy(snap)), \
             patch.object(ps, 'capture', return_value=copy.deepcopy(after)), \
             patch.object(ps, 'act', return_value=receipt) as send:
            self.assertIsNone(session.step(message))
            self.assertEqual(send.call_count, 1)
        self.assertEqual(session.record['charged_hours'], 2)
        self.assertEqual(session.record['observed_hours'], 2)
        self.assertTrue(session.state['interruption']['watch_unit_unavailable'])
        self.assertEqual(session.state['interruption']['unit'], UNIT)


if __name__ == '__main__':
    unittest.main(verbosity=2)
