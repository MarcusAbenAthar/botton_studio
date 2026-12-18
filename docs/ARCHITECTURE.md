# Arquitetura — Botton Studio

## Escopo

A fase 2 adiciona projetos, biblioteca e upload em lote. A fase 3 acrescenta formatos configuráveis e preparação automática de imagens com prévias das áreas de corte. A fase 4 adiciona o editor interativo de enquadramento com pan, zoom e rotação. A fase 5 gera mockups rasterizados com estilos visuais usando preparações limpas. A fase 6 monta cartelas A4/A5 e a fase 7 empacota os artefatos selecionados em ZIP. Não há banco de dados: metadados, transformações, execuções e exportações ficam em JSON e arquivos locais.

## Frontend

`frontend/src/app` define as rotas do App Router (`/`, `/projects`, `/projects/[projectId]`, `/library` e `/formats`). `components` contém elementos reutilizáveis, incluindo formulários, prévias, `frame-editor-dialog.tsx`/`frame-canvas.tsx` e `mockup-gallery.tsx`. Na página do projeto, o usuário escolhe formato e estilo, gera mockups individuais ou em lote e pode ampliar cada imagem. `features/library/image-search-panel.tsx` pesquisa candidatos, mantém a seleção e integra download local na biblioteca ou projeto. `features/sheets/print-sheet-panel.tsx` configura a cartela, seleciona preparações e mostra o resumo e as prévias das folhas. `features/exports/export-package-panel.tsx` seleciona cartelas, preparações e mockups, inicia a geração e apresenta o histórico de downloads. `lib/api.ts` concentra chamadas HTTP; `types/api.ts` define os contratos da API.

## Backend

`app/main.py` configura a aplicação FastAPI, CORS e tratamento básico de erros. `app/api/routes.py` declara os endpoints REST; `app/schemas` valida contratos com Pydantic; `app/core/config.py` lê origens CORS e o caminho de armazenamento; `app/services/storage.py` gerencia projetos/artes; `app/services/geometry.py` converte medidas; `app/services/preparation.py` persiste formatos e processa enquadramentos; `app/services/mockups.py` compõe produtos a partir de preparações limpas e persiste imagens WEBP; `app/services/sheets.py` distribui imagens preparadas em páginas e grava PNGs/metadados; `app/services/exports.py` valida seleções, sanitiza nomes e monta ZIPs com manifesto; `app/services/media_search.py` consulta provedores externos, protege downloads contra SSRF e valida imagens antes da integração com a biblioteca. Testes HTTP ficam em `backend/tests` e substituem a pasta de armazenamento por `tmp_path`.

## Persistência local

O caminho padrão é `backend/storage/`; pode ser alterado com `STORAGE_DIR`. A pasta é ignorada pelo Git.

```text
storage/
├── projects/
│   └── <project_id>/
│       └── project.json
├── library/
│   ├── arts.json
│   ├── originals/
│   └── thumbnails/
├── formats.json
├── prepared/
    ├── items/<prepared_id>.json
    ├── frames.json
    └── images/<prepared_id>.png e <prepared_id>_guias.png
├── sheets/
    ├── sheets.json
    └── images/<sheet_id>_<pagina>.png
├── mockups/
    ├── mockups.json
    ├── styles.json
    ├── images/<mockup_id>.webp
└── exports/
    ├── exports.json
    └── packages/<export_id>.zip
```

Cada `project.json` contém id, nome, descrição opcional, formato padrão (`button_44mm` ou `square_50mm`) e datas UTC de criação/atualização. `arts.json` contém os metadados da biblioteca, incluindo nome de origem, nome seguro do arquivo, thumbnail WebP, dimensões, tamanho, formato, data de upload, ids dos projetos vinculados e, quando baixada da web, `source_url` e `source`. A thumbnail é gerada pelo Pillow com o lado maior limitado a 400 px.

As alterações nos JSONs são gravadas em arquivo temporário e renomeadas no mesmo diretório. Um bloqueio de processo serializa as alterações concorrentes dentro do worker. O projeto usa um worker Uvicorn por padrão; não se deve iniciar múltiplos workers compartilhando o mesmo diretório de armazenamento.

## API da fase 2

| Método | Caminho | Função |
| --- | --- | --- |
| `GET` | `/api/projects` | Lista projetos por atualização recente. |
| `POST` | `/api/projects` | Cria projeto com nome, descrição opcional e formato padrão. |
| `GET` | `/api/projects/{project_id}` | Retorna detalhes do projeto e artes vinculadas. |
| `DELETE` | `/api/projects/{project_id}` | Exclui o projeto e remove os vínculos, mantendo as artes na biblioteca. |
| `POST` | `/api/projects/{project_id}/arts` | Recebe `art_ids` em formulário multipart e/ou imagens para upload direto no projeto. |
| `DELETE` | `/api/projects/{project_id}/arts/{art_id}` | Desvincula a arte do projeto, mantendo o arquivo na biblioteca. |
| `GET` | `/api/arts?search=termo` | Lista e filtra artes pelo nome original. |
| `POST` | `/api/arts/upload` | Recebe vários arquivos em `files`; aceita PNG, JPG/JPEG e WEBP. |
| `DELETE` | `/api/arts/{art_id}` | Exclui os metadados e arquivos originais/miniaturas da arte. |
| `POST` | `/api/arts/batch-delete` | Exclui até 5.000 artes selecionadas, atualizando `arts.json` uma única vez e removendo originais/miniaturas. |
| `GET` | `/api/media/originals/{filename}` | Serve um arquivo original salvo com nome gerado pelo servidor. |
| `GET` | `/api/media/thumbnails/{filename}` | Serve a miniatura otimizada. |
| `POST` | `/api/media/search` | Agrega resultados paginados do Pexels, Pixabay e Unsplash, com limite de 100 e filtros opcionais. |
| `POST` | `/api/media/download` | Baixa URLs em lote com falha isolada por item; valida a imagem e grava biblioteca/projeto. |
| `GET` | `/api/health` | Informa o estado da API. |

O upload valida extensão, MIME informado, formato real detectado pelo Pillow e limite de 25 MB por arquivo. Nomes enviados pelo usuário são preservados apenas como metadado; os caminhos físicos usam ids aleatórios e as rotas de mídia rejeitam caminhos com diretórios.

### Busca externa e download seguro

As chaves opcionais `PEXELS_API_KEY`, `PIXABAY_API_KEY` e `UNSPLASH_ACCESS_KEY` são lidas do ambiente do backend. A busca percorre páginas até atingir o limite solicitado (máximo 100), agrega provedores configurados e normaliza id, título, prévia, URL, dimensões e fonte. Se nenhuma chave existir, retorna HTTP 503 com instruções em português; o download direto não depende dos provedores. O download verifica esquema HTTP/HTTPS, rejeita credenciais, portas alternativas, localhost, IPs privados/reservados e DNS que resolva para endereços não públicos; não segue redirecionamentos, usa timeout e limite de 25 MB. Cada URL é tratada separadamente. Pillow verifica o conteúdo e restringe a PNG/JPEG/WEBP; a gravação usa o pipeline comum da biblioteca para gerar miniatura, dimensões e tamanho. `arts.json` guarda também `source_url` e `source`; `project_id` cria vínculo ao projeto no próprio salvamento. Não é criada outra camada persistente além dos JSONs/arquivos locais.

`formats.json` inicializa dois padrões: circular de 44 mm com 5 mm de sangria e margem segura de 3 mm; e retangular de 50 × 50 mm com 4 mm de sangria (instalações novas; `formats.json` existente não é migrado) e margem segura de 3 mm. Ambos começam em 300 DPI. Formatos personalizados guardam nome, forma, dimensões finais, sangria, margem segura, DPI e datas. Formatos padrão não podem ser excluídos; preparações existentes preservam um retrato das medidas mesmo se um formato personalizado for removido.

### Cálculo e imagens preparadas

A conversão é `px = round((mm / 25.4) × DPI)`. Para um formato circular de diâmetro final `D`, sangria `B` e margem segura `S`, as dimensões são: área segura `D − 2S`, área final `D` e corte `D + 2B`. Para retângulos, aplica-se a mesma operação separadamente à largura e à altura. O Pillow cria a imagem final no tamanho em pixels da área de corte, redimensionando com `ImageOps.fit` e centro em `(0.5, 0.5)` para cobrir toda a tela sem deformar a proporção. Outra PNG recebe linhas vermelhas para o corte, âmbar para a área final e verdes para a área segura. O aviso de baixa resolução compara as dimensões da arte original com os pixels necessários à área de corte no DPI escolhido.

## API das fases 2, 3 e 4

Além dos endpoints de projeto e biblioteca listados acima:

| Método | Caminho | Função |
| --- | --- | --- |
| `GET` | `/api/preparation/formats` | Lista formatos padrão e personalizados. |
| `POST` | `/api/preparation/formats` | Cria formato circular ou retangular. |
| `PUT` | `/api/preparation/formats/{format_id}` | Atualiza campos informados e valida dimensões. |
| `DELETE` | `/api/preparation/formats/{format_id}` | Remove formato personalizado; protege padrões. |
| `POST` | `/api/preparation/run` | Prepara uma ou várias artes com formato escolhido ou padrão do projeto/sistema. |
| `GET` | `/api/preparation/items?project_id=...&art_id=...` | Lista resultados e metadados, opcionalmente filtrados. |
| `GET` | `/api/preparation/media/{filename}` | Serve apenas PNGs preparados dentro da pasta controlada. |
| `GET` | `/api/preparation/frame?art_id=...&format_id=...&project_id=...` | Consulta o enquadramento salvo, com projeto opcional e fallback para enquadramento global da arte/formato. |
| `PUT` | `/api/preparation/frame` | Persiste o enquadramento e gera novamente as imagens preparada e com guias; `reset: true` restaura o cover centralizado. |

### Enquadramento interativo (fase 4)

`prepared/frames.json` guarda uma transformação por combinação de arte, formato e escopo de projeto. Cada registro contém `offset_x_norm` e `offset_y_norm` (pan normalizado de -1 a 1), `scale` (zoom de 0,35 a 4 vezes o encaixe mínimo), `rotation_deg` (-180° a 180°) e data de atualização. O projeto pode ter um enquadramento próprio; quando o editor é aberto em um projeto sem ajuste próprio, consulta o ajuste global daquela arte e formato.

Ao salvar, Pillow calcula o encaixe mínimo para cobrir a área de corte e aplica escala, pan e rotação, persistindo os valores solicitados sem clamping. A chave inclui arte, formato e escopo de projeto. Com `project_id` explícito, o registro do projeto tem prioridade e o global é fallback; sem projeto, o registro global tem prioridade, um registro de projeto único pode ser resolvido, e múltiplos registros de projetos sem escopo explícito resultam em HTTP 409 para evitar selecionar um ajuste arbitrário. Leitura, listagem/preparação e geração de mockup usam a mesma regra de resolução.

Se o enquadramento deixar parte da sangria exposta, a composição usa fundo neutro opaco e os metadados marcam `has_exposed_area` e `coverage_warning`. Ao salvar, os valores enviados são gravados exatamente em `prepared/frames.json` e a imagem preparada, a prévia com guias e o JSON de resultado são regenerados imediatamente em `prepared/images/` e `prepared/items/`. A resposta contém o item atualizado para sincronizar o editor. Os metadados incluem a transformação, dimensões em mm e px, DPI configurado e `effective_dpi`; um aviso indica quando a escala reduz a densidade efetiva. Cada versão de imagem usa nome novo e parâmetro `?v=<id>` para evitar cache obsoleto. O editor mantém o rascunho local durante os gestos, indica alterações pendentes e, após salvar, mostra os parâmetros confirmados pela API. O reset persiste escala 1, rotação 0 e pan centralizado e também reprocessa a arte.

### Mockups realistas (fase 5)

`MockupService` carrega a PNG limpa da preparação mais recente para a arte, o formato e o projeto selecionados; se ela não existir, executa a preparação com o enquadramento salvo. A imagem com guias nunca é usada. Para bottons circulares, `STORAGE_DIR/mockup_bases/bottom_template.png` (padrão `backend/storage/mockup_bases/bottom_template.png`) é a cena fotográfica. A área final é encaixada em uma máscara fixa da face frontal. A sangria usa máscaras laterais estreitas, contidas nos contornos frontal e traseiro; a camada traseira é aplicada antes da frontal para respeitar a oclusão. Não são desenhados círculos ou aros adicionais sobre a cena. O template mantém sua proporção completa no canvas de 1100 × 850 px. Se estiver ausente ou inválido, o serviço usa uma composição Pillow simples e previsível. Formatos retangulares usam esse fallback. Não há serviço nem endpoint duplicado: imagens WEBP e metadados continuam em `mockups/images/` e `mockups/mockups.json`, com URLs versionadas para atualização do cache.

## API da fase 5

| Método | Caminho | Função |
| --- | --- | --- |
| `POST` | `/api/mockups/generate` | Gera WEBP para uma ou mais artes com formato e estilo opcionais; aceita projeto opcional para validação e vínculo. |
| `GET` | `/api/mockups?project_id=...&art_id=...` | Lista mockups, opcionalmente filtrados por projeto ou arte. |
| `GET` | `/api/mockups/media/{filename}` | Serve WEBP de `mockups/images/` com validação do nome e do caminho. |

## API e diagramação de cartelas (fase 6)

| Método | Caminho | Função |
| --- | --- | --- |
| `POST` | `/api/sheets/generate` | Gera uma cartela a partir de preparações selecionadas, com quantidade manual ou preenchimento automático. |
| `GET` | `/api/sheets?project_id=...` | Lista cartelas persistidas, opcionalmente por projeto. |
| `GET` | `/api/sheets/media/{filename}` | Serve PNG por nome seguro dentro de `sheets/images/`. |

O pedido inclui ids de itens preparados e cópias, projeto opcional, `paper_size` (`A4`/`A5`), `orientation` (`portrait`/`landscape`), `fill_mode` (`manual`/`auto_fill`), margem, espaçamento, DPI, rotação automática e guias. Dimensões da folha: A4 210 × 297 mm e A5 148 × 210 mm; paisagem inverte largura e altura. A conversão é `px = round((mm / 25.4) × DPI)`, com DPI padrão de 300. As peças são posicionadas por sua área total de corte (incluindo sangria) sem redimensionar sua dimensão física configurada.

O modo manual gera exatamente as quantidades solicitadas, paginando o excedente. O modo `auto_fill` repete as artes selecionadas em rodízio e usa o empacotamento em prateleiras para preencher a capacidade de uma folha sem sobreposição; peças retangulares podem girar 90° quando isso melhora o encaixe. As linhas de corte são opcionais. `sheets/sheets.json` armazena projeto, papel, orientação, modo, parâmetros, capacidade, quantidade de páginas/peças e dimensões/URLs de cada página; os PNGs de alta resolução ficam em `sheets/images/`. Não existe dependência de banco de dados.

## API e pacote de exportação (fase 7)

| Método | Caminho | Função |
| --- | --- | --- |
| `POST` | `/api/exports` | Gera ZIP a partir das categorias habilitadas e dos ids selecionados. |
| `GET` | `/api/exports?project_id=...` | Lista o histórico, opcionalmente filtrado por projeto. |
| `GET` | `/api/exports/{export_id}/download` | Transfere o ZIP como `application/zip` e `Content-Disposition: attachment`. |

O payload aceita `include_sheets`, `include_prepared` e `include_mockups`, além das listas `sheet_ids`, `prepared_ids` e `mockup_ids`. Listas vazias significam nenhum arquivo daquela categoria; lista omitida significa todos os registros disponíveis daquela categoria. O pacote usa pastas estáveis `cartelas/`, `preparadas/` e `mockups/`; nomes derivados de artes são normalizados em Unicode NFC, removem separadores/caracteres de caminho e são limitados em tamanho. Os caminhos físicos são resolvidos e validados para permanecer dentro de `STORAGE_DIR`; os caminhos ZIP são construídos pelo serviço com ids gerados pelo servidor. `manifesto.json` é UTF-8 sem BOM e resume projeto, configurações de cartelas, formatos, contagens e nomes incluídos. ZIP e histórico são salvos em `exports/packages/` e `exports/exports.json`. A montagem usa arquivo temporário, valida a integridade do ZIP e só então o publica no histórico; não usa banco de dados.

O formato não informado usa o padrão do projeto ou `button_44mm`. Estilos aceitos para novas gerações: `studio_pin_duo` (padrão), `studio_single` e `matte_soft`; outros valores são rejeitados pelo Pydantic. `studio_clean` é aceito apenas ao ler registros legados.

## Configuração

O frontend lê `NEXT_PUBLIC_API_BASE_URL` (padrão `http://127.0.0.1:8000`). O backend lê `CORS_ORIGINS` e `STORAGE_DIR`. Os exemplos estão nos arquivos `.env.example`.





