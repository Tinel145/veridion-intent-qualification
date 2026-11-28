import unittest
from pathlib import Path
from unittest.mock import Mock

from catalog import load_companies, normalize
from evaluate import Tfidf, ranking_metrics
from intent import UnsupportedQuery, parse_query
from solution import SearchEngine, qualify, queries_from
from suggestions import suggest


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
                                     'description': 'The cosmetics brand buys packaging from a packaging manufacturer.',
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

    def test_natural_queries_and_merchant_filters(self):
        self.assertEqual(parse_query('ecom stores'), parse_query('online shops'))
        self.assertEqual(parse_query('Who makes food and drinks in France?').topic, 'food')
        self.assertEqual(parse_query('Which firms help cosmetics brands source their packaging?').topic,
                         'packaging')
        query = 'Online stores in Romania using Shopify with more than 100 employees'
        profiles = [
            normalize({'address': {'country_code': country}, 'employee_count': count,
                       'description': description, 'business_model': model}, i)
            for i, (country, count, description, model) in enumerate((
                ('RO', 101, 'Our online store is powered by Shopify.', []),
                ('FR', 101, 'Our online store is powered by Shopify.', []),
                ('RO', 100, 'Our online store is powered by Shopify.', []),
                ('RO', None, 'Our online store is powered by Shopify.', []),
                ('RO', 101, 'Our online store is powered by WooCommerce.', []),
                ('RO', 101, 'We operate online stores for customers using Shopify.', ['E-commerce']),
                ('RO', 101, 'We operate an ecommerce technology platform.', ['E-commerce']),
                ('RO', 101, 'We operate an online shop.', []),
            ), 1)
        ]
        engine = SearchEngine(profiles, mode='rules')
        result = engine.search(query, 10)
        self.assertEqual(result['status'], 'matched')
        self.assertEqual([row['profile_id'] for row in result['qualified']], [1])
        stores = engine.search('ecom stores in Romania', 10)
        self.assertEqual({row['profile_id'] for row in stores['qualified']}, {1, 3, 4, 5, 8})

    def test_strict_search_expands_empty_shortlist_and_distinguishes_states(self):
        companies = [normalize({}, i) for i in range(1, 101)] + [
            normalize({'description': 'We operate an online store.'}, 101)
        ]
        engine = SearchEngine(companies, mode='rules')
        engine.index = Mock()
        engine.index.scores.return_value = {i: 1 / i for i in range(1, 102)}
        result = engine.search('ecom stores', 10)
        self.assertEqual(result['status'], 'matched')
        self.assertEqual([row['profile_id'] for row in result['qualified']], [101])
        self.assertEqual(result['retrieval']['shortlisted_profiles'], 100)
        self.assertEqual(result['retrieval']['checked_profiles'], 101)
        missing = engine.search('Online stores using Shopify', 10)
        self.assertEqual(missing['status'], 'no_match')
        self.assertEqual(missing['qualified'], [])
        self.assertIn('in this catalog', missing['message'])
        # Unknown constraints are preserved as a failure of interpretation.
        unsupported = engine.search('Online stores with purple logos', 10)
        self.assertEqual(unsupported['status'], 'unsupported')
        self.assertIn('purple logos', unsupported['unsupported_detail'])
        self.assertEqual(unsupported['qualified'], [])
        self.assertEqual(engine.index.scores.call_count, 2)

    def test_suggestions_preserve_criteria_or_explain_the_change(self):
        examples = queries_from(ROOT / 'queries.txt')
        query = 'ecom stores in Romania using Shopify with over 40 employees'
        intent = parse_query(query)
        options = suggest(query, examples)
        self.assertEqual(len(options), 3)
        for option in options[:2]:
            self.assertEqual(option['kind'], 'reformulation')
            self.assertEqual(parse_query(option['query']), intent)
        relaxed = parse_query(options[2]['query'])
        self.assertEqual(options[2]['kind'], 'broader')
        self.assertIn('Without the Shopify requirement', options[2]['explanation'])
        self.assertEqual((relaxed.countries, relaxed.numbers), (intent.countries, intent.numbers))
        self.assertEqual(relaxed.topic, 'online_stores')
        uncertain = suggest('ecom stores in Romania with purple logos', examples)
        self.assertTrue(uncertain)
        self.assertTrue(all(option['kind'] == 'broader' and
                            'purple logos' in option['explanation'] for option in uncertain))
        self.assertTrue(all(parse_query(option['query']).countries == {'ro'} for option in uncertain))
        self.assertFalse(suggest('a recipe for pancakes', examples))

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
