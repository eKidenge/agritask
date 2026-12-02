"""
Tests for apps.datasets.anonymization.

Covers every policy level (NONE, PSEUDONYMIZE, STRIP_PII, FULL), the
GPS coarsening path, free-text scrubbing, determinism, tier guardrails,
and `apply_rows`.
"""
from django.test import TestCase, override_settings

from apps.datasets import anonymization


@override_settings(DATASET_HASH_SALT='test-salt')
class PseudonymTests(TestCase):
    def test_deterministic(self):
        a = anonymization.pseudonym('+254711000001', dataset_slug='ds1')
        b = anonymization.pseudonym('+254711000001', dataset_slug='ds1')
        self.assertEqual(a, b)
        self.assertTrue(a.startswith('ps_'))

    def test_per_dataset_salt_differs(self):
        a = anonymization.pseudonym('+254711000001', dataset_slug='ds1')
        b = anonymization.pseudonym('+254711000001', dataset_slug='ds2')
        self.assertNotEqual(a, b)

    def test_empty_values_passthrough(self):
        self.assertEqual(anonymization.pseudonym('', dataset_slug='ds1'), '')
        self.assertIsNone(anonymization.pseudonym(None, dataset_slug='ds1'))


@override_settings(DATASET_HASH_SALT='test-salt')
class ApplyRowNoneTests(TestCase):
    def test_returns_copy_without_changes(self):
        row = {'phone': '+254711000001', 'latitude': -1.2921, 'longitude': 36.8219}
        out = anonymization.apply_row(row, level='NONE', dataset_slug='ds1')
        self.assertEqual(out, row)
        self.assertIsNot(out, row)  # copy, not identity


@override_settings(DATASET_HASH_SALT='test-salt')
class ApplyRowPseudonymizeTests(TestCase):
    def setUp(self):
        self.row = {
            'phone': '+254711000001',
            'email': 'a@b.com',
            'full_name': 'Jane Doe',
            'user_id': 'u-1',
            'latitude': -1.29212345,
            'longitude': 36.82198765,
            'notes': 'Call me on +254722000099 or a@b.com please.',
            'verdict': 'APPROVED',
            'submission_id': 's-1',
        }

    def test_direct_identifiers_pseudonymized(self):
        out = anonymization.apply_row(self.row, level='PSEUDONYMIZE', dataset_slug='ds1')
        for k in ('phone', 'email', 'full_name', 'user_id'):
            self.assertTrue(str(out[k]).startswith('ps_'),
                            f'{k} was not pseudonymized: {out[k]!r}')

    def test_direct_identifiers_differ_by_field(self):
        # Same input, different fields → different hashes because we hash the value
        out = anonymization.apply_row(self.row, level='PSEUDONYMIZE', dataset_slug='ds1')
        self.assertNotEqual(out['phone'], out['email'])
        self.assertNotEqual(out['phone'], out['user_id'])

    def test_non_pii_preserved(self):
        out = anonymization.apply_row(self.row, level='PSEUDONYMIZE', dataset_slug='ds1')
        self.assertEqual(out['verdict'], 'APPROVED')
        self.assertEqual(out['submission_id'], 's-1')

    def test_gps_coarsened_to_three_decimals(self):
        out = anonymization.apply_row(self.row, level='PSEUDONYMIZE', dataset_slug='ds1')
        self.assertEqual(out['latitude'], round(-1.29212345, 3))
        self.assertEqual(out['longitude'], round(36.82198765, 3))

    def test_gps_decimals_override(self):
        out = anonymization.apply_row(
            self.row, level='PSEUDONYMIZE', dataset_slug='ds1',
            policy={'gps_decimals': 2},
        )
        self.assertEqual(out['latitude'], round(-1.29212345, 2))

    def test_free_text_scrubbed(self):
        out = anonymization.apply_row(self.row, level='PSEUDONYMIZE', dataset_slug='ds1')
        self.assertIn('[phone]', out['notes'])
        self.assertIn('[email]', out['notes'])
        self.assertNotIn('+254722000099', out['notes'])
        self.assertNotIn('a@b.com', out['notes'])

    def test_extra_drop(self):
        out = anonymization.apply_row(
            self.row, level='PSEUDONYMIZE', dataset_slug='ds1',
            policy={'extra_drop': ['submission_id']},
        )
        self.assertNotIn('submission_id', out)


@override_settings(DATASET_HASH_SALT='test-salt')
class ApplyRowStripPIITests(TestCase):
    def setUp(self):
        self.row = {
            'phone': '+254711000001',
            'email': 'a@b.com',
            'full_name': 'Jane Doe',
            'latitude': -1.2921,
            'longitude': 36.8219,
            'notes': 'ping a@b.com',
            'verdict': 'APPROVED',
        }

    def test_direct_keys_removed(self):
        out = anonymization.apply_row(self.row, level='STRIP_PII', dataset_slug='ds1')
        for k in ('phone', 'email', 'full_name', 'latitude', 'longitude'):
            self.assertNotIn(k, out)

    def test_free_text_scrubbed(self):
        out = anonymization.apply_row(self.row, level='STRIP_PII', dataset_slug='ds1')
        self.assertIn('[email]', out['notes'])

    def test_non_pii_preserved(self):
        out = anonymization.apply_row(self.row, level='STRIP_PII', dataset_slug='ds1')
        self.assertEqual(out['verdict'], 'APPROVED')


@override_settings(DATASET_HASH_SALT='test-salt')
class ApplyRowFullTests(TestCase):
    def test_identifiers_removed(self):
        row = {'phone': '+254711000001', 'latitude': -1.29,
               'longitude': 36.82, 'category': 'scout', 'count': 12}
        out = anonymization.apply_row(row, level='FULL', dataset_slug='ds1')
        self.assertNotIn('phone', out)
        self.assertNotIn('latitude', out)
        self.assertEqual(out['category'], 'scout')
        self.assertEqual(out['count'], 12)


class ApplyRowUnknownLevelTests(TestCase):
    def test_raises(self):
        with self.assertRaises(ValueError):
            anonymization.apply_row({'a': 1}, level='BOGUS', dataset_slug='ds1')


@override_settings(DATASET_HASH_SALT='test-salt')
class ApplyRowsTests(TestCase):
    def test_applies_to_every_row(self):
        rows = [{'phone': '+254711000001'}, {'phone': '+254711000002'}]
        out = anonymization.apply_rows(rows, level='PSEUDONYMIZE', dataset_slug='ds1')
        self.assertEqual(len(out), 2)
        self.assertTrue(all(r['phone'].startswith('ps_') for r in out))
        self.assertNotEqual(out[0]['phone'], out[1]['phone'])


class PolicyIsAllowedTests(TestCase):
    def test_internal_allows_all_levels(self):
        for lvl in ('NONE', 'PSEUDONYMIZE', 'STRIP_PII', 'FULL'):
            self.assertTrue(anonymization.policy_is_allowed(lvl, 'INTERNAL'), lvl)

    def test_partner_blocks_none(self):
        self.assertFalse(anonymization.policy_is_allowed('NONE', 'PARTNER'))
        self.assertTrue(anonymization.policy_is_allowed('PSEUDONYMIZE', 'PARTNER'))
        self.assertTrue(anonymization.policy_is_allowed('STRIP_PII', 'PARTNER'))
        self.assertTrue(anonymization.policy_is_allowed('FULL', 'PARTNER'))

    def test_public_blocks_none_and_pseudonymize(self):
        self.assertFalse(anonymization.policy_is_allowed('NONE', 'PUBLIC'))
        self.assertFalse(anonymization.policy_is_allowed('PSEUDONYMIZE', 'PUBLIC'))
        self.assertTrue(anonymization.policy_is_allowed('STRIP_PII', 'PUBLIC'))
        self.assertTrue(anonymization.policy_is_allowed('FULL', 'PUBLIC'))


class CoarsenGPSTests(TestCase):
    def test_invalid_returns_none_pair(self):
        self.assertEqual(anonymization._coarsen_gps(None, None), (None, None))
        self.assertEqual(anonymization._coarsen_gps('x', 'y'), (None, None))

    def test_string_numbers_ok(self):
        lat, lng = anonymization._coarsen_gps('-1.29212345', '36.82198765', 3)
        self.assertEqual(lat, round(-1.29212345, 3))
        self.assertEqual(lng, round(36.82198765, 3))