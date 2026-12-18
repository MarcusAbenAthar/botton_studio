# Botton Studio

Aplicação para organizar projetos, artes, formatos de impressão, preparação de imagens, enquadramento manual, mockups, cartelas e pacotes ZIP para bottons personalizados. A persistência usa arquivos locais JSON e imagens, sem banco de dados.

## Requisitos

- Node.js 20.9 ou superior e npm
- Python 3.12 ou superior
- Windows PowerShell (os comandos abaixo também são adaptáveis a outros shells)

## Estrutura

```text
button-studio/
├── backend/
│   ├── app/ (api, core, models, schemas, services)
│   ├── tests/
│   ├── requirements.txt
│   └── storage/ (criado em execução; ignorado pelo Git)
├── docs/
│   ├── ARCHITECTURE.md
├── frontend/
│   ├── src/app/
│   ├── src/components/
│   ├── src/features/
│   ├── src/hooks/
│   ├── src/lib/
│   ├── src/types/
├── .gitignore
└── README.md
```

## Backend (PowerShell)

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 --env-file .env
```

API: `http://127.0.0.1:8000/api/health` — documentação interativa: `http://127.0.0.1:8000/docs`.

Para executar o teste automatizado, em outro terminal PowerShell, na pasta `backend` e com o ambiente virtual ativado:

```powershell
pytest
```

## Frontend (PowerShell)

Em outro terminal, na raiz do projeto:

```powershell
cd frontend
npm install
Copy-Item .env.example .env.local
npm run dev
```

Acesse `http://localhost:3000`. Para validar o build de produção:

```powershell
npm run build
```

## Início rápido (Git Bash)

Com as dependências do backend e frontend instaladas, execute na raiz do projeto:

```bash
bash start.sh
```

O script inicia o FastAPI e o Next.js, aguarda os serviços responderem e abre `http://localhost:3000` no navegador. Os logs dos dois processos aparecem no terminal. Use `Ctrl+C` para encerrar ambos.

A URL do backend é configurável em `frontend/.env.local` por `NEXT_PUBLIC_API_BASE_URL`. O valor padrão é `http://127.0.0.1:8000`. CORS local está restrito às origens `localhost:3000` e `127.0.0.1:3000`; configure `CORS_ORIGINS` no backend se alterar a origem. Para busca externa, opcionalmente configure `PEXELS_API_KEY`, `PIXABAY_API_KEY` ou `UNSPLASH_ACCESS_KEY` em `backend/.env` (veja `backend/.env.example`).

## Recursos da fase 2

- `/`: visão geral com contadores e projetos recentes carregados da API.
- `/projects`: criar, listar e excluir projetos.
- `/projects/{project_id}`: ver detalhes, enviar artes direto ao projeto e vincular artes da biblioteca.
- `/library`: upload múltiplo por seleção ou arrastar e soltar, busca local/externa, download por URL, vínculo a projetos, seleção individual ou em massa e exclusão otimizada.
- `/formats`: criar e editar formatos circulares e retangulares com dimensões, sangria, área segura e DPI.
- Na página do projeto: preparar uma arte ou todas as artes vinculadas, editar o enquadramento, visualizar o resultado e alternar as guias.
- Na página do projeto: gerar mockups individuais ou em lote, escolher o acabamento e ampliar os resultados.
- Na página do projeto: montar cartelas A4/A5 em retrato ou paisagem, com quantidade manual por arte ou preenchimento automático, margem, espaçamento e guias de corte.
- Na página do projeto: selecionar cartelas, preparações e mockups para gerar e baixar um pacote ZIP com manifesto e histórico local.

### Endpoints

- `GET` e `POST /api/projects`
- `GET` e `DELETE /api/projects/{project_id}`
- `POST /api/projects/{project_id}/arts` (associação por `art_ids` multipart e/ou upload direto)
- `DELETE /api/projects/{project_id}/arts/{art_id}` (remove a arte apenas do projeto)
- `GET /api/arts?search=termo`
- `POST /api/arts/upload` (arquivos PNG, JPG/JPEG e WEBP; limite de 25 MB por arquivo)
- `DELETE /api/arts/{art_id}`
- `POST /api/arts/batch-delete` (remove várias artes de uma vez enviando `{ "art_ids": ["..."] }`)
- `GET /api/media/originals/{filename}` e `GET /api/media/thumbnails/{filename}`
- `POST /api/media/search` (busca paginada até 100 resultados; requer chave de provedor)
- `POST /api/media/download` (URLs HTTP/HTTPS, download parcial por item, validação Pillow e vínculo opcional a projeto)
- `GET`, `POST /api/preparation/formats`; `PUT`, `DELETE /api/preparation/formats/{format_id}`
- `POST /api/preparation/run` e `GET /api/preparation/items?project_id=...&art_id=...`
- `GET /api/preparation/frame?art_id=...&format_id=...&project_id=...` consulta o enquadramento salvo (o projeto é opcional). Com projeto explícito, usa o enquadramento do projeto e recorre ao global quando não houver um próprio; sem projeto, prioriza o global, aceita um único enquadramento de projeto e retorna conflito se houver vários escopos possíveis.
- `PUT /api/preparation/frame` salva pan, zoom e rotação e reprocessa a arte; envie `reset: true` para voltar ao enquadramento automático centralizado.
- `GET /api/preparation/media/{filename}`
- `POST /api/mockups/generate` (artes, formato opcional, projeto opcional e estilo `studio_pin_duo`, `studio_single` ou `matte_soft`)
- `GET /api/mockups?project_id=...&art_id=...`
- `GET /api/mockups/media/{filename}`
- `POST /api/sheets/generate` (preparações selecionadas, papel A4/A5, orientação, modo e parâmetros de layout)
- `GET /api/sheets?project_id=...`
- `GET /api/sheets/media/{filename}`
- `POST /api/exports` (seleção de cartelas, preparações e mockups)
- `GET /api/exports?project_id=...`
- `GET /api/exports/{export_id}/download`
- `GET /api/health`

### Armazenamento local

Os dados são gravados em `backend/storage/` por padrão. `STORAGE_DIR` no `backend/.env` permite definir outro caminho. Projetos ficam em `projects/<id>/project.json`; a biblioteca, em `library/arts.json`, `library/originals/` e `library/thumbnails/`; formatos, em `formats.json`; preparações, em `prepared/items/` e `prepared/images/`; enquadramentos em `prepared/frames.json`; mockups em `mockups/mockups.json`, `mockups/styles.json` e `mockups/images/`; cartelas em `sheets/sheets.json` e `sheets/images/`; e pacotes e histórico em `exports/exports.json` e `exports/packages/`. A pasta de armazenamento está ignorada no Git. Para preservar os dados, inclua esse diretório nos backups locais.

Imagens externas validadas entram no fluxo existente da biblioteca: originais e miniaturas são salvos em `library/originals/` e `library/thumbnails/`, metadados em `library/arts.json`, incluindo URL e provedor de origem. Ao informar `project_id`, o vínculo é criado no mesmo salvamento.

### Formatos e preparação

O primeiro acesso inicializa `formats.json` com Botton circular 44 mm (5 mm de sangria, margem segura de 3 mm e 300 DPI) e Quadrado 5 × 5 cm (4 mm de sangria — margem mais segura para corte manual —, margem segura de 3 mm e 300 DPI). A sangria de 4 mm vale para instalações novas; um `formats.json` já existente não é alterado. Formatos personalizados aceitam geometria circular ou retangular.

A conversão usa `px = round((mm / 25.4) × DPI)`. Para cada formato, a área final usa as medidas configuradas; a área segura subtrai duas margens; e a área de corte soma duas sangrias. O editor aplica rotação em graus, escala entre `0.35` e `4.0` vezes o encaixe mínimo (cover) e deslocamentos normalizados `offset_x_norm`/`offset_y_norm` entre -1 e 1. Afastar ou deslocar a imagem pode expor partes da sangria; essas áreas recebem fundo neutro opaco e o resultado sinaliza a cobertura incompleta. `original_effective_dpi` mede o detalhe real da arte e `ai_effective_dpi` os pixels após o upscale com IA (`effective_dpi` é mantido por compatibilidade); o aviso de baixa resolução usa o DPI original, porque pixel gerado pela IA não é detalhe real O reset salva os valores automáticos centralizados e gera novamente a imagem preparada e a prévia com guias. Resultados guardam um retrato dos parâmetros usados, portanto excluir um formato personalizado não altera preparações anteriores.

### Mockups (fase 5)

No detalhe do projeto, escolha o formato e um dos estilos: `studio_pin_duo` (produto principal e verso com alfinete), `studio_single` (vista frontal) ou `matte_soft` (acabamento fosco). O mockup circular curva a arte com Pillow, aproveita as cores da sangria na dobra e compõe domo, película, filetinho metálico e sombras de contato/projetada sobre fundo de estúdio. A traseira recebe gradiente metálico prateado, granulação discreta, sombra interna junto à dobra e alfinete em camadas com articulação e trava. Formatos retangulares recebem volume, chanfro, reflexo sutil e sombra. O gerador sempre carrega a PNG limpa da preparação mais recente para arte, formato e projeto; se ela não existir, cria e persiste uma preparação com o enquadramento salvo antes de renderizar o mockup. A face usa a área final central e a borda usa pixels da sangria externa. As URLs de imagem têm versão para invalidar o cache. Os resultados são WEBP e ficam disponíveis na galeria ampliável. O identificador legado `studio_clean` continua válido na leitura de mockups já salvos e corresponde visualmente ao estilo frontal.

### Cartelas de impressão (fase 6)

No detalhe do projeto, selecione as artes já preparadas e gere folhas A4 (210 × 297 mm) ou A5 (148 × 210 mm), em retrato ou paisagem. O modo manual respeita as cópias informadas e cria páginas adicionais quando necessário. O modo `auto_fill` repete e distribui de forma equilibrada as artes selecionadas até ocupar a capacidade estimada de uma folha. Margem, espaçamento, guias de corte e rotação para encaixe são configuráveis. O cálculo converte cada dimensão em pixels com `round((mm / 25.4) × DPI)`; o padrão de saída é 300 DPI. As folhas PNG e os metadados ficam em `backend/storage/sheets/` (`sheets.json` e `images/`).

### Pacotes de exportação (fase 7)

No detalhe do projeto, marque os arquivos desejados das cartelas, preparações limpas e mockups. A API cria um ZIP com pastas `cartelas/`, `preparadas/` e `mockups/`, além de `manifesto.json` em UTF-8 com o projeto, formatos, parâmetros e arquivos incluídos. Os pacotes e o histórico ficam em `backend/storage/exports/`; o download usa `Content-Disposition: attachment`. A exportação não altera nem remove os originais locais.

### Busca externa e download de imagens

Na biblioteca, consulte provedores configurados com termo, quantidade (até 100), orientação e largura mínima. Configure `PEXELS_API_KEY`, `PIXABAY_API_KEY` e/ou `UNSPLASH_ACCESS_KEY` em `backend/.env`; sem chave, a API explica como habilitar a busca, mas download direto por URL continua disponível. A paginação é agregada até atingir o limite. A seleção pode ser baixada em lote para a biblioteca ou para um projeto; URLs diretas também podem ser coladas, uma por linha. Cada item falha isoladamente quando necessário. O backend aceita somente HTTP/HTTPS público, bloqueia endereços privados/locais e redirecionamentos, limita downloads a 25 MB e valida o conteúdo real com Pillow antes de gravar original, miniatura e metadados. Nenhuma imagem fictícia é mostrada quando a busca não está configurada.

## Tecnologias

- Next.js 15, React 19 e TypeScript strict
- Tailwind CSS 3
- FastAPI, Pydantic 2, Pillow, Uvicorn e Pytest

As versões exatas estão declaradas em `frontend/package.json` e `backend/requirements.txt`.

## Template fotográfico de mockups

O renderizador circular reutiliza `backend/storage/mockup_bases/bottom_template.png` como cena fotográfica. A área final da PNG limpa preparada substitui a impressão na face por meio de uma máscara fixa. A sangria é aplicada apenas em máscaras estreitas das laterais frontal e traseira, dentro do contorno da peça. Se o template não estiver disponível ou válido, o serviço atual faz uma composição Pillow simples; não há rota ou serviço paralelo. A API continua priorizando a preparação mais recente da arte, formato e projeto selecionados.


## Melhoria de imagem com IA e recorte inteligente

- Dois modelos Real-ESRGAN locais (ONNX, CPU): **anime** (`RealESRGAN_x4plus_anime_6B`, para ilustração) e **foto** (`RealESRGAN_x4plus`, para fotografia). O campo `model` do request aceita `auto` (padrão; heurística simples de cores/áreas chapadas decide), `anime` ou `photo`. O modelo anime pode plastificar foto — a tela avisa e permite forçar o modelo. Se o modelo escolhido estiver indisponível, o outro é tentado antes do fallback Pillow.
- Todo modelo baixado (incluindo o detector de rosto) tem **SHA-256 esperado fixo no código**, conferido após o download e ao reutilizar arquivo existente. Arquivo reprovado é descartado e o recurso cai no fallback; nunca é executado.
- Upscale sem travar a requisição: `POST /api/arts/{id}/enhance/jobs` cria um job em segundo plano e `GET /api/arts/enhance/jobs/{job_id}` devolve `status`, `progress` (0–100, contado por tiles), `tiles_done/tiles_total` e o `result` ao concluir. Jobs vivem em memória e somem ao reiniciar o backend. O endpoint síncrono `POST /api/arts/{id}/enhance` continua existindo por compatibilidade. A tela usa o job e mostra a barra de progresso.
- Nitidez: o upscale já aplica sharpen; no fluxo automático de preparação (`auto_enhance`) a preparação **não reaplica** nitidez, para não gerar halo — a menos que `sharpen: true` seja pedido explicitamente na requisição. O sharpen manual do editor de enquadramento continua funcionando.
- Preset "Focar topo / rosto": usa o detector **BlazeFace** (ONNX leve, opcional) quando disponível; sem modelo/runtime, cai na heurística de saliência anterior. A resposta do smart-crop indica `face_detected`.
- Formatos circulares: o recorte inteligente limita o zoom para o assunto caber no **círculo seguro inscrito** (diagonal do assunto ≤ diâmetro seguro), e o "Encaixar inteiro" usa o quadrado inscrito no círculo — os cantos do quadrado final somem na dobra do botton.
