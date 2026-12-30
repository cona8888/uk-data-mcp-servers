"""Unified local UK civil engineering MCP server. No special credentials required."""

import argparse
import asyncio
import csv
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Literal

import httpx

from . import archive_review, bridge_dimensions, public_server, visible_labels
from . import civil_housing as housing
from . import civil_tables as tables
from .assurance import tools as assurance
from .assurance.drawing import MAX_REQUEST
from .bridge_check import service as bridge_check
from .civil_coverage import civil_coverage
from .corridor import corridor_query
from .json_safety import loads_json
from .service import TOOLS, DataService
from .transport import DataAccessError, HttpClient
from .utility_handoff import utility_handoff as handoff

GROUND = ('list_sources', 'source_details', *TOOLS, 'site_context', 'desk_study')
CIVIL = ('civil_coverage', 'area_census', 'road_collisions', 'civil_area_context', 'corridor_screen', 'utility_handoff')
DOCUMENT_TOOLS = (*assurance.TOOLS, bridge_check.TOOL, archive_review.TOOL, bridge_dimensions.TOOL, visible_labels.TOOL)
NAMES = (*GROUND, *public_server.TOOL_NAMES, *CIVIL, *DOCUMENT_TOOLS)
HPI_AREAS = {'E08000025': 'birmingham', 'E08000035': 'leeds', 'W06000015': 'cardiff'}


def census(gss_code, table='ts001'):
    if table not in tables.CENSUS:
        raise ValueError('Use a supported Census 2021 table: ' + ', '.join(tables.CENSUS))
    return tables.area_record(table, gss_code)


def collisions(gss_code, year=2025):
    if type(year) is not int or year not in tables.YEARS:
        raise ValueError('Supported final STATS19 editions are 2024 and 2025.')
    return tables.area_record(f'stats19-{year}', gss_code)


async def context(http, gss_code, collision_year=2025, housing_month=None, housing_edition='live'):
    if housing_month is not None and (not isinstance(housing_month, str) or not re.fullmatch(r'\d{4}-(?:0[1-9]|1[0-2])', housing_month)):
        raise ValueError('Use an explicit YYYY-MM for the optional housing period.')
    if housing_edition not in ('live',housing.EDITION):
        raise ValueError('housing_edition must be live or ' + housing.EDITION)
    result = {'population': await asyncio.to_thread(census, gss_code),
              'road_safety': await asyncio.to_thread(collisions, gss_code, collision_year)}
    if housing_month is not None:
        slug = HPI_AREAS.get(gss_code)
        if housing_edition == housing.EDITION:
            result['housing'] = await asyncio.to_thread(housing.record, gss_code, housing_month)
        elif slug:
            result['housing'] = await public_server.invoke(http, 'house_prices', {'region': slug, 'month': housing_month})
            result['housing']['area_mapping'] = {'code': gss_code, 'hpi_slug': slug,
                'authority_reference': f'https://www.ons.gov.uk/explore-local-statistics/areas/{gss_code}-{slug}'}
            if result['housing']['status'] == 'error' and housing_month <= housing.EDITION:
                result['housing']['alternative'] = {'prepare':'uk-civil-data prepare '+housing.KEY,
                    'housing_edition':housing.EDITION,'note':'Re-run with this explicit historical publication; live result was not replaced.'}
        else:
            result['housing'] = {'status':'error', 'error':{'code':'no_reviewed_area_mapping'}, 'data':[]}
    statuses = [r['status'] for r in result.values()]
    return {'status': 'ok' if all(x == 'ok' for x in statuses) else 'error' if all(x == 'error' for x in statuses) else 'partial',
            'gss_code': gss_code, 'results': result,
            'warning': 'Same area code does not prove identical boundaries or dates. Census, collision year and HPI month remain separate. No causal inference, collision rate or site-level exposure is calculated.'}


async def invoke(http, name, args):
    if name not in NAMES or not isinstance(args, dict):
        raise ValueError('Unknown tool or invalid argument object.')
    try:
        if name == bridge_check.TOOL:
            return await asyncio.to_thread(bridge_check.invoke, args)
        if name == archive_review.TOOL:
            return await asyncio.to_thread(archive_review.invoke, args)
        if name == bridge_dimensions.TOOL:
            return await asyncio.to_thread(bridge_dimensions.invoke, args)
        if name == visible_labels.TOOL:
            return await asyncio.to_thread(visible_labels.invoke, args)
        if name in assurance.TOOLS:
            return await asyncio.to_thread(assurance.run, name, args)
        if name in public_server.TOOL_NAMES:
            return await public_server.invoke(http, name, args)
        if name in GROUND:
            return await DataService(http).call(name, args)
        if name == 'civil_area_context':
            return await context(http, **args)
        if name == 'corridor_screen':
            requested = args.get('layers')
            if isinstance(requested, list) and any(isinstance(k, str) and k in
                    ('gas', 'gas_mains', 'electricity', 'cables', 'sewers', 'utilities') for k in requested):
                return {'status':'error', 'tool':name, 'data':[],
                        'error':{'code':'unsupported_asset_layer',
                                 'message':'Restricted utility records are not a public corridor layer.'},
                        'next_action':{'tool':'utility_handoff', 'arguments':{'nation':args.get('nation')}},
                        'note':'No utility absence, capacity or clearance is established.'}
            return await corridor_query(http, **args)
        fn = {'civil_coverage': civil_coverage, 'area_census': census, 'road_collisions': collisions, 'utility_handoff': handoff}[name]
        return await asyncio.to_thread(fn, **args)
    except (ValueError, TypeError, DataAccessError, OSError, RecursionError) as e:
        return {'status': 'error', 'tool': name, 'error': {'code': getattr(e, 'code', 'invalid_request_or_cache'), 'message': str(e)}, 'data': []}


def create_server(http=None):
    from .server import READ_ONLY, _result
    from .server import create_server as ground_server

    client = http if http is not None else HttpClient(public_data=True)
    server = ground_server(client)
    public_server.register_tools(server, lambda: client)
    assurance.register(server)
    bridge_check.register(server)
    archive_review.register(server)
    bridge_dimensions.register(server)
    visible_labels.register(server)

    @server.tool(name='civil_coverage', annotations=READ_ONLY)
    def coverage(query: str = '', nation: Literal['England','Scotland','Wales','Northern Ireland'] | None = None):
        """Find a civil domain and its next tool. Distinguish direct queries, prepared official data, metadata, manual discovery and restricted records."""
        return _result(civil_coverage(query, nation))

    @server.tool(annotations=READ_ONLY)
    def utility_handoff(sector: Literal['gas','electricity','water','utilities'] = 'utilities',
                        nation: Literal['England','Scotland','Wales','Northern Ireland'] | None = None,
                        purpose: Literal['asset_records','capacity','connection','diversion'] = 'asset_records',
                        operator: str | None = None):
        """Find the official evidence-holder route for utilities. No asset, capacity, offer or excavation clearance is returned; operator selection is not a site-coverage check."""
        return _result(handoff(sector, nation, purpose, operator))

    @server.tool(annotations=READ_ONLY)
    async def area_census(gss_code: str, table: Literal['ts001','ts041','ts045','ts061','ts066'] = 'ts001'):
        """Read one 2021 England/Wales LTLA by GSS code: residents, households, cars, commuting or economic activity. Requires the prepared Nomis edition; not a current estimate."""
        return _result(await invoke(client, 'area_census', {'gss_code': gss_code, 'table': table}))

    @server.tool(annotations=READ_ONLY)
    async def road_collisions(gss_code: str, year: int = 2025):
        """Count GB STATS19 police-reported injury collisions by district and raw severity, 2024 or 2025. Not casualties, live incidents or traffic risk. Requires a prepared edition."""
        return _result(await invoke(client, 'road_collisions', {'gss_code': gss_code, 'year': year}))

    @server.tool(annotations=READ_ONLY)
    async def civil_area_context(gss_code: str, collision_year: int = 2025, housing_month: str | None = None,
                                housing_edition: Literal['live','2025-01'] = 'live'):
        """Compare census and road safety using a GSS area code; optional HPI: live (3 reviewed areas) or a prepared January 2025 release matched by code. No silent vintage substitution or risk rate."""
        return _result(await invoke(client, 'civil_area_context', dict(gss_code=gss_code, collision_year=collision_year, housing_month=housing_month, housing_edition=housing_edition)))

    @server.tool(annotations=READ_ONLY)
    async def corridor_screen(alignment: dict, nation: Literal['England','Scotland','Wales'], radius_m: float = 250,
                              input_crs: Literal['OGC:CRS84','EPSG:27700'] = 'OGC:CRS84',
                              layers: list[str] | None = None, candidate_budget: int = 500, limit: int = 25):
        """Screen a 2-D LineString (2–256 vertices, max 20 km) for boreholes, bridges (Trust network), flood_defences (England), collisions (mapped 2025 events), and communities (2024 wards). Distance and chainage are British National Grid metres. Not an asset inventory or proof of beneficiaries. Inspect per-source completeness."""
        return _result(await invoke(client, 'corridor_screen', dict(alignment=alignment,nation=nation,radius_m=radius_m,
                       input_crs=input_crs,layers=layers,candidate_budget=candidate_budget,limit=limit)))

    return server


def main():
    p = argparse.ArgumentParser(description='UK civil engineering data: one MCP connection')
    sub = p.add_subparsers(dest='cmd', required=True)
    sub.add_parser('serve', help='Start one read-only stdio gateway')
    sub.add_parser('tools', help='List registered tools')
    from .assurance.cli import add_options, run_local

    add_options(sub)
    prep = sub.add_parser('prepare', help='Download a specified public edition to a local aggregate index')
    prep.add_argument('editions', nargs='+', choices=(*tables.DATASETS,housing.KEY))
    call = sub.add_parser('call')
    call.add_argument('tool', choices=NAMES)
    inputs = call.add_mutually_exclusive_group()
    inputs.add_argument('--json', default='{}')
    inputs.add_argument('--json-file', type=Path, help='Read a local JSON argument object (CLI only).')
    args = p.parse_args()
    if args.cmd == 'serve':
        create_server().run(transport='stdio')
        return
    if args.cmd == 'tools':
        print(json.dumps(NAMES, indent=2))
        return

    async def run():
        if args.cmd == 'prepare':
            return [await housing.prepare() if key == housing.KEY else await tables.prepare(key) for key in dict.fromkeys(args.editions)]
        if args.cmd == 'assure':
            return await asyncio.to_thread(run_local, args)
        if args.json_file:
            limit = MAX_REQUEST if args.tool in DOCUMENT_TOOLS else 32768
            with args.json_file.open('rb') as fh:
                raw = fh.read(limit + 1)
            if len(raw) > limit:
                raise ValueError(f'CLI argument file exceeds {limit // 1024} KiB.')
            params = loads_json(raw)
        else:
            params = loads_json(args.json)
        if args.tool in DOCUMENT_TOOLS:
            return await invoke(None, args.tool, params)
        async with HttpClient(public_data=True) as http:
            return await invoke(http, args.tool, params)

    try:
        result = asyncio.run(run())
        print(json.dumps(result, ensure_ascii=True, allow_nan=False, indent=2))
        if isinstance(result, dict) and result.get('status') == 'error':
            raise SystemExit(1)
    except (ValueError, csv.Error, zipfile.BadZipFile, httpx.HTTPError, OSError) as exc:
        print(f'Civil data error: {exc}', file=sys.stderr)
        raise SystemExit(2) from exc


if __name__ == '__main__':
    main()
