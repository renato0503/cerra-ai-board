# Cerra.AI Board (Open-Core)

Assistente local para conselhos de administração e conselhos consultivos — roda **100% no computador do usuário** (FastAPI em loopback `127.0.0.1` + janela nativa desktop `pywebview` + Ollama local).

## Principais Recursos
- **1 Pasta = 1 Cofre (Empresa):** leitura recursiva somente leitura, sincronização incremental (`SHA-256`), OCR local com sinalização `⚠️` para leitura incerta e isolamento total entre empresas.
- **Personas Especialistas com `@`:** biblioteca editável (Financeiro, Engenheiro, TI, Jurídico, RH, Auditor de Consistência e Nexialista 5P™), suporte a múltiplas personas na mesma pergunta e consolidação.
- **Cálculos Determinísticos:** indicadores financeiros e verificações de consistência calculados por código testado, com memória de cálculo (a IA não faz conta).
- **Conferência de Fontes (*Click-to-Verify*):** citações clicáveis com prévia lado a lado da página original de PDF/imagem.
- **Entregáveis Padronizados:** 11 templates com prévia editável e exportação local (`.docx`, `.pdf`, `.xlsx`, `.csv`, `.md`).
- **Licenças Abertas Permissivas:** 100% dependências MIT/Apache-2.0/BSD/PSF/HPND (auditáveis via `scripts/check_licenses.py`).

## Instalação Rápida (Windows 10/11)
1. Baixe e execute `Instalar_CerraBoard_Online.bat` (instala Python 3.12, Ollama, dependências e cria o atalho **Cerra.AI Board** na Área de Trabalho).
2. Consulte o [GUIA-DE-USO.md](GUIA-DE-USO.md) para o passo a passo de cada funcionalidade.

## Desenvolvimento e Testes
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\check_licenses.py
.\.venv\Scripts\python.exe -m pytest -q
```
