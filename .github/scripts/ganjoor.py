"""Make the reading texts of the Ganjoor editions and put them into the repository.

Ganjoor publishes one JSON file per poem. An edition here is one file for a whole book, in the same markup as
the texts of OpenITI: `### |` before a heading, `# a %~% b` for a couplet, `# ` for prose. The wording is not
changed. Summaries written by software, metres and tags of Ganjoor are left out.
"""
import hashlib
import json
import re
import subprocess
import sys
import tempfile

from catalog import CATALOG, VERSION, git, load, main_tip, tree
from refresh import commit

REPOSITORY = "https://github.com/ganjoor/ganjoor-data"
COMMIT = "2cdd8344dcaa40e6a1082525993b958b89025cad"
HEADER = """#META# Title :: {title}
#META# Author :: {author}
#META# Source :: https://ganjoor.net/{page}
#META# Data :: {repository}, commit {commit}
#META# Licence :: CC BY-NC-SA 4.0, https://creativecommons.org/licenses/by-nc-sa/4.0/
#META# Changes :: The poems of the book were joined into one file by Open Islamic Repo. The wording is unchanged.
#META#Header#End#

"""
# Works of their own that Ganjoor files beside the poems of their author.
APART = {"ghazzali/pandname", "abdullah/mavaez", "isa/hezarmazar", *(f"khajenasir/{name}" for name in
         ("osaf", "mohtashami", "adabvajiz", "tavalla", "fazael", "meyar"))}
# Selections made in our time.
LEFT_OUT = {"khayyam/tarane", "khayyam/mirafzali", "mahsati/dehghan"}
PREFACE = ("مقدم", "مقدّم", "دیباچ")  # these come before the poems
MOVED = {"osmani/qushayriyya/bab3/": "osmani/qushayriyya/bab-svm/"}  # listed under one address, stored under another


class Archive:
    """Reads the files of one commit out of a clone, without unpacking it."""

    def __init__(self, folder):
        self.blobs = tree(COMMIT, "poets", cwd=folder)
        self.reader = subprocess.Popen(["git", "cat-file", "--batch"], cwd=folder, stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE)

    def __call__(self, name):
        path = f"poets/{name}.json"
        for listed, stored in MOVED.items():
            if path not in self.blobs:
                path = path.replace(listed, stored)
        self.reader.stdin.write(f"{self.blobs[path]}\n".encode())
        self.reader.stdin.flush()
        size = int(self.reader.stdout.readline().split()[2])
        data = self.reader.stdout.read(size)
        self.reader.stdout.read(1)
        return json.loads(data)


def address(entry):
    return entry["FullUrl"].strip("/")


def one_line(text):
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"[ \t\r\n\xa0]+", " ", text).strip()


def poem(data, level):
    """Heading and lines of one poem or section of prose."""
    lines = [f"### {'|' * level} {one_line(data['Title'])}"]
    verses = data.get("Verses") or []
    number = 0
    while number < len(verses):
        verse = verses[number]
        after = verses[number + 1] if number + 1 < len(verses) else {}
        number += 1
        if (verse["Position"], after.get("Position")) in (("Right", "Left"), ("CenteredVerse1", "CenteredVerse2")):
            halves = [one_line(verse["Text"]), one_line(after["Text"])]
            if any(halves):
                lines.append(f"# {halves[0]} %~% {halves[1]}".rstrip())
            number += 1
        else:
            lines += [f"# {one_line(part)}" for part in verse["Text"].splitlines() if one_line(part)]
    return lines


def section(read, name, level):
    """Everything in a category, in the order of Ganjoor."""
    category = read(f"{name}/_cat")
    lines = []
    for entry in category["Poems"]:
        lines += poem(read(address(entry)), level)
    for entry in category["ChildCats"]:
        lines.append(f"### {'|' * level} {one_line(entry['Title'])}")
        lines += section(read, address(entry), level + 1)
    return lines


def loose(read, poet):
    """The categories of a poet that are not books: ghazals, qasidas, quatrains and the like."""
    return [entry for entry in read(f"{poet}/_cat")["ChildCats"]
            if address(entry) not in APART | LEFT_OUT and read(f"{address(entry)}/_cat")["CatType"] != "Book"]


def edition(read, name):
    """Title and text. `hafez` stands for all poems of Hafez outside his books, `saadi/golestan` for one book."""
    poet = read(f"{name.split('/')[0]}/poet")
    if "/" in name:
        title = read(f"{name}/_cat")["Title"]
        lines = section(read, name, 1)
    else:
        poems, groups = read(f"{name}/_cat")["Poems"], loose(read, name)
        title = groups[0]["Title"] if len(groups) == 1 else "دیوان اشعار" if groups else "اشعار"
        prefaces = [entry for entry in poems if entry["Title"].startswith(PREFACE)]
        lines = [line for entry in prefaces for line in poem(read(address(entry)), 1)]
        for entry in groups:
            if len(groups) > 1 or poems:
                lines.append(f"### | {one_line(entry['Title'])}")
            lines += section(read, address(entry), 2 if len(groups) > 1 or poems else 1)
        lines += [line for entry in poems if entry not in prefaces for line in poem(read(address(entry)), 1)]
    title = one_line(title)
    head = HEADER.format(title=title, author=one_line(poet["Name"]), page=name, repository=REPOSITORY, commit=COMMIT)
    return title, (head + "\n".join(lines) + "\n").encode()


def store():
    """Make the texts that main does not have yet, compare them with the catalog and push them in one commit."""
    wanted = {src["path"]: src for record in sorted((CATALOG / "works").rglob("*.json"))
              for src in load(record)["sources"] if src["source_id"] == "ganjoor"}
    have = tree(main_tip()[0], "text")
    missing = {path: src for path, src in wanted.items() if path not in have}
    print(f"Ganjoor: {len(wanted)} editions in the catalog, {len(missing)} to make", flush=True)
    if not missing:
        return
    files = {}
    with tempfile.TemporaryDirectory(prefix="ganjoor-") as folder:
        git("init", "-q", "--bare", folder)
        git("remote", "add", "origin", REPOSITORY, cwd=folder)
        git("fetch", "-q", "--depth=1", "origin", COMMIT, cwd=folder)
        read = Archive(folder)
        for path, src in sorted(missing.items()):
            data = edition(read, src["upstream_id"])[1]
            if len(data) != src["size_bytes"] or hashlib.sha256(data).hexdigest() != src["checksum_sha256"]:
                sys.exit(f"the text of {src['upstream_id']} is not the one in the catalog")
            files[path] = data
        read.reader.stdin.close()
        read.reader.wait()
    commit(files, f"v{VERSION}: {len(files)} texts from Ganjoor")
    print(f"Ganjoor: {len(files)} editions are in the repository", flush=True)


if __name__ == "__main__":
    store()
