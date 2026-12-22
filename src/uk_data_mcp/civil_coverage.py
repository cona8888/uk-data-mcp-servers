"""Reviewed source directory with practical vocabulary and explicit evidence handoffs."""

from ._civil_routes import civil_coverage as _base
from ._civil_routes import route
from .corridor_policy import PRODUCTS
from .utility_handoff import NATIONS, intent_domains, tokens


def _groundwork_intent(query, nation):
    """Keep specific study and water-level requests out of the utility router."""
    words = tokens(query)
    if words & {'leakage', 'leak', 'sewer', 'sewers', 'capacity', 'supply'}:
        return None
    if ({'desk', 'study'} <= words or {'ground', 'investigation'} <= words
            or ('gi' in words and words & {'gap', 'gaps', 'plan', 'planner'})
            or 'groundwork' in words):
        examples = {
            'England': (52.45, -1.93), 'Scotland': (55.86, -4.25),
            'Wales': (51.48, -3.18), 'Northern Ireland': (54.60, -5.93),
        }
        lat, lon = examples[nation or 'England']
        return route('ground', 'Groundwork desk study and GI gap planner', 'query',
                     'UK point study with nation-specific omissions',
                     'https://github.com/cona8888/uk-data-mcp-servers/blob/main/docs/GROUNDWORK.md',
                     'Replace the example point and confirm nation. EA follow-up is England only. '
                     'Northern Ireland requires GSNI records. Index search is bounded.',
                     'desk_study', latitude=lat, longitude=lon, nation=nation or 'England')
    groundwater = 'groundwater' in words or {'water', 'table'} <= words or {'ground', 'water'} <= words
    if not groundwater and not ('water' in words and words & {'level', 'levels'}):
        return None
    if not groundwater:
        return route('water level', 'Clarify the water level required', 'discovery',
                     'Confirm nation and location', 'https://environment.data.gov.uk/hydrology/doc/reference',
                     'Is this groundwater, river level, tidal level or flood depth? Confirm the datum.')
    other = {
        'Scotland': ('SEPA', 'https://timeseriesdoc.sepa.org.uk/'),
        'Wales': ('NRW', 'https://api-portal.naturalresources.wales/'),
        'Northern Ireland': ('GSNI', 'https://www.gsni.gov.uk/'),
    }
    if nation in other:
        holder, url = other[nation]
        return route('groundwater', holder + ' groundwater enquiry', 'discovery', nation, url,
                     'Confirm local network, availability and rights. The EA adapter is England only.')
    return route('groundwater', 'EA groundwater monitoring stations', 'query', 'England',
                 'https://environment.data.gov.uk/hydrology/doc/reference',
                 'Replace the example point. Check station distance, aquifer, date, quality and datum.',
                 'hydrology_stations', latitude=52.45, longitude=-1.93,
                 radius_km=1, observed_property='groundwaterLevel')


def civil_coverage(query='', nation=None):
    result = _base(query)  # also validates query type/length
    if nation is not None and nation not in NATIONS:
        raise ValueError('Use a UK nation or leave nation unspecified.')
    w = tokens(query)
    asset_review = route('asset assurance', 'Infrastructure Asset Assurance', 'local',
                         'Caller-supplied work order and documents',
                         'https://github.com/cona8888/uk-data-mcp-servers/blob/main/docs/ASSET_ASSURANCE.md',
                         'Fictional example. No access to owner records or safety approval.',
                         'asset_assurance', case='highways' if w & {'highway','highways','embankment'}
                         else 'substation', stage='first')
    result['access_key']['local'] = 'Offline review of supplied records or synthetic examples'
    if (w & {'asbuilt','handback','handover'} or {'as','built'} <= w
            or ('asset' in w and w & {'assurance','register'})
            or ('contractor' in w and w & {'maintenance','return','submission'})):
        if w & {'extract','extraction','parse'}:
            asset_review['next_call']['tool'] = 'extract_asset_drawing'
        result.update(data=[asset_review], count=1, status='ok', nation_filter=nation,
                      nation_filter_note='User-supplied evidence. No owner records retrieved.')
        return result
    if not query.strip():
        result['data'].append(asset_review)
    intent = _groundwork_intent(query, nation)
    if intent:
        result.update(data=[intent], count=1, status='ok', nation_filter=nation,
                      nation_filter_note='Confirm location and coverage before using example arguments.')
        return result
    words = query.casefold().replace('_', ' ').split()
    selected = intent_domains(query) if query else set()
    existing = {(r['domain'], r['product']) for r in result['data']}
    for row in _base()['data']:
        if row['domain'] in selected and (row['domain'], row['product']) not in existing:
            row['match_basis'] = 'reviewed_task_vocabulary'
            result['data'].append(row)
    for key, (_, title, area, url, terms) in PRODUCTS.items():
        domain = 'corridor ' + key
        if all(w in f'{domain} {title} {area}'.replace('_', ' ').casefold() for w in words):
            result['data'].append(route(domain, title, 'query', area, url, terms, 'corridor_screen',
                alignment={'type': 'LineString', 'coordinates': [[-1.888, 52.4728], [-1.8856, 52.47515]]},
                nation='England', radius_m=250, layers=[key]))
    for row in result['data']:
        domain = row['domain']
        if domain not in ('utilities', 'energy', 'water'):
            continue
        sector = ('gas' if domain == 'utilities' and 'gas' in w else 'electricity'
                  if domain == 'energy' or w & {'electricity', 'electric', 'cable', 'cables'}
                  else 'water' if domain == 'water' else 'utilities')
        purpose = ('diversion' if w & {'divert', 'diversion'} else 'connection'
                   if w & {'connection', 'connect'} else 'capacity'
                   if w & {'capacity', 'headroom'} else 'asset_records')
        row['handoff'] = {'tool': 'utility_handoff',
                          'arguments': {'sector': sector, 'nation': nation, 'purpose': purpose}}
        # Do not route a sewer-capacity request to a company-level leakage number.
        if domain == 'utilities' or purpose != 'asset_records':
            row['next_call'] = row['handoff']
        row['scope_note'] = 'A directory match or handoff is not retrieved utility evidence.'
    result['count'] = len(result['data'])
    result['status'] = 'ok' if result['count'] else 'empty'
    result['nation_filter'] = nation
    result['nation_filter_note'] = 'Nation selects handoff guidance, not a claim that every listed product covers it.'
    if not result['data']:
        result['next_action'] = {'tool': 'find_public_data', 'arguments': {'query': query}}
        result['note'] += ' No reviewed match does not mean no assets or no data exist.'
    return result
