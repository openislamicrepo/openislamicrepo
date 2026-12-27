"""Validate the catalog, build the release files and copy the texts into the repository."""
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import unicodedata
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "catalog"
BATCH = 1_600_000_000  # bytes of text in one push, about 400 MB compressed; GitHub refuses more than 2 GB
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


def git(*args, stdin=None, cwd=ROOT, **env):
    """Run git and return its output. Extra keyword arguments become environment variables."""
    done = subprocess.run(["git", *args], cwd=cwd, input=stdin, text=True, capture_output=True,
                          env={**os.environ, **{k: str(v) for k, v in env.items()}})
    if done.returncode:
        sys.exit(f"git {' '.join(args)[:200]}\n{done.stderr.strip()[-2000:]}")
    return done.stdout


def tree(commit, folder, cwd=ROOT):
    """Path -> blob ID for every file under a folder of a commit."""
    lines = git("-c", "core.quotePath=false", "ls-tree", "-r", commit, "--", folder, cwd=cwd).splitlines()
    return {path: meta.split()[2] for meta, path in (line.split("\t", 1) for line in lines)}


def groups(items, limit):
    """Split (blob, source) pairs into lists of at most `limit` bytes of text."""
    size, group = 0, []
    for item in items:
        if group and size + item[1]["size_bytes"] > limit:
            yield group
            size, group = 0, []
        group.append(item)
        size += item[1]["size_bytes"]
    if group:
        yield group


def receive(batch, cwd):
    """Download the blobs of a batch in small requests, and ask again for any that did not arrive."""
    for attempt in range(1, 6):
        held = set(git("cat-file", "--batch-all-objects", "--batch-check=%(objectname)", cwd=cwd).split())
        batch = [item for item in batch if item[0] not in held]
        if not batch:
            return
        if attempt > 1:
            time.sleep(20 * attempt)
        for part in groups(batch, 300_000_000):
            subprocess.run(["git", "-c", "fetch.negotiationAlgorithm=noop", "-c", "maintenance.auto=false", "fetch",
                            "-q", "origin", "--no-tags", "--no-write-fetch-head", "--filter=blob:none", "--stdin"],
                           cwd=cwd, input="".join(f"{blob}\n" for blob, _ in part), text=True)
    sys.exit(f"{len(batch)} texts could not be downloaded, first: {batch[0][1]['upstream_id']}")


def check_blobs(batch, cwd):
    """Compare size and SHA-256 of every text in the batch with its catalog record."""
    with tempfile.TemporaryFile() as wanted:
        wanted.write("".join(f"{blob}\n" for blob, _ in batch).encode())
        wanted.seek(0)
        with subprocess.Popen(["git", "cat-file", "--batch", "--buffer"], cwd=cwd, stdin=wanted,
                              stdout=subprocess.PIPE) as reader:
            for blob, src in batch:
                head = reader.stdout.readline().split()
                if len(head) != 3 or head[0].decode() != blob:
                    sys.exit(f"not received from the archive: {src['upstream_id']}")
                data = reader.stdout.read(int(head[2]))
                reader.stdout.read(1)
                if len(data) != src["size_bytes"] or hashlib.sha256(data).hexdigest() != src["checksum_sha256"]:
                    sys.exit(f"checksum mismatch: {src['upstream_id']}")


def store():
    """Copy every hosted text that main does not have yet from its archive into this repository.

    Works on git objects only, so nothing is unpacked to disk. Each batch is one commit and one push;
    a run that was interrupted continues where it stopped.
    """
    archives = {s["id"]: s for s in load(CATALOG / "sources.json")}
    hosted = [src for path in sorted((CATALOG / "works").rglob("*.json")) for src in load(path)["sources"]
              if src.get("path") and src["path"].startswith("text/")]
    main = os.environ.get("STORE_BRANCH", "main")
    git("fetch", "-q", "--depth=1", "--filter=blob:none", "origin", f"refs/heads/{main}")
    tip = git("rev-parse", "FETCH_HEAD").strip()
    have = tree(tip, "text")
    for archive in sorted({s["source_id"] for s in hosted}):
        texts = [s for s in hosted if s["source_id"] == archive]
        with tempfile.TemporaryDirectory(prefix="archive-") as folder:
            url = os.environ.get("STORE_ARCHIVE", archives[archive]["repository"])
            git("init", "-q", "--bare", folder)
            git("remote", "add", "origin", url, cwd=folder)
            git("fetch", "-q", "--depth=1", "--filter=blob:none", "origin",
                f"refs/tags/v{archives[archive]['version']}", cwd=folder)
            blobs = tree("FETCH_HEAD", "data", folder)
            todo = []
            for src in sorted(texts, key=lambda s: s["path"]):
                blob = blobs.get(src["upstream_url"].split(f"/v{src['upstream_version']}/", 1)[1])
                if not blob:
                    sys.exit(f"not in the archive: {src['upstream_id']}")
                if have.get(src["path"]) != blob:
                    todo.append((blob, src))
            print(f"{archive}: {len(texts)} texts in the catalog, {len(todo)} to copy", flush=True)
            batches = list(groups(todo, BATCH))
            for number, batch in enumerate(batches, 1):
                receive(batch, folder)
                check_blobs(batch, folder)
                shared = {"GIT_INDEX_FILE": f"{folder}/store.index",
                          "GIT_ALTERNATE_OBJECT_DIRECTORIES": f"{folder}/objects"}
                git("read-tree", tip, **shared)
                git("update-index", "--index-info", **shared,
                    stdin="".join(f"100644 {blob}\t{src['path']}\n" for blob, src in batch))
                new = git("write-tree", "--missing-ok", **shared).strip()
                years = " to ".join(dict.fromkeys(b[1]["path"].split("/")[2] for b in (batch[0], batch[-1])))
                tip = git("-c", "user.name=github-actions[bot]",
                          "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
                          "commit-tree", new, "-p", tip, "-m",
                          f"v{VERSION}: texts of authors who died {years} AH ({number} of {len(batches)})",
                          **shared).strip()
                for attempt in range(1, 4):
                    # The texts arrive compressed; searching for better compression would take hours.
                    push = subprocess.run(["git", "-c", "pack.window=0", "push", "-q", "origin",
                                           f"{tip}:refs/heads/{main}"], cwd=ROOT, env={**os.environ, **shared},
                                          text=True, capture_output=True)
                    if push.returncode == 0:
                        break
                    print(push.stderr.strip()[-1000:], flush=True)
                    time.sleep(20 * attempt)
                else:
                    sys.exit("push failed three times")
                print(f"{number}/{len(batches)}: {len(batch)} texts, {years} AH", flush=True)
            stored = tree(tip, "text")
            missing = [s["path"] for s in texts if stored.get(s["path"]) is None]
            if missing:
                sys.exit(f"{len(missing)} texts are missing, first: {missing[0]}")
            print(f"{archive}: all {len(texts)} texts are in the repository")


def validate():
    from jsonschema import Draft202012Validator

    errors = []
    sources = load(CATALOG / "sources.json")
    works, paths = [], []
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
                if local.is_file() and digest(local) != src.get("checksum_sha256"):
                    errors.append(f"{path.name}: checksum mismatch for {src['path']}")
                if not src.get("checksum_sha256") or not src.get("size_bytes"):
                    errors.append(f"{path.name}: hosted file without size and checksum")
                paths.append(src["path"])
                if src["redistribution"] is not True:
                    errors.append(f"{path.name}: hosted file without redistribution permission")
        available = {s["language"] for s in work["sources"]}
        for lang in set(work["languages"]) - available:
            errors.append(f"{path.name}: language {lang} has no source")
    ids = {w["id"] for w in works}
    for key, values in (("id", [w["id"] for w in works]), ("slug", [w["slug"] for w in works]), ("path", paths)):
        errors += [f"duplicate {key}: {value}" for value, times in Counter(values).items() if times > 1]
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
    index = ",\n".join(json.dumps(w, ensure_ascii=False, separators=(",", ":")) for w in works)
    (dist / "index.json").write_text(f"[\n{index}\n]\n", encoding="utf-8")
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
    {"validate": validate, "build": build, "store": store}[sys.argv[1]]()
