# Kindergarten 3 — tradução PT-BR (macOS)

Ferramentas locais para traduzir uma instalação legítima de Kindergarten 3, na Steam e no macOS, para português brasileiro. Isto não é um port e não redistribui o jogo, as fontes nem os textos.

O idioma interno de destino continua sendo `ru`. Inglês e chinês permanecem como estão. O seletor passa a mostrar "Português".

Os arquivos do jogo, os CSVs e os patches ficam nesta pasta e não entram no Git. Guarde uma cópia privada deles em outro disco.

## O que é preciso

- Kindergarten 3 instalado pela Steam, ainda sem esta tradução.
- Python 3.9. As versões do `requirements.txt` são as que geram os patches. Evite atualizá-las.
- [Claude Code](https://code.claude.com/docs/en/overview), o CLI `claude`, instalado e com login feito. A tradução dos diálogos envia os textos ao Claude. Confira `claude --version` antes de começar. O app desktop do Claude não substitui esse comando.

Há uma alternativa pela API da OpenAI. Nesse caso, defina `OPENAI_API_KEY` no terminal e use `--provider openai --model` com um modelo que aceite Chat Completions em JSON. Essa chamada é cobrada à parte.

Os scripts leem as DLLs em `Managed` e, na etapa da fonte, o arquivo `sharedassets1.assets.resS`. Eles gravam só nesta pasta do projeto. O jogo fica em:

`$HOME/Library/Application Support/Steam/steamapps/common/Kindergarten 3/Kindergarten3.app/Contents/Resources/Data`

## Ambiente

Na raiz deste repositório:

```bash
python3.9 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Os comandos abaixo também rodam nessa raiz, com o ambiente ativo e o jogo fechado.

```bash
GAME_DATA="$HOME/Library/Application Support/Steam/steamapps/common/Kindergarten 3/Kindergarten3.app/Contents/Resources/Data"
```

Para outra pasta de instalação, passe `--game-data` nos scripts que aceitam essa opção.

## Gerar a tradução

1. Copie os dois arquivos originais, antes de instalar qualquer patch:

   ```bash
   mkdir -p backup
   cp -n "$GAME_DATA/sharedassets1.assets" backup/sharedassets1.assets
   cp -n "$GAME_DATA/level1" backup/level1
   ```

2. Extraia o banco de diálogos (objeto 990) para `KG3Dialogue.json`:

   ```bash
   python scripts/extract_dialogues.py
   ```

3. Gere o CSV com os textos em inglês e a coluna `pt_BR` vazia:

   ```bash
   python scripts/export_translations.py
   ```

   A saída é `translations/dialogues.csv`.

4. Traduza os diálogos com o Claude. Comece por um lote de 50 linhas e confira `translations/dialogues_ptbr.csv`. Se o resultado estiver bom, rode de novo sem `--limit`. O script retoma do que já foi salvo e grava cada lote só depois de validar os identificadores e as tags.

   ```bash
   python scripts/translate_dialogues.py --input translations/dialogues.csv --provider claude --limit 50
   python scripts/translate_dialogues.py --input translations/dialogues.csv --provider claude
   ```

   Para validar o CSV pronto, sem enviar nada ao Claude:

   ```bash
   python scripts/translate_dialogues.py --check
   ```

5. Monte o patch de diálogos a partir do backup e de `translations/dialogues_ptbr.csv`:

   ```bash
   python scripts/import_translations.py
   ```

   Saída: `patched/sharedassets1.assets`.

6. Extraia a estrutura da interface a partir do backup. O script lê as dez tabelas (objetos 1014 a 1023), grava `table`, `key` e `en_sha256`, e deixa `pt_BR` vazio. As traduções já validadas continuam em `translations/interface_ptbr.csv`.

   ```bash
   python scripts/export_interface.py
   python scripts/patch_interface.py
   ```

   A primeira saída é `translations/interface_source.csv`. A segunda é `patched_ui/sharedassets1.assets`. A coluna alterada no asset é a de `ru`.

7. Troque o texto do seletor, no objeto 3321 de `level1`, para "Português". O identificador interno permanece `ru`.

   ```bash
   python scripts/patch_language_label.py --source backup/level1
   ```

   Saída: `patched_ui/level1`.

8. Acrescente 26 glifos estáticos à fonte Crayawn (áàâãéêíóôõúüç e as maiúsculas). O atlas passa de 1024×1024 para 1024×2048. Referências: fonte TMP 1013, textura 13, material 12, fonte nativa 498. O script lê o atlas original no `.resS` e em `patched_ui/sharedassets1.assets`.

   ```bash
   python scripts/patch_static_font.py
   ```

   Saída: `patched_static_fonts/sharedassets1.assets`.

Cada script reabre o arquivo gerado e confere os objetos que deveriam permanecer iguais. Siga para o próximo passo quando o comando terminar sem erro.

## Arquivos produzidos

| Caminho | Função |
|---|---|
| `backup/sharedassets1.assets` | Asset original |
| `backup/level1` | `level1` original |
| `KG3Dialogue.json` | Banco de diálogos extraído |
| `translations/dialogues.csv` | Falas em inglês, ainda sem tradução |
| `translations/dialogues_ptbr.csv` | Falas traduzidas |
| `translations/interface_source.csv` | Estrutura da interface, sem tradução |
| `translations/interface_ptbr.csv` | Textos de interface traduzidos |
| `patched/sharedassets1.assets` | Só os diálogos |
| `patched_ui/sharedassets1.assets` | Diálogos e interface |
| `patched_ui/level1` | Rótulo do seletor |
| `patched_static_fonts/sharedassets1.assets` | Patch final do asset principal |

## Instalar

Com o jogo fechado, copie os dois arquivos finais:

```bash
cp patched_static_fonts/sharedassets1.assets "$GAME_DATA/sharedassets1.assets"
cp patched_ui/level1 "$GAME_DATA/level1"
```

Abra o jogo no idioma que o seletor mostra como Português. Uma atualização da Steam pode substituir esses arquivos. Nesse caso, confira se os identificadores ainda são os mesmos e repita a geração a partir de um backup da versão nova.

## Desfazer

Com o jogo fechado:

```bash
cp backup/sharedassets1.assets "$GAME_DATA/sharedassets1.assets"
cp backup/level1 "$GAME_DATA/level1"
```

Para ficar só com diálogos e interface, sem a fonte nova, copie `patched_ui/sharedassets1.assets` para o jogo. Para ficar só com os diálogos, copie `patched/sharedassets1.assets`.
