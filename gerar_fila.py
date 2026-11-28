"""Fila do @vigia.promos (achadinhos Shopee + AliExpress).

Fonte: https://vigiatech.vercel.app/api/ofertas -> produtos já ranqueados, com link de afiliado
(as chaves da Shopee/AliExpress ficam só na Vercel do site; aqui não entra chave nenhuma).

Cada post tem data/hora (`agendado`) e um tema (categoria, faixa de preço, data especial).
Os produtos são os que MAIS VENDEM no tema: selo "mais vendido" > vendas > nota > desconto, com
nota alta, muitas vendas e desconto real. Não repete produto em posts com menos de 6 dias de
distância, nem o mesmo item de outra loja, nem mais de 2 do mesmo tipo no post.
Link longo (AliExpress) é encurtado no is.gd (grátis, sem chave) pra caber no texto da DM.
Preço muda: o workflow roda `--renovar-proximo` antes de postar (troca pelos produtos do dia).
Fotos ficam fora do git (assets/produtos/); o --renovar baixa de novo.

Uso:
  python gerar_fila.py --mes 2026-11-28 2026-12-31   # monta a fila do período (refaz só os pendentes)
  python gerar_fila.py --renovar 012                 # produtos do dia pro post 012
  python gerar_fila.py --renovar-proximo             # o próximo pendente (workflow, antes de postar)
  python gerar_fila.py --temas                       # lista os temas
Depois: python render.py 012
"""
import argparse
import datetime as dt
import io
import json
import pathlib
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request

API = "https://vigiatech.vercel.app/api/ofertas"
SITE = "https://vigiatech.vercel.app"
ENCURTADOR = "https://is.gd/create.php?format=json&url="
ROOT = pathlib.Path(__file__).resolve().parent
FILA = ROOT / "fila.json"
FOTOS = ROOT / "assets" / "produtos"
UA = {"User-Agent": "vigia-promos-fila/1.0"}

HORARIOS = ["12:00", "20:00"]  # 2 por dia (Brasília); igual ao cron do postar.yml
QTD = 8                         # produtos por carrossel (slide 1 é a capa)
MIN_ITENS = 6
JANELA_DIAS = 6                 # produto não volta antes disso
NOTA_MIN = 4.7                  # Shopee (estrelas)
APROVACAO_MIN = 92              # AliExpress (% de avaliações positivas)
VENDAS_MIN = 500
DESCONTO_MIN, DESCONTO_MAX = 15, 80  # acima de 80% costuma ser preço inflado
MAX_POR_TIPO = 2
LIMITE_DM = 640                 # texto do template de botões do Instagram
PROIBIDO = re.compile(r"iptv|r[ée]plica|1:1|primeira linha|cart[ãa]o|conta (netflix|spotify)|crack|desbloqueio|"
                      r"\+18|sexy|lingerie|arma|faca|vape|pod descart", re.I)
PARADA = {"de", "da", "do", "das", "dos", "para", "pra", "com", "e", "em", "a", "o", "no", "na", "sem", "+", "-", "—", "/", "|"}
LOJA = {"shopee": "Shopee", "aliexpress": "AliExpress", "amazon": "Amazon"}
NA = {"Shopee": "na Shopee", "AliExpress": "no AliExpress", "Amazon": "na Amazon"}
TECH = ["celular", "som", "pc", "gamer", "casa"]
TAGS = ["#achadinhosshopee", "#achadinhosaliexpress"]
NATAL = ("presente50", "amigo", "presentegamer", "brinquedo", "natal")

# Termo de cada categoria (pra não pôr esponja de limpeza num post de teclado): olha só o começo do nome.
F = {
    "celular": r"carregador|cabo|power ?bank|bateria port|smartwatch|rel[oó]gio|suporte|capa|capinha|pel[ií]cula|adaptador|fonte",
    "som": r"fone|caixa de som|headphone|earbud|tws|microfone|soundbar|headset",
    "pc": r"ssd|mem[oó]ria|mouse|teclado|webcam|hub|pendrive|monitor|roteador|wi-?fi|cooler|notebook|organizador",
    "gamer": r"gamer|gaming|jogos|mouse|teclado|headset|controle|joystick|mouse ?pad|desk ?pad|cadeira",
    "casa": r"inteligente|smart|wi-?fi|c[aâ]mera|alexa|echo|tuya|zigbee|fechadura|sensor|l[aâ]mpada|projetor",
    "leds-natal": r"natal|pisca|led|luz|luzes|[aá]rvore|enfeite|cord[aã]o|fada",
    "brinquedos": r"brinquedo|carrinho|boneca|blocos|pel[uú]cia|drone|infantil|squishy|quebra-cabe|lousa",
}
TUDO = "|".join(F[c] for c in TECH)
BASE = ["celular", "fone", "pc", "gamer", "casa", "ate20", "office", "rgb", "carro"]

# id -> tema. cats: categorias da API (None = todas tech); lista "black" = aba Black Friday do site.
TEMAS = {
    "black": dict(palavra="BLACK", cats=None, lista="black", desconto_min=30, pagina="black-friday", termo="Black Friday",
                  capa="Black Friday estendida: os {n} achadinhos com ==maior desconto== que mais vendem {lojas}",
                  linha1="Black Friday estendida {lojas}: {n} achadinhos tech com até {max}% off 👇",
                  amigo="que deixou pra comprar depois da Black Friday", tags=["#blackfriday", "#promocao"]),
    "cyber": dict(palavra="CYBER", cats=None, desconto_min=40, pagina="black-friday", termo="Cyber Monday",
                  capa="Cyber Monday: os {n} achadinhos tech ==mais vendidos== com desconto {lojas}",
                  linha1="Cyber Monday {lojas}: {n} achadinhos tech com até {max}% off, só hoje 👇",
                  amigo="que perdeu a Black Friday", tags=["#cybermonday", "#promocao"]),
    "1212": dict(palavra="DOZE", cats=None, fonte="shopee", pagina="cupons", termo="12.12 da Shopee",
                 capa="12.12 da Shopee: os {n} achadinhos tech ==mais vendidos== com desconto",
                 linha1="12.12 da Shopee: {n} achadinhos tech mais vendidos com desconto hoje 👇",
                 amigo="que tá esperando o 12.12", tags=["#shopee1212", "#promocao"]),
    "celular": dict(palavra="CELULAR", cats=["celular"], pagina="celular-e-acessorios", termo="acessórios de celular",
                    amigo="que vive com o celular descarregado", tags=["#acessoriosparacelular", "#promocao"]),
    "fone": dict(palavra="FONE", cats=["som"], pagina="fone-de-ouvido-e-caixa-de-som", termo="fone bluetooth e caixa de som",
                 amigo="que vive sem fone", tags=["#fonebluetooth", "#promocao"]),
    "pc": dict(palavra="PC", cats=["pc"], pagina="pc-e-perifericos", termo="PC e periféricos",
               amigo="que tá montando o PC", tags=["#perifericos", "#setup"]),
    "gamer": dict(palavra="GAMER", cats=["gamer"], pagina="gamer", termo="setup gamer",
                  amigo="que tá montando o setup gamer", tags=["#setupgamer", "#promocao"]),
    "casa": dict(palavra="CASA", cats=["casa"], pagina="casa-inteligente", termo="casa inteligente",
                 amigo="que quer deixar a casa inteligente", tags=["#casainteligente", "#promocao"]),
    "ate20": dict(palavra="BARATO", cats=None, preco_max=20, pagina="black-friday", termo="tech até R$ 20",
                  capa="{n} achadinhos tech ==até R$ 20== que mais vendem {lojas}",
                  linha1="Achadinhos baratos {lojas}: {n} gadgets até R$ 20 que mais vendem 👇",
                  amigo="que diz que tá sem dinheiro", tags=["#achadinhosbaratos", "#promocao"]),
    "office": dict(palavra="OFFICE", cats=["pc", "casa", "celular"], pagina="pc-e-perifericos", termo="home office",
                   filtro=r"mouse|teclado|suporte|hub|webcam|lumin[aá]ria|l[aâ]mpada|organizador|monitor|notebook|headset|microfone",
                   amigo="que trabalha de casa", tags=["#homeoffice", "#setup"]),
    "viagem": dict(palavra="VIAGEM", cats=["celular", "som"], pagina="celular-e-acessorios", termo="viagem de férias",
                   filtro=r"power ?bank|bateria|carregador|fone|adaptador|cabo|caixa de som|suporte",
                   capa="{n} achadinhos pra ==viagem de férias== que mais vendem {lojas}",
                   linha1="Achadinhos pra viagem de férias {lojas}: {n} que mais vendem 👇",
                   amigo="que vai viajar nas férias", tags=["#viagem", "#ferias"]),
    "carro": dict(palavra="CARRO", cats=None, pagina="celular-e-acessorios", termo="carro",
                  filtro=r"carro|veicular|automotiv|autom[oó]vel",
                  capa="{n} achadinhos pro ==carro== que mais vendem {lojas}",
                  linha1="Achadinhos pro carro {lojas}: {n} acessórios que mais vendem 👇",
                  amigo="que vive no carro", tags=["#acessoriosautomotivos", "#carro"]),
    "rgb": dict(palavra="RGB", cats=["leds-natal", "gamer", "casa"], pagina="luzes-de-natal-e-led", termo="LED e RGB pro quarto",
                filtro=r"led|rgb|fita|luz|lumin", capa="{n} achadinhos de ==LED e RGB== pro quarto que mais vendem {lojas}",
                linha1="Fita LED e luz RGB {lojas}: {n} achadinhos pro quarto e setup 👇",
                amigo="que quer deixar o quarto bonito", tags=["#fitaled", "#setupgamer"]),
    # Natal: presente só até 20/12 (prazo de entrega); a partir de 10/12 só Shopee (chega mais rápido)
    "presente50": dict(palavra="PRESENTE", cats=None, preco_max=50, pagina="black-friday", termo="presentes de Natal até R$ 50",
                       capa="{n} ==presentes de Natal== tech até R$ 50 que mais vendem {lojas}",
                       linha1="Presente de Natal barato {lojas}: {n} gadgets até R$ 50 que mais vendem 👇",
                       amigo="que ainda não comprou presente", tags=["#presentedenatal", "#natal"]),
    "amigo": dict(palavra="AMIGO", cats=None, preco_max=40, preco_min=15, pagina="black-friday", termo="amigo secreto",
                  capa="{n} presentes de ==amigo secreto== até R$ 40 que todo mundo quer",
                  linha1="Presente de amigo secreto até R$ 40 {lojas}: {n} ideias que mais vendem 👇",
                  amigo="que tirou você no amigo secreto", tags=["#amigosecreto", "#presentedenatal"]),
    "presentegamer": dict(palavra="GAMER", cats=["gamer", "som"], preco_max=150, pagina="gamer", termo="presente gamer",
                          capa="{n} ==presentes pra gamer== até R$ 150 que mais vendem {lojas}",
                          linha1="Presente pra gamer {lojas}: {n} achadinhos até R$ 150 que mais vendem 👇",
                          amigo="que é gamer", tags=["#presentedenatal", "#setupgamer"]),
    "brinquedo": dict(palavra="BRINQUEDO", cats=["brinquedos"], pagina="brinquedos", termo="brinquedos",
                      capa="{n} ==brinquedos== mais vendidos {lojas} pro Natal das crianças",
                      linha1="Presente de Natal pra criança {lojas}: {n} brinquedos que mais vendem 👇",
                      amigo="que ainda não comprou o presente das crianças", tags=["#brinquedos", "#presentedenatal"]),
    "natal": dict(palavra="NATAL", cats=["leds-natal"], pagina="luzes-de-natal-e-led", termo="decoração de Natal e LED",
                  capa="{n} achadinhos de ==decoração de Natal== que mais vendem {lojas}",
                  linha1="Decoração de Natal barata {lojas}: {n} luzes e enfeites que mais vendem 👇",
                  amigo="que já tá montando a árvore", tags=["#decoracaodenatal", "#natal"]),
    "festa": dict(palavra="FESTA", cats=["som", "leds-natal"], pagina="fone-de-ouvido-e-caixa-de-som", termo="festa de Ano Novo",
                  filtro=r"caixa de som|microfone|led|luz|rgb|fita|projetor|karaok",
                  capa="{n} achadinhos pra ==festa de Ano Novo== que mais vendem {lojas}",
                  linha1="Festa de Ano Novo: {n} achadinhos de som e luz {lojas} que mais vendem 👇",
                  amigo="que vai fazer a festa da virada", tags=["#anonovo", "#reveillon"]),
}


def temas_do_dia(d: dt.date) -> list[str]:
    """Temas permitidos no dia, em ordem de prioridade (datas especiais primeiro)."""
    m, dia = d.month, d.day
    if m == 11 and dia in (28, 29):
        return ["black"]
    if m == 11 and dia == 30:
        return ["cyber"]
    if m == 12 and dia == 12:
        return ["1212"]
    if m == 12 and dia <= 20:
        return list(NATAL) + BASE
    if m == 12 and dia <= 26:
        return ["ate20", "viagem", "celular", "fone", "gamer", "carro", "casa", "pc", "rgb"]
    return ["festa", "viagem", "ate20", "celular", "fone", "gamer", "casa", "carro", "rgb", "pc", "office"]


def plano(inicio: dt.date, fim: dt.date) -> list[tuple[str, str]]:
    """[("AAAA-MM-DD HH:MM", tema)], sem o mesmo tema em sequência e espalhando os temas."""
    saida, uso, ultimo = [], {}, None
    d = inicio
    while d <= fim:
        permitidos = temas_do_dia(d)
        for hora in HORARIOS:
            if len(permitidos) == 1:  # data especial: o dia todo no tema
                tema = permitidos[0]
            else:
                cands = [t for t in permitidos if t != ultimo]
                tema = min(cands, key=lambda t: (uso.get(t, -99), permitidos.index(t)))
            uso[tema] = len(saida)
            ultimo = tema
            saida.append((f"{d.isoformat()} {hora}", tema))
        d += dt.timedelta(days=1)
    return saida


# ---------- dados ----------
def baixar(url: str, timeout: int = 60) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def baixar_foto(url: str, destino: pathlib.Path) -> bool:
    """Baixa e comprime (máx. 900 px, JPEG): a foto entra no slide, não precisa de mais."""
    if destino.is_file():
        return True
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(baixar(url))).convert("RGB")
        if min(img.size) < 200:
            return False
        img.thumbnail((900, 900))
        destino.parent.mkdir(parents=True, exist_ok=True)
        img.save(destino, "JPEG", quality=85, optimize=True)
        return True
    except Exception as e:  # foto que falha só tira o produto da lista
        print(f"  foto falhou ({e.__class__.__name__}): {url[:60]}")
        return False


_curtos: dict[str, str] = {}


def encurtar(url: str) -> str | None:
    """Link curto pra DM. Shopee já vem curto; o resto passa no is.gd (grátis, sem chave)."""
    if len(url) <= 60:
        return url
    if url in _curtos:
        return _curtos[url]
    try:
        r = json.loads(baixar(ENCURTADOR + urllib.parse.quote(url, safe=""), 30))
        time.sleep(1)  # respeita o limite do is.gd
        curto = r.get("shorturl", "")
        if curto.startswith("https://is.gd/"):
            _curtos[url] = curto
            return curto
    except Exception as e:
        print(f"  encurtador falhou ({e.__class__.__name__})")
    return None


def pool_ofertas() -> tuple[str, list[dict]]:
    """Todas as ofertas do site, sem repetir, com as categorias de cada uma e se está na aba Black Friday."""
    dados = json.loads(baixar(API, 300))
    if not dados.get("ok"):
        sys.exit(f"API do site sem dados: {dados.get('motivo')}")
    todas: dict[str, dict] = {}
    for bloco in dados["categorias"]:
        for o in bloco["ofertas"]:
            todas.setdefault(o["id"], {**o, "cats": set(), "black": False})["cats"].add(bloco["cat"]["id"])
    for o in dados.get("blackFriday", []):
        todas.setdefault(o["id"], {**o, "cats": set(), "black": False})["black"] = True
    for o in dados.get("doDia", []):
        todas.setdefault(o["id"], {**o, "cats": set(), "black": False})
    return dados["geradoEm"], list(todas.values())


# ---------- seleção ----------
def sem_acento(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()


def assinatura(nome: str) -> str:
    """Código do modelo (ex.: ak820) ou 4 primeiras palavras: pega o mesmo item vendido por lojas diferentes."""
    palavras = [w for w in re.findall(r"[a-z0-9]+", sem_acento(nome)) if w not in PARADA and len(w) > 1]
    modelo = next((w for w in palavras if re.search(r"[a-z]", w) and re.search(r"\d", w) and len(w) >= 4), None)
    return modelo or " ".join(sorted(palavras[:4]))


def filtro_do(o: dict, t: dict) -> str:
    if t.get("filtro"):
        return t["filtro"]
    cats = [c for c in (t.get("cats") or TECH) if c in o["cats"]]
    return "|".join(F[c] for c in cats) if cats else TUDO


def serve(o: dict, t: dict, d: dt.date) -> bool:
    if PROIBIDO.search(o["nome"]):
        return False
    if t.get("lista") == "black":
        if not o["black"]:
            return False
    elif t.get("cats"):
        if not (o["cats"] & set(t["cats"])):
            return False
    elif not t.get("filtro") and not (o["cats"] & set(TECH)) and not o["black"]:
        return False
    if not re.search(filtro_do(o, t), o["nome"][:45], re.I):
        return False
    fonte = t.get("fonte") or ("shopee" if t["id"] in NATAL and d >= dt.date(d.year, 12, 10) else None)
    if fonte and o["fonte"] != fonte:
        return False
    if not (o.get("link", "").startswith("https://") and o.get("imagem", "").startswith("https://")):
        return False
    if o["vendas"] < VENDAS_MIN or not (max(DESCONTO_MIN, t.get("desconto_min", 0)) <= o["desconto"] <= DESCONTO_MAX):
        return False
    if not (t.get("preco_min", 0) <= o["preco"] <= t.get("preco_max", 10 ** 6)):
        return False
    if o["fonte"] == "aliexpress":
        return (o.get("aprovacao") or 0) >= APROVACAO_MIN or o.get("nota", 0) >= NOTA_MIN
    return o.get("nota", 0) >= NOTA_MIN


def chave_venda(o: dict):
    """Mais vendido primeiro: selo, vendas, nota, desconto."""
    return (o.get("maisVendido", False), o["vendas"], o.get("nota", 0), o["desconto"])


def escolher(pool: list[dict], t: dict, d: dt.date, bloqueados: set) -> list[dict]:
    itens, vistos, tipos = [], set(), {}
    for o in sorted((o for o in pool if o["id"] not in bloqueados and serve(o, t, d)), key=chave_venda, reverse=True):
        if len(itens) == QTD:
            break
        ass = assinatura(o["nome"])
        m = re.search(filtro_do(o, t), o["nome"][:45], re.I)
        tipo = sem_acento(m.group(0)) if m else ""
        if ass in vistos or tipos.get(tipo, 0) >= MAX_POR_TIPO:
            continue
        curto = encurtar(o["link"])
        if not curto or not baixar_foto(o["imagem"], FOTOS / f"{o['id']}.jpg"):
            continue
        vistos.add(ass)
        tipos[tipo] = tipos.get(tipo, 0) + 1
        itens.append({**o, "curto": curto})
    return itens


# ---------- texto ----------
def nome_curto(nome: str, max_c: int = 40) -> str:
    nome = re.sub(r"[\[\(【].*?[\]\)】]", " ", nome)
    nome = re.split(r"\s[—|]\s|,|—", nome)[0]
    nome = re.sub(r"\s+", " ", nome).strip(" -|,/")
    if len(nome) > max_c:
        nome = nome[:max_c].rsplit(" ", 1)[0]
    palavras = nome.split()
    while len(palavras) > 1 and sem_acento(palavras[-1]) in PARADA:
        palavras.pop()
    nome = " ".join(palavras)
    return nome[:1].upper() + nome[1:]


def reais(v: float) -> str:
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def milhar(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def selo(o: dict) -> str:
    if o["fonte"] == "aliexpress" and o.get("aprovacao"):
        aval = f"{o['aprovacao']:.0f}% aprovam"
    else:
        aval = f"nota {o.get('nota', 0):.1f}".replace(".", ",")
    return f"{milhar(o['vendas'])} vendidos · {aval}"


def montar(pid: str, quando: str, tema_id: str, itens: list) -> dict:
    t = TEMAS[tema_id]
    n, palavra = len(itens), t["palavra"]
    lojas = " e ".join(NA[l] for l in sorted({LOJA[o["fonte"]] for o in itens}, reverse=True))
    fmt = dict(n=n, lojas=lojas, max=max(o["desconto"] for o in itens))
    capa = t.get("capa", "Os {n} achadinhos de ==" + t["termo"] + "== que mais vendem {lojas}").format(**fmt)
    linha1 = t.get("linha1", "Achadinhos de " + t["termo"] + " {lojas}: os {n} mais vendidos hoje 👇").format(**fmt)
    foto = lambda o: f"assets/produtos/{o['id']}.jpg"  # noqa: E731
    slides = [{"texto": f"{capa}\n\nNota alta, desconto de verdade e link no direct. Aqui estão os {n}:",
               "imagens": [foto(o) for o in itens[:4]]}]
    for i, o in enumerate(itens, 1):
        texto = f"**a partir de {reais(o['preco'])}**" + (f" (-{o['desconto']}%)" if o["desconto"] else "") + f"\n\n{selo(o)}"
        slides.append({
            "titulo": f"{i}/ {nome_curto(o['nome'])}", "texto": texto, "imagem": foto(o),
            "preco": reais(o["preco"]), "preco_antes": reais(o["precoAntes"]) if o.get("precoAntes") else None,
            "desconto": o["desconto"], "selo": selo(o), "loja": LOJA[o["fonte"]], "mais_vendido": bool(o.get("maisVendido")),
            "alt": f"{nome_curto(o['nome'], 80)} em promoção {NA[LOJA[o['fonte']]]} por {reais(o['preco'])}",
        })

    # DM: os N links (o que o post promete) + botões pro nº 1 e pra página do site.
    topo, fim = "Pronto, aqui estão os links 👇\n\n", "\n\nPreço do dia, pode mudar. Confere o prazo de entrega na loja."
    for tam in range(24, 0, -2):  # encurta os nomes até caber no limite do Instagram
        texto_dm = topo + "\n".join(f"{i}. {nome_curto(o['nome'], tam)}: {o['curto']}" for i, o in enumerate(itens, 1)) + fim
        if len(texto_dm) <= LIMITE_DM:
            break
    else:
        texto_dm = topo + "\n".join(f"{i}. {o['curto']}" for i, o in enumerate(itens, 1)) + fim
    top = itens[0]
    link_top = top["curto"]
    if top["fonte"] == "shopee":  # marca a origem "insta" no relatório de afiliados da Shopee
        link_top = f"{SITE}/api/ir?id={top['id']}&o=insta&u={urllib.parse.quote(top['link'], safe='')}"

    resumo = "\n".join(f"✅ {nome_curto(o['nome'], 45)}" for o in itens)
    tags = (TAGS + t["tags"] + ["#publi"])[:5]
    legenda = (f"{linha1}\n\n"
               f"Comenta \"{palavra}\" que eu te mando os {n} links no direct (só pra quem segue).\n\n"
               f"{resumo}\n\n"
               "Preço do dia, pode mudar. Link de afiliado: você paga o mesmo e ajuda o perfil.\n\n"
               f"Salva e compartilha com aquele amigo {t['amigo']}.\n\n"
               "Mais ofertas atualizadas toda hora no link da bio.\n\n" + " ".join(tags))
    return {
        "id": pid, "status": "pendente", "agendado": quando, "tema": tema_id, "palavra_chave": palavra, "promessa": n,
        "legenda": legenda,
        "rodape": f"Comenta ==\"{palavra}\"== que eu te mando os links",
        "slides": slides,
        "link_dm": {"texto": texto_dm,
                    "botoes": [{"url": link_top, "botao": "Ver o nº 1"},
                               {"url": f"{SITE}/promocoes/{t['pagina']}", "botao": "Mais ofertas"}]},
        "produtos": [{"id": o["id"], "fonte": o["fonte"], "preco": o["preco"], "link": o["link"], "curto": o["curto"]}
                     for o in itens],
    }


# ---------- fila ----------
def data_de(post: dict) -> dt.date:
    return dt.date.fromisoformat(post["agendado"][:10])


def bloqueados_perto(fila: list, d: dt.date, exceto: str | None = None) -> set:
    return {p["id"] for post in fila if post["id"] != exceto and post.get("agendado")
            and abs((data_de(post) - d).days) < JANELA_DIAS for p in post.get("produtos", [])}


def gerar_post(pool, fila, pid, quando, tema_id):
    d = dt.date.fromisoformat(quando[:10])
    bloq = bloqueados_perto(fila, d, pid)
    k = (d.toordinal() * 2 + (quando[11:13] >= "18")) % len(BASE)  # fallback gira entre os temas
    tentativas = [tema_id] + [x for x in temas_do_dia(d) if x != tema_id] + BASE[k:] + BASE[:k]
    for tid in dict.fromkeys(tentativas):  # tema sem produto suficiente cai pro próximo do dia
        itens = escolher(pool, {**TEMAS[tid], "id": tid}, d, bloq)
        if len(itens) >= MIN_ITENS:
            return montar(pid, quando, tid, itens)
    return None


def limpar_fotos(fila: list):
    em_uso = {f"{p['id']}.jpg" for post in fila if post.get("status") == "pendente" for p in post.get("produtos", [])}
    for f in FOTOS.glob("*.jpg"):
        if f.name not in em_uso:
            f.unlink()


def salvar(fila: list):
    fila.sort(key=lambda p: p.get("agendado", ""))
    FILA.write_text(json.dumps(fila, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--mes", nargs=2, metavar=("INICIO", "FIM"), help="monta a fila do período (AAAA-MM-DD AAAA-MM-DD)")
    ap.add_argument("--renovar", metavar="ID", help="troca os produtos do post pelos do dia")
    ap.add_argument("--renovar-proximo", action="store_true", help="renova o próximo pendente (antes de postar)")
    ap.add_argument("--temas", action="store_true")
    a = ap.parse_args()
    fila = json.loads(FILA.read_text(encoding="utf-8")) if FILA.is_file() else []

    if a.temas:
        for k, t in TEMAS.items():
            print(f"{k:<14} {t['palavra']:<10} {t['termo']}")
        return

    if a.renovar or a.renovar_proximo:
        pend = sorted((p for p in fila if p.get("status") == "pendente"), key=lambda p: p.get("agendado", ""))
        alvo = next((p for p in fila if p["id"] == a.renovar), None) if a.renovar else (pend[0] if pend else None)
        if not alvo:
            sys.exit("Post não encontrado.")
        if alvo.get("status") != "pendente":
            sys.exit(f"Post {alvo['id']} já foi postado: não mexer.")
        gerado, pool = pool_ofertas()
        novo = gerar_post(pool, fila, alvo["id"], alvo["agendado"], alvo["tema"])
        if not novo:
            sys.exit(f"Post {alvo['id']}: produtos insuficientes hoje.")
        fila[fila.index(alvo)] = novo
        salvar(fila)
        limpar_fotos(fila)
        print(f"Post {novo['id']} ({novo['agendado']}, {novo['tema']}) renovado com ofertas de {gerado}")
        return

    if a.mes:
        ini, fim = (dt.date.fromisoformat(x) for x in a.mes)
        manter = [p for p in fila if p.get("status") != "pendente"]  # postado nunca muda
        prox = max([int(p["id"]) for p in manter] + [0]) + 1
        gerado, pool = pool_ofertas()
        print(f"Ofertas geradas em {gerado}")
        fila = list(manter)
        for quando, tema_id in plano(ini, fim):
            if any(p.get("agendado") == quando for p in manter):
                continue
            post = gerar_post(pool, fila, f"{prox:03d}", quando, tema_id)
            if not post:
                print(f"- {quando} {tema_id}: sem produtos suficientes, pulei")
                continue
            fila.append(post)
            prox += 1
            print(f"+ {post['id']} {quando} {post['tema']:<13} {post['palavra_chave']:<9} {post['promessa']} itens | "
                  + " / ".join(nome_curto(s['titulo'][3:], 22) for s in post["slides"][1:4]))
        salvar(fila)
        limpar_fotos(fila)
        print(f"{len(fila) - len(manter)} posts pendentes em fila.json")
        return
    ap.print_help()


if __name__ == "__main__":
    main()
