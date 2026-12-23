"""Generate the 100-case study, transcribe inputs, run the real server or score responses."""

import argparse
import asyncio
import hashlib
import json
import sys
import time
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from .cases import SECTORS, corpus
from .protocol import GUIDE, expected, sheet
from .review import assisted, direct


def dump(path, data):
    with path.open("x", encoding="utf8", newline="\n") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def digest(files):
    h = hashlib.sha256()
    for name in sorted(files):
        h.update(name.encode() + b"\0" + hashlib.sha256(files[name]).digest())
    return h.hexdigest()


def generate(folder, seed):
    folder.mkdir(parents=True, exist_ok=False)
    ledger = {}
    with ZipFile(folder / "manual.zip", "x", compression=ZIP_DEFLATED) as z:
        z.writestr("START.md", GUIDE)
        for key, sector, files, faults in corpus(seed):
            ledger[key] = {
                "sector": sector,
                "injected": sorted(faults),
                "expected": expected(faults),
                "sha256": digest(files),
            }
            for name, v in files.items():
                z.writestr(f"{key}/{name}", v)
        z.writestr("responses.csv", sheet(ledger, seed + 1))
        z.writestr(
            "index.txt",
            "\n".join(
                f"{k}   {v['sector']}   {SECTORS[v['sector']][0]}" for k, v in ledger.items()
            ),
        )
    dump(folder / "key.json", {"seed": seed, "cases": ledger})


def packets(path):
    with ZipFile(path) as z:
        for n in range(1, 101):
            k = f"K{n:03d}"
            files = {p.split("/")[1]: z.read(p) for p in z.namelist() if p.startswith(k + "/")}
            yield k, files


async def run(packet, method, out):
    rows = {}
    startup = None

    async def process(client=None):
        for k, files in packets(packet):
            start = time.perf_counter()
            view = direct(files) if client is None else await assisted(client, files)
            seconds = time.perf_counter() - start
            rows[k] = {"view": view, "seconds": round(seconds, 6), "sha256": digest(files)}

    if method == "direct":
        await process()
    else:
        from mcp import Client, StdioServerParameters

        start = time.perf_counter()
        server = StdioServerParameters(
            command=sys.executable, args=["-B", "-m", "uk_data_mcp.civil_server", "serve"]
        )
        async with Client(server, read_timeout_seconds=90) as client:
            await client.list_tools()
            startup = round(time.perf_counter() - start, 6)
            await process(client)
    dump(out, {"method": method, "startup": startup, "cases": rows})


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    mk = sub.add_parser("generate")
    mk.add_argument("folder", type=Path)
    mk.add_argument("--seed", type=int, default=231226)
    for name in ["direct", "mcp"]:
        r = sub.add_parser(name)
        r.add_argument("packet", type=Path)
        r.add_argument("out", type=Path)
    check = sub.add_parser("verify")
    check.add_argument("key", type=Path)
    check.add_argument("pilot", type=Path)
    check.add_argument("views", type=Path, nargs="*")
    sc = sub.add_parser("score")
    sc.add_argument("key", type=Path)
    sc.add_argument("responses", type=Path)
    sc.add_argument("out", type=Path)
    a = p.parse_args()
    if a.action == "generate":
        generate(a.folder, a.seed)
    elif a.action == "verify":
        from .audit import verify

        verify(
            json.loads(a.key.read_bytes()),
            json.loads(a.pilot.read_bytes()),
            [json.loads(x.read_bytes()) for x in a.views],
        )
    elif a.action == "score":
        from .score import score

        dump(a.out, score(json.loads(a.key.read_bytes())["cases"], a.responses))
    else:
        asyncio.run(run(a.packet, a.action, a.out))


if __name__ == "__main__":
    main()
