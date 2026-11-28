"""Compile supported English query forms into explicit criteria."""

import re
from dataclasses import dataclass


class UnsupportedQuery(ValueError):
    pass


@dataclass(frozen=True)
class NumericFilter:
    field: str
    operator: str
    value: int


@dataclass(frozen=True)
class Intent:
    topic: str
    countries: frozenset[str] = frozenset()
    numbers: tuple[NumericFilter, ...] = ()
    public: bool | None = None


LOCATIONS = {
    'romania': 'ro', 'germany': 'de', 'france': 'fr', 'switzerland': 'ch',
    'united states': 'us', 'usa': 'us', 'us': 'us', 'united kingdom': 'gb',
    'uk': 'gb', 'canada': 'ca', 'china': 'cn', 'india': 'in', 'australia': 'au',
    'spain': 'es', 'italy': 'it', 'poland': 'pl', 'netherlands': 'nl',
    'norway': 'no', 'sweden': 'se', 'denmark': 'dk', 'finland': 'fi',
    'iceland': 'is', 'austria': 'at', 'belgium': 'be', 'ireland': 'ie',
    'luxembourg': 'lu', 'portugal': 'pt', 'greece': 'gr', 'croatia': 'hr',
    'lithuania': 'lt', 'ukraine': 'ua', 'singapore': 'sg', 'japan': 'jp',
    'south korea': 'kr', 'new zealand': 'nz', 'brazil': 'br', 'chile': 'cl',
    'indonesia': 'id', 'vietnam': 'vn', 'taiwan': 'tw', 'hong kong': 'hk',
    'turkey': 'tr', 'russia': 'ru', 'argentina': 'ar', 'kuwait': 'kw', 'egypt': 'eg',
    'scandinavia': 'dk no se',
    'nordics': 'dk fi is no se', 'nordic countries': 'dk fi is no se',
    'europe': 'ad al at ba be bg by ch cy cz de dk ee es fi fr gb gr hr hu ie is it '
              'li lt lu lv mc md me mk mt nl no pl pt ro rs ru se si sk sm ua va xk',
}
AMOUNT = r'(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)'
PLACE = r'(?P<place>[a-z][a-z ]*)'
ABOVE = r'(?:over|more than|greater than)'
BELOW = r'(?:under|fewer than|less than)'

MERCHANT = r'(?:e-?comm?(?:erce)? (?:stores|shops|retailers|companies|businesses)|online (?:stores|shops|retailers)|stores)'
MERCHANT_HEAD = re.compile(rf'(?P<merchant>{MERCHANT})(?= |$)')
MERCHANT_CLAUSE = re.compile(
    rf'(?:in (?:the )?(?P<country>{"|".join(sorted(LOCATIONS, key=len, reverse=True))})'
    rf'|(?:with )?(?:(?P<over>{ABOVE})|(?P<under>{BELOW})) (?P<count>{AMOUNT}) employees'
    r'|(?:using|running on) (?P<shopify>shopify)(?P<similar> or (?:similar|comparable) platforms)?)'
    r'(?= |$)'
)


def normalize_query(query: str) -> str:
    normalized = ' '.join(query.casefold().replace('–', '-').replace('’', "'").split()).rstrip('.?!')
    return re.sub(r"^(?:please )?(?:find(?: me)?|show me|list|i need|i'm looking for|we need) ", '', normalized)


def merchant_intent(query: str) -> Intent | None:
    head = MERCHANT_HEAD.match(query)
    if head is None:
        return None
    remaining = query[head.end():].lstrip()
    countries = frozenset()
    filters = ()
    topic = 'online_stores'
    while remaining:
        clause = MERCHANT_CLAUSE.match(remaining)
        if clause is None:
            raise UnsupportedQuery(f'Unverified requirement: {remaining}')
        if clause['country'] and not countries:
            countries = frozenset(LOCATIONS[clause['country']].split())
        elif clause['count'] and not filters:
            filters = (NumericFilter('employee_count', '>' if clause['over'] else '<',
                                     int(clause['count'].replace(',', ''))),)
        elif clause['shopify'] and topic == 'online_stores':
            topic = 'commerce' if clause['similar'] else 'shopify'
        else:
            raise UnsupportedQuery(f'Repeated requirement: {clause[0]}')
        tail = remaining[clause.end():].lstrip()
        remaining = tail.removeprefix('and ') if tail.startswith('and ') else tail
        if tail == 'and':
            raise UnsupportedQuery('Expected a requirement after and.')
    if head['merchant'] == 'stores' and topic == 'online_stores':
        raise UnsupportedQuery('Specify online stores or a named commerce platform.')
    return Intent(topic, countries, filters)


# A complete match prevents a supported clause from silently swallowing an
# additional constraint. Each form may be combined with the locations/numbers it accepts.
FORMS = tuple((topic, re.compile(pattern)) for topic, pattern in (
    ('logistics', rf'(?:logistics?|freight|freight forwarding) (?:companies|firms|providers) in {PLACE}'),
    ('software', rf'(?:public(?:ly traded)?|listed) software (?:companies|firms) with {ABOVE} (?P<employees_over>{AMOUNT}) employees'),
    ('food', rf'food and (?:beverage|drinks) (?:manufacturers|producers) in {PLACE}'),
    ('food', rf'who (?:makes|manufactures|produces) food and (?:drinks|beverages) in {PLACE}'),
    ('packaging', r'(?:companies (?:that (?:could |can )?supply|supplying)|suppliers of) packaging(?: materials)? for (?:a )?(?:(?:direct-to-consumer|dtc) )?(?:cosmetics?|beauty|skincare) (?:brands?|companies)'),
    ('packaging', r'packaging(?: materials)? (?:suppliers|manufacturers|vendors) for (?:a )?(?:(?:direct-to-consumer|dtc) )?(?:cosmetics?|beauty|skincare) (?:brands?|companies)'),
    ('packaging', r'(?:which|what) (?:firms|companies) help (?:cosmetics?|beauty|skincare) brands source (?:their )?packaging'),
    ('construction', rf'construction (?:companies|firms) in {PLACE} with (?:annual )?revenue {ABOVE} (?:usd )?\$?(?P<revenue>{AMOUNT})(?: ?(?P<scale>million|billion|m|b))?(?: usd)?'),
    ('pharma', rf'(?:pharmaceutical|pharma) (?:companies|firms) in {PLACE}'),
    ('hr_saas', rf'b2b saas (?:companies|firms) (?:providing|offering) hr (?:solutions|software) in {PLACE}'),
    ('clean_energy', rf'clean energy (?:startups|start-ups) founded after (?P<year>[0-9]{{4}}) with {BELOW} (?P<employees_under>{AMOUNT}) employees'),
    ('fintech', rf'fast[- ]growing fintech (?:companies|firms) competing with (?:traditional|incumbent) banks in {PLACE}'),
    ('renewables', rf'renewable energy equipment (?:manufacturers|makers) in {PLACE}'),
    ('battery', r'(?:companies that (?:manufacture or supply|manufacture|supply)|(?:manufacturers|suppliers) of) (?:critical )?components for (?:electric vehicle|ev) battery production'),
))


def parse_query(query: str) -> Intent:
    normalized = normalize_query(query)
    merchant = merchant_intent(normalized)
    if merchant is not None:
        return merchant
    for topic, pattern in FORMS:
        match = pattern.fullmatch(normalized)
        if match is None:
            continue
        parts = match.groupdict()
        place = parts.get('place', '').removeprefix('the ').strip()
        if place and place not in LOCATIONS:
            raise UnsupportedQuery(f'Unsupported location: {place}')
        countries = frozenset(LOCATIONS.get(place, '').split())
        filters = []
        for slot, field, operator in (
            ('employees_over', 'employee_count', '>'),
            ('employees_under', 'employee_count', '<'),
            ('year', 'year_founded', '>'),
            ('revenue', 'revenue', '>'),
        ):
            if parts.get(slot):
                value = int(parts[slot].replace(',', ''))
                scale = parts.get('scale') or ''
                if slot == 'revenue' and scale:
                    value *= 10**6 if scale in {'m', 'million'} else 10**9
                filters.append(NumericFilter(field, operator, value))
        if topic == 'battery':
            if normalized.startswith(('companies that manufacture components', 'companies that manufacture critical', 'manufacturers of')):
                topic = 'battery_manufacturer'
            elif normalized.startswith(('companies that supply', 'suppliers of')):
                topic = 'battery_supplier'
        return Intent(topic, countries, tuple(filters), True if topic == 'software' else None)
    raise UnsupportedQuery('Unsupported query. See queries.txt for supported forms.')
