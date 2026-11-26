import unittest
from pathlib import Path

from catalog import load_companies, normalize
from evaluate import Tfidf, ranking_metrics
from intent import UnsupportedQuery, parse_query
from solution import qualify, queries_from


ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'companies.jsonl'


class QualificationTests(unittest.TestCase):
    def test_all_example_queries_parse(self):
        queries = queries_from(ROOT / 'queries.txt')
        self.assertEqual(len(queries), 12)
        self.assertEqual(len({parse_query(query).topic for query in queries}), 12)

    def test_unknown_extra_constraint_is_rejected(self):
        for query in ('Logistics companies in Romania and Germany',
                      'Public software companies with over 1,000 employees founded after 2020',
                      'E-commerce companies using Shopify or any payment gateway'):
            with self.subTest(query=query), self.assertRaises(UnsupportedQuery):
                parse_query(query)

    def test_geography_revenue_and_year(self):
        intent = parse_query('Find construction firms in the USA with revenue greater than $50m')
        self.assertEqual(intent.countries, frozenset({'us'}))
        self.assertEqual(intent.numbers[0].value, 50_000_000)
        nordic = parse_query('Renewable energy equipment makers in Scandinavia')
        self.assertEqual(nordic.countries, frozenset({'dk', 'no', 'se'}))

    def test_employee_threshold_and_missing_are_distinct(self):
        query = parse_query('Listed software firms with over 1,000 employees')
        profiles = [
            normalize({'primary_naics': "{'code': '513210', 'label': 'Software Publishers'}",
                       'is_public': True, 'employee_count': employees}, profile_id)
            for profile_id, employees in enumerate((1000, 1001, None, float('nan')), 1)
        ]
        result = qualify(profiles, query, 10)
        self.assertEqual([item['profile_id'] for item in result['qualified']], [2])
        self.assertEqual([item['profile_id'] for item in result['needs_review']], [3, 4])

    def test_supplier_and_buyer_are_different(self):
        manufacturer = normalize({'core_offerings': ['Cosmetic Packaging Manufacturing']}, 1)
        cosmetics_brand = normalize({'core_offerings': ['Cosmetic Products Manufacturing'],
                                     'description': 'The cosmetics brand buys packaging from outside suppliers.',
                                     'target_markets': ['Cosmetics']}, 2)
        query = parse_query('Companies supplying packaging for cosmetics brands')
        result = qualify([manufacturer, cosmetics_brand], query, 10)
        self.assertEqual([item['profile_id'] for item in result['qualified']], [1])
        hybrid = qualify([manufacturer, cosmetics_brand], query, 10, {1: .65, 2: .92}, 2)
        self.assertEqual([item['profile_id'] for item in hybrid['qualified']], [1])
        self.assertEqual(hybrid['needs_review'], [])

    def test_platform_use_requires_named_platform(self):
        merchant = normalize({'business_model': ['E-commerce'],
                              'description': 'Our online store is powered by Shopify.'}, 1)
        unverified = normalize({'business_model': ['E-commerce'],
                                'description': 'We operate an e-commerce platform.'}, 2)
        vendor = normalize({'target_markets': ['E-commerce'],
                            'core_offerings': ['Shopify integration services']}, 3)
        query = parse_query('E-commerce companies using Shopify or similar platforms')
        result = qualify([merchant, unverified, vendor], query, 10)
        self.assertEqual([item['profile_id'] for item in result['qualified']], [1])
        self.assertEqual([item['profile_id'] for item in result['needs_review']], [2, 3])

    def test_fintech_growth_requires_metric_and_period(self):
        query = parse_query('Fast-growing fintech companies competing with traditional banks in Europe')
        companies = [
            normalize({'address': {'country_code': 'FR'},
                       'core_offerings': ['Digital Banking App', 'Mobile Banking Services'],
                       'description': description}, profile_id)
            for profile_id, description in enumerate(
                ('Revenue grew 20% year over year.', 'Revenue grew 20%.',
                 'Revenue grew 19% year over year.', 'The company is growing rapidly.'), 1)
        ]
        result = qualify(companies, query, 10)
        self.assertEqual([item['profile_id'] for item in result['qualified']], [1])
        self.assertEqual({item['profile_id'] for item in result['needs_review']}, {2, 3, 4})

    def test_shared_domain_deduplication_is_conservative(self):
        query = parse_query('Logistics companies in Romania')
        profiles = [normalize({'address': {'country_code': 'RO'},
                               'website': domain, 'operational_name': name,
                               'core_offerings': ['Freight forwarding services']}, pid)
                    for pid, domain, name in (
                        (1, 'example.com', 'Company A'), (2, 'https://www.example.com', 'company a'),
                        (3, 'example.com', 'Company B'))]
        result = qualify(profiles, query, 1)
        self.assertEqual(result['qualified_count'], 2)
        self.assertEqual([item['profile_id'] for item in result['qualified']], [1])

    def test_cosine_and_judged_metric(self):
        companies = [normalize({'core_offerings': ['freight logistics']}, 1),
                     normalize({'core_offerings': ['software services']}, 2)]
        ranking = Tfidf(companies).rank('freight logistics')
        self.assertEqual(ranking, [1])
        self.assertEqual(ranking_metrics(ranking, {1: 2, 2: 0})['judged_only_ndcg_at_5'], 1)

    @unittest.skipUnless(DATA.exists(), 'Challenge data is available separately')
    def test_challenge_dataset(self):
        companies = list(load_companies(DATA))
        self.assertEqual(len(companies), 477)
        self.assertEqual(sum(company.country is not None for company in companies), 477)
        for query in queries_from(ROOT / 'queries.txt'):
            with self.subTest(query=query):
                intent = parse_query(query)
                result = qualify(companies, intent, 5)
                self.assertEqual(result['profiles_scanned'], 477)
                self.assertGreater(result['qualified_count'] + result['needs_review_count'], 0)
                for entry in result['qualified']:
                    self.assertFalse(entry['review_reasons'])
                    self.assertTrue(all(c['status'] == 'supported' for c in entry['criteria']))


if __name__ == '__main__':
    unittest.main()
