# Seção "Para você" — desenho

Status: proposta (não implementado). Escrito em 2026-12-01.

## Situação atual

| Onde | Usa o gosto do usuário? |
|---|---|
| Grade principal / categorias | Não — carrega `cats[0]` do site e mostra na ordem do site (`_load_page`, `_apply_page`) |
| Busca | Não — `_rank_search_results` só prioriza match exato de código/título |
| Relacionados no preview | Parcial — o pool inclui salvos e histórico, mas `_rank_category_pool` ordena por tags em comum com o **vídeo atual**; histórico/salvos não guardam tags, então ficam no fim |
| Favoritos (estrela ☆) | Não — `toggle_favorite_tag` grava em `favorite_tags`, mas `get_favorite_tags()` não é lida por nenhuma tela |

Limitação relacionada: `favorite_tags` guarda só o nome. `is_tag_favorite` e
`toggle_favorite_tag` recebem `kind`, mas o ignoram, então uma tag e uma atriz
com o mesmo nome compartilham a mesma estrela. O perfil precisa do tipo para
montar `tag:x` / `atriz:x` / `estudio:x`.

## Objetivo

Uma entrada "Para você" na sidebar que mostra, na grade existente, vídeos
ordenados pelo perfil do usuário, com o motivo de cada recomendação. Tudo
local, no JSON de preferências.

## 1. Captura de dados (pré-requisito)

`add_view_history` é chamado na renderização do preview **antes** dos metadados
chegarem; as tags/atriz/estúdio só existem quando os chips são renderizados.

- Novo `config.update_view_history_meta(url, tags, actress, studio, code)`,
  chamado onde os chips de atriz/estúdio/tags são desenhados.
- Idem para `saved_videos` e `download_history` (hoje guardam só url, título,
  thumbnail, duração, site).
- Limite do histórico continua 100.
- Backfill: entradas antigas sem tags são completadas em background com
  `metadata_fetcher.fetch_tags_for_code`, no máximo 8 por sessão.

## 2. Perfil do usuário — `modern_ui/recommend.py` (novo, sem Tk)

Features: `tag:x`, `atriz:x`, `estudio:x`, `serie:ABC` (prefixo do código).

| Sinal | Peso | Fonte |
|---|---|---|
| Estrela em tag/atriz/estúdio | 5 | `favorite_tags` |
| Download concluído | 3 | `download_history` |
| Vídeo salvo | 2 | `saved_videos` |
| Visualização | 1 | `view_history` |

- Decaimento temporal: meia-vida de 30 dias (usa o `timestamp` já gravado).
- Tags genéricas (presentes em mais de 60% do histórico) perdem peso.
- Features silenciadas pelo usuário ficam em `for_you_muted` e são ignoradas.

## 3. Geração de candidatos

- Para as 3–4 features mais fortes: busca no site atual (`browser.search(termo)`
  ou a página da entidade, reaproveitando a lógica de `_open_entity_page`), em
  paralelo, com cache de 6 h.
- Mais: relacionados dos últimos previews e a primeira página da categoria "novos".
- Filtros: já visto, já baixado, mesmo código (`video_code`), outros sites
  (exceto no modo "buscar em todos").

## 4. Pontuação

- Score = soma dos pesos do perfil para as features do candidato.
- Card sem tags herda o peso da feature que o trouxe — evita buscar metadados
  de cada card e já fornece o motivo ("Porque você favoritou X").
- Diversidade: no máximo 3 por atriz/série por página.
- Exploração: ~1 em cada 6 cards vem de "novos" (evita bolha).

## 5. Interface

- Item "Para você" no topo da lista de categorias, com URL virtual
  `fetchjav://for-you`. `_load_page` intercepta o esquema e chama o recomendador
  numa thread; o resultado passa pelo `_apply_page` / `_refresh_grid` normais,
  então seleção, download em lote e paginação funcionam sem mudanças
  (página 2 = próxima fatia).
- Card: uma linha extra com o motivo.
- Topo: chips "Seus interesses" com "x" para silenciar.
- Sem dados suficientes (menos de 5 vistos e nenhuma estrela): estado vazio
  convidando a assistir/favoritar.
- Favoritos passam a aparecer na sidebar como atalhos.
- Configurações > Histórico: botão "Limpar perfil de recomendação".

## 6. Ordem de implementação (um commit por passo)

1. Gravar tags/atriz/estúdio no histórico, salvos e downloads; gravar o tipo
   (`kind`) nos favoritos, mantendo a leitura dos favoritos antigos.
2. `recommend.py` (perfil + score) com testes unitários.
3. Geração de candidatos com cache.
4. Integração na sidebar/grade, linha de motivo e chips.
5. Favoritos na sidebar e botão de limpar perfil.

## Decisões em aberto

- Escopo: só o site selecionado (mais simples, coerente com o app) ou todos os
  sites (mais variedade, mais requisições).
- Abrir o app direto em "Para você" quando houver perfil suficiente?
