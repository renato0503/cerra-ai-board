# Cerra.AI Board — Guia Completo de Uso e Funcionalidades

Este guia explica **como usar cada funcionalidade e botão** do **Cerra.AI Board** na prática do conselheiro.

---

## 1. Como Abrir o Programa

- **Uso no dia a dia (Programa Nativo):** dê duplo clique em **`CerraBoard.bat`** (ou **`CerraBoard Desktop.bat`**) dentro da pasta `app\`.
  - O programa abre em uma **janela própria do Windows** (sem abas nem barra de navegador) e inicia automaticamente o **Ollama local** em segundo plano, caso esteja parado.
- **Modo Navegador (Desenvolvimento):** dê duplo clique em **`CerraBoard Web (Dev).bat`** e acesse `http://127.0.0.1:8765`.
- **Selo de Saúde (canto superior direito):**
  - **Bolinha verde pulsante (`Ollama local`):** motor de IA local pronto para responder.
  - **Bolinha âmbar:** Ollama indisponível ou sem modelo aprovado instalado. Clique no ícone de **atualizar (`↻`)** ao lado do selo para verificar novamente.

---

## 2. Cofres do Conselho (Coluna Esquerda)

No Cerra.AI Board, **1 Pasta no seu computador = 1 Cofre (1 Empresa/Conselho)**. Os dados, conversas e documentos de uma empresa nunca se misturam com os de outra, e os **arquivos originais nunca são alterados** (somente leitura).

### 2.1 Vincular uma Nova Empresa
1. Clique em **`Escolher pasta`** para abrir o seletor nativo do Windows e escolher a pasta da empresa (ex.: `D:\Conselhos\Empresa_Alfa`).
2. Clique em **`Vincular pasta`**.
3. O app lê automaticamente a pasta e **todas as subpastas em qualquer profundidade**, convertendo os arquivos para uma cópia textual limpa dentro da subpasta `.cerra\` do próprio cofre.
   - **Formatos suportados:** `.pdf` (nativo e escaneado com OCR local automático), `.xlsx`, `.xls`, `.csv`, `.docx`, `.pptx`, `.zip` (lido como subpasta virtual), imagens (`.png`, `.jpg`, `.jpeg`, `.tif`, `.tiff`, `.bmp`) e `.txt`/`.md`.
   - **Proteções automáticas:** arquivos temporários do Office (`~$*`), atalhos (`.lnk`), links simbólicos e arquivos somente-online do OneDrive/Dropbox são ignorados com aviso, sem baixar nada da nuvem nem puxar arquivos de fora da pasta.

### 2.2 Árvore de Documentos e Seleção de Escopo
- Cada subpasta e cada arquivo tem uma caixa de seleção (`checkbox`).
- **Dica prática:** marque apenas as pastas que interessam para a pergunta atual (ex.: `00_Fundacional` + `2026-11_Reuniao`) para respostas mais rápidas e focadas.
- **Selos visuais ao lado dos arquivos:**
  - **`📷 OCR`:** o arquivo (ou parte dele) era imagem/escaneado e foi lido por OCR local.
  - **`⚠️`:** há algum número ou trecho com leitura incerta — confira no original antes de usar em decisão.

### 2.3 Atualizar, Cancelar, Retentar e Reprocessar
- **`↻ Atualizar`:** clique sempre que colocar, alterar, mover ou apagar arquivos na pasta pelo Windows Explorer. Só converte o que mudou (sincronização incremental por `SHA-256`).
- **Barra de progresso:** exibe em tempo real `Documentos: X/Y · Arquivo (pág. A/B)`.
- **`Cancelar`:** interrompe uma atualização longa com segurança, **salvando o checkpoint** dos arquivos já convertidos — ao clicar em *Atualizar* depois, ele continua de onde parou sem reconverter os concluídos.
- **`Retentar falhas`:** aparece automaticamente se algum arquivo falhou (ex.: planilha aberta/bloqueada no Excel) e tenta novamente apenas os arquivos com erro.
- **Botão `↻` ao lado de cada arquivo:** força o reprocessamento individual daquele arquivo específico.

---

## 3. Consulta ao Conselho e Histórico (Coluna Central)

### 3.1 Modelo Local
- No topo da coluna central, selecione qual **modelo local do Ollama** deseja usar (ex.: modelos mais leves para perguntas rápidas ou modelos maiores para análises profundas).
- **Leitura adaptativa automática:** se os documentos marcados couberem no contexto do modelo, o app lê **na íntegra**; se o escopo for grande, usa **busca híbrida local (BM25 + embeddings)** quando houver modelo de embeddings instalado.

### 3.2 Conversas Salvas por Cofre
- Logo abaixo do título, a barra de conversas permite gerenciar o histórico **daquele cofre** (salvo em `.cerra/chats/`):
  - **Seletor de conversas:** alterna entre conversas anteriores, restaurando todas as respostas, citações clicáveis e painéis de cálculo.
  - **`+ Nova`:** inicia uma nova conversa limpa.
  - **`Renomear`:** dá um título personalizado (ex.: *"Fechamento Novembro 2026"*).
  - **`Excluir`:** apaga definitivamente a conversa selecionada do cofre.

### 3.3 Perguntar, Chamar Personas com `@` e Cancelar
- Digite sua pergunta na caixa inferior e clique em **`Enviar pergunta`**.
- **Chamar especialistas com `@`:**
  - Uma persona: `@Jurídico qual o risco da cláusula 7.2?`
  - **Várias personas na mesma pergunta:** `@Financeiro @Engenheiro @Jurídico avaliem o CAPEX da nova planta`
  - Cada persona responde em um card separado e identificado (com indicador de progresso *"respondendo (1 de 3)…"*) usando os mesmos documentos.
  - Ao final de uma rodada com 2 ou mais personas, aparece o botão **`Consolidar na Lente 5P™`** para a *Nexialista 5P™* sintetizar convergências, divergências e perguntas para a mesa.
- **`Cancelar resposta`:** interrompe imediatamente a geração no Ollama e marca o trecho parcial como interrompido, sem poluir o contexto das próximas perguntas.

### 3.4 Critérios do Auditor (Expansível abaixo da caixa de pergunta)
- **`Tolerância (%)`:** diferenças pequenas abaixo desse percentual (padrão `0,5%`, arredondamento) são ignoradas pelo Auditor de Consistência.
- **`Materialidade (%)`:** define o limite de impacto relevante (padrão `1%`) para priorizar divergências.

---

## 4. Ações Rápidas 5P™ e Conferência de Fontes (Coluna Direita)

### 4.1 Ações Rápidas (5P™)
Botões prontos que preenchem automaticamente prompts otimizados para a rotina de conselho:
- **Briefing Pré-Reunião (10 min)**
- **Raio-X Financeiro (`@Financeiro`)**
- **Checar Consistência (`@Auditor`)**
- **Leitura na Lente 5P™**
- **Perguntas para a Mesa**

### 4.2 Conferência de Fontes (*Click-to-Verify*)
Toda afirmação da IA vem acompanhada de um badge clicável:
- **`📄`** = Documento da pasta da empresa (ex.: `📄 DRE_Nov2026.xlsx • Aba: Consolidado | L. 4`)
- **`📚`** = Referência técnica/legal da persona (ex.: `📚 Lei 6.404/76 • Art. 118`)

Ao clicar em qualquer badge:
1. O painel **`Fonte citada`** exibe imediatamente o trecho exato que embasou aquela afirmação.
2. **`Visualizar página`** (para PDFs, imagens e TIFF multipágina): abre um modal **lado a lado** mostrando a **imagem renderizada da página original** junto ao texto extraído — ideal para conferir números de OCR e tabelas.
3. **`Abrir original`:** abre o arquivo original diretamente no programa padrão do Windows (Excel, Word, leitor de PDF).

---

## 5. Biblioteca e Editor de Personas (Botão `Personas` no Topo)

Funciona como o *Editor de GPTs*, porém **100% local**. O app já vem com **7 personas prontas** (todas editáveis):
1. **Financeiro (Contador / CFO)** — `@Financeiro`, `@Contador` *(aciona automaticamente o Painel de Indicadores Financeiros calculado pelo app, sem a IA fazer conta)*
2. **Engenheiro / Operações** — `@Engenheiro`
3. **Especialista de TI & Dados** — `@TI`
4. **Jurídico / Societário** — `@Jurídico`
5. **RH / Cultura & Sucessão** — `@RH`
6. **Auditor de Consistência** — `@Auditor`, `@Consistência` *(aciona verificações aritméticas e de cruzamento pelo app, separando `🔴 Inconsistência confirmada` de `🟡 Ponto a esclarecer`)*
7. **Nexialista 5P™** — `@Nexialista`, `@5P` *(visão integradora nos 5 pilares)*

### O que você pode configurar em cada Persona
- **Identidade:** Nome, apelidos `@`, Descrição, Instruções (o viés/critério técnico daquela ótica) e Sugestões de conversa.
- **Toggle *"Citar somente com base nas referências da persona"*:** força a persona a fundamentar regras técnicas/legais apenas nos arquivos e links cadastrados nela (se não constar, ela diz explicitamente que não consta).
- **Acesso à Web pela IA:** permanentemente desligado e travado.
- **Base de Conhecimento da Persona:**
  - **Importar arquivo local:** anexe PDFs, normas, manuais ou páginas salvas (até 8 MiB por arquivo).
  - **Link público HTTPS (`Baixar conteúdo`):** único ponto do app que acessa a internet, sempre por clique manual. Baixa a página pública (ex.: Lei das S.A. no Planalto) **uma única vez**, trata artigos/parágrafos/trechos revogados e guarda localmente para uso 100% offline.
  - **`Atualizar links`:** reconsulta os links cadastrados e substitui a base com segurança (mantendo a versão anterior se algum link falhar).
  - **`Modo Estrito`:** desliga completamente a captura de links pela internet.
  - **`Registro de acessos à internet`:** histórico auditável de toda captura pública realizada (data, URL e resultado).

---

## 6. Gerador e Gestão de Documentos do Conselho (Botão `Gerar documento` no Topo)

Permite gerar entregáveis padronizados sem risco de layout quebrado — **a IA apenas preenche os campos estruturados e o app formata e exporta localmente**:

1. Escolha um dos **11 templates prontos**:
   - *Dossiê Pré-Reunião*, *Leitura e Diagnóstico 5P™*, *Minuta de Ata*, *Matriz de Deliberações*, *Parecer Técnico*, *Auditoria de Continuidade*, *Mapa de Riscos*, *Consolidação Multi-Persona*, *Resposta Livre*, *Raio-X Financeiro* e *Relatório de Inconsistências*.
2. Clique em **`Gerar prévia`**: o app preenche cada seção com base nos documentos selecionados e nos motores determinísticos.
3. **Revise e edite** livremente o texto de qualquer seção direto na prévia.
4. Escolha o formato (**`.docx`**, **`.pdf`**, **`.xlsx`**, **`.csv`** ou **`.md`**, conforme o template) e clique em **`Exportar entregável`**.
5. **Entregáveis salvos no cofre:** logo abaixo, o modal lista todos os documentos já exportados daquela empresa (em `.cerra/outputs/`) com botões **`Abrir`** (abre direto no Word/Excel/PDF) e **`Excluir`**.

---

## 7. Transparência e Rodapé

- **Barra de status (esquerda):** mostra mensagens de operação, progresso de sincronização, status de rodadas multi-persona e avisos.
- **`Licenças de terceiros` (direita):** abre a página local com todas as licenças abertas permissivas das bibliotecas instaladas e os avisos do modelo de OCR embutido.
