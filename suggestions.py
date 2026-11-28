"""Offer parser-validated search wording without changing the submitted query."""
import re
from dataclasses import replace

from intent import LOCATIONS, UnsupportedQuery, normalize_query, parse_query


STORE_NAMES = ('Online stores', 'E-commerce shops', 'Online retailers')
STORE_TOPICS = {'online_stores', 'shopify', 'commerce'}
COUNTRY_LABELS = {'us': 'United States', 'gb': 'United Kingdom'}
ANCHORS = {
    'online_stores': r'\b(?:e-?comm?(?:erce)?|shopify|online (?:shops?|stores?|retail\w*)|stores)\b',
    'commerce': r'\b(?:shopify|online stores?|e-?commerce)\b',
    'logistics': r'\b(?:logistics?|freight|forwarders?)\b',
    'software': r'\b(?:software|publishers?)\b',
    'food': r'\b(?:food|beverages?|drinks)\b',
    'packaging': r'\b(?:packaging|packaging suppliers?)\b',
    'construction': r'\b(?:construction|contractors?)\b',
    'pharma': r'\b(?:pharma\w*|drug manufacturers?)\b',
    'hr_saas': r'\b(?:hr|human resources|payroll)\b',
    'clean_energy': r'\b(?:clean energy|renewable energy|energy startups?)\b',
    'fintech': r'\b(?:fintech|neobanks?|banking)\b',
    'renewables': r'\b(?:renewable energy|wind turbines?|solar equipment)\b',
    'battery': r'\b(?:batter(?:y|ies)|cathodes?|anodes?)\b',
}


KNOWN_PLACES = '|'.join(sorted((place for place in LOCATIONS if len(place) > 2), key=len, reverse=True))
LOCATION_MENTION = re.compile(rf'\b(?:in|from|based in) (?:the )?({KNOWN_PLACES}|us|uk)\b')


def parse_or_none(query):
    try:
        return parse_query(query)
    except UnsupportedQuery:
        return None


def store_phrases(intent):
    location = ''
    if intent.countries:
        country = next(name for name, codes in LOCATIONS.items()
                       if frozenset(codes.split()) == intent.countries)
        location = ' in ' + COUNTRY_LABELS.get(LOCATIONS[country], country.title())
    platform = {
        'online_stores': '', 'shopify': ' using Shopify',
        'commerce': ' using Shopify or similar platforms',
    }[intent.topic]
    headcount = ''
    if intent.numbers:
        condition = intent.numbers[0]
        comparator = 'more than' if condition.operator == '>' else 'fewer than'
        headcount = f' with {comparator} {condition.value:,} employees'
    return [name + location + platform + headcount for name in STORE_NAMES]


def equivalent_phrases(query, intent):
    if intent.topic in STORE_TOPICS:
        return store_phrases(intent)
    # Preserve role language for legacy queries, even when their policy IDs coincide.
    normalized = normalize_query(query)
    core = normalized[:1].upper() + normalized[1:]
    return [core, 'Find ' + normalized, 'Show me ' + normalized,
            'List ' + normalized]


def suggestion(query, kind, explanation=None):
    return {'query': query, 'kind': kind, 'explanation': explanation}


def suggest(query, examples, index=None):
    if len(query.strip()) < 3:
        return []
    parsed = parse_or_none(query)
    alternatives = []
    broader = []
    if parsed is not None:
        alternatives = [suggestion(phrase, 'reformulation')
                        for phrase in equivalent_phrases(query, parsed)
                        if parse_or_none(phrase) == parsed]
        if parsed.topic in {'shopify', 'commerce'}:
            relaxed = replace(parsed, topic='online_stores')
            broader = [suggestion(store_phrases(relaxed)[0], 'broader',
                                  ('Without the Shopify requirement.' if parsed.topic == 'shopify' else
                                   'Without the commerce platform requirement.'))]
    else:
        words = query.rstrip('?! .').split()
        for end in range(len(words) - 1, 0, -1):
            prefix = ' '.join(words[:end])
            interpreted = parse_or_none(prefix)
            if interpreted is not None:
                dropped = ' '.join(words[end:])
                broader = [suggestion(phrase, 'broader', f'Unverified text omitted: “{dropped}”.')
                           for phrase in equivalent_phrases(prefix, interpreted)
                           if parse_or_none(phrase) == interpreted]
                break
        if not broader:
            normalized_query = normalize_query(query)
            specified_places = {frozenset(LOCATIONS[place].split())
                                for place in LOCATION_MENTION.findall(normalized_query)}
            seeds = ['Online stores', 'Online shops', 'Online retailers',
                     'Packaging suppliers for cosmetics brands', *examples]
            for seed in seeds:
                intent = parse_or_none(seed)
                anchor = ANCHORS.get(intent.topic) if intent else None
                if (anchor and re.search(anchor, normalized_query)
                        and (not specified_places or specified_places == {intent.countries})):
                    broader.append(suggestion(seed, 'broader',
                                              f'Only the topic was recognized in “{query.strip()}”. Check the criteria before searching.'))

    candidates = []
    normalized = {query.strip().casefold().rstrip('.?!')}
    for option in alternatives + broader:
        text = option['query']
        key = text.casefold().rstrip('.?!')
        if key not in normalized and len(text) <= 300:
            normalized.add(key)
            candidates.append(option)
    if not candidates:
        return []
    if index is not None:
        vectors = index.embed_queries([query, *(option['query'] for option in candidates)])
        ranked = sorted(zip(vectors[1:] @ vectors[0], candidates), key=lambda item: -item[0])
        candidates = [option for _, option in ranked]
    reformulations = [option for option in candidates if option['kind'] == 'reformulation']
    general = [option for option in candidates if option['kind'] == 'broader']
    if reformulations and general:
        return reformulations[:2] + general[:1]
    return candidates[:3]
