#!/usr/bin/env python3
"""Controleert alle edities in editions/ op de regels uit REDACTIE.md en FERMENTATIE.md.

Gepubliceerd is wat in editions/index.json staat. Een nieuwere editions/<id>.json die daar nog niet in staat, is een
concept: de wekelijkse routine schrijft het, de Action "Trends en foto's meten" meet het en zet het pas live
(in index.json) als het de regels haalt. Het nieuwste concept wordt ook gecontroleerd.

Trendregel (vanaf editie 4, oudere edities blijven zoals ze zijn): minstens 3 van de recepten zijn echt in trek,
en minstens 1 daarvan is trending op Instagram. In trek is: Google Trends zegt Nieuw, Seizoen, Piek of Stijgt, of de
Instagram-post achter het recept (veld `instagram`) is trending volgens scripts/instagram_trend.py: een uitschieter
(minstens 5× normaal voor dat account, afgelopen 4 weken) of een oudere post die er deze week veel bij kreeg.
- Nog niet gemeten (concept, direct na het schrijven): de eerste zoekterm (trendTerms[0]) is een stijger uit
  data/buzz.json die Google Trends al in trek noemt, of de Instagram-post staat in de lijst van instagram_trend.py.
- Gemeten (--gemeten <id>, in de Action na de meting): de gemeten labels (`spark` en `igTrend`) tellen. Ontbreekt de
  meting, dan telt het recept niet mee.

Gebruik: python3 scripts/check_edition.py                    (exit 1 bij fouten)
         python3 scripts/check_edition.py --gemeten 2026-46   (trendregel op de gemeten labels van die editie)
"""
import datetime as dt
import json
import pathlib
import re
import sys

import instagram_trend

ROOT = pathlib.Path(__file__).resolve().parent.parent
ED = ROOT / "editions"
TINTS = {"sage", "sky", "blush", "persimmon", "mustard"}
OLD_TINTS = {"lavender", "peach", "rose", "butter"}  # uit de eerste versie, nog geldig
COVERS = {"navy", "ink", "kaki", "moss"}
UNITS = {"g", "ml", ""}
RESERVED = re.compile(r"^(deze-week|archief|zoek|fermentatie|editie-.*|fermentatie-.*)$")
SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

errors, warnings = [], []


def err(where, msg):
    errors.append(f"{where}: {msg}")


def warn(where, msg):
    warnings.append(f"{where}: {msg}")


def need(obj, keys, where):
    for k in keys:
        if obj.get(k) in (None, "", []):
            err(where, f"veld '{k}' ontbreekt of is leeg")


def check_ingredients(items, where):
    for i, ing in enumerate(items or []):
        w = f"{where} ingrediënt {i + 1}"
        if not ing.get("item"):
            err(w, "geen omschrijving")
        if ing.get("qty") is not None and not isinstance(ing["qty"], (int, float)):
            err(w, "qty moet een getal zijn")
        if (ing.get("unit") or "") not in UNITS:
            err(w, f"eenheid '{ing.get('unit')}' is niet metrisch (alleen g, ml of leeg)")


VIDEO_IDS = {"youtube": r"[\w-]{11}", "instagram": r"[\w-]{5,40}", "tiktok": r"\d{8,25}"}


def check_video(v, where):
    """Optioneel: een video van de maker zelf. Het recept staat er altijd ook in tekst bij (ingredients en steps)."""
    if v is None:
        return
    if not isinstance(v, dict):
        return err(where, "video moet een object zijn met platform, id en url")
    platform = v.get("platform")
    if platform not in VIDEO_IDS:
        return err(where, f"video.platform '{platform}' is onbekend ({', '.join(VIDEO_IDS)})")
    if not re.fullmatch(VIDEO_IDS[platform], str(v.get("id", ""))):
        err(where, f"video.id '{v.get('id')}' is geen geldig {platform}-id")
    if not str(v.get("url", "")).startswith("https://"):
        err(where, "video.url moet een https-link zijn")
    if "vertical" in v and not isinstance(v["vertical"], bool):
        err(where, "video.vertical moet true of false zijn")


def check_recipe(r, where, seen):
    need(r, ["slug", "title", "dek", "category", "minutes", "servings", "ingredients", "steps", "photoCredit", "tint", "glyph", "trend"], where)
    slug = r.get("slug", "")
    if slug and not SLUG.match(slug):
        err(where, f"slug '{slug}' mag alleen kleine letters, cijfers en streepjes bevatten")
    if RESERVED.match(slug or ""):
        err(where, f"slug '{slug}' botst met een vaste route van de site")
    if slug in seen:
        err(where, f"slug '{slug}' bestaat al in {seen[slug]}")
    seen[slug] = where
    if r.get("tint") and r["tint"] not in TINTS | OLD_TINTS:
        err(where, f"tint '{r['tint']}' is onbekend ({', '.join(sorted(TINTS))})")
    if r.get("glyph") and len(r["glyph"]) != 1:
        err(where, "glyph moet precies één teken zijn")
    if r.get("photo"):
        if not str(r["photo"]).startswith("https://"):
            err(where, "photo moet een https-link zijn")
        if "cdninstagram" in str(r["photo"]) or "fbcdn" in str(r["photo"]) or "instagram.com" in str(r["photo"]):
            err(where, "photo mag geen adres van Instagram zijn (dat verloopt); laat photo weg, dan haalt GitHub de foto van de post op (veld instagram)")
    elif not instagram_trend.code(r.get("instagram")):
        err(where, "geen photo: dat mag alleen bij een recept dat van Instagram zelf komt (veld instagram met de url van de post)")
    check_video(r.get("video"), where)
    t = r.get("trend") or {}
    if r.get("trend") and not (t.get("text") and t.get("source")):
        err(where, "trend heeft 'source' en 'text' nodig")
    if re.search(r"[+-]\d+\s?%", t.get("text", "")):
        err(where, "trend-tekst bevat een kaal percentage; schrijf het in woorden")
    if not r.get("tip"):
        warn(where, "geen tip (voor kinderen)")
    check_ingredients(r.get("ingredients"), where)
    mise = r.get("mise")
    if mise is None:
        warn(where, "geen mise (mise en place: wat je klaarzet voor je begint)")
    elif not (isinstance(mise, list) and 2 <= len(mise) <= 4 and all(isinstance(x, str) and x.strip() for x in mise)):
        err(where, "mise moet een lijst van 2 tot 4 korte regels zijn")
    elif any(len(x) > 80 for x in mise):
        err(where, "mise: houd elke regel korter dan 80 tekens")
    if not r.get("trendTerms"):
        warn(where, "geen trendTerms (zoektermen voor Google Trends); de titel wordt gebruikt")
    elif not (isinstance(r["trendTerms"], list) and all(isinstance(x, str) and x.strip() for x in r["trendTerms"]) and len(r["trendTerms"]) <= 3):
        err(where, "trendTerms moet een lijst van 1 tot 3 zoektermen zijn")
    check_signals(r.get("signals"), where)
    if r.get("source") and r["source"] not in SOURCES:
        err(where, f"source '{r['source']}' staat niet in data/sources.csv")
    if r.get("instagram") and not instagram_trend.code(r["instagram"]):
        err(where, "instagram moet de url van een Instagram-post zijn (https://www.instagram.com/p/… of /reel/…)")
    sp = r.get("spark")
    if sp is not None:
        if sp.get("label") not in SPARK_LABELS:
            err(where, f"spark.label '{sp.get('label')}' is onbekend ({', '.join(sorted(SPARK_LABELS))})")
        if not (isinstance(sp.get("weeks"), list) and len(sp["weeks"]) == 52 and all(isinstance(x, int) for x in sp["weeks"])):
            err(where, "spark.weeks moet 52 hele getallen zijn (maak spark met scripts/trends_spark.py)")
        if not sp.get("text"):
            err(where, "spark.text ontbreekt")


SOURCES = {}
if (ROOT / "data" / "sources.csv").exists():
    import csv
    with (ROOT / "data" / "sources.csv").open(newline="") as _f:
        SOURCES = {row["id"]: row for row in csv.DictReader(_f)}
SPARK_LABELS = {"Nieuw", "Seizoen", "Piek", "Stijgt", "Stabiel", "Dalend"}
TRENDING = {"Nieuw", "Seizoen", "Piek", "Stijgt"}
TREND_RULE_FROM = 4   # editienummer vanaf waar de trendregel hard is; 1 t/m 3 blijven zoals ze zijn
MEASURED = sys.argv[sys.argv.index("--gemeten") + 1] if "--gemeten" in sys.argv else None


def rising_trending():
    """{zoekterm: label} van de stijgers in data/buzz.json die Google Trends al in trek noemt."""
    try:
        b = json.loads((ROOT / "data" / "buzz.json").read_text())
    except Exception:  # noqa: BLE001
        return {}
    return {r["phrase"].lower(): r["google"]["label"] for r in b.get("rising", [])
            if (r.get("google") or {}).get("label") in TRENDING}


CONCEPT_FROM = 5   # vanaf dit editienummer: het beste van Instagram (4 gerechten + 1 zoet, minstens 4 van Instagram)


def instagram_rule(ed, where, concept):
    """Vanaf Nº 05. 4 gerechten en 1 baksel of zoet; minstens 4 van de 5 zijn een hit op Instagram, de vijfde ook
    of een seizoensgerecht volgens Google Trends (label Seizoen); hooguit 1 recept per maker."""
    recipes = ed.get("recipes", [])
    if ed.get("trendUitzondering"):
        return
    sweet = [r for r in recipes if r.get("category") in instagram_trend.SWEET]
    if len(recipes) != 5 or len(sweet) != 1:
        err(where, f"{len(recipes)} recepten waarvan {len(sweet)} zoet; nodig: 4 gerechten en precies 1 baksel of zoet "
                   f"(category een van: {', '.join(sorted(instagram_trend.SWEET))})")
    asian = sum("Aziatisch" in (r.get("tags") or []) for r in recipes if r not in sweet)
    if asian < 2:
        warn(where, f"maar {asian} van de gerechten is Aziatisch (liefst minstens 2, tag 'Aziatisch')")
    measured = not (concept and MEASURED != ed.get("id"))
    if measured:
        insta = [r for r in recipes if instagram_trend.counts(r.get("igTrend"))]
        season = [r for r in recipes if r not in insta and (r.get("spark") or {}).get("label") == "Seizoen"]
        makers = [(r.get("igTrend") or {}).get("source") or (r.get("igTrend") or {}).get("name") for r in insta]
    else:
        today = dt.date.fromisoformat(ed["date"]) if ed.get("date") else None
        pool = {instagram_trend.code(s["url"]): s for s in instagram_trend.trending(today)}
        rising = rising_trending()
        insta = [r for r in recipes if instagram_trend.code(r.get("instagram")) in pool]
        season = [r for r in recipes if r not in insta and rising.get(((r.get("trendTerms") or [""])[0] or "").lower()) == "Seizoen"]
        makers = [pool[instagram_trend.code(r["instagram"])]["source"] for r in insta]
    rest = [r.get("slug") for r in recipes if r not in insta and r not in season]
    if len(insta) < 4 or rest or len(season) > 1:
        how = "gemeten hit op Instagram (igTrend)" if measured else "post uit TRENDING OP INSTAGRAM (veld instagram)"
        err(where, f"{len(insta)} van de {len(recipes)} recepten hebben een {how}; nodig: minstens 4, en de vijfde ook of een "
                   f"seizoensgerecht (Google Trends: Seizoen{'' if measured else ', als eerste trendTerm'}). Voldoet niet: {', '.join(rest) or '-'}")
    double = sorted({m for m in makers if m and makers.count(m) > 1})
    if double:
        err(where, f"meer dan 1 recept van dezelfde maker ({', '.join(double)}); hooguit 1 per maker per editie")


def trend_rule(ed, where, concept):
    """Minstens 3 recepten echt in trek, waarvan minstens 1 op Instagram. Fout vanaf editie TREND_RULE_FROM,
    daarvoor alleen een waarschuwing (en geen Instagram-eis)."""
    recipes = ed.get("recipes", [])
    hard = (ed.get("number") or 0) >= TREND_RULE_FROM and not ed.get("trendUitzondering")  # met de hand toch gepubliceerd
    if concept and MEASURED != ed.get("id"):
        rising = rising_trending()
        ig_now = {instagram_trend.code(s["url"]) for s in instagram_trend.trending(
            dt.date.fromisoformat(ed["date"]) if ed.get("date") else None)}
        google = [r for r in recipes if ((r.get("trendTerms") or [""])[0] or "").lower() in rising]
        insta = [r for r in recipes if instagram_trend.code(r.get("instagram")) in ig_now]
        good = {r["slug"] for r in google + insta}
        if hard and len(good) < 3:
            options = ", ".join(sorted(rising)) or "(data/buzz.json heeft nog geen stijgers met een Google-label)"
            err(where, f"maar {len(good)} recepten zijn nu al aantoonbaar in trek (nodig: 3). Zet bij een recept een stijger "
                       f"als eerste trendTerm ({options}) of de url van een post uit TRENDING OP INSTAGRAM als \"instagram\".")
        if hard and not insta:
            err(where, "geen enkel recept komt uit TRENDING OP INSTAGRAM (nodig: minstens 1). Kies een gerecht uit die lijst "
                       "(python3 scripts/summary.py) en zet de url van de post in het recept als \"instagram\".")
        return
    google = [r for r in recipes if (r.get("spark") or {}).get("label") in TRENDING]
    insta = [r for r in recipes if instagram_trend.counts(r.get("igTrend"))]
    good = {r["slug"] for r in google + insta}
    if len(good) < 3:
        labels = ", ".join(f"{r.get('slug')}: {(r.get('spark') or {}).get('label', 'niet gemeten')}"
                           + (f" / Instagram {r['igTrend']['ratio']}×" if r.get("igTrend") else "") for r in recipes)
        msg = (f"maar {len(good)} van de {len(recipes)} recepten zijn echt in trek (nodig: 3; Google Trends Nieuw, Seizoen, "
               f"Piek of Stijgt, of trending op Instagram). {labels}")
        (err if hard else warn)(where, msg)
    if hard and not insta:
        err(where, "geen recept is gemeten trending op Instagram (nodig: minstens 1 met een igTrend die meetelt: "
                   "uitschieter of groeit nu, zie scripts/instagram_trend.py).")
SIGNAL_KEYS = {"source", "metric", "value", "unit", "period", "geo", "url", "note"}


def check_signals(items, where):
    for i, s in enumerate(items or []):
        w = f"{where} signal {i + 1}"
        if not isinstance(s, dict):
            err(w, "moet een object zijn")
            continue
        if set(s) - SIGNAL_KEYS:
            err(w, f"onbekende velden {sorted(set(s) - SIGNAL_KEYS)} (toegestaan: {', '.join(sorted(SIGNAL_KEYS))})")
        need(s, ["source", "metric", "period"], w)
        if "value" in s and not isinstance(s["value"], (int, float)):
            err(w, "value moet een getal zijn (zet tekst in 'note')")


FERMENTS = []
if (ROOT / "data" / "ferments.json").exists():
    FERMENTS = json.loads((ROOT / "data" / "ferments.json").read_text())["ferments"]


def library_item(title):
    t = title.lower()
    for f in FERMENTS:
        if f["naam"].lower() in t or t in f["naam"].lower() or any(a in t for a in f["ook"]):
            return f
    return None


def check_ferment(f, where, recipes, seen):
    need(f, ["slug", "title", "glyph", "lede", "teaser", "ingredients", "steps", "ok", "bad", "kids", "sources", "timeline", "science"], where)
    slug = f.get("slug", "")
    if slug in seen:
        err(where, f"slug '{slug}' bestaat al in {seen[slug]}")
    seen[slug] = where
    if f.get("usedIn") and f["usedIn"] not in {r.get("slug") for r in recipes}:
        err(where, f"usedIn '{f['usedIn']}' is geen recept uit deze editie")
    check_ingredients(f.get("ingredients"), where)
    lib = library_item(f.get("title", ""))
    mode = (lib or {}).get("zout") or ("afspoelen" if f.get("saltMode") == "afspoelen" else "pct")
    if FERMENTS and not lib:
        err(where, f"'{f.get('title')}' staat niet in de bibliotheek (data/ferments.json, FERMENTATIE.md §9)")
    # FERMENTATIE.md §2: zout gewogen in grammen
    salts = [i for i in f.get("ingredients", []) if "zout" in i.get("item", "").lower()]
    if not salts and mode != "geen":
        err(where, "geen zout in de ingrediënten (FERMENTATIE.md §2)")
    for s in salts:
        if s.get("unit") != "g":
            err(where, "zout moet in grammen gewogen worden (FERMENTATIE.md §2)")
        if "jodium" not in s.get("item", "").lower():
            err(where, "zout moet 'zonder jodium' vermelden (FERMENTATIE.md §2)")
    # Hoeveel maak je?: groente + water (base) en zout moeten herkenbaar zijn, zout 2–5 % van dat gewicht
    ings = f.get("ingredients", [])
    base = [i for i in ings if i.get("base")]
    if not base:
        err(where, "geen ingrediënten met \"base\": true (groente en water die samen het gewicht voor 'Hoeveel maak je?' vormen)")
    for i in base:
        if i.get("unit") not in ("g", "ml") or not isinstance(i.get("qty"), (int, float)):
            err(where, f"base-ingrediënt '{i.get('item')}' moet in g of ml")
    salt = [i for i in ings if i.get("salt")]
    if mode == "geen":
        if salt:
            err(where, "dit ferment gaat zonder zout (bibliotheek), maar er staat een ingrediënt met \"salt\": true")
    elif len(salt) != 1:
        err(where, "precies één ingrediënt moet \"salt\": true hebben")
    elif base and mode != "afspoelen":
        # zout als percentage: van groente + water samen, of bij shio koji van het gewicht van de koji
        ref = [i for i in base if "koji" in i.get("item", "").lower()] if mode == "koji" else base
        total = sum(i.get("qty") or 0 for i in ref)
        pct = salt[0]["qty"] / total * 100 if total else 0
        lo, hi = ((lib or {}).get("min", 2), (lib or {}).get("max", 5))
        if not lo - 0.05 <= pct <= hi + 0.05:
            of = "de koji" if mode == "koji" else "groente + water"
            err(where, f"zout is {pct:.1f} % van {of}; voor {(lib or {}).get('naam', 'dit ferment')} moet dat {lo:g}–{hi:g} % zijn (FERMENTATIE.md §9)")
    keys = {i.get("key") for i in ings if i.get("key")} | {"totaal"}
    for s in f.get("steps", []):
        for k in re.findall(r"\{([a-z]+)\}", s):
            if k not in keys:
                err(where, f"stap gebruikt {{{k}}}, maar geen ingrediënt heeft \"key\": \"{k}\"")
    text = " ".join(f.get("steps", []) + [x.get("text", "") for x in f.get("timeline", [])] + [x.get("value", "") for x in f.get("facts", [])]).lower()
    brine = mode in ("pct", "afspoelen") and (lib or {}).get("lijn", "klassiek") == "klassiek"   # groente in pekel
    checks = [
        (r"\b(1[89]|2[0-8])\s?[–-]\s?(2[0-8])\s?°c|\b(18|19|2[0-8])\s?°c", "geen temperatuur genoemd (§3)"),
        *([(r"5\s?cm", "geen 5 cm kopruimte (§5)"),
           (r"onder|boven de", "niets over de groente onder het vocht houden (§5)"),
           (r"pekel", "geen pekel om bij te vullen (§2)"),
           (r"ph", "geen pH-controle genoemd (§4)")] if brine else []),
        *([(r"ph", "geen pH-controle genoemd (verplicht bij chilisaus, §4)")] if lib and "chili" in lib["naam"].lower() else []),
        (r"heet|sop|schoon", "niets over een schone pot (§5)"),
        (r"koelkast", "niets over bewaren in de koelkast (§7)"),
    ]
    for pattern, msg in checks:
        if not re.search(pattern, text):
            err(where, msg)
    bad = f.get("bad", "").lower()
    for word in ("schimmel", "slijm", "rot"):
        if word not in bad:
            err(where, f"'bad' noemt '{word}' niet als reden om weg te gooien (§6)")
    for s in f.get("sources", []):
        if not str(s.get("url", "")).startswith("https://"):
            err(where, "elke bron heeft een https-link nodig")


def check_english(ed, eid):
    """editions/en/<id>.json (Engelse versie, REDACTIE.md stap 8b): alleen vertaalde teksten, en lijsten even lang als in de editie,
    want de site legt ze per positie over het origineel."""
    path = ED / "en" / f"{eid}.json"
    if not path.exists():
        return
    where = f"editions/en/{eid}.json"
    try:
        en = json.loads(path.read_text())
    except json.JSONDecodeError as e:
        err(where, f"geen geldige JSON: {e}")
        return
    if not isinstance(en, dict):
        err(where, "moet een object zijn")
        return
    m = en.get("mail")
    if m is not None and (not isinstance(m.get("subject"), str) or not 10 <= len(m["subject"]) <= 70 or len(m.get("preview") or "") > 120):
        err(where, "mail.subject moet tekst zijn van 10 tot 70 tekens, mail.preview hooguit 120")
    elif m is None and ed.get("mail"):
        warn(where, "mail ontbreekt: de Engelse nieuwsbrief krijgt dan een standaard-onderwerpregel")
    by_slug = {r.get("slug"): r for r in ed.get("recipes", [])}
    pairs = [(f"recept {slug}", by_slug.get(slug), tr) for slug, tr in (en.get("recipes") or {}).items()]
    if en.get("ferment"):
        pairs.append(("ferment", ed.get("ferment"), en["ferment"]))
    for slug in by_slug:
        if slug not in (en.get("recipes") or {}):
            warn(where, f"recept {slug} is niet vertaald (Engelse lezers zien dan Nederlands)")
    for name, orig, tr in pairs:
        if orig is None:
            err(where, f"{name} staat niet in editions/{eid}.json")
            continue
        for key in ("ingredients", "steps", "mise", "facts", "timeline", "science"):
            if key in tr and len(tr[key]) != len(orig.get(key) or []):
                err(where, f"{name}: '{key}' heeft {len(tr[key])} regels, de editie {len(orig.get(key) or [])} (zelfde volgorde en aantal nodig)")
        if "steps" in tr and name == "ferment":
            for i, (a, b) in enumerate(zip(orig.get("steps") or [], tr["steps"])):
                if sorted(re.findall(r"\{[a-z]+\}", a)) != sorted(re.findall(r"\{[a-z]+\}", b)):
                    err(where, f"ferment stap {i + 1}: de {{…}}-plekken moeten gelijk blijven aan het origineel")
        for k in ("slug", "qty", "unit", "photo", "spark", "igTrend") if name != "ferment" else ("slug", "number"):
            if k in tr and not (k == "spark" and set(tr[k]) <= {"text"}):
                err(where, f"{name}: '{k}' hoort niet in de vertaling (alleen teksten)")


def main():
    try:
        index = json.loads((ED / "index.json").read_text())
    except Exception as e:  # noqa: BLE001
        print(f"editions/index.json is niet te lezen: {e}")
        return 1
    ids = index.get("editions", [])
    if len(ids) != len(set(ids)):
        err("index.json", "een editie staat er dubbel in")
    # het nieuwste concept (een editie die nog niet in index.json staat) controleren we mee, als nieuwste editie
    concepts = sorted(p.stem for p in ED.glob("*-*.json") if re.fullmatch(r"\d{4}-\d{2}", p.stem) and p.stem not in ids and (not ids or p.stem > max(ids)))
    concept = concepts[-1] if concepts else None
    if MEASURED and MEASURED not in ids + concepts:
        err("--gemeten", f"editions/{MEASURED}.json bestaat niet")
    ids_all = ([concept] if concept else []) + ids
    seen, numbers, prev_cover = {}, {}, None
    md = (ROOT / "FERMENTATIE.md").read_text() if (ROOT / "FERMENTATIE.md").exists() else ""
    library = md.split("## 9.", 1)[1].split("## Bronnen", 1)[0].lower() if "## 9." in md else ""
    recent_ferments = []
    for eid in reversed(ids_all):  # oud naar nieuw
        path = ED / f"{eid}.json"
        where = f"editions/{eid}.json"
        if not path.exists():
            err("index.json", f"{eid} staat in de lijst maar het bestand bestaat niet")
            continue
        try:
            ed = json.loads(path.read_text())
        except json.JSONDecodeError as e:
            err(where, f"geen geldige JSON: {e}")
            continue
        need(ed, ["id", "number", "year", "week", "date", "intro", "recipes"], where)
        check_english(ed, eid)
        m = ed.get("mail")
        if m is not None:
            if not isinstance(m.get("subject"), str) or not 10 <= len(m["subject"]) <= 70:
                err(where, "mail.subject moet tekst zijn van 10 tot 70 tekens (langer valt weg in de inbox)")
            if m.get("preview") is not None and (not isinstance(m["preview"], str) or len(m["preview"]) > 120):
                err(where, "mail.preview mag hooguit 120 tekens zijn")
        elif ed.get("number", 0) >= 3:
            err(where, "mail.subject ontbreekt: schrijf een onderwerpregel voor de nieuwsbrief (REDACTIE.md stap 7)")
        # nog niet gemeten maar wel in index.json: dan zou het live staan zonder dat de trendregel getoetst is
        if eid != concept and (ed.get("number") or 0) >= TREND_RULE_FROM and not ed.get("trendUitzondering") \
                and not any(r.get("spark") or r.get("igTrend") for r in ed.get("recipes", [])):
            err(where, "staat in editions/index.json maar is nog niet gemeten. Haal het id uit editions/index.json: "
                       "GitHub zet de editie zelf live na de meting, als de trendregel klopt (REDACTIE.md stap 10).")
        if str(ed.get("date", "")) >= "2026-11-07":
            core = sum((SOURCES.get(r.get("source") or "") or {}).get("tier") == "core" for r in ed.get("recipes", []))
            if core < 3 and (ed.get("number") or 0) < CONCEPT_FROM:
                warn(where, f"maar {core} van de recepten komen van een kernbron (doel: minstens 3, veld 'source')")
            (instagram_rule if (ed.get("number") or 0) >= CONCEPT_FROM else trend_rule)(ed, where, eid == concept)
        for i, wt in enumerate(ed.get("watch") or []):
            ww = f"{where} watch {i + 1}"
            need(wt, ["term", "source"], ww)
            check_signals(wt.get("signals"), ww)
        if ed.get("id") != eid:
            err(where, f"id '{ed.get('id')}' hoort '{eid}' te zijn")
        try:
            d = dt.date.fromisoformat(ed.get("date", ""))
            y, w, _ = d.isocalendar()
            if (y, w) != (ed.get("year"), ed.get("week")) or eid != f"{y}-{w:02d}":
                err(where, f"datum {d} valt in week {y}-{w:02d}, niet in {eid}")
            if d.weekday() != 5:
                warn(where, f"datum {d} is geen zaterdag")
        except ValueError:
            err(where, "date moet JJJJ-MM-DD zijn")
        n = ed.get("number")
        if n in numbers:
            err(where, f"nummer {n} is al gebruikt door {numbers[n]}")
        numbers[n] = eid
        cover = (ed.get("cover") or {}).get("color")
        if cover and cover not in COVERS:
            err(where, f"cover.color '{cover}' is onbekend ({', '.join(sorted(COVERS))})")
        if cover and cover == prev_cover:
            warn(where, "zelfde omslagkleur als de vorige editie")
        prev_cover = cover or prev_cover
        recipes = ed.get("recipes", [])
        if not 4 <= len(recipes) <= 6:
            err(where, f"{len(recipes)} recepten; verwacht 5 (4 tot 6)")
        for i, r in enumerate(recipes):
            check_recipe(r, f"{where} recept {i + 1} ({r.get('slug', '?')})", seen)
        if "ferment" in ed:
            check_ferment(ed["ferment"], f"{where} ferment", recipes, seen)
            title = ed["ferment"].get("title", "").lower()
            if title in recent_ferments[-4:]:
                warn(f"{where} ferment", "zelfde ferment als in een van de laatste 4 edities")
            recent_ferments.append(title)
        elif n and n >= 2:
            err(where, "geen Fermentatie van de week")
    for w in warnings:
        print("let op:", w)
    for e in errors:
        print("FOUT:  ", e)
    extra = f" (plus concept {concept}, nog niet live)" if concept else ""
    print(f"{len(ids)} editie(s) gecontroleerd{extra}: {len(errors)} fout(en), {len(warnings)} waarschuwing(en).")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
