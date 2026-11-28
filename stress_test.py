"""Probe novel query wording, role confusion, and the shortlist recall trade-off."""

import argparse
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from catalog import load_companies, normalize
from evaluate import judgments
from intent import UnsupportedQuery, parse_query
from semantic import DenseIndex, dense_ranking
from solution import qualify, queries_from


ROOT = Path(__file__).resolve().parent

# These examples use the challenge policies on previously unused wording.
# The final two include explicit constraints outside the current grammar.
PARAPHRASES = (
    ('Find me packaging vendors for skincare brands', 'packaging'),
    ('Show me freight providers in Romania', 'logistics'),
    ('Listed software firms with over 1000 employees', 'software'),
    ('Please list construction firms in the USA with annual revenue over $50m', 'construction'),
    ('We need renewable energy equipment makers in Scandinavia', 'renewables'),
    ('Who makes food and drinks in France?', 'food'),
    ('Which firms help cosmetics brands source their packaging?', 'packaging'),
    ('Online stores in Romania with purple logos', 'online_stores'),
    ('Logistics companies in Germany and Romania', 'logistics'),
)

# Expectations are specified independently of engine output.
PROBES = (
    ('Find me packaging vendors for skincare brands', (
        ('Bottle maker', {'core_offerings': ['Cosmetic glass bottle manufacturing'],
                         'target_markets': ['Cosmetics']}, 'qualified'),
        ('Skincare label', {'description': 'Our cosmetics brand buys packaging from outside suppliers.',
                            'core_offerings': ['Cosmetic product manufacturing']}, 'excluded'),
        ('Packaging distributor', {'core_offerings': ['Cosmetics packaging distribution'],
                                   'target_markets': ['Beauty']}, 'qualified'),
    )),
    ('Listed software firms with over 1000 employees', (
        ('Large publisher', {'primary_naics': {'label': 'Software Publishers'},
                             'is_public': True, 'employee_count': 1001}, 'qualified'),
        ('At threshold', {'core_offerings': ['Software development services'],
                          'is_public': True, 'employee_count': 1000}, 'excluded'),
        ('Missing count', {'core_offerings': ['Software development services'],
                           'is_public': True}, 'needs_review'),
    )),
    ('Ecommerce businesses running on Shopify', (
        ('Online merchant', {'business_model': ['E-commerce'],
                             'description': 'Our online store is powered by Shopify.'}, 'qualified'),
        ('Unverified stack', {'business_model': ['E-commerce'],
                              'description': 'We operate an e-commerce platform.'}, 'needs_review'),
        ('Integration vendor', {'core_offerings': ['Shopify integration services'],
                                'target_markets': ['E-commerce']}, 'needs_review'),
    )),
)


def wording_checks(companies, index, labels):
    report = []
    for query, topic in PARAPHRASES:
        try:
            intent = parse_query(query)
        except UnsupportedQuery:
            report.append({'query': query, 'expected_topic': topic, 'status': 'unsupported'})
            continue
        result = qualify(companies, intent, len(companies), index.scores(query))
        positives = {i for i, grade in labels[topic].items() if grade == 2}
        found = {row['profile_id'] for row in result['qualified']}
        report.append({
            'query': query, 'expected_topic': topic, 'parsed_topic': intent.topic,
            'status': 'matched' if intent.topic == topic else 'wrong_topic',
            'qualified': len(found), 'known_positives_qualified': len(found & positives),
            'known_positives': len(positives),
        })
    return report


def role_checks():
    groups = []
    profile_id = 0
    for query, examples in PROBES:
        profiles, expected = [], {}
        for name, record, status in examples:
            profile_id += 1
            profiles.append(normalize({'operational_name': name, **record}, profile_id))
            expected[profile_id] = status
        groups.append((query, profiles, expected))
    index = DenseIndex([company for _, profiles, _ in groups for company in profiles])
    report = []
    for query, profiles, expected in groups:
        scores = index.scores(query)
        result = qualify(profiles, parse_query(query), len(profiles), scores)
        status = {row['profile_id']: group
                  for group in ('qualified', 'needs_review') for row in result[group]}
        report.append({
            'query': query,
            'dense_order': dense_ranking(profiles, scores),
            'profiles': [{'id': c.id, 'name': c.name, 'expected': expected[c.id],
                          'actual': status.get(c.id, 'excluded')} for c in profiles],
        })
    return report


def shortlist_checks(companies, index, queries, labels, repetitions):
    sizes = (25, 50, 100)
    by_size = {size: [] for size in sizes}
    for query in queries:
        intent = parse_query(query)
        scores = index.scores(query)
        exhaustive = qualify(companies, intent, len(companies))
        reference = {row['profile_id'] for row in exhaustive['qualified']}
        judged = {profile_id for profile_id, grade in labels[intent.topic].items() if grade == 2}
        for size in sizes:
            times = []
            for _ in range(repetitions):
                start = perf_counter()
                result = qualify(companies, intent, len(companies), scores, size)
                times.append((perf_counter() - start) * 1000)
            retained = {row['profile_id'] for row in result['qualified']}
            by_size[size].append({
                'topic': intent.topic,
                'checked': result['retrieval']['shortlisted_profiles'],
                'exhaustive_qualified': len(reference),
                'exhaustive_qualified_retained': len(reference & retained),
                'judged_qualified': len(reference & judged),
                'judged_qualified_retained': len(reference & retained & judged),
                'median_post_embedding_ms': round(median(times), 3),
            })

    def total(items, key):
        return sum(item[key] for item in items)

    return [{
        'candidate_limit': size,
        'total_candidates_checked': total(items, 'checked'),
        'exhaustive_qualified': total(items, 'exhaustive_qualified'),
        'exhaustive_qualified_retained': total(items, 'exhaustive_qualified_retained'),
        'judged_qualified': total(items, 'judged_qualified'),
        'judged_qualified_retained': total(items, 'judged_qualified_retained'),
        'median_of_query_medians_post_embedding_ms': round(
            median(item['median_post_embedding_ms'] for item in items), 3),
        'queries': items,
    } for size, items in by_size.items()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=ROOT / 'companies.jsonl')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.output and args.output.resolve() == args.data.resolve():
        parser.error('--output must differ from the company dataset')
    companies = list(load_companies(args.data))
    index = DenseIndex(companies)
    probes = role_checks()
    report = {
        'profiles': len(companies),
        'paraphrases': wording_checks(companies, index, judgments(ROOT / 'judgments.csv')),
        'controlled_role_probes': probes,
        'shortlist': shortlist_checks(companies, index, queries_from(ROOT / 'queries.txt'),
                                      judgments(ROOT / 'judgments.csv'), repetitions=10),
    }
    content = json.dumps(report, indent=2) + '\n'
    if args.output:
        args.output.write_text(content, encoding='utf-8')
    else:
        print(content, end='')


if __name__ == '__main__':
    main()
