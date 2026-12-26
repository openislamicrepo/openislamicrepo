"""Fetch hosted texts, validate the catalog and build the release files."""
import hashlib
import json
import re
import sqlite3
import sys
import unicodedata
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "catalog"
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ی": "ي", "ة": "ه",
                      "ک": "ك", "گ": "ك", "ؤ": "و", "ئ": "ي", "ـ": None, "\u200c": " ",
                      "ı": "i", "’": None, "'": None})


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def fold(text):
    """Search form only: catalog values are never changed."""
    text = text.replace("İ", "i").lower().translate(FOLD)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"(?<!\w)ال(?=\w{2})", "", text)
    return re.sub(r"\s+", " ", text).strip()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch_one(src):
    """Download one hosted file from its upstream URL. Returns an error message or None."""
    local = ROOT / src["path"]
    if local.is_file() and digest(local) == src["checksum_sha256"]:
        return None
    local.parent.mkdir(parents=True, exist_ok=True)
    error = "no attempt"
    for _ in range(4):
        try:
            with urllib.request.urlopen(src["external_url"], timeout=120) as response:
                data = response.read()
            if hashlib.sha256(data).hexdigest() != src["checksum_sha256"]:
                raise ValueError("checksum mismatch")
            part = local.with_name(local.name + ".part")
            part.write_bytes(data)
            part.replace(local)
            return None
        except (OSError, ValueError) as exc:
            error = str(exc)
    return f"{src['path']}: {error}"


def fetch():
    hosted = [src for path in sorted((CATALOG / "works").rglob("*.json"))
              for src in load(path)["sources"] if src.get("path") and src.get("external_url")]
    errors = []
    with ThreadPoolExecutor(6) as pool:
        for done, error in enumerate(pool.map(fetch_one, hosted), 1):
            errors += [error] if error else []
            print(f"\r{done}/{len(hosted)} files", end="", flush=True)
    print()
    if errors:
        sys.exit("\n".join(errors))
    print("all files present, checksums match")


def validate():
    from jsonschema import Draft202012Validator

    errors = []
    sources = load(CATALOG / "sources.json")
    works = []
    checker = Draft202012Validator(load(CATALOG / "schema/item.schema.json"))
    for err in Draft202012Validator(load(CATALOG / "schema/sources.schema.json")).iter_errors(sources):
        errors.append(f"sources.json: {err.json_path}: {err.message}")
    source_ids = [s["id"] for s in sources]
    if len(source_ids) != len(set(source_ids)):
        errors.append("sources.json: duplicate id")
    for path in sorted((CATALOG / "works").rglob("*.json")):
        work = load(path)
        found = [f"{path.name}: {e.json_path}: {e.message}" for e in checker.iter_errors(work)]
        errors += found
        if found:
            continue
        works.append(work)
        if path.stem != work["id"]:
            errors.append(f"{path.name}: file name does not match id {work['id']}")
        for src in work["sources"]:
            if src["source_id"] not in source_ids:
                errors.append(f"{path.name}: unknown source_id {src['source_id']}")
            if src["language"] not in work["languages"]:
                errors.append(f"{path.name}: {src['language']} missing from languages")
            if src.get("path"):
                local = ROOT / src["path"]
                if not local.is_file():
                    errors.append(f"{path.name}: missing file {src['path']}")
                elif digest(local) != src.get("checksum_sha256"):
                    errors.append(f"{path.name}: checksum mismatch for {src['path']}")
                if src["redistribution"] is not True:
                    errors.append(f"{path.name}: hosted file without redistribution permission")
        available = {s["language"] for s in work["sources"]}
        for lang in set(work["languages"]) - available:
            errors.append(f"{path.name}: language {lang} has no source")
    ids = {w["id"] for w in works}
    for key in ("id", "slug"):
        values = [w[key] for w in works]
        for dup in sorted({v for v in values if values.count(v) > 1}):
            errors.append(f"duplicate {key}: {dup}")
    for work in works:
        for rel in work["relations"]:
            if rel["target"] not in ids or rel["target"] == work["id"]:
                errors.append(f"{work['id']}: bad relation target {rel['target']}")
    if errors:
        sys.exit("\n".join(errors))
    print(f"valid: {len(works)} works, {sum(len(w['sources']) for w in works)} editions, {len(sources)} sources")
    return works, sources


def build():
    works, sources = validate()
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    for old in dist.iterdir():
        old.unlink()
    works.sort(key=lambda w: w["id"])
    dump = lambda o: json.dumps(o, ensure_ascii=False, indent=1) + "\n"
    (dist / "index.json").write_text(dump(works), encoding="utf-8")
    (dist / "sources.json").write_text(dump(sources), encoding="utf-8")
    db = sqlite3.connect(dist / "catalog.sqlite")
    db.executescript("""
        CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE works(id TEXT PRIMARY KEY, slug TEXT UNIQUE, title TEXT, author TEXT, category TEXT,
                           original_language TEXT, author_death_hijri INTEGER, author_death_ce INTEGER, record TEXT);
        CREATE TABLE editions(work_id TEXT REFERENCES works(id), source_id TEXT, upstream_id TEXT, type TEXT,
                              format TEXT, language TEXT, url TEXT, path TEXT, size_bytes INTEGER, sha256 TEXT,
                              license TEXT);
        CREATE TABLE relations(work_id TEXT, type TEXT, target TEXT);
        CREATE VIRTUAL TABLE search USING fts5(id UNINDEXED, title, author, aliases);
    """)
    db.execute("INSERT INTO meta VALUES('version', ?)", (VERSION,))
    for w in works:
        db.execute("INSERT INTO works VALUES(?,?,?,?,?,?,?,?,?)",
                   (w["id"], w["slug"], w["title"]["canonical"], w["author"]["canonical"], w["category"],
                    w["original_language"], w.get("author_death_hijri"), w.get("author_death_ce"),
                    json.dumps(w, ensure_ascii=False)))
        db.execute("INSERT INTO search VALUES(?,?,?,?)",
                   (w["id"], fold(" ".join(w["title"].values())), fold(" ".join(w["author"].values())),
                    fold(" ".join(w.get("aliases", [])))))
        db.executemany("INSERT INTO relations VALUES(?,?,?)",
                       [(w["id"], r["type"], r["target"]) for r in w["relations"]])
        db.executemany("INSERT INTO editions VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                       [(w["id"], s["source_id"], s.get("upstream_id"), s["type"], s["format"], s["language"],
                         s.get("external_url"), s.get("path"), s.get("size_bytes"), s.get("checksum_sha256"),
                         s["license"]) for s in w["sources"]])
    db.commit()
    for query in ("بخاري", "البخاري", "buhari", "bukhari", "mesnevî", "مثنوی"):
        if not db.execute("SELECT 1 FROM search WHERE search MATCH ?", (fold(query) + "*",)).fetchone():
            sys.exit(f"search self-check failed: {query}")
    db.close()
    sums = "".join(f"{digest(p)}  {p.name}\n" for p in sorted(dist.iterdir()))
    (dist / "SHA256SUMS").write_text(sums, encoding="utf-8")
    print("built:", ", ".join(p.name for p in sorted(dist.iterdir())))


if __name__ == "__main__":
    {"fetch": fetch, "validate": validate, "build": build}[sys.argv[1]]()
