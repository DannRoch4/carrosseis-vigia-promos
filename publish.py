"""Publica um carrossel já gerado (saida/<id>/*.jpg) no Instagram via API oficial.

Uso:
  python publish.py 001              # publica e marca como "postado" na fila.json
  python publish.py 001 --dry-run    # só mostra o que faria
  python publish.py --whoami         # mostra o IG_USER_ID da conta do token

Variáveis de ambiente:
  IG_ACCESS_TOKEN   token de usuário do sistema (login unificado; não expira)
  IG_USER_ID        id da conta do Instagram (obrigatório no login unificado)
  GRAPH_HOST        opcional: graph.facebook.com (padrão) ou graph.instagram.com
  IMAGE_BASE_URL    URL pública da raiz do repo, ex.:
                    https://raw.githubusercontent.com/USUARIO/REPO/<commit>
  GRAPH_VERSION     opcional, padrão v23.0
"""
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
def _limpar_token(v: str) -> str:
    """Tolera valor colado como 'IG_ACCESS_TOKEN=...', com aspas ou espaços."""
    v = v.strip().strip('"').strip("'")
    if "=" in v[:20] and v.split("=", 1)[0].isupper():
        v = v.split("=", 1)[1]
    return v.strip().strip('"').strip("'")


os.environ["IG_ACCESS_TOKEN"] = _limpar_token(os.environ.get("IG_ACCESS_TOKEN", ""))
HOST = os.environ.get("GRAPH_HOST") or (  # token "IG..." = login do Instagram; senão login unificado/Facebook
    "graph.instagram.com" if os.environ.get("IG_ACCESS_TOKEN", "").startswith("IG") else "graph.facebook.com")  # login unificado (token de usuário do sistema)
API = f"https://{HOST}/{os.environ.get('GRAPH_VERSION', 'v23.0')}"


def chamar(metodo: str, caminho: str, **params) -> dict:
    params["access_token"] = os.environ["IG_ACCESS_TOKEN"]
    r = requests.request(metodo, f"{API}/{caminho}", params=params if metodo == "GET" else None,
                         data=params if metodo != "GET" else None, timeout=60)
    dados = r.json()
    if r.status_code >= 400 or "error" in dados:
        sys.exit(f"Erro da API em {caminho}: {dados.get('error', dados)}")
    return dados


def esperar_pronto(container_id: str):
    for _ in range(30):
        status = chamar("GET", container_id, fields="status_code").get("status_code")
        if status == "FINISHED":
            return
        if status in ("ERROR", "EXPIRED"):
            sys.exit(f"Container {container_id} falhou: {status}")
        time.sleep(5)
    sys.exit(f"Container {container_id} não ficou pronto a tempo.")


def esperar_url(url: str):
    """O raw do GitHub pode demorar alguns segundos depois do push."""
    for _ in range(12):
        if requests.head(url, timeout=20).status_code == 200:
            return
        time.sleep(5)
    sys.exit(f"Imagem não está pública: {url}")


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    if sys.argv[1] == "--whoami":
        tok = os.environ["IG_ACCESS_TOKEN"]
        print("prefixo do token:", tok[:4], "tamanho:", len(tok))
        v = os.environ.get("GRAPH_VERSION", "v23.0")
        testes = [("graph.instagram.com", "me", "user_id,username,account_type"),
                  ("graph.facebook.com", "me", "id,name"),
                  ("graph.facebook.com", "me/accounts", "name,instagram_business_account{id,username}"),
                  ("graph.facebook.com", "me", "instagram_business_account{id,username}")]
        r = requests.get(f"https://graph.facebook.com/{v}/debug_token",
                         params={"input_token": tok, "access_token": tok}, timeout=30).json()
        print("debug_token bruto:", str(r)[:600]); r = r.get("data", {})
        print("debug_token:", {k: r.get(k) for k in ("type", "app_id", "is_valid", "expires_at", "scopes", "granular_scopes", "profile_id", "user_id")})
        if os.environ.get("IG_USER_ID"):
            testes.append(("graph.facebook.com", os.environ["IG_USER_ID"], "id,username,media_count"))
            testes.append(("graph.facebook.com", os.environ["IG_USER_ID"] + "/insights?metric=reach&period=day", ""))
        for host, caminho, campos in testes:
            r = requests.get(f"https://{host}/{v}/{caminho}", params={"fields": campos, "access_token": tok}, timeout=30)
            print(host, caminho, "->", r.status_code, r.text[:400])
        return

    post_id = sys.argv[1]
    dry = "--dry-run" in sys.argv
    fila_path = ROOT / "fila.json"
    fila = json.loads(fila_path.read_text(encoding="utf-8"))
    post = next((p for p in fila if p["id"] == post_id), None)
    if post is None:
        sys.exit(f"Post {post_id} não está na fila.json")
    if post.get("status") == "postado":
        sys.exit(f"Post {post_id} já foi postado (media_id {post.get('media_id')}). Nada feito.")

    imagens = sorted((ROOT / "saida" / post_id).glob("*.jpg"))
    if not imagens:
        sys.exit(f"Sem imagens em saida/{post_id}. Rode: python render.py {post_id}")
    base = os.environ["IMAGE_BASE_URL"].rstrip("/")
    urls = [f"{base}/saida/{post_id}/{img.name}" for img in imagens]

    if dry:
        print("Legenda:\n" + post["legenda"] + "\n\nImagens:\n" + "\n".join(urls))
        return

    usuario = os.environ.get("IG_USER_ID")
    if not usuario and HOST == "graph.instagram.com":
        usuario = chamar("GET", "me", fields="user_id")["user_id"]
    if not usuario:
        sys.exit("Defina IG_USER_ID (id da conta do Instagram).")
    for u in urls:
        esperar_url(u)

    if len(urls) == 1:
        cont = chamar("POST", f"{usuario}/media", image_url=urls[0], caption=post["legenda"])["id"]
    else:
        filhos = []
        for u in urls:
            c = chamar("POST", f"{usuario}/media", image_url=u, is_carousel_item="true")["id"]
            esperar_pronto(c)
            filhos.append(c)
        cont = chamar("POST", f"{usuario}/media", media_type="CAROUSEL",
                      children=",".join(filhos), caption=post["legenda"])["id"]
    esperar_pronto(cont)
    media_id = chamar("POST", f"{usuario}/media_publish", creation_id=cont)["id"]

    # Story divulgando o post (falha aqui não derruba o post)
    story = ROOT / "saida" / post_id / "story" / "story.jpg"
    if story.is_file():
        try:
            url = f"{base}/saida/{post_id}/story/story.jpg"
            esperar_url(url)
            tok = os.environ["IG_ACCESS_TOKEN"]
            c = requests.post(f"{API}/{usuario}/media", data={"media_type": "STORIES", "image_url": url,
                                                              "access_token": tok}, timeout=60).json()["id"]
            for _ in range(20):
                if requests.get(f"{API}/{c}", params={"fields": "status_code", "access_token": tok},
                                timeout=30).json().get("status_code") == "FINISHED":
                    break
                time.sleep(5)
            sid = requests.post(f"{API}/{usuario}/media_publish", data={"creation_id": c, "access_token": tok},
                                timeout=60).json().get("id")
            print(f"Story publicado: {sid}")
        except Exception as e:
            print("Story falhou (post ok):", repr(e))

    post["status"] = "postado"
    post["media_id"] = media_id
    post["postado_em"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    fila_path.write_text(json.dumps(fila, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Publicado! media_id={media_id}")


if __name__ == "__main__":
    main()
