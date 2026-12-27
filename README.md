# Open Islamic Repo

An open archive of Islamic scholarly works, with a catalog that connects them across the archives that hold them. One work, one permanent ID, every known edition: machine-readable text, printed PDF or manuscript scan.

**v0.0.2** holds 7,587 works in 12,090 editions, all in full text, from [OpenITI](https://openiti.org) release 2025.1.9. Every file is stored in this repository and has a size and a SHA-256 checksum.

Works whose authors died after 1374 AH (1955 CE) are not included, because they may still be under copyright.

This is an independent project. It is not affiliated with OpenITI or any other archive listed here.

## Get the data

Each [release](https://github.com/openislamicrepo/openislamicrepo/releases) carries these files:

| File | Content |
| :--- | :--- |
| `index.json` | All work records in one file |
| `sources.json` | Registry of upstream archives |
| `catalog.sqlite` | The same records with a full-text search table |
| `SHA256SUMS` | Checksums of the files above |

The latest catalog is always at:

```text
https://github.com/openislamicrepo/openislamicrepo/releases/latest/download/index.json
```

`catalog.sqlite` stores search text in a folded form: no diacritics, unified alif, ya, ta marbuta and kaf, and no leading `ال`. Fold a query the same way before matching; `fold()` in `.github/scripts/catalog.py` is the reference. Folding is for search only and never merges records.

## Structure

```text
catalog/
  works/000/oir-000001.json ...  one file per work, a folder for every thousand
  sources.json                   upstream archives and their licence status
  schema/                        JSON Schemas for both
text/
  openiti/0256/...               full texts, a folder for each year of death (AH)
  structured/                    parsed datasets: json, jsonl, xml, csv
media/
  pdf/  images/  audio/  video/
.github/                         release workflow and its script
```

`index.json` is built at release time and is not committed, so a change to one work is a change to one file.

Texts keep the file names of their archive, so they can be cited and compared. `text/works/` holds second copies of 116 texts at their v0.0.1 addresses; use the `path` in the catalog instead. `text/structured/` and `media/` are ready but hold no files yet.

The texts take about 21 GB. To work on the catalog without downloading them:

```text
git clone --filter=blob:none --sparse https://github.com/openislamicrepo/openislamicrepo
cd openislamicrepo
git sparse-checkout set catalog .github
```

Parsers, converters, the CLI and the apps live in a separate repository, `isrepo`. The only code here is the script that validates and packages the catalog and copies texts from their archives.

## Work records

| Field | Meaning |
| :--- | :--- |
| `id` | Permanent identifier, such as `oir-000023`. Never reused or changed. |
| `slug` | Readable name: `<death_year_hijri>-<author>-<title>`. It may be corrected later, so do not use it as a key. |
| `title`, `author` | `canonical` plus names by language code (`ar`, `fa`, `ota`, `tr`, `en`) |
| `author_death_hijri`, `author_death_ce` | Year of the author's death, approximate where sources differ |
| `composed_hijri`, `composed_ce` | Year of composition, or `null` when not recorded |
| `category` | One value from the list in the schema |
| `relations` | Links to other works: `commentary_on`, `abridgement_of`, `translation_of`, `selection_from`, `based_on` |
| `generated` | `true` when names, category and dates come from archive metadata and nobody has checked them yet |
| `sources` | Editions of the work |

Each entry in `sources` keeps the upstream ID, version and URL unchanged, and states:

| Field | Meaning |
| :--- | :--- |
| `role` | `primary` for the edition its archive prefers, otherwise `secondary` |
| `editor`, `publisher`, `publication_year`, `volumes` | Details of the printed edition, `null` when not recorded |
| `edition_note` | The archive's own description of the edition, as written there |
| `uncorrected_ocr` | `true` when the text was read by software and not corrected |
| `path`, `external_url` | Where the file is in this repository, and its address at the archive |
| `size_bytes`, `checksum_sha256` | For checking a download |
| `license` | Licence of that edition |
| `commercial_use`, `redistribution` | `true`, `false` or `"unknown"` |

Most records were generated from the metadata of OpenITI. Their Latin names follow its spelling, and the category is an estimate; `other` means that none could be assigned. Corrections are welcome.

An archive may attribute a work to an author whose authorship scholars dispute. The catalog follows the upstream attribution and takes no position.

## Sources

| ID | Archive | Status | Licence |
| :--- | :--- | :--- | :--- |
| `openiti` | [Open Islamicate Texts Initiative](https://openiti.org) | Active | CC BY-NC-SA 4.0 |
| `shamela` | [al-Maktaba al-Shamela](https://shamela.ws) | Planned | Not verified |
| `isam` | [İSAM](https://isam.org.tr) | Planned | Not verified |
| `almoheet` | [Al-Moheet Library](https://almoheetlibrary.com) | Planned | Not verified |
| `harvard-ihp` | [Harvard Islamic Heritage Project](https://library.harvard.edu/collections/islamic-heritage-project) | Planned | Not verified |
| `openislamicrepo` | Editions prepared by this project | Planned | Per item |

A file is stored here only when its licence allows redistribution. Until an archive's reuse terms are confirmed, the catalog only links to it.

## Contributing

1. Add the archive to `catalog/sources.json` if it is new.
2. Create `catalog/works/NNN/oir-NNNNNN.json` with the next free number, or add an entry to `sources` in an existing record. Check first that the work is not already listed; a commentary is a separate work linked through `relations`.
3. Put texts in `text/<source>/` and media in `media/<type>/`, set `path`, `size_bytes` and `checksum_sha256`, and keep the file byte for byte as published. A text may be up to 95 MB and a media file up to 10 MB; link anything larger through `external_url`.
4. Use UTF-8.

To check your change:

```text
pip install jsonschema
python .github/scripts/catalog.py validate
```

## Licence

The catalog records and schemas are released under [CC BY 4.0](LICENSE).

**The works themselves are not covered by that licence.** Each edition keeps the terms given in its own `license` field. All files now in `text/` come from OpenITI under CC BY-NC-SA 4.0: they may not be used commercially, and adaptations must be shared under the same licence.
