"""Load and normalize the challenge JSONL file."""

import ast
import json
import re
from dataclasses import dataclass
from pathlib import Path


def mapping(value):
    if isinstance(value, str):
        try:
            value = ast.literal_eval(value)
        except (SyntaxError, ValueError):
            return {}
    return value if isinstance(value, dict) else {}


def strings(value):
    if isinstance(value, str):
        return (value.strip(),) if value.strip() else ()
    if isinstance(value, list):
        return tuple(item.strip() for item in value if isinstance(item, str) and item.strip())
    return ()


def optional_string(value):
    return next(iter(strings(value)), None)


def industry_lines(value):
    records = value if isinstance(value, list) else [value]
    lines = []
    for record in records:
        fields = mapping(record)
        line = ' '.join(part for key in ('code', 'label') if (part := optional_string(fields.get(key))))
        if line:
            lines.append(line)
    return tuple(lines)


@dataclass(frozen=True)
class Company:
    id: int
    name: str | None
    website: str | None
    country: str | None
    public: bool | None
    numbers: dict
    fields: dict[str, tuple[str, ...]]

    @property
    def entity_key(self):
        # Require both domain and name to agree. Shared domains alone are ambiguous.
        if not (self.website and self.name and self.country):
            return ('profile', self.id)
        domain = self.website.casefold().removeprefix('https://').removeprefix('http://')
        domain = domain.removeprefix('www.').split('/')[0].rstrip('.')
        name = ' '.join(self.name.casefold().split())
        return ('entity', domain, name, self.country)


def normalize(value, profile_id):
    location = mapping(value.get('address'))
    country = optional_string(location.get('country_code'))
    country = country.casefold() if country and re.fullmatch(r'[a-zA-Z]{2}', country) else None
    public = value.get('is_public')
    description = optional_string(value.get('description'))
    descriptions = tuple(re.split(r'(?<=[.!?;])\s+|\n+', description)) if description else ()
    return Company(
        profile_id,
        optional_string(value.get('operational_name')),
        optional_string(value.get('website')),
        country,
        public if isinstance(public, bool) else None,
        {key: value.get(key) for key in ('employee_count', 'year_founded', 'revenue')},
        {
            'offering': strings(value.get('core_offerings')),
            'description': descriptions,
            'model': strings(value.get('business_model')),
            'market': strings(value.get('target_markets')),
            'industry': industry_lines(value.get('primary_naics')),
            'secondary_industry': industry_lines(value.get('secondary_naics')),
        },
    )


def load_companies(path: Path):
    with path.open(encoding='utf-8-sig') as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f'Invalid JSON at line {line_number}: {error.msg}') from error
            if not isinstance(value, dict):
                raise ValueError(f'Expected a profile object at line {line_number}')
            yield normalize(value, line_number)
