#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Gera a dashboard estática (dist/index.html) da Live Style. Fontes (SOMENTE LEITURA):

  Meta Ads — API de Insights da Meta (Graph API), com o token do usuário de
  sistema da BM (env META_ACCESS_TOKEN, secret do GitHub Actions). Por anúncio e
  por dia: campanha, conjunto, anúncio, gasto, impressões, cliques no link
  (inline_link_clicks) e landing page views. O painel de cada campanha sai do
  prefixo do nome: LSC = cantores, EVT = evento, LIVE = seguidores.
  Os "leads" da Meta NÃO são usados como resultado.

  Planilha "Dash LiveStyle", aba "Seguidores " -> SÓ a coluna H (seguidores
  ganhos, lançados à mão), cruzada com a API por dia + anúncio. A API de anúncios
  não informa seguidores ganhos.

  Planilha "Leads - LiveStyle", aba "Leads"            -> cadastros de cantores
  Planilha "Artista Ilimitado", aba "Leads Jornada"    -> inscrições do evento

Resultado de anúncio = cadastro REAL na base de leads com utm_source da Meta
(Meta Ads / Meta-Ads / Meta+Ads+ / META), deduplicado por WhatsApp (com/sem DDI
55, com/sem 9º dígito) com fallback no e-mail. Testes (utm_source teste_gtm /
"Outro: Teste técnico interno") e cadastros sem origem Meta ficam separados e
não contam como resultado de anúncio.

Atribuição (cadastro -> linha do Meta): utm_campaign = Campaign Name,
utm_medium = Ad Set Name, utm_content = Ad Name. Nos dados reais o utm_term
traz o ID do conjunto (não o nome) — usado só como reserva para recuperar o
conjunto quando utm_campaign/utm_medium vêm vazios. Quando as colunas UTM vêm
vazias, os valores são lidos da URL da "Página de entrada". Sem match: o
cadastro entra no total, sem campanha ("sem vínculo").

O build NÃO agrega: exporta registros brutos e toda a lógica (período, filtros,
imposto, KPIs, tabelas, gráficos) roda no navegador (app.js).

Teste local (arquivos baixados; não commitar):
  python build/build.py --meta-api-file api.json --seg-file seg.csv \
      --leads-lsc-file leads_lsc.csv --leads-evt-file leads_evt.csv --out dist/index.html
  (api.json = lista de linhas da API de Insights, level=ad, time_increment=1)
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as C  # noqa: E402

SP = ZoneInfo("America/Sao_Paulo")
EXPORT_URL = "https://docs.google.com/spreadsheets/d/{sid}/gviz/tq?tqx=out:csv&headers={h}&sheet={sheet}"
SEM = {"camp": "(sem campanha)", "adset": "(sem conjunto)", "ad": "(sem anúncio)"}


# --------------------------------------------------------------------------- #
# Leitura
# --------------------------------------------------------------------------- #
def fetch_csv(url: str) -> list[list[str]]:
    req = urllib.request.Request(url, headers={"User-Agent": "dash-bot/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    return list(csv.reader(io.StringIO(raw)))


def read_csv_file(path: str) -> list[list[str]]:
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as f:
        return list(csv.reader(f))


def load(sid: str, sheet: str, headers: int, local: str | None) -> list[list[str]]:
    if local:
        return read_csv_file(local)
    return fetch_csv(EXPORT_URL.format(sid=sid, h=headers, sheet=urllib.parse.quote(sheet)))


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def norm(s: str | None) -> str:
    return strip_accents((s or "").strip().lower())


def key(s: str | None) -> str:
    """Chave de comparação de UTM x Meta: decodifica %XX e '+', tira acento,
    caixa e tudo que não for letra/número. Assim "IG + Engajamento",
    "IG   Engajamento" (o '+' virou espaço na URL) e "IG+%2B+Engajamento" batem."""
    return re.sub(r"[^a-z0-9]", "", norm(urllib.parse.unquote_plus(s or "")))


def to_float(v) -> float:
    s = re.sub(r"[^\d,.\-]", "", str(v or "").strip())
    if not s:
        return 0.0
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return 0.0


def parse_day(v: str) -> str | None:
    """Data pura (coluna Day do Meta, já no fuso da conta)."""
    s = (v or "").strip()
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m:
        return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    return None


def parse_ts_sp(v: str) -> tuple[str | None, str]:
    """Data/hora de entrada do cadastro -> (dia em São Paulo, chave de ordenação).
    Timestamp com fuso (ISO com Z/+00:00) é CONVERTIDO para São Paulo antes de
    extrair o dia. Sem fuso ("dd/mm/aaaa HH:MM", como vem das planilhas) já é
    horário local de São Paulo."""
    s = (v or "").strip()
    if not s:
        return None, ""
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = dt.astimezone(SP)
        return dt.strftime("%Y-%m-%d"), dt.strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        pass
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?", s)
    if m:
        d = f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
        hh, mm, ss = int(m.group(4) or 0), int(m.group(5) or 0), int(m.group(6) or 0)
        return d, f"{d} {hh:02d}:{mm:02d}:{ss:02d}"
    d = parse_day(s)
    return d, (d or "")


def canon_phone(p: str) -> str:
    """WhatsApp canônico p/ deduplicar: tira DDI 55 e usa DDD + últimos 8 dígitos
    (igual com ou sem o 9º dígito). Números curtos voltam vazios (não deduplicam)."""
    d = re.sub(r"\D", "", p or "")
    if len(d) > 11 and d.startswith("55"):
        d = d[2:]
    if len(d) >= 10:
        return d[:2] + d[-8:]
    return ""


def cell(row, i):
    if i is None or i < 0 or i >= len(row):
        return ""
    return (row[i] or "").strip()


def header_index(header, wanted, fallback):
    """Casa cada alias com uma coluna do cabeçalho (exato > substring); sem
    match usa a posição conhecida (fallback)."""
    hn = [norm(h) for h in header]
    idx = {}
    for k, aliases in wanted.items():
        found = None
        for a in map(norm, aliases):
            found = next((i for i, h in enumerate(hn) if h == a), None)
            if found is not None:
                break
        if found is None:
            for a in map(norm, aliases):
                found = next((i for i, h in enumerate(hn) if a and a in h), None)
                if found is not None:
                    break
        idx[k] = found if found is not None else fallback.get(k)
    return idx


def is_macro(s: str) -> bool:
    return not s or "{{" in s


def utm_from_url(url: str) -> dict:
    q = urllib.parse.urlparse(url or "").query
    return {k: v[0] for k, v in urllib.parse.parse_qs(q).items() if v}


# --------------------------------------------------------------------------- #
# Meta Ads (API de Insights)
# --------------------------------------------------------------------------- #
INSIGHTS_FIELDS = "campaign_name,adset_name,ad_name,impressions,inline_link_clicks,spend,actions"


def fetch_meta_insights(since: str, until: str) -> list[dict]:
    """Linhas da API de Insights, por anúncio e por dia (level=ad, time_increment=1),
    com paginação. Token do usuário de sistema em META_ACCESS_TOKEN (header
    Authorization, nunca na URL nem em log)."""
    token = os.environ.get("META_ACCESS_TOKEN", "").strip()
    if not token:
        sys.exit("ERRO: META_ACCESS_TOKEN não definido (secret do GitHub Actions com o token "
                 "do usuário de sistema da Meta).")
    params = {"level": "ad", "time_increment": "1", "limit": "500", "fields": INSIGHTS_FIELDS,
              "time_range": json.dumps({"since": since, "until": until})}
    url = (f"https://graph.facebook.com/{C.META_API_VERSION}/act_{C.META_AD_ACCOUNT_ID}/insights?"
           + urllib.parse.urlencode(params))
    rows = []
    while url:
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}", "User-Agent": "dash-bot/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                d = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            try:
                msg = json.loads(body).get("error", {}).get("message", body)
            except ValueError:
                msg = body
            sys.exit(f"ERRO na API da Meta (HTTP {e.code}): {msg[:300]}")
        rows += d.get("data", [])
        url = d.get("paging", {}).get("next")
    return rows


def build_meta_api(rows):
    """Linhas da API -> {"lsc": [...], "evt": [...], "seg": [...]} no formato
    {d, camp, adset, ad, sp, im, cl, pv}. Painel pelo prefixo da campanha
    (META_PANELS); campanha sem prefixo conhecido fica fora (avisada no log)."""
    out = {p: [] for _, p in C.META_PANELS}
    outras = Counter()
    for r in rows:
        camp = (r.get("campaign_name") or "").strip()
        panel = next((p for pre, p in C.META_PANELS if camp.upper().startswith(pre)), None)
        sp, im = round(to_float(r.get("spend")), 4), to_float(r.get("impressions"))
        cl = to_float(r.get("inline_link_clicks"))
        pv = sum(to_float(a.get("value")) for a in r.get("actions") or [] if a.get("action_type") == "landing_page_view")
        if not (sp or im or cl or pv):
            continue
        if panel is None:
            outras[camp] += sp
            continue
        out[panel].append({"d": r.get("date_start"), "camp": camp or SEM["camp"],
                           "adset": (r.get("adset_name") or "").strip() or SEM["adset"],
                           "ad": (r.get("ad_name") or "").strip() or SEM["ad"],
                           "sp": sp, "im": im, "cl": cl, "pv": pv})
    for p, lst in out.items():
        print(f"  meta {p}: {len(lst)} linhas | gasto bruto R$ {sum(x['sp'] for x in lst):,.2f}", file=sys.stderr)
    for camp, sp in outras.items():
        print(f"  AVISO: campanha sem painel (prefixo desconhecido), fora da dash: {camp!r} R$ {sp:,.2f}",
              file=sys.stderr)
    return out


def merge_followers(meta_seg, seg_rows):
    """Seguidores = coluna H da aba "Seguidores " (à mão), cruzada por dia + anúncio
    com as linhas da API. Vazio = não preenchido (None), diferente de 0."""
    manual = {}
    if seg_rows:
        idx = header_index(seg_rows[0], {"day": ["day"], "ad": ["ad name"], "seg": ["seguidores"]},
                           {"day": 0, "ad": 3, "seg": 7})
        for row in seg_rows[1:]:
            d, raw = parse_day(cell(row, idx["day"])), cell(row, idx["seg"])
            if d and raw:
                k = (d, key(cell(row, idx["ad"])))
                manual[k] = manual.get(k, 0) + int(round(to_float(raw)))
    out, usados = [], set()
    for r in meta_seg:
        k = (r["d"], key(r["ad"]))
        seg = manual.get(k) if k not in usados else None   # anúncio repetido no dia: conta 1 vez
        usados.add(k)
        out.append({k2: v for k2, v in r.items() if k2 != "pv"} | {"seg": seg})
    sobras = sum(v for k, v in manual.items() if k not in usados)
    print(f"  seguidores: {len(out)} linhas | gasto R$ {sum(r['sp'] for r in out):,.2f} | "
          f"seguidores {sum(r['seg'] or 0 for r in out)} | linhas sem preencher {sum(1 for r in out if r['seg'] is None)}"
          + (f" | AVISO: {sobras} seguidores na planilha sem anúncio correspondente na API" if sobras else ""),
          file=sys.stderr)
    return out

# --------------------------------------------------------------------------- #
# Leads (cantores / evento)
# --------------------------------------------------------------------------- #
LEAD_COLS = {
    # Cantores: A id · B entrada · D etapa · N e-mail · O WhatsApp · Q-U UTMs · Z página
    "lsc": ({"id": ["id do lead"], "dt": ["entrou em"], "etapa": ["etapa atual"], "email": ["e-mail"],
             "wa": ["whatsapp"], "src": ["utm_source"], "med": ["utm_medium"], "camp": ["utm_campaign"],
             "cont": ["utm_content"], "term": ["utm_term"], "pg": ["pagina de entrada"]},
            {"id": 0, "dt": 1, "etapa": 3, "email": 13, "wa": 14, "src": 16, "med": 17, "camp": 18,
             "cont": 19, "term": 20, "pg": 25}),
    # Evento: A id · B entrada · D etapa · G WhatsApp · H e-mail · T como chegou · V-Z UTMs · AC página
    "evt": ({"id": ["id"], "dt": ["entrada"], "etapa": ["etapa"], "wa": ["whatsapp"], "email": ["e-mail"],
             "como": ["como chegou"], "src": ["utm_source"], "med": ["utm_medium"], "camp": ["utm_campaign"],
             "term": ["utm_term"], "cont": ["utm_content"], "pg": ["pagina de entrada"]},
            {"id": 0, "dt": 1, "etapa": 3, "wa": 6, "email": 7, "como": 19, "src": 21, "med": 22, "camp": 23,
             "term": 24, "cont": 25, "pg": 28}),
}


def classify_lsc(etapa: str) -> str:
    """MQL = Etapa atual em ETAPAS_MQL (decisão do cliente, 23/11/2026).
    Compara sem diferença de maiúsculas/acentos/espaços nas pontas."""
    e = norm(etapa)
    if e in {norm(x) for x in C.ETAPAS_MQL}:
        return "mql"
    if e == norm(C.ETAPA_DESQUALIFICADO):
        return "dq"
    if e == norm(C.ETAPA_NAO_AVALIADO):
        return "na"
    if e in {norm(x) for x in C.ETAPAS_FORA}:
        return "fora"
    return "outra"


def build_leads(rows, meta, panel, start):
    """Cadastros -> (leads[], separados[], diagnóstico).
    leads[]     : 1 por cadastro de anúncio Meta deduplicado
                  {d, camp, adset, ad, v (1=atribuído a uma linha do Meta), st?/et? (cantores)}
    separados[] : {d, g} com g in teste | duplicado | nao_meta (contagem por período)."""
    wanted, fb = LEAD_COLS[panel]
    idx = header_index(rows[0] if rows else [], wanted, fb)

    combos = {(key(m["camp"]), key(m["adset"]), key(m["ad"])): m for m in meta}
    by_camp_ad = defaultdict(set)
    for m in meta:
        by_camp_ad[(key(m["camp"]), key(m["ad"]))].add((m["camp"], m["adset"], m["ad"]))

    recs = []
    for row in rows[1:]:
        lid = cell(row, idx["id"])
        if not lid:
            continue
        d, ts = parse_ts_sp(cell(row, idx["dt"]))
        r = {k: cell(row, idx[k]) for k in idx}
        pg = utm_from_url(r["pg"]) if "?" in r["pg"] else {}
        for col, q in (("camp", "utm_campaign"), ("med", "utm_medium"), ("cont", "utm_content"),
                       ("src", "utm_source"), ("term", "utm_term")):
            if is_macro(r[col]) and not is_macro(pg.get(q, "")):
                r[col] = pg[q]
        r.update(d=d, ts=ts)
        recs.append(r)

    # utm_term = ID do conjunto: aprende ID -> (campanha, conjunto) nos cadastros completos
    id_map = defaultdict(Counter)
    for r in recs:
        if r["term"].isdigit() and not is_macro(r["camp"]) and not is_macro(r["med"]):
            id_map[r["term"]][(r["camp"], r["med"])] += 1

    def match(r):
        c, m, a = r["camp"], r["med"], r["cont"]
        if (is_macro(c) or is_macro(m)) and r["term"] in id_map:
            c, m = id_map[r["term"]].most_common(1)[0][0]
        hit = combos.get((key(c), key(m), key(a)))
        if hit:
            return hit["camp"], hit["adset"], hit["ad"]
        cand = by_camp_ad.get((key(c), key(a)), set())
        if len(cand) == 1:
            return next(iter(cand))
        return None

    leads, sep, seen = [], [], {}
    antes, unknown, sem_vinc = 0, Counter(), []
    for r in sorted(recs, key=lambda x: x["ts"]):
        if not r["d"] or r["d"] < start:
            antes += 1
            continue
        src = key(r["src"])
        if src in C.TEST_SOURCES or r.get("como", "") in C.TEST_COMO_CHEGOU:
            sep.append({"d": r["d"], "g": "teste"})
            continue
        dk = canon_phone(r["wa"]) or norm(r["email"])
        if dk and dk in seen:
            sep.append({"d": r["d"], "g": "duplicado"})
            continue
        if dk:
            seen[dk] = r["id"]
        if src not in C.META_SOURCES:
            sep.append({"d": r["d"], "g": "nao_meta"})
            continue
        hit = match(r)
        rec = {"d": r["d"], "camp": hit[0], "adset": hit[1], "ad": hit[2], "v": 1} if hit else {"d": r["d"], **SEM, "v": 0}
        if not hit:
            sem_vinc.append(r)
        if panel == "lsc":
            rec["st"] = classify_lsc(r["etapa"])
            if rec["st"] in ("fora", "mql"):
                rec["et"] = r["etapa"]
            if rec["st"] == "outra":
                rec["et"] = r["etapa"] or "(vazio)"
                unknown[rec["et"]] += 1
        leads.append(rec)

    g = Counter(s["g"] for s in sep)
    print(f"  leads {panel}: {len(leads)} de anúncio Meta ({len(leads) - len(sem_vinc)} atribuídos, "
          f"{len(sem_vinc)} sem vínculo) | separados: {dict(g)} | antes de {start}: {antes}", file=sys.stderr)
    for r in sem_vinc:
        print(f"    - sem vínculo: {r['id']} {r['d']} camp={r['camp'][:40]!r} medium={r['med'][:30]!r} "
              f"content={r['cont'][:30]!r}", file=sys.stderr)
    if unknown:
        print(f"  ATENÇÃO: etapa(s) fora das 5 conhecidas em {panel}: {dict(unknown)}", file=sys.stderr)
    return leads, sep, sorted(unknown)


# --------------------------------------------------------------------------- #
# Processamento / render
# --------------------------------------------------------------------------- #
def process(meta_api_rows, seg_rows, leads_lsc_rows, leads_evt_rows):
    meta = build_meta_api(meta_api_rows)
    meta_lsc, meta_evt = meta["lsc"], meta["evt"]
    seg = merge_followers(meta["seg"], seg_rows)
    leads_lsc, sep_lsc, unk = build_leads(leads_lsc_rows, meta_lsc, "lsc", C.LSC_START)
    leads_evt, sep_evt, _ = build_leads(leads_evt_rows, meta_evt, "evt", C.EVT_START)

    dates = sorted({r["d"] for r in meta_lsc + meta_evt + seg + leads_lsc + leads_evt if r["d"]})
    now = datetime.now(SP)
    return {
        "build": {
            "generated_at_brt": now.strftime("%d/%m/%Y %H:%M"),
            "build_id": datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S"),
            "today": now.strftime("%Y-%m-%d"),
            "now_hm": now.strftime("%H:%M"),
            "date_min": dates[0] if dates else None,
            "date_max": dates[-1] if dates else None,
            "tax_factor": C.TAX_FACTOR,
            "client_name": C.CLIENT_NAME,
            "client_sub": C.CLIENT_SUB,
            "lsc_start": C.LSC_START,
            "evt_start": C.EVT_START,
            "evt_end": C.EVT_END,
            "evt_goal": C.EVT_GOAL,
            "unknown_etapas": unk,
        },
        "meta_lsc": meta_lsc,
        "meta_evt": meta_evt,
        "seg": seg,
        "leads_lsc": leads_lsc,
        "leads_evt": leads_evt,
        "sep_lsc": sep_lsc,
        "sep_evt": sep_evt,
    }


def render(data, template_path):
    # Costura os arquivos separados (visual x lógica) e injeta os dados:
    #   template.html (esqueleto) · identidade-visual.css (cores) · estilos.css (layout) · app.js (lógica)
    base = os.path.dirname(os.path.abspath(template_path))

    def readf(name):
        with open(os.path.join(base, name), "r", encoding="utf-8") as f:
            return f.read()

    tpl = readf(os.path.basename(template_path))
    tpl = tpl.replace("__STYLES__", readf("identidade-visual.css") + "\n" + readf("estilos.css"))
    tpl = tpl.replace("__APP_JS__", readf("app.js"))
    tpl = tpl.replace("__DATA_JSON__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    tpl = tpl.replace("__BUILD_ID__", data["build"]["build_id"])
    tpl = tpl.replace("__CLIENT_NAME__", data["build"]["client_name"])
    return tpl


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--meta-api-file", help="JSON local com as linhas da API de Insights (em vez de chamar a API)")
    ap.add_argument("--seg-file", help="CSV local da aba 'Seguidores ' (só a coluna H é usada)")
    ap.add_argument("--leads-lsc-file", help="CSV local da aba Leads (cantores), exportado com headers=2")
    ap.add_argument("--leads-evt-file", help="CSV local da aba Leads Jornada (evento)")
    ap.add_argument("--template", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "template.html"))
    ap.add_argument("--out", default="dist/index.html")
    a = ap.parse_args()

    if a.meta_api_file:
        with open(a.meta_api_file, encoding="utf-8") as f:
            meta_api_rows = json.load(f)
    else:
        meta_api_rows = fetch_meta_insights(C.META_SINCE, datetime.now(SP).strftime("%Y-%m-%d"))
    data = process(
        meta_api_rows,
        load(C.SPREADSHEET_ID_TRAFEGO, C.SHEET_SEG, 1, a.seg_file),
        load(C.SPREADSHEET_ID_LSC, C.SHEET_LEADS_LSC, C.HEADERS_LEADS_LSC, a.leads_lsc_file),
        load(C.SPREADSHEET_ID_EVT, C.SHEET_LEADS_EVT, C.HEADERS_LEADS_EVT, a.leads_evt_file),
    )
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(render(data, a.template))
    b = data["build"]
    print(f"== build ok == {b['date_min']} -> {b['date_max']} | hoje {b['today']} {b['now_hm']} | out {a.out}",
          file=sys.stderr)


if __name__ == "__main__":
    main()
