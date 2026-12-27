"""Keep the Quran translations of QuranEnc and the texts of Quranpedia at their latest version.

Both let others publish copies on the condition that the version is stated, the wording is left
alone and the copies are kept up to date.

    refresh.py refresh     take over new versions and commit them
    refresh.py decide      compare with the last release and, if it is behind, set the next VERSION
    refresh.py publish     tag and release that version
"""
import datetime
import gzip
import hashlib
import html
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.request
import zipfile

from catalog import CATALOG, ROOT, git, load, main_tip

QURANENC = os.environ.get("QURANENC", "https://quranenc.com")
QURANPEDIA = os.environ.get("QURANPEDIA", "https://api.quranpedia.net/dumps")
RELEASES = os.environ.get("RELEASES", "https://github.com/openislamicrepo/openislamicrepo/releases/latest/download")
PAUSE = float(os.environ.get("PAUSE", "1"))
AGENT = "OpenIslamicRepo (+https://openislamicrepo.com; info@openislamicrepo.com)"
MUSHAF, TRANSLATIONS = "oir-000137", "oir-007593"
DUMPS = {"qpc-hafs": 2, "hafs-nastaliq": 3, "warsh": 4, "duri": 6, "qalun": 7, "shubah": 9, "susi": 10}
VERSES = [7, 286, 200, 176, 120, 165, 206, 75, 129, 109, 123, 111, 43, 52, 99, 128, 111, 110, 98, 135, 112, 78, 118, 64, 77, 227,
          93, 88, 69, 60, 34, 30, 73, 54, 45, 83, 182, 88, 75, 85, 54, 53, 89, 59, 37, 35, 38, 29, 18, 45, 60, 49, 62, 55, 78, 96,
          29, 22, 24, 13, 14, 11, 11, 18, 12, 12, 30, 52, 52, 44, 28, 28, 20, 56, 40, 31, 50, 40, 46, 42, 29, 19, 36, 25, 22, 17,
          19, 26, 30, 20, 15, 21, 11, 8, 8, 19, 5, 8, 8, 11, 11, 8, 3, 9, 5, 4, 7, 3, 6, 3, 5, 4, 5, 6]
TODAY = datetime.date.today().isoformat()


def get(url):
    for attempt in range(1, 4):
        try:
            time.sleep(PAUSE)
            request = urllib.request.Request(url, headers={"User-Agent": AGENT})
            with urllib.request.urlopen(request, timeout=120) as answer:
                return answer.read()
        except (OSError, urllib.error.URLError) as error:
            if attempt == 3 or getattr(error, "code", 0) in (400, 401, 403, 404, 410):
                raise ValueError(f"{url}: {error}") from error
            time.sleep(10 * attempt)


def record(work):
    return CATALOG / "works" / f"{int(work[4:]) // 1000:03}" / f"{work}.json"


def numbers(version):
    return [int(n) for n in re.findall(r"\d+", version)]


# QuranEnc: translations

def listed():
    entries = json.loads(get(f"{QURANENC}/api/v1/translations/list"))["translations"]
    return {x["key"]: x for x in entries}


def shown_version(key):
    """Version on the page of a translation that the list leaves out."""
    page = html.unescape(re.sub(r"<[^>]*>", " ", get(f"{QURANENC}/en/browse/{key}/").decode("utf-8", "replace")))
    found = re.search(r"\bVersion\s*:?\s*V?\s*(\d+\.\d+\.\d+)", page, re.IGNORECASE)
    if not found:
        raise ValueError("its page states no version")
    return found[1]


def archive_rows(url):
    with zipfile.ZipFile(io.BytesIO(get(url))) as pack:
        names = [n for n in pack.namelist() if n.endswith(".sqlite")]
        if len(names) != 1:
            raise ValueError("the archive does not hold one SQLite file")
        with tempfile.NamedTemporaryFile(suffix=".sqlite") as file:
            file.write(pack.read(names[0]))
            file.flush()
            base = sqlite3.connect(file.name)
            columns = {row[1] for row in base.execute("PRAGMA table_info(translations)")}
            notes = "footnotes" if "footnotes" in columns else "''"
            rows = base.execute(f"SELECT sura, aya, translation, {notes} FROM translations ORDER BY sura, aya").fetchall()
            base.close()
    return rows


def surah_rows(key):
    return [(r["sura"], r["aya"], r["translation"], r.get("footnotes"))
            for n in range(1, 115) for r in json.loads(get(f"{QURANENC}/api/v1/translation/sura/{key}/{n}"))["result"]]


def translation(key, archive):
    """The text as JSON: chapter, verse, text and footnotes, worded as in the source."""
    rows = sorted((archive_rows(archive) if archive else surah_rows(key)), key=lambda r: (int(r[0]), int(r[1])))
    if [(int(r[0]), int(r[1])) for r in rows] != [(c, v) for c, n in enumerate(VERSES, 1) for v in range(1, n + 1)]:
        raise ValueError("the verses are not complete")
    chapters = {}
    for chapter, verse, text, notes in rows:
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"no text at {chapter}:{verse}")
        entry = {"chapter": int(chapter), "verse": int(verse), "text": text}
        if notes:
            entry["footnotes"] = notes
        chapters.setdefault(str(int(chapter)), []).append(entry)
    return (json.dumps(chapters, ensure_ascii=False, separators=(",", ":")) + "\n").encode()


# Quranpedia: Arabic texts

def dump(number):
    data = json.loads(gzip.decompress(get(f"{QURANPEDIA}/mushafs-{number}.json.gz")))
    if int(data["data"]["id"]) != number:
        raise ValueError("the file holds another text")
    chapters = {}
    for surah in data["data"]["surahs"]:
        chapters[str(int(surah["id"]))] = [
            {"chapter": int(surah["id"]), "verse": int(a["number"]), "text": a["text"].strip(), "number_in_hafs": list(a["number_in_hafs"])}
            for a in surah["ayahs"]]
    return data["license"]["version"], chapters


def letters(chapters):
    """The bare letters of every verse, without vowel signs, pause marks and lengthening."""
    return {c: ["".join(x for x in unicodedata.normalize("NFKD", v["text"]) if unicodedata.category(x) == "Lo") for v in verses]
            for c, verses in chapters.items()}


def stored(src):
    """A text as it is now: from this repository, or from the archive if it is not here yet."""
    for url in (f"https://raw.githubusercontent.com/openislamicrepo/openislamicrepo/main/{src['path']}", src.get("external_url")):
        try:
            data = get(url) if url else b""
        except ValueError:
            continue
        if hashlib.sha256(data).hexdigest() == src["checksum_sha256"]:
            return data
    raise ValueError("the present text could not be read")


def take(src, data, version, page):
    src.update(upstream_version=version, upstream_url=page, external_url=None, size_bytes=len(data),
               path=f"text/{src['source_id']}/{src['upstream_id']}-{version}.json",
               checksum_sha256=hashlib.sha256(data).hexdigest(), fetched_at=TODAY)


def refresh():
    works = {work: load(record(work)) for work in (MUSHAF, TRANSLATIONS)}
    texts, news, trouble = {}, [], []

    editions = {s["upstream_id"]: s for s in works[TRANSLATIONS]["sources"] if s["source_id"] == "quranenc"}
    try:
        entries = listed()
    except (ValueError, KeyError) as error:
        entries = {}
        trouble.append(f"QuranEnc, list: {error}")
    for key in [*editions, *(k for k in entries if k not in editions)] if entries else []:
        src, entry = editions.get(key), entries.get(key)
        try:
            version = entry["version"] if entry else shown_version(key)
            if src and numbers(version) <= numbers(src["upstream_version"]):
                continue
            archive = entry.get("database_url") if entry else f"{QURANENC}/downloads/sqlite/{key}.zip"
            try:
                data = translation(key, archive)
            except (ValueError, KeyError, zipfile.BadZipFile, sqlite3.Error):
                data = translation(key, None)
        except (ValueError, KeyError, TypeError, zipfile.BadZipFile, sqlite3.Error) as error:
            if src:  # a new translation that is still incomplete is simply left for later
                trouble.append(f"QuranEnc, {key}: {error}")
            continue
        old = src and src["upstream_version"]
        if not src:
            src = {"source_id": "quranenc", "role": "secondary", "upstream_id": key, "upstream_version": None, "upstream_url": None,
                   "type": "text", "format": "quran-json", "language": entry["language_iso_code"], "editor": None, "publisher": None,
                   "publication_year": None, "volumes": None, "path": None, "external_url": None, "size_bytes": None,
                   "checksum_sha256": None, "fetched_at": None, "license": next(iter(editions.values()))["license"],
                   "commercial_use": "unknown", "redistribution": True}
            works[TRANSLATIONS]["sources"].append(src)
        if entry:
            src["edition_note"] = entry["title"]
        take(src, data, version, f"https://quranenc.com/en/browse/{key}/")
        texts[src["path"]] = data
        news.append(f"QuranEnc, {src.get('edition_note', key)}: {old or 'new'} -> {version}")
    works[TRANSLATIONS]["languages"] = sorted({s["language"] for s in works[TRANSLATIONS]["sources"]})

    for src in works[MUSHAF]["sources"]:
        if src["source_id"] != "quranpedia":
            continue
        name = src["upstream_id"]
        try:
            version, chapters = dump(DUMPS[name])
            if version == src["upstream_version"]:
                continue
            present = json.loads(stored(src))
            if chapters == present:
                continue
            # Signs may be corrected without a person looking. A changed letter or verse division may not.
            if letters(chapters) != letters(present) or any(
                    [(v["verse"], v["number_in_hafs"]) for v in chapters[c]] != [(v["verse"], v["number_in_hafs"]) for v in present[c]]
                    for c in present):
                raise ValueError(f"version {version} changes letters or the division of verses, so a person has to look at it")
        except (ValueError, KeyError, TypeError, OSError) as error:
            trouble.append(f"Quranpedia, {name}: {error}")
            continue
        changed = sum(a["text"] != b["text"] for c in present for a, b in zip(present[c], chapters[c]))
        old = src["upstream_version"]
        data = (json.dumps(chapters, ensure_ascii=False, indent=2) + "\n").encode()
        take(src, data, version, "https://quranpedia.net")
        texts[src["path"]] = data
        news.append(f"Quranpedia, {src['edition_note']}: {old} -> {version}, signs corrected in {changed} verses")

    if texts:
        for work, data in works.items():
            record(work).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        files = {str(record(work).relative_to(ROOT)).replace(os.sep, "/"): record(work).read_bytes() for work in works}
        commit({**files, **texts}, "Quran texts: " + (news[0] if len(news) == 1 else f"{len(news)} new versions"), news)
    for line in news:
        print(line)
    for line in trouble:
        print(f"::warning title=Quran texts::{line}")
    print(f"{len(news)} taken over, {len(trouble)} with trouble")
    (ROOT / "trouble.txt").write_text("\n".join(trouble), encoding="utf-8")


def commit(files, title, lines=(), push=True):
    """Commit files on top of main without checking the texts out, and push them."""
    tip, main = main_tip()
    with tempfile.TemporaryDirectory() as folder:
        index = {"GIT_INDEX_FILE": f"{folder}/index"}
        git("read-tree", tip, **index)
        rows = []
        for path, data in files.items():
            done = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=ROOT, input=data, capture_output=True, check=True)
            rows.append(f"100644 {done.stdout.decode().strip()}\t{path}\n")
        git("update-index", "--index-info", stdin="".join(rows), **index)
        new = git("write-tree", "--missing-ok", **index).strip()
    if new == git("rev-parse", f"{tip}^{{tree}}").strip():
        return tip
    body = ["-m", "\n".join(lines)] if lines else []
    made = git("-c", "user.name=github-actions[bot]", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
               "commit-tree", new, "-p", tip, "-m", title, *body).strip()
    if push:
        git("push", "-q", "origin", f"{made}:refs/heads/{main}")
    return made


def living(works):
    return {(s["upstream_id"], s["upstream_version"], s["checksum_sha256"]) for w in works if w["id"] in (MUSHAF, TRANSLATIONS)
            for s in w["sources"] if s["source_id"] in ("quranenc", "quranpedia")}


def following(version):
    """0.0.4 -> 0.0.5, 0.0.9 -> 0.1.0"""
    a, b, c = map(int, version.split("."))
    n = a * 100 + b * 10 + c + 1
    return f"{n // 100}.{n // 10 % 10}.{n % 10}"


def decide():
    now = living([load(record(MUSHAF)), load(record(TRANSLATIONS))])
    behind = now - living(json.loads(get(f"{RELEASES}/index.json")))
    if behind:
        version = following((ROOT / "VERSION").read_text(encoding="utf-8").strip())
        (ROOT / "VERSION").write_text(version + "\n", encoding="utf-8")
        print(f"{len(behind)} texts are newer than the last release: v{version} follows")
    else:
        print("the last release is up to date")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
        out.write(f"release={'yes' if behind else 'no'}\n")


def publish():
    """The number on main changes last, so that isr never looks for a release that is not there yet."""
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    made = commit({"VERSION": f"{version}\n".encode()}, f"v{version}: latest versions of the Quran texts", push=False)
    git("push", "-q", "origin", f"{made}:refs/tags/v{version}")
    files = sorted(str(p) for p in (ROOT / "dist").iterdir())
    subprocess.run([os.environ.get("GH", "gh"), "release", "create", f"v{version}", *files, "--title", f"v{version}: Open Islamic Repo catalog",
                    "--notes", "New versions of the Quran translations of QuranEnc and the texts of Quranpedia.", "--verify-tag"], cwd=ROOT, check=True)
    git("push", "-q", "origin", f"{made}:refs/heads/{os.environ.get('STORE_BRANCH', 'main')}")


def report():
    """Fail at the very end, so that GitHub writes to the owner when something needs a person."""
    trouble = (ROOT / "trouble.txt").read_text(encoding="utf-8")
    if trouble:
        sys.exit(trouble)


if __name__ == "__main__":
    {"refresh": refresh, "decide": decide, "publish": publish, "report": report}[sys.argv[1]]()
