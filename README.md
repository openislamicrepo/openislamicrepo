# Open Islamic Repo

An open archive of Islamic scholarly works, with a catalog that connects them across the archives that hold them. One work, one permanent ID, every known edition with an ID of its own: machine-readable text, printed PDF or manuscript scan.

The archive holds 7,864 works in more than 12,600 editions, all in full text. They were gathered from ten open archives, listed under [Sources](#sources), and put in order here: the same work from different archives stands under one ID. Among them are 130 translations of the Quran in 81 languages. Every edition is stored in this repository and has a size and a SHA-256 checksum.

Works whose authors died after 1374 AH (1955 CE) are included only when their own publisher released them under an open licence. Modern translations and commentaries are included only when their publisher allows copies.

This is an independent project. It is not affiliated with any archive listed here.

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

The whole repository is also on [Hugging Face](https://huggingface.co/datasets/openislamicrepo/openislamicrepo), texts and latest release included. It is a copy, brought up to date after every release, with a list of all files and their checksums in `FILES.tsv`.

`catalog.sqlite` stores search text in a folded form: no diacritics, unified alif, ya, ta marbuta and kaf, and no leading `ال`. Fold a query the same way before matching; `fold()` in `.github/scripts/catalog.py` is the reference. Folding is for search only and never merges records.

## Structure

```text
catalog/
  works/000/oir-000001.json ...  one file per work, a folder for every thousand
  sources.json                   upstream archives and their licence status
  schema/                        JSON Schemas for both
text/
  openiti/0256/...               full texts, a folder for each year of death (AH)
  ganjoor/                       Persian books, one file for each
  tafsir-api/  hadith-api/ ...   texts of the other archives, a folder for each
  structured/                    parsed datasets: json, jsonl, xml, csv
media/
  pdf/  images/  audio/  video/
.github/                         release workflow and its scripts
```

`index.json` is built at release time and is not committed, so a change to one work is a change to one file.

Texts keep the file names of their archive, so they can be cited and compared. Ganjoor publishes poems one by one, so its books are joined here by `.github/scripts/ganjoor.py`; the wording is unchanged, and each file names its source, its licence and this change. `text/works/` holds second copies of 116 texts at their v0.0.1 addresses; use the `path` in the catalog instead. `text/structured/` and `media/` are ready but hold no files yet.

The texts take about 24 GB. To work on the catalog without downloading them:

```text
git clone --filter=blob:none --sparse https://github.com/openislamicrepo/openislamicrepo
cd openislamicrepo
git sparse-checkout set catalog .github
```

Parsers, converters, the CLI and the apps live in a separate repository, `isrepo`. The only code here validates and packages the catalog, copies texts from their archives, joins the poems of Ganjoor into books, keeps the Quran texts up to date and makes the copy on Hugging Face.

## Work records

| Field | Meaning |
| :--- | :--- |
| `id` | Permanent identifier, such as `oir-000023`. Never reused or changed. `https://openislamicrepo.com/oir-000023` opens its record, and the ID of an edition works there too. |
| `slug` | Readable name: `<death_year_hijri>-<author>-<title>`. It may be corrected later, so do not use it as a key. |
| `title`, `author` | `canonical` plus names by language code (`ar`, `fa`, `ota`, `tr`, `en`) |
| `author_death_hijri`, `author_death_ce` | Year of the author's death, approximate where sources differ |
| `composed_hijri`, `composed_ce` | Year of composition, or `null` when not recorded |
| `category` | One value from the list in the schema |
| `relations` | Links to other works: `commentary_on`, `abridgement_of`, `translation_of`, `selection_from`, `based_on` |
| `generated` | `true` when names, category and dates come from archive metadata and nobody has checked them yet |
| `sources` | Editions of the work |

Each entry in `sources` has an ID of its own, keeps the upstream ID, version and URL unchanged, and states:

| Field | Meaning |
| :--- | :--- |
| `id` | Permanent identifier of the edition, such as `oir-000023.ar.1`: the work, the language, and the number of the edition in that language. A corrected version of the same edition keeps it. The number says nothing about quality and is never given to another edition. |
| `role` | `primary` for the edition to read first, otherwise `secondary` |
| `editor`, `publisher`, `publication_year`, `volumes` | Details of the printed edition, `null` when not recorded |
| `edition_note` | The archive's own description of the edition, as written there |
| `uncorrected_ocr` | `true` when the text was read by software and not corrected |
| `path`, `external_url` | Where the file is in this repository, and its address at the archive |
| `parts` | File names, in order, when the edition is in several files; `path` and `external_url` are then their folder |
| `size_bytes`, `checksum_sha256` | For checking a download. For an edition in several files they cover all of them, joined with the three bytes `0A 1E 0A` between one file and the next |
| `license` | Licence of that edition |
| `commercial_use`, `redistribution` | `true`, `false` or `"unknown"` |

Most records were generated from the metadata of OpenITI. Their Latin names follow its spelling, and the category is an estimate; `other` means that none could be assigned. A `slug` that starts with `0000` belongs to a work without a single author of known date. Corrections are welcome.

An archive may attribute a work to an author whose authorship scholars dispute. The catalog follows the upstream attribution and takes no position.

## Sources

| ID | Archive | Status | Licence |
| :--- | :--- | :--- | :--- |
| `openislamicrepo` | Editions prepared by this project | Planned | Per item |
| `openiti` | [Open Islamicate Texts Initiative](https://openiti.org) | Active | CC BY-NC-SA 4.0 |
| `ganjoor` | [Ganjoor](https://ganjoor.net), Persian poetry and prose of authors who died before 1375 AH | Active | CC BY-NC-SA 4.0 |
| `tafsir-api` | [Tafsir API](https://github.com/spa5k/tafsir_api), Arabic commentaries of authors who died before 1375 AH | Active | MIT, as stated by the repository |
| `open-hadith-data` | [Open Hadith Data](https://github.com/mhashim6/Open-Hadith-Data) | Active | ODbL 1.0 |
| `hadith-api` | [Hadith API](https://github.com/fawazahmed0/hadith-api), Arabic texts | Active | Unlicense, as stated by the repository |
| `quran-json` | [Quran JSON](https://github.com/risan/quran-json), Arabic texts of the [Tanzil Project](https://tanzil.net) and [DigitalKhatt](https://digitalkhatt.org), and older translations | Active | CC BY 3.0, verbatim copies only (Tanzil); MIT (DigitalKhatt); CC BY-ND 4.0 ([ClearQuran](https://www.clearquran.com)); public domain |
| `quranenc` | [QuranEnc](https://quranenc.com), translations of the Quran | Active | QuranEnc.com terms: wording unchanged, source and version named, kept up to date |
| `quranpedia` | [Quranpedia](https://quranpedia.net), the Quran in the readings of Hafs, Shuba, Warsh, Qalun, al-Duri and al-Susi | Active | Quranpedia.net terms: source and version named, kept up to date |
| `openarabicpe` | [Open Arabic Periodical Editions](https://openarabicpe.github.io) | Active | CC BY-SA 4.0 |
| `corpus-coranicum` | [Corpus Coranicum](https://corpuscoranicum.de), Berlin-Brandenburg Academy of Sciences and Humanities | Active | CC BY-SA 4.0 |
| `shamela` | [al-Maktaba al-Shamela](https://shamela.ws) | Planned | Not verified |
| `isam` | [İSAM](https://isam.org.tr) | Planned | Not verified |
| `almoheet` | [Al-Moheet Library](https://almoheetlibrary.com) | Planned | Not verified |
| `harvard-ihp` | [Harvard Islamic Heritage Project](https://library.harvard.edu/collections/islamic-heritage-project) | Planned | Not verified |

A file is stored here only when its licence allows redistribution. Until an archive's reuse terms are confirmed, the catalog only links to it.

### Texts that change

QuranEnc and Quranpedia correct their texts and ask that copies follow. On the first day of every month, `.github/scripts/refresh.py` looks for new versions, stores them beside the old ones (`text/quranenc/<name>-<version>.json`) and publishes a new release. A change to a letter of the Arabic text or to the division of its verses is never taken over by the script; a person has to look at it first.

## Contributing

1. Add the archive to `catalog/sources.json` if it is new.
2. Create `catalog/works/NNN/oir-NNNNNN.json` with the next free number, or add an entry to `sources` in an existing record. A new edition takes the next number of its language. Check first that the work is not already listed; a commentary is a separate work linked through `relations`.
3. Put texts in `text/<source>/` and media in `media/<type>/`, set `path`, `size_bytes` and `checksum_sha256`, and keep the file byte for byte as published. A text may be up to 95 MB and a media file up to 10 MB; link anything larger through `external_url`.
4. Use UTF-8.

To check your change:

```text
pip install jsonschema
python .github/scripts/catalog.py validate
```

## Licence

The catalog records and schemas are released under [CC BY 4.0](LICENSE).

**The works themselves are not covered by that licence.** Each edition keeps the terms given in its own `license` field. The files in `text/openiti/`, `text/ganjoor/` and `text/works/` are under CC BY-NC-SA 4.0: they may not be used commercially, and adaptations must be shared under the same licence. The Quran texts of the Tanzil Project may be copied only without any change, with credit and a link to [tanzil.net](https://tanzil.net).

If you hold the rights to a text here and object to it, write to info@openislamicrepo.com.
