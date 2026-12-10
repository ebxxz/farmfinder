from __future__ import annotations

import csv
import html
from datetime import datetime

from .analyzer import CLASSIFICATION, METHOD_LABEL, Result, Settings, Spot
from .i18n import lang_code, tr
from .util import fmt_gold

PROF_ORDER = ["skinning", "herbalism", "mining", "fishing", "pickpocket"]
UNIT = {"skinning": "Kill", "pickpocket": "Kill", "herbalism": "Knoten", "mining": "Knoten", "fishing": "Wurf"}


def method_label(method: str) -> str:
    return tr(METHOD_LABEL.get(method, method))


def unit(method: str) -> str:
    return tr(UNIT.get(method, "Kill"))


def class_label(classification) -> str:
    tag = CLASSIFICATION.get(classification, "")
    return tr(tag) if tag else ""


def _levels(sp: Spot) -> str:
    if sp.minlevel is None:
        return "-"
    if sp.maxlevel is None or sp.maxlevel == sp.minlevel or sp.maxlevel > 1000:
        return str(sp.minlevel)
    return f"{sp.minlevel}-{sp.maxlevel}"


def _zones(sp: Spot, names: dict[int, str], limit: int = 2) -> str:
    zs = [names.get(z, f"Zone {z}") for z in sp.zones[:limit]]
    if len(sp.zones) > limit:
        zs.append(f"+{len(sp.zones) - limit}")
    return ", ".join(zs) or "?"


def _top_loot(sp: Spot, n: int = 3, method: str | None = None) -> str:
    parts = []
    loot = [l for l in sp.loot if l.method != "gold" and (method is None or l.method == method)]
    for l in sorted(loot, key=lambda l: l.ev, reverse=True)[:n]:
        parts.append(tr("{name} ({chance}% à {price})", name=l.name, chance=f"{l.chance * 100:.1f}",
                        price=fmt_gold(l.price)))
    return "; ".join(parts)


def _cut(s: str, w: int) -> str:
    return s if len(s) <= w else s[: w - 1] + "…"


def _kills(sp: Spot) -> str:
    """Datenbasis: 'W9248' = Wowhead-Seite, '~39' = aus ForeverDB geschätzt."""
    if not sp.kills:
        return "?"
    k = f"{sp.kills / 1000:.0f}k" if sp.kills >= 10000 else str(sp.kills)
    return ("W" if sp.rate_src == "Wowhead" else "~") + k


def _kills_long(sp: Spot) -> str:
    if not sp.kills:
        return "?"
    if sp.rate_src == "Wowhead":
        return tr("{n} Kills (Wowhead)", n=sp.kills)
    return tr("{n} Kills (geschätzt, ForeverDB)", n=sp.kills)


def _spot_name(sp: Spot) -> str:
    name = tr("Offenes Wasser") if sp.kind == "zone" and sp.method == "fishing" else sp.name
    return name + (f" (Skill {sp.skill})" if sp.skill else "")


def _mob_name(m: Spot) -> str:
    tag = class_label(m.classification)
    return m.name + (f" [{tag}]" if tag else "")


def print_console(res: Result, s: Settings, names: dict[int, str], top: int = 20) -> None:
    show_skin = "skinning" in s.professions
    print()
    print(tr("=== Beste Mob-Farmen für Level {lo}-{hi} (Wert pro Kill, ~{kph} Kills/h) ===",
             lo=s.min_level, hi=s.max_level, kph=s.kills_per_hour))
    if not res.mobs:
        print(tr("  Keine passenden Mobs gefunden. Tipp: --min-price senken oder Levelbereich erweitern."))
    else:
        hdr = (f"{'#':>3}  {'Mob':<28} {'Lvl':>7} {'Zone':<22} {'Kills':>6} {'Loot':>9} {'Gold':>8}"
               + (f" {tr('Kürschn.'):>9}" if show_skin else "")
               + f" {tr('Summe'):>10} {tr('pro Std.'):>10}  " + tr("Wertvollster Loot"))
        print(hdr)
        print("-" * len(hdr))
        for i, m in enumerate(res.mobs[:top], 1):
            loot = m.ev_for("drop") + m.ev_for("pickpocket")
            line = (f"{i:>3}  {_cut(_mob_name(m), 28):<28} {_levels(m):>7} {_cut(_zones(m, names), 22):<22} "
                    f"{_kills(m):>6} {fmt_gold(loot):>9} {fmt_gold(m.ev_for('gold')):>8}")
            if show_skin:
                line += f" {fmt_gold(m.ev_for('skinning')):>9}"
            line += f" {fmt_gold(m.ev):>10} {fmt_gold(m.ev * s.kills_per_hour):>10}  {_top_loot(m, 2)}"
            print(line)

    if res.zones:
        print()
        print(tr("=== Beste Zonen (Gold pro Stunde: Ø der 3 besten Mobs bzw. bestes Vorkommen) ==="))
        for i, z in enumerate(res.zones[:10], 1):
            lvl = f"{z.minlevel}-{z.maxlevel}" if z.minlevel else "?"
            best = ", ".join(m.name for m in sorted(z.mobs, key=lambda m: m.ev, reverse=True)[:3])
            line = f"{i:>3}  {_cut(z.name, 24):<24} (Lvl {lvl:>5})"
            if best:
                line += f"  Mobs: {fmt_gold(z.mob_score * s.kills_per_hour)}/h ({best})"
            if z.gathering:
                g = max(z.gathering, key=lambda g: g.ev * s.per_hour(g.method))
                line += (f"  | {method_label(g.method)}: {_spot_name(g)} "
                         f"{fmt_gold(g.ev * s.per_hour(g.method))}/h")
            print(line)

    for method in PROF_ORDER:
        if method not in s.professions:
            continue
        spots = res.by_method(method)
        per_h = s.per_hour(method)
        print()
        print(tr("=== {label} (Wert pro {unit}, ~{n}/h) ===", label=method_label(method), unit=unit(method), n=per_h))
        if not spots:
            print(tr("  Keine Daten für deinen Levelbereich."))
            continue
        for i, sp in enumerate(spots[: max(5, top // 2)], 1):
            ev = sp.ev_for(method)
            lvl = _levels(sp) if sp.kind == "npc" else ""
            name = _mob_name(sp) if sp.kind == "npc" else _spot_name(sp)
            print(f"{i:>3}  {_cut(name, 30):<30} {lvl:>7} {_cut(_zones(sp, names, 3), 34):<34} "
                  f"{fmt_gold(ev):>10} {fmt_gold(ev * per_h):>10}/h  {_top_loot(sp, 2, method)}")

    print()
    print(tr("Geprüfte Items: {n}  (ohne Quelle, z.B. hergestellt: {m})", n=res.items_checked,
             m=res.items_without_source))
    for e in res.errors:
        print(tr("WARNUNG:"), e)


def write_csv(path: str, res: Result, s: Settings, names: dict[int, str]) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow([tr(h) for h in ["Typ", "Methode", "Name", "ID", "Level", "Klassifikation", "Zonen",
                                    "Gold pro Kill/Knoten (gesamt)", "Item", "Item-ID", "Chance %", "Preis (Gold)",
                                    "Wert (Gold)", "Verkäufe/Tag"]])
        for sp in res.mobs + res.gathering:
            for l in sorted(sp.loot, key=lambda l: l.ev, reverse=True):
                w.writerow([
                    sp.kind, method_label(l.method), sp.name, sp.id, _levels(sp),
                    class_label(sp.classification), _zones(sp, names, 10), f"{sp.ev / 10000:.2f}",
                    l.name, l.item_id or "", f"{l.chance * 100:.2f}", f"{l.price / 10000:.2f}",
                    f"{l.ev / 10000:.2f}", "" if l.sold_per_day is None else f"{l.sold_per_day:.2f}",
                ])


def write_html(path: str, res: Result, s: Settings, names: dict[int, str], url_of, source_label: str = "") -> None:
    e = html.escape

    def loot_html(sp, method=None):
        rows = []
        for l in sorted(sp.loot, key=lambda l: l.ev, reverse=True):
            if method and l.method != method:
                continue
            if l.method == "gold":
                rows.append(f"<li>{tr('Gold (Münzen)')}: <b>{fmt_gold(l.ev)}</b> "
                            f"<span class=m>{tr('Ø pro Kill')}</span></li>")
                continue
            spd = "" if l.sold_per_day is None else tr("{n}/Tag", n=f"{l.sold_per_day:.1f}")
            tag = "" if l.method == "drop" else f" <span class=tag2>{method_label(l.method)}</span>"
            rows.append(
                f'<li><a href="{url_of("item", l.item_id)}">{e(l.name)}</a>{tag} – {l.chance * 100:.1f}% × '
                f"{fmt_gold(l.price)} = <b>{fmt_gold(l.ev)}</b> <span class=m>{spd}</span></li>"
            )
        return "<ul>" + "".join(rows[:12]) + ("<li class=m>…</li>" if len(rows) > 12 else "") + "</ul>"

    def zones_html(sp):
        return ", ".join(
            f'<a href="{url_of("zone", z)}">{e(names.get(z, f"Zone {z}"))}</a>' for z in sp.zones[:4]
        )

    def mob_rows(spots):
        out = []
        for i, sp in enumerate(spots, 1):
            tag = class_label(sp.classification)
            out.append(
                f"<tr><td>{i}</td><td><a href=\"{url_of('npc', sp.id)}\">{e(sp.name)}</a>"
                f"{' <span class=tag>' + tag + '</span>' if tag else ''}</td><td>{_levels(sp)}</td>"
                f"<td>{zones_html(sp)}</td><td class=m>{_kills_long(sp)}</td><td class=g>{fmt_gold(sp.ev)}</td>"
                f"<td class=g>{fmt_gold(sp.ev * s.kills_per_hour)}</td><td>{loot_html(sp)}</td></tr>"
            )
        return "".join(out)

    def prof_rows(spots, method):
        out = []
        per_h = s.per_hour(method)
        for i, sp in enumerate(spots, 1):
            kind = "npc" if sp.kind == "npc" else "object"
            ev = sp.ev_for(method)
            label = (e(tr("Offenes Wasser")) if sp.kind == "zone"
                     else f'<a href="{url_of(kind, sp.id)}">{e(sp.name)}</a>')
            out.append(
                f"<tr><td>{i}</td><td>{label}"
                f"{' <span class=m>(Skill ' + str(sp.skill) + ')</span>' if sp.skill else ''}</td>"
                f"<td>{_levels(sp) if sp.kind == 'npc' else ''}</td><td>{zones_html(sp)}</td>"
                f"<td class=g>{fmt_gold(ev)}</td><td class=g>{fmt_gold(ev * per_h)}</td>"
                f"<td>{loot_html(sp, method)}</td></tr>"
            )
        return "".join(out)

    zone_rows = "".join(
        f"<tr><td>{i}</td><td><a href=\"{url_of('zone', z.zone_id)}\">{e(z.name)}</a></td>"
        f"<td>{(str(z.minlevel) + '-' + str(z.maxlevel)) if z.minlevel else '?'}</td>"
        f"<td class=g>{fmt_gold(z.mob_score * s.kills_per_hour)}</td>"
        f"<td>{e(', '.join(m.name for m in sorted(z.mobs, key=lambda m: m.ev, reverse=True)[:4]))}</td>"
        f"<td>{e(', '.join(g.name for g in sorted(z.gathering, key=lambda g: g.ev, reverse=True)[:3]))}</td></tr>"
        for i, z in enumerate(res.zones, 1)
    )
    prof_sections = ""
    for method in PROF_ORDER:
        if method not in s.professions:
            continue
        spots = res.by_method(method)[:40]
        body = (prof_rows(spots, method) if spots
                else f"<tr><td colspan=7 class=m>{tr('Keine Daten für deinen Levelbereich.')}</td></tr>")
        prof_sections += (
            f"<h2>{method_label(method)}</h2><table><tr><th>#</th><th>{tr('Quelle')}</th><th>Level</th>"
            f"<th>Zone</th><th>{tr('pro {unit}', unit=unit(method))}</th><th>{tr('pro Stunde')}</th>"
            f"<th>{tr('Ausbeute (Chance × Preis)')}</th></tr>{body}</table>"
        )

    meta = tr("Erstellt {when} · Preise: TSM ({src}) · Quellen: {label} · {kph} Kills/h, {nph} Knoten/h, "
              "{cph} Würfe/h angenommen · {n} Items geprüft", when=f"{datetime.now():%d.%m.%Y %H:%M}",
              src=e(s.price_source), label=e(source_label), kph=s.kills_per_hour, nph=s.nodes_per_hour,
              cph=s.casts_per_hour, n=res.items_checked)
    mob_head = (tr("Beste Mobs (Loot + Gold + Kürschnern)") if "skinning" in s.professions
                else tr("Beste Mobs (Loot + Gold)"))
    css = """
body{font:14px/1.45 system-ui,sans-serif;margin:2rem;background:#14161a;color:#e6e6e6}
h1{font-size:1.5rem} h2{margin-top:2rem;font-size:1.15rem;color:#f2c14e}
table{border-collapse:collapse;width:100%} th,td{padding:.35rem .6rem;border-bottom:1px solid #2c3038;vertical-align:top;text-align:left}
th{background:#1e2128;position:sticky;top:0} a{color:#7cb7ff;text-decoration:none} a:hover{text-decoration:underline}
td.g{color:#f2c14e;white-space:nowrap;font-variant-numeric:tabular-nums} ul{margin:0;padding-left:1rem}
.tag{font-size:.75rem;background:#5a3b8c;padding:0 .3rem;border-radius:3px}
.tag2{font-size:.75rem;background:#2f5d3a;padding:0 .3rem;border-radius:3px} .m,.meta{color:#8a8f99}
"""
    note = tr("Hinweis: Werte = AH-Preis laut TSM × Chance. Händlerwert grauer Items und die 5 % AH-Gebühr sind "
              "nicht enthalten. Dropchancen aus kleinen Stichproben können stark schwanken.")
    doc = f"""<!DOCTYPE html><html lang="{lang_code()}"><head><meta charset="utf-8">
<title>TSM Farm Finder – Level {s.min_level}-{s.max_level}</title>
<style>{css}</style></head><body>
<h1>{tr("Farm-Empfehlungen für Level {lo}–{hi}", lo=s.min_level, hi=s.max_level)}</h1>
<p class=meta>{meta}</p>
<h2>{tr("Beste Zonen")}</h2>
<table><tr><th>#</th><th>Zone</th><th>Level</th><th>{tr("Mobs pro Stunde (Ø Top 3)")}</th><th>{tr("Beste Mobs")}</th>
<th>{tr("Sammeln/Angeln")}</th></tr>{zone_rows}</table>
<h2>{mob_head}</h2>
<table><tr><th>#</th><th>Mob</th><th>Level</th><th>Zone</th><th>{tr("Datenbasis")}</th><th>{tr("pro Kill")}</th>
<th>{tr("pro Stunde")}</th><th>{tr("Loot (Chance × Preis)")}</th></tr>
{mob_rows(res.mobs[:100])}</table>
{prof_sections}
<p class=meta>{note}</p>
</body></html>"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(doc)
