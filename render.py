"""Gera os slides de um carrossel da fila.json como JPEG 1080x1350.

Uso:
  python render.py 001          # gera o carrossel com id 001
  python render.py --proximo    # gera o próximo "pendente" (usado no GitHub Actions)
  python render.py --conta vigia-promos 001   # outra conta: contas/<conta>/config.json + fila.json

Saída: saida/<id>/01.jpg, 02.jpg, ... e saida/<id>/<id>.pdf (outra conta: saida/<conta>/<id>/)
"""
import asyncio
import base64
import html
import json
import os
import re
import sys
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent
W, H = 1080, 1350

SELO = (
    '<svg class="selo" viewBox="0 0 24 24"><path fill="#1D9BF0" d="M22.25 12c0-1.43-.88-2.67-2.19-3.34'
    '.46-1.39.2-2.9-.81-3.91s-2.52-1.27-3.91-.81C14.68 2.63 13.43 1.75 12 1.75s-2.67.88-3.33 2.19c-1.4-.46'
    '-2.91-.2-3.92.81s-1.26 2.52-.8 3.91C2.64 9.33 1.75 10.57 1.75 12s.89 2.67 2.2 3.34c-.46 1.39-.21 2.9.8'
    ' 3.91s2.52 1.26 3.91.81c.67 1.31 1.91 2.19 3.34 2.19s2.68-.88 3.34-2.19c1.39.45 2.9.2 3.91-.81s1.27-2.52'
    '.81-3.91c1.31-.67 2.19-1.91 2.19-3.34z"/><path fill="#fff" d="M10.54 16.4 6.9 12.77l1.42-1.42 2.17'
    ' 2.18 4.8-5.23 1.47 1.36z"/></svg>'
)

BANDEIRA = (
    '<svg class="bandeira" viewBox="0 0 28 20"><rect width="28" height="20" rx="2" fill="#229E45"/>'
    '<path d="M14 2.5 25.5 10 14 17.5 2.5 10z" fill="#F8E509"/><circle cx="14" cy="10" r="4.6" fill="#2B49A3"/>'
    '<path d="M9.6 9.1c2.9-.4 6.2.3 8.7 1.9" stroke="#fff" stroke-width=".9" fill="none"/></svg>'
)


def formatar(texto: str) -> str:
    """**negrito**, ==destaque==, linha em branco = parágrafo novo."""
    s = html.escape(texto)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"==(.+?)==", r'<span class="hl">\1</span>', s)
    paragrafos = [p.replace("\n", "<br>") for p in s.split("\n\n")]
    return "".join(f"<p>{p}</p>" for p in paragrafos)


def avatar_html(cfg: dict) -> str:
    caminho = ROOT / cfg.get("avatar", "")
    if cfg.get("avatar") and caminho.is_file():
        mime = "image/png" if caminho.suffix.lower() == ".png" else "image/jpeg"
        dados = base64.b64encode(caminho.read_bytes()).decode()
        return f'<img class="avatar" src="data:{mime};base64,{dados}">'
    inicial = html.escape((cfg.get("nome") or "?")[0].upper())
    return f'<div class="avatar vazio">{inicial}</div>'


def imagem_html(slide: dict) -> str:
    """Foto opcional abaixo do texto: "imagem": "assets/produtos/x.jpg"."""
    caminho = ROOT / slide.get("imagem", "")
    if not slide.get("imagem") or not caminho.is_file():
        return ""
    mime = "image/png" if caminho.suffix.lower() == ".png" else "image/jpeg"
    foco = html.escape(slide.get("foco", "center"), quote=True)  # ex.: "center 80%" mostra mais a parte de baixo
    return (f'<img class="foto" style="object-position:{foco}" '
            f'src="data:{mime};base64,{base64.b64encode(caminho.read_bytes()).decode()}">')


def tech_html(cfg: dict, slide: dict, i: int, total: int, rodape: str | None) -> str:
    """Layout escuro "tech": grade neon, título em caixa alta, foto com brilho."""
    fonte = cfg.get("fonte", "Inter")
    ac = cfg["cor_destaque"]
    titulo = slide.get("titulo", "")
    m = re.match(r"^\s*(\d+)\s*/\s*", titulo)
    kicker = slide.get("kicker") or (f"DICA {int(m.group(1)):02d}" if m else ("DANN TECH" if i == 1 else ""))
    titulo = titulo[m.end():] if m else titulo
    texto = slide.get("texto", "")
    if i == 1 and not titulo:  # capa: 1º parágrafo vira manchete
        partes = texto.split("\n\n", 1)
        titulo, texto = partes[0], (partes[1] if len(partes) > 1 else "")
    h1 = f'<h1 class="{"capa" if i == 1 else ""}">{formatar(titulo)[3:-4]}</h1>' if titulo else ""
    estilo = cfg.get("estilo", "grade")
    extra, barra, fundo_num = "", "", ""
    if estilo == "terminal":
        extra = f"""body{{background:{cfg['cor_fundo']}}}
.slide{{inset:190px 60px 150px;padding:110px 60px 50px;background:#0D1117;border:2px solid {ac}55;border-radius:30px;
  box-shadow:0 0 80px {ac}22}}
.barra{{position:absolute;top:0;left:0;right:0;height:64px;display:flex;align-items:center;gap:14px;padding:0 28px;
  border-bottom:1px solid #ffffff18;font-family:'JetBrains Mono',monospace;font-size:24px;color:{cfg['cor_secundaria']}}}
.barra i{{width:18px;height:18px;border-radius:50%;background:#ff5f57}} .barra i:nth-child(2){{background:#febc2e}}
.barra i:nth-child(3){{background:#28c840}} .barra span{{margin-left:16px}}
h1{{font-family:'JetBrains Mono',monospace;text-transform:none;font-weight:800;letter-spacing:-2px;color:{ac}}}
.corpo{{font-family:'JetBrains Mono',monospace;line-height:1.5}}
.kicker::before{{content:'$ '}}"""
        barra = f'<div class="barra"><i></i><i></i><i></i><span>{html.escape(cfg["usuario"])} — bash</span></div>'
    elif estilo == "gradiente":
        extra = f"""body{{background:radial-gradient(circle at 100% 0%,{ac}55,transparent 50%),
  linear-gradient(160deg,{cfg['cor_fundo']} 0%,#020617 70%)}}
h1{{background:linear-gradient(90deg,#fff,{ac});-webkit-background-clip:text;background-clip:text;color:transparent}}
.num{{position:absolute;right:40px;bottom:120px;font-size:520px;font-weight:900;line-height:1;color:transparent;
  -webkit-text-stroke:3px {ac}33;z-index:0}}
.slide{{z-index:1}}"""
        fundo_num = f'<div class="num">{i:02d}</div>'
    base = (f'<div class="rodape">{formatar(rodape)}</div>' if rodape else
            f'<div class="base"><span>@{html.escape(cfg["usuario"])}</span><span class="arrasta">ARRASTA &rarr;</span></div>')
    return f"""<!doctype html><html><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family={fonte.replace(' ', '+')}:wght@400;500;600;700;800;900&family=JetBrains+Mono:wght@500;700&display=block" rel="stylesheet">
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
html,body{{width:{W}px;height:{H}px;overflow:hidden}}
body{{font-family:'{fonte}',-apple-system,'Segoe UI',Helvetica,Arial,sans-serif;color:{cfg['cor_texto']};-webkit-font-smoothing:antialiased;
  background:radial-gradient(circle at 85% 0%,{ac}33,transparent 55%),radial-gradient(circle at 0% 100%,{ac}1f,transparent 50%),
  linear-gradient(rgba(255,255,255,.045) 1px,transparent 1px) 0 0/60px 60px,
  linear-gradient(90deg,rgba(255,255,255,.045) 1px,transparent 1px) 0 0/60px 60px,{cfg['cor_fundo']}}}
.topo{{position:absolute;top:70px;left:90px;right:90px;display:flex;align-items:center;gap:22px}}
.avatar{{width:84px;height:84px;border-radius:50%;object-fit:cover;flex:none;box-shadow:0 0 0 3px {ac}}}
.vazio{{background:#1e293b;display:flex;align-items:center;justify-content:center;font-size:40px;color:#fff}}
.nome{{font-size:32px;font-weight:700;color:{cfg['cor_titulo']}}} .usuario{{font-size:26px;color:{cfg['cor_secundaria']}}}
.cont{{margin-left:auto;font-family:'JetBrains Mono',monospace;font-size:28px;color:{cfg['cor_secundaria']}}}
.slide{{position:absolute;inset:0;padding:210px 90px 180px;display:flex;flex-direction:column;justify-content:center}}
.kicker{{font-family:'JetBrains Mono',monospace;font-weight:700;font-size:30px;letter-spacing:4px;color:{ac};margin-bottom:22px}}
.corpo{{font-size:var(--fs);line-height:1.4}}
h1{{font-size:calc(var(--fs) * 1.6);font-weight:900;text-transform:uppercase;line-height:1.04;color:{cfg['cor_titulo']};margin-bottom:.55em;letter-spacing:-1px}}
h1.capa{{font-size:calc(var(--fs) * 2.05)}}
.corpo p+p{{margin-top:.9em}} .corpo b{{color:{cfg['cor_titulo']};font-weight:700}}
.hl{{color:{ac};font-weight:800}}
.foto{{display:block;width:100%;max-height:var(--fh);object-fit:cover;border-radius:28px;margin-top:40px;flex:none;
  border:2px solid {ac};box-shadow:0 0 60px {ac}55}}
.rodape,.base{{position:absolute;left:90px;right:90px;bottom:70px;font-size:32px;line-height:1.35;color:{cfg['cor_secundaria']}}}
.base{{display:flex;justify-content:space-between;font-family:'JetBrains Mono',monospace;font-size:28px}}
.arrasta{{color:{ac};font-weight:700}}
{extra}
</style></head><body>{fundo_num}
<div class="topo">{avatar_html(cfg)}<div><div class="nome">{html.escape(cfg['nome'])}</div>
<div class="usuario">@{html.escape(cfg['usuario'])}</div></div><div class="cont">{i:02d}/{total:02d}</div></div>
<div class="slide">{barra}<div class="kicker">{html.escape(kicker)}</div>
<div class="corpo" style="--fs:{cfg.get('tamanho_fonte', 46) - 4}px">{h1}{formatar(texto)}</div>{imagem_html(slide)}</div>{base}
<script>
document.fonts.ready.then(()=>{{
  const s=document.querySelector('.slide'),c=document.querySelector('.corpo');
  let fs=parseFloat(c.style.getPropertyValue('--fs'));
  const f=document.querySelector('.foto');let fh=640;
  if(f){{f.style.setProperty('--fh',fh+'px');while(s.scrollHeight>s.clientHeight&&fh>300){{fh-=10;f.style.setProperty('--fh',fh+'px')}}}}
  while(s.scrollHeight>s.clientHeight && fs>24){{fs-=1;c.style.setProperty('--fs',fs+'px')}}
  document.body.dataset.pronto='1';
}});
</script></body></html>"""


def _foto_b64(rel: str) -> str:
    caminho = ROOT / rel
    if not rel or not caminho.is_file():
        return ""
    mime = "image/png" if caminho.suffix.lower() == ".png" else "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(caminho.read_bytes()).decode()}"


def produto_html(cfg: dict, slide: dict, i: int, total: int, rodape: str | None) -> str:
    """Layout de achadinho (@vigia.promos): foto grande do produto, preço em destaque, selo de vendas.
    Slide de produto: "titulo":"1/ Nome", "imagem", "preco", "preco_antes", "desconto", "selo", "loja", "mais_vendido".
    Capa: "texto" (1º parágrafo = manchete) + "imagens" (até 4 fotos em grade)."""
    fonte = cfg.get("fonte", "Inter")
    ac, ac2 = cfg["cor_destaque"], cfg.get("cor_destaque2", cfg["cor_destaque"])
    fundo, tit, sec = cfg["cor_fundo"], cfg.get("cor_titulo", "#fff"), cfg["cor_secundaria"]
    card = cfg.get("cor_card", "#1F1F29")
    titulo = slide.get("titulo", "")
    m = re.match(r"^\s*(\d+)\s*/\s*", titulo)
    num, titulo = (int(m.group(1)), titulo[m.end():]) if m else (None, titulo)
    if i == 1:
        partes = slide.get("texto", "").split("\n\n", 1)
        manchete, sub = partes[0], (partes[1] if len(partes) > 1 else "")
        fotos = "".join(f'<div class="cel"><img src="{_foto_b64(f)}"></div>' for f in slide.get("imagens", [])[:4] if _foto_b64(f))
        miolo = f"""<div class="kicker">{html.escape(slide.get('kicker', 'OFERTAS DO DIA'))}</div>
<h1 class="capa">{formatar(manchete)[3:-4]}</h1><div class="sub">{formatar(sub)}</div>
<div class="grade">{fotos}</div>"""
    else:
        desc = slide.get("desconto")
        badge = f'<div class="badge">-{int(desc)}%</div>' if desc else ""
        chip = '<div class="chip">MAIS VENDIDO</div>' if slide.get("mais_vendido") else ""
        antes = f'<span class="antes">{html.escape(slide["preco_antes"])}</span>' if slide.get("preco_antes") else ""
        preco = (f'<div class="preco"><span class="de">a partir de</span><span class="valor">{html.escape(slide["preco"])}</span>{antes}</div>'
                 if slide.get("preco") else f'<div class="sub">{formatar(slide.get("texto", ""))}</div>')
        kicker = " · ".join(x for x in [f"#{num}" if num else "", (slide.get("loja") or "").upper()] if x)
        miolo = f"""<div class="foto-card">{badge}{chip}<img src="{_foto_b64(slide.get('imagem', ''))}"></div>
<div class="kicker">{html.escape(kicker)}</div><h1>{html.escape(titulo)}</h1>{preco}
<div class="selo-linha">{html.escape(slide.get('selo', ''))}</div>"""
    base = (f'<div class="rodape">{formatar(rodape)}</div>' if rodape else
            f'<div class="rodape arrasta">Arrasta pro lado e veja todos &rarr;</div>')
    return f"""<!doctype html><html><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family={fonte.replace(' ', '+')}:wght@400;500;600;700;800;900&display=block" rel="stylesheet">
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
html,body{{width:{W}px;height:{H}px;overflow:hidden}}
body{{font-family:'{fonte}',-apple-system,'Segoe UI',Helvetica,Arial,sans-serif;color:{cfg['cor_texto']};-webkit-font-smoothing:antialiased;
  background:radial-gradient(circle at 100% 0%,{ac}40,transparent 45%),radial-gradient(circle at 0% 100%,{ac2}33,transparent 45%),{fundo}}}
.topo{{position:absolute;top:56px;left:70px;right:70px;display:flex;align-items:center;gap:20px}}
.avatar{{width:76px;height:76px;border-radius:50%;object-fit:cover;flex:none}}
.vazio{{background:{ac};display:flex;align-items:center;justify-content:center;font-size:36px;color:#fff}}
.nome{{font-size:30px;font-weight:800;color:{tit}}} .usuario{{font-size:24px;color:{sec}}}
.cont{{margin-left:auto;font-size:26px;font-weight:700;color:{sec}}}
.slide{{position:absolute;top:160px;left:70px;right:70px;bottom:150px;display:flex;flex-direction:column;justify-content:center}}
.kicker{{font-size:28px;font-weight:800;letter-spacing:3px;color:{ac};margin:26px 0 10px}}
h1{{font-size:var(--fs);font-weight:800;line-height:1.12;color:{tit};letter-spacing:-.5px}}
h1.capa{{font-size:calc(var(--fs) * 1.55);font-weight:900;line-height:1.05;letter-spacing:-1.5px}}
h1 b,.hl{{background:linear-gradient(90deg,{ac},{ac2});-webkit-background-clip:text;background-clip:text;color:transparent}}
.sub{{font-size:36px;line-height:1.35;color:{cfg['cor_texto']};margin-top:22px}} .sub b{{color:{tit}}}
.grade{{display:grid;grid-template-columns:1fr 1fr;gap:22px;margin-top:40px}}
.cel{{background:#fff;border-radius:28px;height:var(--gh,300px);display:flex;align-items:center;justify-content:center;overflow:hidden}}
.cel img{{width:100%;height:100%;object-fit:contain}}
.foto-card{{position:relative;background:#fff;border-radius:36px;height:var(--fh,700px);flex:none;display:flex;align-items:center;
  justify-content:center;overflow:hidden;box-shadow:0 20px 60px rgba(0,0,0,.35)}}
.foto-card img{{width:100%;height:100%;object-fit:contain}}
.badge{{position:absolute;top:26px;left:26px;background:linear-gradient(135deg,{ac},{ac2});color:#fff;font-size:54px;font-weight:900;
  padding:10px 26px;border-radius:22px;letter-spacing:-1px}}
.chip{{position:absolute;top:30px;right:26px;background:#15151C;color:#fff;font-size:26px;font-weight:800;letter-spacing:2px;
  padding:14px 22px;border-radius:999px}}
.preco{{display:flex;align-items:baseline;gap:18px;flex-wrap:wrap;margin-top:18px}}
.de{{font-size:30px;color:{sec};font-weight:600}}
.valor{{font-size:88px;font-weight:900;letter-spacing:-2px;line-height:1;background:linear-gradient(90deg,{ac},{ac2});
  -webkit-background-clip:text;background-clip:text;color:transparent}}
.antes{{font-size:36px;color:{sec};text-decoration:line-through}}
.selo-linha{{font-size:30px;color:{sec};font-weight:600;margin-top:14px}}
.rodape{{position:absolute;left:70px;right:70px;bottom:56px;font-size:32px;line-height:1.3;color:{sec};text-align:center}}
.rodape .hl{{font-weight:800}} .arrasta{{color:{ac};font-weight:800}}
</style></head><body>
<div class="topo">{avatar_html(cfg)}<div><div class="nome">{html.escape(cfg['nome'])}</div>
<div class="usuario">@{html.escape(cfg['usuario'])}</div></div><div class="cont">{i:02d}/{total:02d}</div></div>
<div class="slide" style="--fs:{cfg.get('tamanho_fonte', 46)}px">{miolo}</div>{base}
<script>
document.fonts.ready.then(()=>{{
  const s=document.querySelector('.slide'),r=document.documentElement;
  let fs={cfg.get('tamanho_fonte', 46)},fh=700,gh=300;
  while(s.scrollHeight>s.clientHeight&&(fh>440||gh>200)){{fh-=10;gh-=5;s.style.setProperty('--fh',fh+'px');s.style.setProperty('--gh',gh+'px')}}
  while(s.scrollHeight>s.clientHeight&&fs>28){{fs-=1;s.style.setProperty('--fs',fs+'px')}}
  document.body.dataset.pronto='1';
}});
</script></body></html>"""


def tema(cfg: dict, post: dict) -> dict:
    """Mistura as cores do tema do post na config. Sem "layout": rotação por id."""
    temas = cfg.get("temas", {})
    rot = cfg.get("rotacao", list(temas) or ["x"])
    nome = post.get("layout") or rot[(int(post["id"]) - 1) % len(rot)]
    return {**cfg, **temas.get(nome, {}), "tema_nome": nome}


def slide_html(cfg: dict, slide: dict, rodape: str | None) -> str:
    fonte = cfg.get("fonte", "Inter")
    titulo = f'<h1>{formatar(slide["titulo"])}</h1>' if slide.get("titulo") else ""
    rod = f'<div class="rodape">{formatar(rodape)}</div>' if rodape else ""
    nome_extra = (SELO if cfg.get("verificado") else "") + (BANDEIRA if cfg.get("bandeira_brasil") else "")
    return f"""<!doctype html><html><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family={fonte.replace(' ', '+')}:wght@400;500;600;700&display=block" rel="stylesheet">
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
html,body{{width:{W}px;height:{H}px;background:{cfg['cor_fundo']};overflow:hidden}}
body{{font-family:'{fonte}',-apple-system,'Segoe UI',Helvetica,Arial,sans-serif;color:{cfg['cor_texto']};
  -webkit-font-smoothing:antialiased}}
.slide{{position:absolute;inset:0;padding:150px 110px 190px;display:flex;flex-direction:column;justify-content:center}}
.topo{{display:flex;align-items:center;gap:26px;margin-bottom:50px}}
.avatar{{width:112px;height:112px;border-radius:50%;object-fit:cover;flex:none}}
.vazio{{background:#d9d4ca;display:flex;align-items:center;justify-content:center;font-size:52px;font-weight:600;color:#fff}}
.nome{{display:flex;align-items:center;gap:10px;font-size:38px;font-weight:600;color:{cfg.get('cor_titulo','#1a1a1a')}}}
.selo{{width:36px;height:36px}} .bandeira{{width:40px;height:29px;margin-left:4px}}
.usuario{{font-size:33px;color:{cfg['cor_secundaria']};margin-top:2px}}
.corpo{{font-size:var(--fs);line-height:1.45}}
.corpo h1{{font-size:calc(var(--fs) * 1.12);font-weight:500;color:{cfg.get('cor_titulo','#1a1a1a')};margin-bottom:.6em;line-height:1.3}}
.corpo p+p{{margin-top:1.05em}}
.corpo b{{font-weight:700}}
.foto{{display:block;width:100%;max-height:var(--fh);object-fit:cover;border-radius:28px;margin-top:40px;flex:none}}
.hl{{color:{cfg['cor_destaque']};font-weight:600}}
.rodape{{position:absolute;left:110px;right:110px;bottom:95px;font-size:38px;line-height:1.35}}
</style></head><body><div class="slide">
<div class="topo">{avatar_html(cfg)}<div><div class="nome">{html.escape(cfg['nome'])}{nome_extra}</div>
<div class="usuario">@{html.escape(cfg['usuario'])}</div></div></div>
<div class="corpo" style="--fs:{cfg.get('tamanho_fonte', 46)}px">{titulo}{formatar(slide.get('texto', ''))}</div>{imagem_html(slide)}
</div>{rod}
<script>
// diminui a fonte até o texto caber no slide
document.fonts.ready.then(()=>{{
  const s=document.querySelector('.slide'),c=document.querySelector('.corpo');
  let fs=parseFloat(c.style.getPropertyValue('--fs'));
  const f=document.querySelector('.foto');let fh=620;
  if(f){{f.style.setProperty('--fh',fh+'px');while(s.scrollHeight>s.clientHeight&&fh>300){{fh-=10;f.style.setProperty('--fh',fh+'px')}}}}
  while(s.scrollHeight>s.clientHeight && fs>26){{fs-=1;c.style.setProperty('--fs',fs+'px')}}
  document.body.dataset.pronto='1';
}});
</script></body></html>"""


def pdf_html(cfg: dict, arquivos: list[Path]) -> str:
    """Slides como páginas + página final com links. A URL fica escondida atrás do botão."""
    fonte = cfg.get("fonte", "Inter")
    paginas = "".join(
        f'<div class="pg"><img src="data:image/jpeg;base64,{base64.b64encode(a.read_bytes()).decode()}"></div>'
        for a in arquivos)
    cards = "".join(
        f'<a class="card" href="{html.escape(l["url"], quote=True)}" style="--c:{l.get("cor", cfg["cor_destaque"])}">'
        f'<div><div class="t">{html.escape(l["titulo"])}</div><div class="d">{html.escape(l.get("descricao", ""))}</div></div>'
        f'<div class="seta">&rarr;</div></a>'
        for l in cfg.get("links_pdf", []))
    links = "" if not cards else f"""<div class="pg links"><div class="slide">
<div class="topo">{avatar_html(cfg)}<div><div class="nome">{html.escape(cfg['nome'])}</div>
<div class="usuario">@{html.escape(cfg['usuario'])}</div></div></div>
<h2>{html.escape(cfg.get('links_pdf_titulo', 'Links'))}</h2>{cards}
<p class="toque">Toque nos botões para abrir.</p></div></div>"""
    return f"""<!doctype html><html><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family={fonte.replace(' ', '+')}:wght@400;500;600;700&display=block" rel="stylesheet">
<style>
@page{{size:{W}px {H}px;margin:0}}
*{{margin:0;padding:0;box-sizing:border-box}}
body{{font-family:'{fonte}',-apple-system,'Segoe UI',Helvetica,Arial,sans-serif;color:{cfg['cor_texto']}}}
.pg{{width:{W}px;height:{H}px;overflow:hidden;page-break-after:always;position:relative}}
.pg>img{{display:block;width:{W}px;height:{H}px}}
.links{{background:{cfg['cor_fundo']}}}
.slide{{position:absolute;inset:0;padding:130px 110px;display:flex;flex-direction:column;justify-content:center}}
.topo{{display:flex;align-items:center;gap:26px;margin-bottom:56px}}
.avatar{{width:112px;height:112px;border-radius:50%;object-fit:cover;flex:none}}
.vazio{{background:#d9d4ca;display:flex;align-items:center;justify-content:center;font-size:52px;color:#fff}}
.nome{{font-size:38px;font-weight:600;color:{cfg.get('cor_titulo','#1a1a1a')}}}
.usuario{{font-size:33px;color:{cfg['cor_secundaria']}}}
h2{{font-size:52px;font-weight:600;color:{cfg.get('cor_titulo','#1a1a1a')};margin-bottom:44px}}
.card{{display:flex;align-items:center;justify-content:space-between;gap:24px;text-decoration:none;color:inherit;
  background:{cfg.get('cor_card','#fff')};border-radius:28px;padding:28px 40px;margin-bottom:20px;border-left:14px solid var(--c);
  box-shadow:0 4px 18px rgba(0,0,0,.07)}}
.t{{font-size:38px;font-weight:600;color:{cfg.get('cor_titulo','#1a1a1a')}}}
.d{{font-size:29px;color:{cfg['cor_secundaria']};margin-top:6px}}
.seta{{font-size:52px;font-weight:700;color:var(--c)}}
.toque{{font-size:28px;color:{cfg['cor_secundaria']};margin-top:18px;text-align:center}}
</style></head><body>{paginas}{links}</body></html>"""


def final_html(cfg: dict) -> str:
    """Último slide automático de TODO carrossel: seguir + compartilhar + YouTube/promo/programa."""
    sf = cfg.get("slide_final", {})
    fonte = cfg.get("fonte", "Inter")
    pedidos = "".join(
        f'<div class="pedido"><span class="num">{i}</span><span>{formatar(t)[3:-4]}</span></div>'
        for i, t in enumerate(sf.get("pedidos", []), 1))
    cards = "".join(
        f'<div class="card" style="--c:{l.get("cor", cfg["cor_destaque"])}"><div class="t">{html.escape(l["titulo"])}</div>'
        f'<div class="d">{html.escape(l["texto_slide"])}</div></div>'
        for l in cfg.get("links_pdf", []) if l.get("texto_slide"))
    return f"""<!doctype html><html><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family={fonte.replace(' ', '+')}:wght@400;500;600;700&display=block" rel="stylesheet">
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
html,body{{width:{W}px;height:{H}px;background:{cfg['cor_fundo']};overflow:hidden}}
body{{font-family:'{fonte}',-apple-system,'Segoe UI',Helvetica,Arial,sans-serif;color:{cfg['cor_texto']}}}
.slide{{position:absolute;inset:0;padding:110px 110px;display:flex;flex-direction:column;justify-content:center}}
.topo{{display:flex;align-items:center;gap:26px;margin-bottom:46px}}
.avatar{{width:112px;height:112px;border-radius:50%;object-fit:cover;flex:none}}
.vazio{{background:#d9d4ca;display:flex;align-items:center;justify-content:center;font-size:52px;color:#fff}}
.nome{{font-size:38px;font-weight:600;color:{cfg.get('cor_titulo','#1a1a1a')}}}
.usuario{{font-size:33px;color:{cfg['cor_secundaria']}}}
h2{{font-size:50px;font-weight:600;color:{cfg.get('cor_titulo','#1a1a1a')};margin-bottom:30px}}
.pedido{{display:flex;align-items:center;gap:24px;font-size:42px;margin-bottom:22px}}
.num{{flex:none;width:64px;height:64px;border-radius:50%;background:{cfg['cor_destaque']};color:#fff;
  display:flex;align-items:center;justify-content:center;font-weight:700;font-size:34px}}
.hl{{color:{cfg['cor_destaque']};font-weight:600}}
h3{{font-size:34px;font-weight:600;color:{cfg['cor_secundaria']};margin:34px 0 20px}}
.card{{background:{cfg.get('cor_card','#fff')};border-radius:24px;padding:22px 34px;margin-bottom:16px;border-left:12px solid var(--c);
  box-shadow:0 4px 18px rgba(0,0,0,.07)}}
.t{{font-size:36px;font-weight:600;color:{cfg.get('cor_titulo','#1a1a1a')}}}
.d{{font-size:30px;color:var(--c);font-weight:600;margin-top:4px}}
</style></head><body><div class="slide">
<div class="topo">{avatar_html(cfg)}<div><div class="nome">{html.escape(cfg['nome'])}</div>
<div class="usuario">@{html.escape(cfg['usuario'])}</div></div></div>
<h2>{html.escape(sf.get('titulo', 'Curtiu?'))}</h2>{pedidos}
<h3>{html.escape(sf.get('subtitulo', 'Mais conteúdo:'))}</h3>{cards}
</div><script>document.fonts.ready.then(()=>document.body.dataset.pronto='1')</script></body></html>"""


def story_html(cfg: dict, capa: Path, kw: str, link: bool = False) -> str:
    """Story 1080x1920 que divulga o post novo (a API não aceita sticker de link)."""
    ac = cfg["cor_destaque"] if cfg.get("base") in ("tech", "produto") else "#22D3EE"
    b64 = base64.b64encode(capa.read_bytes()).decode()
    chamada = f'Comenta <b style="color:{ac}">"{html.escape(kw)}"</b> no post e recebe {"o link" if link else "o PDF"}' if kw else "Corre lá ver 👆"
    return f"""<!doctype html><html><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@600;900&display=block" rel="stylesheet">
<style>*{{margin:0;padding:0;box-sizing:border-box}}
body{{width:1080px;height:1920px;overflow:hidden;font-family:Inter,sans-serif;color:#F8FAFC;display:flex;flex-direction:column;
align-items:center;justify-content:center;gap:56px;background:radial-gradient(circle at 50% 0%,{ac}44,transparent 55%),#060A13}}
h1{{font-size:96px;font-weight:900;letter-spacing:-2px}} img{{width:860px;border-radius:36px;box-shadow:0 0 0 4px {ac},0 0 90px {ac}66}}
p{{font-size:52px;font-weight:600;text-align:center;max-width:900px;line-height:1.3}}</style></head>
<body><h1>NOVO POST 🔥</h1><img src="data:image/jpeg;base64,{b64}"><p>{chamada}</p>
<script>document.fonts.ready.then(()=>document.body.dataset.pronto='1')</script></body></html>"""


async def renderizar(post: dict, cfg: dict, saida: Path | None = None) -> list[Path]:
    cfg = tema(cfg, post)
    slides = post["slides"]
    total = len(slides) + (1 if cfg.get("slide_final") else 0)
    if not 1 <= len(slides) <= 9:
        sys.exit(f"Post {post['id']}: precisa ter de 1 a 9 slides (tem {len(slides)}); o 10º é o final automático.")
    if post.get("palavra_chave") and not post.get("link_dm") and len(post.get("pdf_extra", [])) < 3:
        sys.exit(f"Post {post['id']}: PDF prometido sem bônus. Adicione 'pdf_extra' (mín. 3 slides que NÃO estão no post) "
                 "ou use 'link_dm'. Quem segue pra receber tem que ganhar algo a mais.")
    if post.get("promessa"):  # nº de itens prometido no post/legenda: o PDF tem que ter TODOS
        itens = sum(1 for s in slides + post.get("pdf_extra", []) if re.match(r"^\s*\d+\s*/", s.get("titulo", "")))
        if itens < int(post["promessa"]):
            sys.exit(f"Post {post['id']}: prometeu {post['promessa']} itens, PDF tem {itens}. Complete o 'pdf_extra'.")
    pasta = (saida or ROOT / "saida") / post["id"]
    pasta.mkdir(parents=True, exist_ok=True)
    for antigo in pasta.glob("*.jpg"):
        antigo.unlink()
    arquivos = []
    async with async_playwright() as p:
        nav = await p.chromium.launch()
        pagina = await nav.new_page(viewport={"width": W, "height": H})
        for i, slide in enumerate(slides, 1):
            rodape = post.get("rodape") if i > 1 else None
            conteudo = (tech_html(cfg, slide, i, total, rodape) if cfg.get("base") == "tech"
                        else produto_html(cfg, slide, i, total, rodape) if cfg.get("base") == "produto"
                        else slide_html(cfg, slide, rodape))
            await pagina.set_content(conteudo, wait_until="networkidle")
            await pagina.wait_for_selector("body[data-pronto='1']", timeout=15000)
            destino = pasta / f"{i:02d}.jpg"
            await pagina.screenshot(path=str(destino), type="jpeg", quality=92)
            arquivos.append(destino)
        # Bônus só do PDF (nunca vão pro Instagram): ficam em saida/<id>/extra/
        extras = []
        pasta_extra = pasta / "extra"
        pasta_extra.mkdir(exist_ok=True)
        for antigo in pasta_extra.glob("*.jpg"):
            antigo.unlink()
        n_extra = len(post.get("pdf_extra", []))
        for j, slide in enumerate(post.get("pdf_extra", []), 1):
            slide = {"kicker": "BÔNUS DO PDF", **slide}
            conteudo = (tech_html(cfg, slide, len(slides) + j, len(slides) + n_extra, None)
                        if cfg.get("base") == "tech" else slide_html(cfg, slide, None))
            await pagina.set_content(conteudo, wait_until="networkidle")
            await pagina.wait_for_selector("body[data-pronto='1']", timeout=15000)
            destino = pasta_extra / f"{j:02d}.jpg"
            await pagina.screenshot(path=str(destino), type="jpeg", quality=92)
            extras.append(destino)
        if cfg.get("slide_final"):
            await pagina.set_content(final_html(cfg), wait_until="networkidle")
            await pagina.wait_for_selector("body[data-pronto='1']", timeout=15000)
            destino = pasta / f"{len(arquivos) + 1:02d}.jpg"
            await pagina.screenshot(path=str(destino), type="jpeg", quality=92)
            arquivos.append(destino)
        # Story (vertical) divulgando o post: saida/<id>/story/story.jpg
        (pasta / "story").mkdir(exist_ok=True)
        await pagina.set_viewport_size({"width": 1080, "height": 1920})
        await pagina.set_content(story_html(cfg, arquivos[0], post.get("palavra_chave", ""), bool(post.get("link_dm"))),
                                 wait_until="networkidle")
        await pagina.wait_for_selector("body[data-pronto='1']", timeout=15000)
        await pagina.screenshot(path=str(pasta / "story" / "story.jpg"), type="jpeg", quality=90)
        await pagina.set_viewport_size({"width": W, "height": H})
        # PDF (o que o bot de DM manda): slides + BÔNUS + slide final + página de links clicáveis
        ordem = arquivos[:len(slides)] + extras + arquivos[len(slides):]
        await pagina.set_content(pdf_html(cfg, ordem), wait_until="networkidle")
        await pagina.pdf(path=str(pasta / f"{post['id']}.pdf"), width=f"{W}px", height=f"{H}px",
                         print_background=True, margin={"top": "0", "right": "0", "bottom": "0", "left": "0"})
        await nav.close()
    return arquivos


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    args = sys.argv[1:]
    base, saida = ROOT, None
    if args[0] == "--conta":  # conta extra (ex.: @vigia.promos): contas/<conta>/
        base, saida = ROOT / "contas" / args[1], ROOT / "saida" / args[1]
        args = args[2:]
        if not args:
            sys.exit(__doc__)
    cfg = json.loads((base / "config.json").read_text(encoding="utf-8"))
    fila = json.loads((base / "fila.json").read_text(encoding="utf-8"))
    alvo = args[0]
    if alvo == "--proximo":
        post = next((p for p in fila if p.get("status") == "pendente"), None)
    else:
        post = next((p for p in fila if p["id"] == alvo), None)
    if post is None:
        print("Nada para gerar.")
        return
    arquivos = asyncio.run(renderizar(post, cfg, saida))
    print(f"Post {post['id']}: {len(arquivos)} slides em {arquivos[0].parent.relative_to(ROOT).as_posix()}/ "
          f"(tema {tema(cfg, post)['tema_nome']})")
    saida_gh = os.environ.get("GITHUB_OUTPUT")
    if saida_gh:
        with open(saida_gh, "a", encoding="utf-8") as f:
            f.write(f"id={post['id']}\n")


if __name__ == "__main__":
    main()
