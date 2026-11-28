"""Bot de DM do @vigia.promos: comentou a palavra-chave -> recebe DM -> se seguir, recebe os links dos produtos.

Separado do bot do @dann.tech (app Meta, projeto Vercel, token e fila próprios).

Fluxo:
  1. Webhook "comments": comentário com a palavra-chave de um post da fila.json
     -> responde o comentário em público e manda DM (private reply) com resposta rápida "Me envie".
  2. Resposta rápida / postback -> checa is_user_follow_business
     -> segue: manda os links (link_dm.texto + botões) | não segue: pede pra seguir e tocar em "Seguindo".

Variáveis de ambiente (Vercel, projeto vigia-promos-dm-bot):
  VERIFY_TOKEN      texto qualquer, igual ao configurado no painel da Meta
  APP_SECRET        "Instagram app secret" do app Vigia Promos (valida a assinatura)
  IG_ACCESS_TOKEN   token do @vigia.promos
  IG_USER_ID        opcional; se vazio, descobre pelo token
  REPO_RAW_URL      https://raw.githubusercontent.com/DannRoch4/carrosseis-vigia-promos/main
"""
import hashlib
import hmac
import json
import os
import unicodedata
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler


def _limpar_token(v: str) -> str:
    """Tolera valor colado como 'IG_ACCESS_TOKEN=...', com aspas ou espaços."""
    v = v.strip().strip('"').strip("'")
    if "=" in v[:20] and v.split("=", 1)[0].isupper():
        v = v.split("=", 1)[1]
    return v.strip().strip('"').strip("'")


os.environ["IG_ACCESS_TOKEN"] = _limpar_token(os.environ.get("IG_ACCESS_TOKEN", ""))
HOST = os.environ.get("GRAPH_HOST") or (  # token "IG..." = login do Instagram; senão login unificado/Facebook
    "graph.instagram.com" if os.environ.get("IG_ACCESS_TOKEN", "").startswith("IG") else "graph.facebook.com")
API = f"https://{HOST}/{os.environ.get('GRAPH_VERSION', 'v23.0')}"
SITE = os.environ.get("SITE_URL", "https://vigiatech.vercel.app/")


def _req(metodo: str, caminho: str, corpo: dict | None = None, params: dict | None = None) -> dict:
    url = f"{API}/{caminho}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    dados = json.dumps(corpo).encode() if corpo is not None else None
    r = urllib.request.Request(url, data=dados, method=metodo, headers={
        "Authorization": f"Bearer {os.environ['IG_ACCESS_TOKEN']}",
        "Content-Type": "application/json",
    })
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            return json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        print("Erro API", caminho, e.read().decode(errors="replace"))
        return {}


_MEU_ID: str | None = None


def _meu_id() -> str:
    global _MEU_ID
    if not _MEU_ID:
        _MEU_ID = os.environ.get("IG_USER_ID") or str(_req("GET", "me", params={"fields": "user_id"}).get("user_id", ""))
    return _MEU_ID


def _normalizar(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return "".join(c for c in s.upper() if c.isalnum() or c.isspace())


def _fila() -> list:
    url = os.environ["REPO_RAW_URL"].rstrip("/") + "/fila.json"
    with urllib.request.urlopen(url, timeout=15) as r:
        return json.loads(r.read())


def _enviar(destino: dict, mensagem: dict):
    _req("POST", f"{_meu_id()}/messages", {"recipient": destino, "message": mensagem})


def _rapida(texto: str, titulo: str, payload: str) -> dict:
    """Texto + resposta rápida. Funciona pra quem ainda não segue (template com botão é bloqueado)."""
    return {"text": texto, "quick_replies": [{"content_type": "text", "title": titulo, "payload": payload}]}


def _botoes(texto: str, botoes: list) -> dict:
    return {"attachment": {"type": "template", "payload": {
        "template_type": "button", "text": texto[:640], "buttons": botoes}}}


def tratar_comentario(v: dict):
    autor = v.get("from", {})
    if autor.get("id") == _meu_id():
        return  # comentário meu
    texto = _normalizar(v.get("text", ""))
    media_id = v.get("media", {}).get("id")
    for post in _fila():
        chave = post.get("palavra_chave")
        if not chave or post.get("media_id") != media_id:
            continue
        if _normalizar(chave) in texto.split() or _normalizar(chave) in texto:
            _req("POST", f"{v['id']}/replies", {"message": "Te mandei os links no direct 📩"})
            _enviar({"comment_id": v["id"]}, _rapida(
                "Opa! 🔥 Toca no botão aqui embaixo que eu já te mando os links dos achadinhos!",
                "Me envie", f"LINK:{post['id']}"))
            return


def tratar_postback(evento: dict):
    payload = (evento.get("postback") or {}).get("payload") \
        or ((evento.get("message") or {}).get("quick_reply") or {}).get("payload", "")
    if not payload.startswith("LINK:"):
        return
    post_id = payload[5:]
    usuario = evento["sender"]["id"]
    perfil = _req("GET", usuario, params={"fields": "username,is_user_follow_business"})
    if perfil.get("is_user_follow_business"):
        post = next((p for p in _fila() if p["id"] == post_id), {})
        link = post.get("link_dm") or {}
        botoes = link.get("botoes") or [{"url": SITE, "botao": "Ver ofertas"}]
        _enviar({"id": usuario}, _botoes(
            link.get("texto", "Pronto, aqui estão as ofertas 👇"),
            [{"type": "web_url", "url": b["url"], "title": b.get("botao", "Ver oferta")[:20]} for b in botoes[:3]]))
        print("Links enviados", post_id, perfil.get("username"), post.get("palavra_chave"))
    else:
        _enviar({"id": usuario}, _rapida(
            "Você já me segue? Os links são liberados só pra seguidores 😉\n\n"
            "👆 Toca no meu nome lá em cima, aqui na conversa, e depois em Seguir.\n\n"
            "Depois volta aqui e toca em \"Seguindo\" que eu confiro e te mando na hora!",
            "Seguindo", f"LINK:{post_id}"))


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if q.get("hub.mode", [""])[0] == "subscribe" and \
                hmac.compare_digest(q.get("hub.verify_token", [""])[0], os.environ.get("VERIFY_TOKEN", "")):
            self._responder(200, q.get("hub.challenge", [""])[0])
        else:
            self._responder(403, "proibido")

    def do_POST(self):
        corpo = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        assinatura = self.headers.get("X-Hub-Signature-256", "")
        esperado = "sha256=" + hmac.new(os.environ["APP_SECRET"].encode(), corpo, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(assinatura, esperado):
            return self._responder(401, "assinatura inválida")
        try:
            dados = json.loads(corpo)
            for entrada in dados.get("entry", []):
                for mudanca in entrada.get("changes", []):
                    if mudanca.get("field") == "comments":
                        tratar_comentario(mudanca.get("value", {}))
                for evento in entrada.get("messaging", []):
                    if not (evento.get("message") or {}).get("is_echo"):
                        tratar_postback(evento)
        except Exception as e:  # nunca devolver erro pra Meta, senão ela reenvia em loop
            print("Falha ao processar:", repr(e))
        self._responder(200, "ok")

    def _responder(self, codigo: int, texto: str):
        self.send_response(codigo)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(texto.encode())
