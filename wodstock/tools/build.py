#!/usr/bin/env python3
"""Validate Wodstock inputs and render one offline HTML. Preview by default."""
import argparse
import json
import re
import sys
import tempfile
import unicodedata
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARKER = "__WOD_DATA__"
DAYS = {11, 12, 13}
CANONICAL_URL = "https://dirkaudaz02.github.io/Competencias-CrossFit-2026/wodstock/"
VENUES = {"Red Bull Arena", "Cancha", "HWM Arena"}
PUBLIC_ATHLETE_FIELDS = {"name", "category", "box", "boxes", "heat", "lane"}
PUBLIC_ASSIGNMENT_FIELDS = {"name", "heat", "lane"}

def normal(s):
    return " ".join("".join(c for c in unicodedata.normalize("NFKD", s.casefold())
                           if not unicodedata.combining(c)).split())

def category_parts(text):
    return set(normal(re.sub(r'\b(?:heat\s+|h-)\d+\b', '', x, flags=re.I))
               for x in text.split('/'))

def valid_lane(value):
    return type(value) is int and 1 <= value <= 20

def minute(value):
    if not isinstance(value, str) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', value):
        raise ValueError(f"Hora inválida: {value!r}")
    return int(value[:2]) * 60 + int(value[3:])

def clean_text(value):
    return isinstance(value, str) and 0 < len(value.strip()) <= 160 and not re.search(
        r"@|https?://|\+?56[\s-]?9[\s-]?\d{8}|\b\d{1,2}\.\d{3}\.\d{3}-[\dkK]\b", value)

def sealed_json(value):
    return (json.dumps(value, ensure_ascii=False, separators=(',', ':'))
            .replace('<', r'\u003c').replace('>', r'\u003e').replace('&', r'\u0026')
            .replace('\u2028', r'\u2028').replace('\u2029', r'\u2029'))

def checked(schedule_doc, roster_doc, scores_doc):
    errors, warnings, rows = [], [], defaultdict(list)
    heat_info = {}
    for h in schedule_doc["heats"]:
        n = h["heat"]
        if type(n) is not int or n in heat_info or h["block"] not in {"AM", "PM"} or not clean_text(h["category"]):
            errors.append(f"Heat duplicado o inválido: {h!r}")
        heat_info[n] = h
    occupied = set()
    event_keys = set()
    venue_windows = defaultdict(list)
    for s in schedule_doc["schedule"]:
        n, d, venue = s["heat"], s["day"], s["venue"]
        t, cap = minute(s["time"]), (minute(s["cap"]) if s["cap"] != "TBA" else 0)
        key, event_key = (d, venue, t), (d, n, s["wod"])
        if d not in DAYS or venue not in VENUES or s["block"] not in {"AM","PM"} or not clean_text(s["wod"]) or not clean_text(s["category"]):
            errors.append(f"Fecha, escenario, bloque o WOD inválido: {s!r}")
        if key in occupied:
            errors.append(f"Dos actividades a la misma hora y escenario: {d}, {venue}, {s['time']}")
        occupied.add(key)
        if cap:
            venue_windows[d,venue].append((t,t+cap,s["wod"]))
        if n is not None:
            if type(n) is not int or n not in heat_info or s["block"] != heat_info[n]["block"]:
                errors.append(f"Heat inexistente o bloque incorrecto: {d}, {n}")
            if event_key in event_keys:
                errors.append(f"WOD duplicado para heat: {d}, {n}, {s['wod']}")
            event_keys.add(event_key)
            rows[d,n].append(s)
    for key, windows in venue_windows.items():
        for prev, cur in zip(sorted(windows), sorted(windows)[1:]):
            if cur[0] < prev[1]:
                errors.append(f"Actividades solapadas en escenario {key}: {prev[2]} / {cur[2]}")
    for a in schedule_doc["awards"]:
        minute(a["time"])
        if a["day"] not in DAYS or a["block"] not in {"AM","PM"}:
            errors.append(f"Premiación inválida: {a!r}")
    if scores_doc.get("results") != [] or scores_doc.get("source") is not None or scores_doc.get("checkedAt") is not None:
        errors.append("Los puntajes aún no tienen un flujo público activo. Mantener puntajes.json vacío.")

    def athlete_window(day, heat, name):
        slots = sorted(rows[day,heat], key=lambda s: minute(s["time"]))
        if not slots:
            errors.append(f"Sin horarios para {name}: día {day}, heat {heat}")
        for prior, current in zip(slots, slots[1:]):
            start = minute(prior["time"])
            dur = minute(prior["cap"]) if prior["cap"] != "TBA" else 0
            next_start = minute(current["time"])
            if next_start == start or next_start < start + dur:
                errors.append(f"Cruce horario para {name}: día {day}, {prior['time']} / {current['time']}")

    friday = defaultdict(list)
    seen_lanes = set()
    for a in roster_doc["athletes"]:
        name, heat, lane = a["name"], a["heat"], a["lane"]
        if (set(a) - PUBLIC_ATHLETE_FIELDS or not clean_text(name) or not clean_text(a["category"])
                or ("box" in a and not clean_text(a["box"]))
                or ("boxes" in a and (not isinstance(a["boxes"],list) or not all(clean_text(x) for x in a["boxes"])))
                or type(heat) is not int
                or heat not in heat_info or not valid_lane(lane)):
            errors.append(f"Registro inválido en la nómina del viernes: {name!r}")
        if (heat, lane) in seen_lanes:
            errors.append(f"Carril duplicado viernes: heat {heat}, carril {lane}")
        friday[normal(name)].append(a)
        seen_lanes.add((heat, lane))
        athlete_window(11,heat,name)
    for name, matches in friday.items():
        if not name or len(matches) > 1:
            errors.append(f"Nombre ambiguo en la nómina del viernes: {name!r}")

    days, new = set(), []
    for feed in roster_doc["days"]:
        d = feed["day"]
        if (type(d) is not int or d not in {12,13} or d in days or
                not isinstance(feed.get("source"), str) or not feed["source"].strip()):
            errors.append(f"Nómina duplicada, día incorrecto o sin fuente: {d!r}")
        if not feed.get("athletes"):
            errors.append(f"Nómina vacía: día {d}; no reemplazar la publicada.")
        days.add(d)
        assigned_names, lanes = set(), set()
        for a in feed["athletes"]:
            name, heat, lane = a["name"], a["heat"], a.get("lane")
            n = normal(name)
            if set(a)-PUBLIC_ASSIGNMENT_FIELDS or not clean_text(name) or type(heat) is not int or heat not in heat_info or (lane is not None and not valid_lane(lane)):
                errors.append(f"Registro inválido día {d}: {name!r}")
                continue
            candidates = friday.get(n, [])
            if len(candidates) != 1:
                errors.append(f"Nombre sin coincidencia única día {d}: {name!r}; resolver manualmente.")
                continue
            base = candidates[0]
            if n in assigned_names:
                errors.append(f"Participante duplicado día {d}: {name!r}")
            assigned_names.add(n)
            if lane is not None:
                if (heat,lane) in lanes:
                    errors.append(f"Carril duplicado día {d}: heat {heat}, carril {lane}")
                lanes.add((heat,lane))
            if not (category_parts(heat_info[heat]["category"]) & category_parts(heat_info[base["heat"]]["category"])):
                errors.append(f"Cambio de categoría sin resolver día {d}: {name!r} de heat {base['heat']} a {heat}")
            athlete_window(d,heat,name)
            new.append(dict(day=d,name=base["name"],heat=heat,**({"lane":lane} if lane is not None else {})))
    if not roster_doc.get("fridaySource"):
        errors.append("Falta la referencia de la nómina del viernes.")
    if errors:
        raise ValueError('\n'.join(errors))
    return new, rows, warnings

def note_changes(base, candidate, slot_index):
    if not base:
        return []
    previous = {(a["name"],a["day"]):a for a in base.get("assignments", [])}
    prior_fri = {a["name"]:a for a in base["athletes"]}
    before_slots = {(s["day"],s["heat"],s["wod"]):s for s in base["schedule"] if s["heat"] is not None}
    previous_confirmed = set(previous)
    after_confirmed = {(a["name"],a["day"]) for a in candidate["assignments"]}
    if previous_confirmed-after_confirmed:
        raise ValueError("La revisión elimina asignaciones oficiales previas. Cotejar antes de publicar.")
    changes = []
    for a in candidate["assignments"]:
        name,d,h = a["name"],a["day"],a["heat"]
        old = previous.get((name,d), prior_fri.get(name))
        if not old:
            continue
        for new in slot_index[d,h]:
            before = before_slots.get((d,old["heat"],new["wod"]))
            if before and (before["time"] != new["time"] or old["heat"] != h):
                changes.append(dict(name=name,day=d,wod=new["wod"],fromTime=before["time"],
                                    toTime=new["time"],fromHeat=old["heat"],toHeat=h,
                                    fromConfirmed=(name,d) in previous_confirmed))
    # Keep the last published adjustment visible if no assignment or slot changed on this rebuild.
    now_by_person = {(x["name"],x["day"]):x for x in candidate["assignments"]}
    changes_index = {(x["name"],x["day"],x["wod"]):x for x in changes}
    for x in base.get("changes", []):
        person = now_by_person.get((x["name"],x["day"]))
        if not person or person["heat"] != x["toHeat"]:
            continue
        latest = next((s for s in slot_index[x["day"],person["heat"]] if s["wod"] == x["wod"]), None)
        if latest and latest["time"] == x["toTime"]:
            changes_index.setdefault((x["name"],x["day"],x["wod"]),x)
    return list(changes_index.values())

def previous_data(file):
    if not file.exists():
        return None
    m = re.search(r"^const DATA = (.+);$",file.read_text(),re.M)
    if not m:
        raise ValueError("No se pudo leer la última versión publicada para comparar.")
    return json.loads(m[1])

def build(root, data_dir, output, baseline_file, write):
    schedule_doc, roster_doc, scores_doc = (json.loads((data_dir/n).read_text()) for n in
        ("cronograma.json","heats.json","puntajes.json"))
    logistics_file = data_dir/"logistica.json"
    logistics=json.loads(logistics_file.read_text()) if logistics_file.exists() else {}
    share_info=logistics.get("shareInfo", [])
    instagram=logistics.get("instagramUrl")
    watch=logistics.get("watchUrl")
    tickets=logistics.get("ticketsUrl")
    maps=logistics.get("mapsUrl")
    if maps is not None and maps != 'https://www.google.com/maps/search/?api=1&query=Estadio+Mayor%2C+Mariano+S%C3%A1nchez+Fontecilla+13010%2C+Pe%C3%B1alol%C3%A9n&query_place_id=ChIJVwcAwrrRYpYRb3SHImm2Af4':
        raise ValueError("Enlace de ubicación inválido.")
    if (watch is not None and watch != "https://www.youtube.com/@wodstockchile654") or (tickets is not None and tickets != "https://www.ecopass.cl/events/evento/19779"):
        raise ValueError("Enlaces oficiales de transmisión o entradas inválidos.")
    if (not isinstance(share_info,list) or any(not isinstance(line,str) or not line.strip() for line in share_info)
            or (instagram is not None and instagram != "https://www.instagram.com/wodstockchile/")):
        raise ValueError("Información logística inválida.")
    assignments, slots, warnings = checked(schedule_doc,roster_doc,scores_doc)
    payload = dict(heats=schedule_doc["heats"],schedule=schedule_doc["schedule"],
                   awards=schedule_doc["awards"],athletes=roster_doc["athletes"],
                   assignments=assignments,canonicalUrl=CANONICAL_URL,
                   shareInfo=share_info,instagramUrl=instagram,watchUrl=watch,ticketsUrl=tickets,mapsUrl=maps)
    baseline = previous_data(baseline_file)
    def assignment_core(rows):
        return [{k:v for k,v in a.items() if k not in {"box","boxes"}} for a in rows]
    if baseline and (assignment_core(baseline["athletes"]) != assignment_core(payload["athletes"]) or
                     [s for s in baseline["schedule"] if s["day"] == 11] !=
                     [s for s in payload["schedule"] if s["day"] == 11]):
        raise ValueError("La nómina o el horario confirmado del viernes cambió. Detener y cotejar como corrección independiente.")
    payload["changes"] = note_changes(baseline,payload,slots)
    source = (root/"src"/"index.template.html").read_text()
    if source.count(MARKER) != 1:
        raise ValueError("Plantilla inválida: se esperaba un único marcador de datos.")
    rendered = source.replace(MARKER,sealed_json(payload),1)
    if write:
        parent = output.resolve().parent
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=parent,delete=False) as tmp:
            tmp.write(rendered)
            scratch = Path(tmp.name)
        scratch.replace(output)
    return payload, warnings

if __name__ == "__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("--data-dir", type=Path, default=ROOT/"data")
    cli.add_argument("--output", type=Path, default=ROOT/"index.html")
    cli.add_argument("--baseline", type=Path, default=ROOT/"index.html")
    cli.add_argument("--write",action="store_true",help="Escribe el HTML local solo después de validar. No publica.")
    ns=cli.parse_args()
    try:
        payload,warnings=build(ROOT,ns.data_dir,ns.output,ns.baseline,ns.write)
    except (ValueError,KeyError,TypeError,OSError) as exc:
        print("ACTUALIZACIÓN BLOQUEADA: "+str(exc),file=sys.stderr)
        sys.exit(1)
    print(f"Verificado: {len(payload['schedule'])} horarios · {len(payload['athletes'])} atletas · {len(payload['assignments'])} reasignaciones oficiales.")
    for change in payload["changes"]:
        print(f"Día {change['day']} · {change['name']} · {change['wod']}: {change['fromTime']} → {change['toTime']} (heat {change['fromHeat']} → {change['toHeat']})")
    for warning in warnings:
        print(f"AVISO: {warning}")
    print("HTML listo localmente; no se publicó." if ns.write else "Vista previa: el HTML no cambió.")
