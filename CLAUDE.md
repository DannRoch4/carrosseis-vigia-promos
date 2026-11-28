# Carrosséis @vigia.promos: regras do projeto

Instagram de achadinhos tech (Shopee + AliExpress, link de afiliado por DM). Marca: Vigia Tech (https://vigiatech.vercel.app/).
**Totalmente separado do @dann.tech** (repo `carrosseis-dann-tech`): app Meta, token, bot, Vercel, fila e secrets próprios. Nunca misturar.

Pipeline (grátis): API do site (`/api/ofertas`) → `gerar_fila.py` → `fila.json` → `render.py` (JPEG 1080x1350, layout `produto`) → GitHub Actions posta no Instagram (carrossel + story) às 12h e 20h → `dm-bot` (Vercel) manda os links a quem comenta a palavra-chave **e segue**.

## Regras
- Respostas curtas em português com acentos. Não ler imagens de `saida/` sem necessidade (custa tokens).
- **Fila = só `gerar_fila.py`.** Não editar produtos/preços à mão. Montar período: `python gerar_fila.py --mes AAAA-MM-DD AAAA-MM-DD` (refaz só os pendentes; postado nunca muda). Renovar um: `--renovar <id>`. Temas: `--temas`.
- Produtos: os que mais vendem no tema (selo, vendas, nota, desconto), nota ≥ 4,7 (Ali: ≥ 92% aprovação), ≥ 500 vendas, desconto 15–80%, sem repetir produto em 6 dias, máx. 2 do mesmo tipo por post. Proibido: réplica, IPTV, conta de streaming, +18, arma.
- Preço muda: o workflow roda `--renovar-proximo` antes de cada post. Texto sempre "a partir de" e "preço do dia".
- Entrega por DM = **links dos produtos** (`link_dm.texto` + botões "Ver o nº 1" e "Mais ofertas"), nunca PDF. Texto ≤ 640 caracteres. Link longo (AliExpress) é encurtado no is.gd.
- Legenda: 1ª linha com termo de busca + benefício, CTA da palavra-chave, lista dos produtos, aviso de afiliado, compartilhar, 5 hashtags com `#publi`.
- Natal: presente só até 20/12; a partir de 10/12 só Shopee (prazo de entrega).
- Fotos dos produtos em `assets/produtos/` (fora do git; baixadas e comprimidas pelo gerador).

## Comandos
- Preview: `python render.py 012` → `saida/012/`.
- Postar agora: `gh workflow run postar.yml --repo DannRoch4/carrosseis-vigia-promos` (posta o próximo pendente).
- Bot: `cd dm-bot && vercel deploy --prod --yes` (projeto Vercel `vigia-promos-dm-bot`). Logs filtrados: só POST / "Erro" / "Links enviados".

## Contas e segredos
- Secrets do GitHub: `IG_ACCESS_TOKEN`, `IG_USER_ID` (do @vigia.promos).
- Env da Vercel: `IG_ACCESS_TOKEN`, `APP_SECRET` (Instagram app secret do app **Vigia Promos**), `VERIFY_TOKEN`, `REPO_RAW_URL` = `https://raw.githubusercontent.com/DannRoch4/carrosseis-vigia-promos/main`.
- Nunca escrever token/secret em arquivo, commit, log ou resposta. Repo é público (o Instagram baixa as imagens do raw).
- Publicar, apagar post ou mandar DM manual só com confirmação explícita do usuário.
- Perfil (bio, nome, destaques, SEO): `PERFIL-SEO.md`.
