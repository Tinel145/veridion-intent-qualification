"""Run evidence-based intent qualification on a company JSONL catalog."""

import argparse
import dataclasses
import json
import math
import operator
import re
import sys
from pathlib import Path

from catalog import load_companies
from criteria import POLICIES
from intent import parse_query


COMPARISONS = {'>': operator.gt, '<': operator.lt}
FIELD_LABELS = {
    'offering': 'Core offering', 'description': 'Description',
    'industry': 'Primary NAICS', 'secondary_industry': 'Secondary NAICS',
    'market': 'Target market', 'model': 'Business model',
}
NEGATION = re.compile(r"\b(?:does not|do not|never|no longer|without)\b[^.!?;]{0,28}$", re.I)


def structured_checks(company, intent):
    evidence = []
    unknowns = []
    if intent.countries:
        if company.country is None:
            unknowns.append('Primary address country is missing')
        elif company.country not in intent.countries:
            return None
        else:
            evidence.append(f'Primary address country: {company.country.upper()}')
    if intent.public is not None:
        if company.public is None:
            unknowns.append('Listing status is missing')
        elif company.public != intent.public:
            return None
        else:
            evidence.append('Publicly traded')
    for condition in intent.numbers:
        value = company.numbers.get(condition.field)
        minimum = 1 if condition.field == 'year_founded' else 0
        if type(value) not in (int, float) or not math.isfinite(value) or value < minimum:
            unknowns.append(f'{condition.field} is missing or invalid')
        elif not COMPARISONS[condition.operator](value, condition.value):
            return None
        else:
            evidence.append(f'{condition.field}: {value:g} ({condition.operator} {condition.value:,})')
    return evidence, unknowns


def evidence_for(company, rule):
    """Return the strongest two independent fields that support a criterion."""
    found = []
    for strength, fields in ((2, rule.strong_fields), (1, rule.weak_fields)):
        if 'industry' in rule.strong_fields or 'industry' in rule.weak_fields:
            if strength == 1:
                fields = (*fields, 'secondary_industry')
        pattern = (rule.direct_pattern or rule.pattern) if strength == 2 else rule.pattern
        for field in fields:
            if any(hit[1] == field for hit in found):
                continue
            for snippet in company.fields[field]:
                match = next((hit for hit in pattern.finditer(snippet)
                              if not NEGATION.search(snippet[max(0, hit.start() - 36):hit.start()])), None)
                if match is not None:
                    quote = snippet[max(0, match.start() - 42):match.end() + 42].strip()
                    found.append((strength, field, quote))
                    break
    return found[:2]


def evaluate_company(company, intent, rules):
    checks = structured_checks(company, intent)
    if checks is None:
        return None
    structured, review = checks
    details = []
    strengths = []
    count_support = 0
    for rule in rules:
        hits = evidence_for(company, rule)
        strength = hits[0][0] if hits else 0
        strengths.append(strength)
        count_support += len(hits)
        details.append({
            'criterion': rule.label,
            'status': ('unverified', 'partial', 'supported')[strength],
            'evidence': [{'field': FIELD_LABELS[field], 'excerpt': quote} for _, field, quote in hits],
        })
        if strength < 2:
            review.append(f'{rule.label}: {("missing evidence", "partial evidence")[strength]}')

    if not strengths[0]:
        return None

    score = (sum(level == 2 for level in strengths), sum(strengths), count_support)
    return score, {
        'profile_id': company.id,
        'name': company.name,
        'website': company.website,
        'country': company.country,
        'structured_evidence': structured,
        'criteria': details,
        'review_reasons': review,
    }


def qualify(companies, intent, limit):
    rules = POLICIES[intent.topic]
    ranked = []
    scanned = 0
    for company in companies:
        scanned += 1
        decision = evaluate_company(company, intent, rules)
        if decision is not None:
            score, result = decision
            ranked.append((score, company, result))

    ranked.sort(key=lambda entry: (
        bool(entry[2]['review_reasons']), *(-value for value in entry[0]), entry[1].id,
    ))
    qualified = []
    review = []
    seen = set()
    for _, company, result in ranked:
        if company.entity_key in seen:
            continue
        seen.add(company.entity_key)
        (review if result['review_reasons'] else qualified).append(result)
    return {
        'intent': {
            'topic': intent.topic, 'countries': sorted(intent.countries),
            'public': intent.public,
            'numeric_filters': [dataclasses.asdict(rule) for rule in intent.numbers],
        },
        'profiles_scanned': scanned,
        'qualified_count': len(qualified), 'needs_review_count': len(review),
        'qualified': qualified[:limit], 'needs_review': review[:limit],
    }


def queries_from(path):
    return [line.strip() for line in path.read_text(encoding='utf-8-sig').splitlines()
            if line.strip() and not line.lstrip().startswith('#')]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=Path(__file__).with_name('companies.jsonl'))
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--query')
    source.add_argument('--queries', type=Path, help='UTF-8 file with one query per line')
    parser.add_argument('--limit', type=int, default=10, help='Maximum results in each group')
    parser.add_argument('--output', type=Path, help='Write JSON to this file')
    args = parser.parse_args()
    if args.limit < 1:
        parser.error('--limit must be at least 1')
    try:
        if args.output and args.output.resolve() == args.data.resolve():
            raise ValueError('--output must differ from the company dataset')
        queries = [args.query] if args.query is not None else queries_from(args.queries)
        if not queries:
            raise ValueError('At least one query is required')
        intents = [(query, parse_query(query)) for query in queries]
        companies = list(load_companies(args.data))
        results = [{'query': query, **qualify(companies, intent, args.limit)}
                   for query, intent in intents]
        output = results[0] if args.query is not None else results
        serialized = json.dumps(output, indent=2, ensure_ascii=False) + '\n'
        if args.output:
            args.output.write_text(serialized, encoding='utf-8')
        else:
            sys.stdout.reconfigure(encoding='utf-8')
            sys.stdout.write(serialized)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
