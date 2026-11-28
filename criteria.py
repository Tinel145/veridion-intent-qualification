"""Evidence policy for the supported company intents.

A criterion can have direct evidence, a clue worth reviewing, or no signal.
Every regex is scoped to the profile fields listed in its rule.
"""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    label: str
    pattern: re.Pattern
    strong_fields: tuple[str, ...]
    weak_fields: tuple[str, ...]
    direct_pattern: re.Pattern | None
    description_direct: re.Pattern | None


def rule(label, pattern, strong=('offering',), weak=('description', 'market'), direct=None, description_direct=None):
    return Rule(label, re.compile(pattern, re.IGNORECASE), strong, weak,
                re.compile(direct, re.IGNORECASE) if direct else None,
                re.compile(description_direct, re.IGNORECASE) if description_direct else None)


def nearby(first, second, distance=52):
    span = rf'[^.!?;]{{0,{distance}}}'
    return rf'(?:\b(?:{first})\b{span}\b(?:{second})\b|\b(?:{second})\b{span}\b(?:{first})\b)'


FREIGHT = r'freight forwarding|freight rail transport|road freight|cargo handling|customs brokerage|warehousing|parcel delivery|courier services|third.party logistics'
GENERAL_LOGISTICS = r'logistics services|logistics and storage services'
SOFTWARE = r'software (?:development|publishers?|products?|platforms?|services|solutions?)|saas'
MAKE = r'manufactur\w*|produc(?:e[sd]?|ing|tion|ers?)|fabricat\w*'
SUPPLY = r'suppl(?:y|ies|ier|iers|ying)|distribut\w*|wholesal\w*'
MAKE_OR_SUPPLY = rf'{MAKE}|{SUPPLY}'
FOOD = r'food|beverages?|dairy|cheese|chocolate|bakery|beer|wine|juice|cereals?|meals?|yog[hu]*rt|soft drinks?|bread|confectionery|bottled water'
PACK = r'packaging|airless pumps?|jars?|bottles?|cartons?|dispensers?|tubes?'
COSMETICS = r'cosmetic[s]?|beauty|skincare|skin care|personal care|makeup|fragrance'
HR = r'hr (?:software|platform|management|solution\w*|tech)|human resources? (?:software|platform|management)|payroll (?:software|platform|management)|hris|applicant tracking|workforce management (?:software|platform)'
ENERGY = r'renewable energy|clean energy|solar (?:energy|power|panels?|photovoltaic)|wind (?:energy|power|turbines?)|offshore wind|green hydrogen|electroly[sz]ers?|wave energy|tidal energy|geothermal energy|hydropower'
EQUIPMENT = r'wind turbines?|wind towers?|(?:wind|turbine) (?:gearboxes|generators|blades|foundations|control systems)|solar (?:panels?|modules?|inverters?)|photovoltaic (?:modules?|panels?)|electroly[sz]ers?|wave energy converters?'
FINTECH = r'fintech|neobank\w*|digital bank\w*|banking app\w*|mobile bank\w*|financial technolog\w*|(?:digital|online) payments?'
BANK = r'neobank\w*|challenger bank\w*|digital bank\w*|mobile bank\w*|retail bank\w*|banking app\w*|bank account\w*|checking account\w*|current account\w*|debit cards?|alternative[s]? to traditional banks'
GROWTH = r'fast.growing|rapid (?:growth|expansion)|grew [0-9]+%|(?:revenue|customer[s]?|user[s]?) growth of [0-9]+%|(?:revenue|user base|customer base) (?:doubled|tripled)'
COMMERCE = r'e-?commerce|online retail\w*|online store\w*|online shopping|online marketplace\w*'
PLATFORM = r'shopify(?: plus)?|woocommerce|bigcommerce|magento|adobe commerce|prestashop|salesforce commerce cloud|shopware|wix stores'
PLATFORM_USE = r'powered by|built on|runs? on|running on|uses|using|migrated to|launched on|hosted on'
BATTERY = r'cathode\w*|anode\w*|(?:battery|lithium.ion) electrolytes?|(?:battery|lithium.ion|cell) separators?|battery cell\w*|lithium (?:hydroxide|carbonate)|current collectors?|(?:battery|cell) foils?|(?:battery|cell) binders?|electrode materials?|(?:battery|cell) membranes?'
EV = r'electric (?:vehicle\w*|car\w*|mobility)|(?:ev|bev|phev)s?|automotive (?:batter\w*|industr\w*|market\w*|applications?|sector)'


POLICIES = {
    'logistics': (
        rule('Freight, storage or distribution services', rf'\b(?:{FREIGHT}|{GENERAL_LOGISTICS})\b',
             ('offering', 'industry'), ('offering', 'description'),
             direct=rf'\b(?:484[0-9]{{3}}|488[0-9]{{3}}|49[123][0-9]{{3}}|{FREIGHT})\b'),
    ),
    'software': (
        rule('Software products or development services', rf'\b(?:{SOFTWARE})\b',
             ('offering', 'industry', 'description'), ('offering', 'description'),
             direct=r'\b(?:software publishers?|software (?:product )?development (?:company|firm|provider)|'
                    r'(?:(?:ai.driven|custom|application|mobile|enterprise) )?software (?:product )?development|'
                    r'software.as.a.service|saas)\b'),
    ),
    'food': (
        rule('Food or beverage manufacturing', rf'{nearby(FOOD, MAKE)}|\b(?:311[0-9]*|3121[0-9]*)\b', ('offering', 'industry'), ('description',)),
    ),
    'packaging': (
        rule('Packaging production or supply', nearby(PACK, rf'{MAKE_OR_SUPPLY}|export\w*|solutions?|packaging materials'),
             ('offering', 'description'), ('industry',),
             description_direct=(
                 rf'^(?![^.!?;]*\b(?:buy\w*|purchas\w*|outsourc\w*|sources?)\b[^.!?;]*\b(?:{PACK})\b)'
                 rf'(?![^.!?;]*\b(?:{PACK})\b[^.!?;]*\b(?:purchased|bought|sourced) from\b)'
                 r'[^.!?;]*?(?:'
                 r'\b(?:is|are|operates as) (?:a|an) (?:[a-z-]+ ){0,2}packaging (?:company|supplier|manufacturer)\b|'
                 r'\b(?:manufactur(?:e[sd]?|ing)|produc(?:e[sd]?|ing)|suppl(?:y|ies|ying)|'
                 r'distribut(?:e[sd]?|ing)|provid(?:e[sd]?|ing)|offers?) '
                 r'(?:custom(?:ized)? |cosmetics? |glass |plastic |eco-friendly |beauty |'
                 r'protective |[a-z]+-based |a range of ){0,4}'
                 rf'(?:{PACK})\b|'
                 rf'{nearby(PACK, r"manufacturing|production|distribution|wholesale", 35)}'
                 r')'
             )),
        rule('Cosmetics or personal care application', rf'{nearby(PACK, COSMETICS, 70)}|\b(?:{COSMETICS})\b', ('offering', 'market'), ('description',)),
    ),
    'construction': (
        rule('Construction as a business activity', r'\b(?:23[0-9]{4}|(?:building|civil|commercial|residential|industrial|infrastructure|road|utility|general) construction|construction (?:services|contracting)|general contracting|design.build construction)\b', ('offering', 'industry'), ('description',)),
    ),
    'pharma': (
        rule('Pharmaceutical products or services', r'\b(?:3254[0-9]*|pharmaceutical (?:manufactur\w*|development|production|distribution|preparations?|products?|research)|drug (?:discovery|development|manufactur\w*)|((?:vaccine|therapeutic|biopharmaceutical) (?:manufactur\w*|development|production)))\b', ('offering', 'industry'), ('description',)),
    ),
    'hr_saas': (
        rule('HR solution', rf'\b(?:{HR})\b', ('offering', 'description'), ('market',)),
        rule('SaaS delivery', r'\b(?:saas|software.as.a.service|cloud.based (?:hr|human resources?|payroll|workforce)|hr software subscription)\b', ('model', 'offering', 'description'), ()),
        rule('B2B customers', r'\bb2b\b|business.to.business|\b(?:employers|enterprise customers|business clients)\b', ('model', 'market', 'description'), ()),
    ),
    'clean_energy': (
        rule('Clean energy activity', rf'\b(?:{ENERGY})\b', ('offering', 'industry'), ('description', 'market')),
    ),
    'fintech': (
        rule('Fintech activity', rf'\b(?:{FINTECH})\b', ('offering', 'industry', 'description'), ('market',)),
        rule('Banking substitute or competing service', rf'\b(?:{BANK})\b', ('offering',), ('description',)),
        rule('Growth evidence', rf'\b(?:{GROWTH})\b', ('description',), ('description', 'offering'),
             direct=r'\b(?:revenue|customers?|users?|customer base|user base) (?:grew|increased|rose) (?:by )?'
                    r'(?:[2-9][0-9]|[1-9][0-9]{2,})(?:\.[0-9]+)?%\s+(?:year.over.year|yoy|over (?:the )?(?:last|past) 12 months)\b'),
    ),
    'renewables': (
        rule('Renewable energy equipment', rf'\b(?:{EQUIPMENT})\b', ('offering', 'description'), ('market',)),
        rule('Equipment manufacturing', nearby(EQUIPMENT, MAKE), ('offering', 'description'), ('industry',)),
    ),
}


ONLINE_MERCHANT = rule(
    'Online merchant activity', rf'\b(?:{COMMERCE}|online shops?)\b',
    ('description', 'offering', 'model'), ('model', 'market', 'description', 'offering'),
    direct=(
        r'^(?=.*\be-?commerce\b)(?=.*(?:^|; )retail(?:;|$)).+$|'
        r'^online (?:retail|product sales|store operations)$|'
        r'\b(?:is an? (?:online retailer|e-commerce retailer)|(?:sells|retails) [^.!?;]{1,75} online)\b|'
        r'\b(?:operates?|maintains?|runs?|our|its|the company.s)\b[^.!?;]{0,85}'
        r'\bonline (?:stores?|shops?)\b'
        r'(?! (?:for|on behalf of|used by) (?:its |their )?(?:clients?|customers?|merchants?))'
    ),
)


def commerce_policy(platforms):
    store = r'(?:our |its |the company.s |the retailer.s )(?:own )?(?:online |web |e-?commerce )?(?:store|shop|website|storefront|platform)'
    return (
        ONLINE_MERCHANT,
        rule('Use of a named commerce platform', nearby(platforms, PLATFORM_USE),
             ('description',), ('description', 'offering', 'market'),
             direct=(rf'\b{store}\b[^.!?;]{{0,32}}\b(?:{PLATFORM_USE}) (?:{platforms})\b|'
                     rf'\b(?:uses|runs on|migrated to) (?:{platforms}) (?:for|to power) {store}\b')),
    )


def battery_policy(role):
    return (
        rule('Manufacture or supply of a battery component', nearby(BATTERY, role), ('offering', 'description'), ('industry',)),
        rule('Electric vehicle application', rf'{nearby(EV, BATTERY, 70)}|\b(?:{EV})\b', ('market', 'offering', 'description'), ('market', 'description'),
             direct=rf'{nearby(EV, BATTERY, 100)}|\b(?:{EV})\b'),
    )


POLICIES.update({
    'online_stores': (ONLINE_MERCHANT,),
    'commerce': commerce_policy(PLATFORM),
    'shopify': commerce_policy(r'shopify(?: plus)?'),
    'battery': battery_policy(MAKE_OR_SUPPLY),
    'battery_manufacturer': battery_policy(MAKE),
    'battery_supplier': battery_policy(SUPPLY),
})
