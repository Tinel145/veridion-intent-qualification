"""Run evidence-based intent qualification on a company JSONL catalog."""

import argparse
import dataclasses
import json
import math
import operator
import re
import sys
from heapq import nsmallest
from pathlib import Path

from catalog import load_companies
from criteria import POLICIES
from intent import UnsupportedQuery, parse_query
from semantic import MODEL, DenseIndex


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
        for field in fields:
            if any(hit[1] == field for hit in found):
                continue
            pattern = rule.pattern
            if strength == 2:
                if field == 'description' and rule.description_direct is not None:
                    pattern = rule.description_direct
                elif rule.direct_pattern is not None:
                    pattern = rule.direct_pattern
            snippets = company.fields[field]
            if field == 'model' and len(snippets) > 1:
                snippets = (*snippets, '; '.join(snippets))
            for snippet in snippets:
                match = next((hit for hit in pattern.finditer(snippet)
                              if not NEGATION.search(snippet[max(0, hit.start() - 36):hit.start()])), None)
                if match is not None:
                    quote = snippet[max(0, match.start() - 42):match.end() + 42].strip()
                    found.append((strength, field, quote))
                    break
    return found[:2]


def evaluate_company(company, rules, checks):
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


def qualify(companies, intent, limit, semantic_scores=None, candidate_limit=100, *, expand_if_empty=False):
    rules = POLICIES[intent.topic]
    eligible = [(company, checks) for company in companies
                if (checks := structured_checks(company, intent)) is not None]
    candidates = eligible
    if semantic_scores is not None:
        candidates = nsmallest(
            candidate_limit, eligible, key=lambda item: (-semantic_scores[item[0].id], item[0].id)
        )

    ranked = []

    def check_batch(batch):
        for company, checks in batch:
            decision = evaluate_company(company, rules, checks)
            if decision is not None:
                score, result = decision
                similarity = semantic_scores[company.id] if semantic_scores is not None else 0
                if semantic_scores is not None:
                    result['semantic_similarity'] = round(similarity, 4)
                ranked.append(((*score, similarity), company, result))

    check_batch(candidates)
    checked = len(candidates)
    if (expand_if_empty and checked < len(eligible)
            and not any(not entry[2]['review_reasons'] for entry in ranked)):
        shortlisted = {company.id for company, _ in candidates}
        check_batch(entry for entry in eligible if entry[0].id not in shortlisted)
        checked = len(eligible)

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
        'profiles_scanned': len(companies),
        'retrieval': {
            'mode': 'hybrid' if semantic_scores is not None else 'rules',
            'model': MODEL if semantic_scores is not None else None,
            'eligible_profiles': len(eligible),
            'shortlisted_profiles': len(candidates),
            'checked_profiles': checked,
        },
        'qualified_count': len(qualified), 'needs_review_count': len(review),
        'qualified': qualified[:limit], 'needs_review': review[:limit],
    }


class SearchEngine:
    def __init__(self, companies, mode='hybrid', candidate_limit=100):
        self.companies = companies
        self.index = DenseIndex(companies) if mode == 'hybrid' else None
        self.candidate_limit = candidate_limit

    def search(self, query, limit, intent=None):
        if intent is None:
            try:
                intent = parse_query(query)
            except UnsupportedQuery as error:
                return {
                    'status': 'unsupported',
                    'message': 'This query includes a requirement the system cannot verify.',
                    'unsupported_detail': str(error),
                    'intent': None, 'profiles_scanned': 0,
                    'retrieval': {'mode': 'unavailable', 'model': None, 'eligible_profiles': 0,
                                  'shortlisted_profiles': 0, 'checked_profiles': 0},
                    'qualified_count': 0, 'qualified': [],
                }
        scores = self.index.scores(query) if self.index is not None else None
        result = qualify(self.companies, intent, limit, scores, self.candidate_limit,
                         expand_if_empty=True)
        result.pop('needs_review')
        result.pop('needs_review_count')
        result['status'] = 'matched' if result['qualified_count'] else 'no_match'
        result['message'] = (None if result['qualified_count'] else
                             'No companies in this catalog could be verified against all your criteria.')
        return result


def queries_from(path):
    return [line.strip() for line in path.read_text(encoding='utf-8-sig').splitlines()
            if line.strip() and not line.lstrip().startswith('#')]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=Path(__file__).with_name('companies.jsonl'))
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--query')
    source.add_argument('--queries', type=Path, help='UTF-8 file with one query per line')
    parser.add_argument('--limit', type=int, default=10, help='Maximum qualified companies to return')
    parser.add_argument('--output', type=Path, help='Write JSON to this file')
    parser.add_argument('--mode', choices=('hybrid', 'rules'), default='hybrid')
    parser.add_argument('--candidate-limit', type=int, default=100)
    args = parser.parse_args()
    if args.limit < 1 or args.candidate_limit < 1:
        parser.error('--limit and --candidate-limit must be at least 1')
    try:
        if args.output and args.output.resolve() == args.data.resolve():
            raise ValueError('--output must differ from the company dataset')
        queries = [args.query] if args.query is not None else queries_from(args.queries)
        if not queries:
            raise ValueError('At least one query is required')
        companies = list(load_companies(args.data))
        engine = SearchEngine(companies, args.mode, args.candidate_limit)
        results = [{'query': query, **engine.search(query, args.limit)}
                   for query in queries]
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
