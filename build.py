#!/usr/bin/env python3
"""Build the repository: hymnbooks/*.json (legacy lists) -> hymnals/<id>.json.gz (hymnal v1) + index.json.

Usage:
    python3 build.py                                  # index points at the GitHub raw URL
    python3 build.py --base-url http://localhost:8000/  # local testing (python3 -m http.server 8000)

Metadata for each book lives in books.json. Source files in hymnbooks/ are never modified.
"""
import argparse
import datetime
import gzip
import hashlib
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent
SRC = ROOT / "hymnbooks"
OUT = ROOT / "hymnals"
BOOK_FIELDS = ("id", "title", "shortTitle", "publisher", "publisherAddress", "publisherUrl",
               "edition", "year", "isbn", "language", "copyright", "permissionNotice", "rightsStatus")
MAX_BYTES = 20 * 1024 * 1024
MAX_HYMNS = 20000


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="https://raw.githubusercontent.com/PopGTN/Hymnbooks-repo/main/")
    args = ap.parse_args()
    base = args.base_url if args.base_url.endswith("/") else args.base_url + "/"

    meta = json.loads((ROOT / "books.json").read_text(encoding="utf-8"))
    repo = meta["repo"]
    today = datetime.date.today().isoformat()
    OUT.mkdir(exist_ok=True)

    entries, errors, listed = [], [], set()
    for b in meta["books"]:
        src = SRC / b["source"]
        hymns = json.loads(src.read_text(encoding="utf-8"))
        if not isinstance(hymns, list):
            errors.append(f"{src.name}: expected a legacy list of hymns")
            continue
        if len(hymns) > MAX_HYMNS:
            errors.append(f"{src.name}: {len(hymns)} hymns exceeds {MAX_HYMNS}")
        book = {k: b[k] for k in BOOK_FIELDS if k in b}
        book.setdefault("takedownContact", repo["takedownContact"])
        doc = {"format": "hymnal", "schemaVersion": 1, "book": book, "hymns": hymns}

        raw = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        # mtime=0 keeps the gzip bytes (and so the sha256) stable between builds.
        data = gzip.compress(raw, compresslevel=9, mtime=0)
        if len(data) > MAX_BYTES:
            errors.append(f"{src.name}: {len(data)} bytes exceeds 20 MB")
        name = f"{b['id']}.json.gz"
        path = OUT / name
        old = path.read_bytes() if path.exists() else None
        if old != data:
            path.write_bytes(data)
        listed.add(name)

        entry = {k: b[k] for k in ("id", "title", "publisher", "language", "year", "rightsStatus") if k in b}
        entry["hymnCount"] = len({h.get("id") for h in hymns})
        notice = b.get("permissionNotice") or b.get("copyright")
        if notice:
            entry["copyrightNotice"] = notice
        entry.update({
            "downloadUrl": base + "hymnals/" + name,
            "sizeBytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "schemaVersion": 1,
            "updatedAt": today if old != data else b.get("updatedAt", today),
        })
        entries.append(entry)

    # Remove build outputs for books no longer in books.json.
    for stale in OUT.glob("*.json.gz"):
        if stale.name not in listed:
            stale.unlink()

    index = {
        "format": "basic-bible-repo",
        "schemaVersion": 1,
        "repo": repo,
        "hymnals": entries,
        "withdrawn": meta.get("withdrawn", []),
        "bibles": [],
    }
    (ROOT / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    for e in errors:
        print("ERROR:", e, file=sys.stderr)
    print(f"Built {len(entries)} books -> hymnals/, index.json (base URL {base})")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
