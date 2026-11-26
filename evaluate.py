"""Compare evidence-based ranking against a local TF-IDF cosine baseline."""

import argparse
import csv
import json
import math
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from time import perf_counter

from catalog import load_companies
from intent import parse_query
from solution import qualify, queries_from
from semantic import DenseIndex, dense_ranking


STOPWORDS = set('a an and are as at be by for from in is of on or that the to using with'.split())


def tokens(text):
    return (token for token in re.findall(r'[a-z0-9]+', text.casefold())
            if token not in STOPWORDS)


class Tfidf:
    def __init__(self, companies):
        counts = {}
        frequencies = Counter()
        self.companies = {company.id: company for company in companies}
        for company in companies:
            text = ' '.join(filter(None, (company.name, company.country,
                                         *(item for group in company.fields.values() for item in group))))
            count = Counter(tokens(text))
            frequencies.update(count.keys())
            counts[company.id] = count
        self.idf = {word: math.log((1 + len(counts)) / (1 + n)) + 1 for word, n in frequencies.items()}
        self.postings = defaultdict(list)
        for profile_id, count in counts.items():
            for word, weight in self.vector(count).items():
                self.postings[word].append((profile_id, weight))

    def vector(self, counts):
        weights = {word: (1 + math.log(n)) * self.idf[word]
                   for word, n in counts.items() if word in self.idf}
        norm = math.sqrt(sum(weight**2 for weight in weights.values()))
        return {word: weight / norm for word, weight in weights.items()}

    def rank(self, query):
        scores = defaultdict(float)
        for word, weight in self.vector(Counter(tokens(query))).items():
            for profile_id, company_weight in self.postings[word]:
                scores[profile_id] += weight * company_weight
        seen = set()
        ranking = []
        for profile_id in sorted(scores, key=lambda item: (-scores[item], item)):
            key = self.companies[profile_id].entity_key
            if key not in seen:
                seen.add(key)
                ranking.append(profile_id)
        return ranking


def judgments(path):
    ratings = defaultdict(dict)
    with path.open(encoding='utf-8-sig', newline='') as stream:
        for row in csv.DictReader(stream):
            profile_id, grade = int(row['profile_id']), int(row['grade'])
            if grade not in {0, 1, 2} or profile_id in ratings[row['topic']]:
                raise ValueError(f'Invalid or duplicate judgment: {row}')
            ratings[row['topic']][profile_id] = grade
    return ratings


def dcg(grades):
    return sum((2**grade - 1) / math.log2(position + 2) for position, grade in enumerate(grades))


def ranking_metrics(ranking, labels, k=5):
    top = ranking[:k]
    ranked_judgments = [labels[profile_id] for profile_id in ranking if profile_id in labels]
    ideal = dcg(sorted(labels.values(), reverse=True)[:k])
    return {
        'judged_in_top_5': sum(profile_id in labels for profile_id in top),
        'top_5_ids': top,
        'judged_only_ndcg_at_5': round(dcg(ranked_judgments[:k]) / ideal, 4) if ideal else None,
    }


def evaluate(companies, queries, labels, repetitions, candidate_limit=100):
    start = perf_counter()
    index = DenseIndex(companies)
    initialization_ms = (perf_counter() - start) * 1_000
    tfidf = Tfidf(companies)
    modes = ('tfidf', 'dense', 'rules', 'hybrid')
    times = {mode: [] for mode in modes}
    results = []

    def profile_ids(result):
        return [item['profile_id'] for item in result['qualified'] + result['needs_review']]

    for query in queries:
        intent = parse_query(query)
        for _ in range(repetitions):
            start = perf_counter()
            lexical = tfidf.rank(query)
            times['tfidf'].append((perf_counter() - start) * 1_000)
            start = perf_counter()
            dense = dense_ranking(companies, index.scores(query))
            times['dense'].append((perf_counter() - start) * 1_000)
            start = perf_counter()
            rules = qualify(companies, intent, limit=len(companies))
            times['rules'].append((perf_counter() - start) * 1_000)
            start = perf_counter()
            hybrid = qualify(companies, intent, len(companies), index.scores(query), candidate_limit)
            times['hybrid'].append((perf_counter() - start) * 1_000)

        topic_labels = labels.get(intent.topic, {})
        rankings = dict(zip(modes, (lexical, dense, profile_ids(rules), profile_ids(hybrid))))
        positives = {profile_id for profile_id, grade in topic_labels.items() if grade == 2}
        rules_qualified = {profile['profile_id'] for profile in rules['qualified']}
        hybrid_qualified = {profile['profile_id'] for profile in hybrid['qualified']}
        results.append({
            'topic': intent.topic,
            'judgments': len(topic_labels),
            'qualified': hybrid['qualified_count'],
            'needs_review': hybrid['needs_review_count'],
            'retrieval': hybrid['retrieval'],
            'judged_qualified_ids_lost_after_shortlisting': sorted(
                positives & (rules_qualified - hybrid_qualified)
            ),
            **{mode: ranking_metrics(rankings[mode], topic_labels) for mode in modes},
        })

    def macro_average(system):
        scores = [row[system]['judged_only_ndcg_at_5'] for row in results
                  if row[system]['judged_only_ndcg_at_5'] is not None]
        return round(statistics.mean(scores), 4) if scores else None

    return {
        'profiles': len(companies),
        'labeled_pairs': sum(row['judgments'] for row in results),
        'median_query_ms_loaded_catalog': {
            mode: round(statistics.median(samples), 3) for mode, samples in times.items()
        },
        'semantic_index_initialization_ms': round(initialization_ms, 3),
        'candidate_limit': candidate_limit,
        'repetitions_per_query': repetitions,
        'macro_judged_only_ndcg_at_5': {name: macro_average(name) for name in modes},
        'queries': results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=Path(__file__).with_name('companies.jsonl'))
    parser.add_argument('--queries', type=Path, default=Path(__file__).with_name('queries.txt'))
    parser.add_argument('--labels', type=Path, default=Path(__file__).with_name('judgments.csv'))
    parser.add_argument('--repetitions', type=int, default=5)
    parser.add_argument('--candidate-limit', type=int, default=100)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.repetitions < 1 or args.candidate_limit < 1:
        parser.error('--repetitions and --candidate-limit must be positive')
    try:
        queries = queries_from(args.queries)
        if not queries:
            raise ValueError('At least one query is required')
        report = evaluate(list(load_companies(args.data)), queries, judgments(args.labels),
                          args.repetitions, args.candidate_limit)
        content = json.dumps(report, indent=2) + '\n'
        if args.output:
            args.output.write_text(content, encoding='utf-8')
        else:
            print(content, end='')
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
