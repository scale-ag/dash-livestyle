# -*- coding: utf-8 -*-
"""
Configuração do cliente Live Style — lida por build/build.py.

Tudo que é específico do cliente fica aqui (planilhas, abas, janelas dos
painéis, imposto, rótulos). A engine (build.py, app.js, template.html, CSS)
não deve precisar de edição para mudar esses valores.

As planilhas são SOMENTE LEITURA: o build só lê via gviz (CSV), nunca escreve.
"""

# --------------------------------------------------------------------------- #
# Rótulos
# --------------------------------------------------------------------------- #
CLIENT_NAME = "Live Style"
CLIENT_SUB = "Cantores · Evento SP · Seguidores"

# --------------------------------------------------------------------------- #
# Planilhas (lidas pelo NOME da aba via gviz, com &headers=N)
# --------------------------------------------------------------------------- #
# Meta Ads — API de Insights, direto da Meta (desde 01/12/2026; antes era a
# planilha da Adveronix). Token do usuário de sistema da BM ("n8n-ads-reader")
# no secret META_ACCESS_TOKEN do GitHub Actions — NUNCA em arquivo do repositório.
META_AD_ACCOUNT_ID = "336817426143057"   # CA01 - Live Style - (Em uso)
META_API_VERSION = "v23.0"
META_SINCE = "2026-11-01"                # primeiro dia buscado na API
# Painel de cada campanha pelo PREFIXO do nome (Campaign Name).
META_PANELS = (("LSC", "lsc"), ("EVT", "evt"), ("LIVE", "seg"))

# Seguidores do Instagram: a API de anúncios NÃO informa seguidores ganhos. Eles
# continuam lançados à mão na coluna H da aba "Seguidores " da planilha Dash
# LiveStyle — é a ÚNICA coisa lida dessa planilha (cruzada por dia + anúncio).
SPREADSHEET_ID_TRAFEGO = "1McCzHKKJzcF3oeQ4c580qG1L16TI8NRrv0OAhL-MRm4"
SHEET_SEG = "Seguidores "             # ATENÇÃO: o nome da aba tem um espaço no final

# Leads - LiveStyle (cadastros de cantores). Linha 1 só agrupa colunas; o
# cabeçalho real está na linha 2 -> headers=2 (o gviz junta as duas linhas, por
# isso o build casa as colunas pela POSIÇÃO, com o nome só como conferência).
SPREADSHEET_ID_LSC = "1JTMI-ZJFRcmk2nh8_AQrMzGzAwsX7LMyY8dCF1kUv8M"
SHEET_LEADS_LSC = "Leads"
HEADERS_LEADS_LSC = 2

# Artista Ilimitado (inscrições do evento). Só a aba "Leads Jornada";
# "Leads Ilimitados" é outro fluxo e NÃO entra.
SPREADSHEET_ID_EVT = "14FFjNMUcnruhXgIqwwuzc0UDX3CP7GSO8T6vXgMyzvQ"
SHEET_LEADS_EVT = "Leads Jornada"
HEADERS_LEADS_EVT = 1

# --------------------------------------------------------------------------- #
# Painéis
# --------------------------------------------------------------------------- #
# Captação de Cantores (LSC): funil contínuo, iniciado em 05/11/2026.
LSC_START = "2026-11-05"
# Evento Presencial SP (EVT): captação de 06 a 18/11/2026, meta de 150 inscrições.
EVT_START = "2026-11-06"
EVT_END = "2026-11-18"
EVT_GOAL = 150

# Classificação de MQL (só cantores) pela coluna D "Etapa atual".
# Comparação sem diferença de maiúsculas/acentos ("aguardando live teste" = "Aguardando live teste").
# Decisão do cliente (23/11/2026): MQL = Etapa atual em QUALQUER um destes status
# (inclui etapas do CRM ainda sem leads, para já contarem quando aparecerem).
ETAPAS_MQL = ("Reunião CEO", "Ativo", "Arquivado", "Aguardando live teste", "Cadastro Backstage",
              "Contato inicial", "Live teste", "Backstage")
ETAPA_DESQUALIFICADO = "Rejeitado"
ETAPA_NAO_AVALIADO = "Formulário preenchido"
# No total de leads, fora da classificação e da taxa ("Outras etapas" na dash).
ETAPAS_FORA = ("Removido",)
# Qualquer valor fora dessas listas é avisado no log do build e na dash.

# --------------------------------------------------------------------------- #
# Regras
# --------------------------------------------------------------------------- #
# Imposto de 13,85% sobre o gasto da Meta (toggle "Imposto Meta", ligado por padrão).
TAX_FACTOR = 1.1385

# utm_source que contam como Meta Ads (comparação sem acento/caixa/símbolos:
# "Meta Ads", "Meta-Ads", "Meta+Ads+", "META" -> "metaads"/"meta").
META_SOURCES = ("metaads", "meta")
# utm_source de teste (separado, nunca conta como resultado de anúncio).
TEST_SOURCES = ("testegtm",)
# "Como chegou" de teste técnico (só a base do evento tem essa coluna).
TEST_COMO_CHEGOU = ("Outro: Teste técnico interno",)
