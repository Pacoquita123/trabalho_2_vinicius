# Simulador de Gerenciamento de Memória

Simulador de substituição de páginas que processa um log de acessos à memória
e calcula o total de **faltas de página** usando dois algoritmos:

- **Ótimo (Belady)** — remove a página cuja próxima referência está mais
  distante no futuro. Serve como limite inferior teórico.
- **Aging (Envelhecimento)** — cada quadro mantém um contador de N bits.
  Em cada interrupção de relógio do SO, o contador é deslocado à direita e o
  bit de referência `R` é inserido no bit mais significativo. A vítima é a
  página com o menor contador.

Ao final, o programa imprime a **eficiência** do Aging em relação ao Ótimo.

---

## 1. Requisitos

- **Python 3.8 ou superior** (testado com Python 3.10+).
- Sistema operacional Linux, macOS ou Windows (com terminal).
- Para arquivos de trace comprimidos em `.zst` (formato usado nos arquivos do
  trabalho), é necessário o módulo Python `zstandard`. Arquivos `.txt` puros
  funcionam sem nenhuma dependência extra.

### Instalando o `zstandard`

Em Linux/macOS:

```bash
pip install --user zstandard
```

Se o sistema reclamar de "externally-managed-environment" (Ubuntu/Debian
recentes), use:

```bash
pip install --user --break-system-packages zstandard
```

Em Windows (PowerShell ou CMD):

```bash
pip install zstandard
```

Para confirmar que ficou OK:

```bash
python3 -c "import zstandard; print(zstandard.__version__)"
```

> **Observação:** se você preferir descompactar os arquivos manualmente em vez
> de instalar `zstandard`, basta usar o utilitário de linha de comando `zstd`
> (`sudo apt install zstd` no Ubuntu) e rodar `unzstd arquivo.txt.zst`. O
> simulador também aceita o `.txt` resultante.

---

## 2. Arquivos de entrada

Os arquivos de trace usados no trabalho são:

| Arquivo                                  | Descrição                                |
| ---------------------------------------- | ---------------------------------------- |
| `acessos-Demo0.txt.zst`                  | Trace pequeno, ideal para sanity-check.  |
| `acessos-A0.txt.zst`                     | Trace médio.                             |
| `acessos-mat-double-1024x1024.txt.zst`   | Trace grande (matriz 1024×1024 double).  |

Cada arquivo descompactado contém **um endereço hexadecimal por linha**, no
formato:

```
0x5913b6760209
0x5913b67602d8
0x5913dd1a92a0
...
```

Linhas que não contiverem um endereço hex válido são ignoradas.

---

## 3. Como executar

A partir do diretório onde está o `simulador.py`:

```bash
python3 simulador.py <arquivo> <memoria_fisica> <tamanho_pagina>
```

### Parâmetros obrigatórios

| Parâmetro          | Descrição                                                                          |
| ------------------ | ---------------------------------------------------------------------------------- |
| `<arquivo>`        | Caminho do log de acessos. Aceita `.txt` ou `.zst` (descompactado em streaming).   |
| `<memoria_fisica>` | Tamanho total da memória física. Ex.: `1GB`, `128MB`, `16MB`, `8KB` ou bytes (`16777216`). |
| `<tamanho_pagina>` | Tamanho de uma página. Mesma sintaxe acima. Ex.: `4KB`, `4096`.                    |

Unidades aceitas (case-insensitive, com ou sem espaço): `B`, `K`/`KB`,
`M`/`MB`, `G`/`GB`. Os múltiplos usam base 1024 (1 KB = 1024 B).

### Opções extras

| Opção                          | Descrição                                                                                                                            |
| ------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------ |
| `--load-counts N`              | Mostra, para cada algoritmo, as `N` páginas mais carregadas (e quantas vezes cada página foi trazida do disco no total).             |
| `--page-table-size`            | Imprime uma estimativa do tamanho (em bytes) da tabela de páginas necessária para cobrir o espaço de endereçamento observado no trace. |
| `--pte-bytes K`                | Tamanho base de cada entrada da tabela (PTE) em bytes. Default `8` (arquitetura 64 bits). Só faz efeito com `--page-table-size`. Os bytes do contador de aging são somados automaticamente. |
| `--didatico [PASSOS]`          | Modo didático: imprime o estado da memória passo a passo para cada algoritmo. `PASSOS` limita a quantos acessos serão mostrados (default `50`). Use só com traces pequenos. |
| `--counter-bits B`             | Largura (em bits) do contador de envelhecimento usado pelo Aging (default: `8`). Quando combinado com `--page-table-size`, soma esses bits ao tamanho de cada PTE (arredondando para bytes inteiros). |
| `--interrupt-freq I`           | Frequência da interrupção de relógio do SO, em quantidade de acessos (default: `1000`). A cada `I` acessos os contadores são deslocados e o bit `R` é incorporado. |

### Exemplos com as opções extras

```bash
# Contagem de cargas: top 10 paginas mais carregadas em cada algoritmo
python3 simulador.py acessos-A0.txt.zst 16MB 4KB --load-counts 10

# Estimativa da tabela de paginas para o trace grande
python3 simulador.py acessos-mat-double-1024x1024.txt.zst 1GB 4KB --page-table-size

# Modo didatico: mostra os primeiros 30 acessos no Demo
python3 simulador.py acessos-Demo0.txt.zst 12KB 4KB --didatico 30

# Tudo junto
python3 simulador.py acessos-Demo0.txt.zst 16MB 4KB \
    --load-counts 5 --page-table-size --didatico 20

# Aging com contador de 8 bits e tick do SO a cada 1000 acessos (defaults)
python3 simulador.py acessos-A0.txt.zst 16MB 4KB --counter-bits 8 --interrupt-freq 1000

# Compara o efeito de larguras diferentes de contador
python3 simulador.py acessos-A0.txt.zst 16MB 4KB --counter-bits 3
python3 simulador.py acessos-A0.txt.zst 16MB 4KB --counter-bits 8
python3 simulador.py acessos-A0.txt.zst 16MB 4KB --counter-bits 16

# Compara o efeito da frequencia da interrupcao do SO
python3 simulador.py acessos-A0.txt.zst 16MB 4KB --interrupt-freq 100
python3 simulador.py acessos-A0.txt.zst 16MB 4KB --interrupt-freq 1000
python3 simulador.py acessos-A0.txt.zst 16MB 4KB --interrupt-freq 10000
```

### Exemplos

```bash
# Sanity-check rapido com o arquivo de demonstracao
python3 simulador.py acessos-Demo0.txt.zst 16MB 4KB

# Trace A0 com 16 MB de RAM e paginas de 4 KB
python3 simulador.py acessos-A0.txt.zst 16MB 4KB

# Trace grande, variando o tamanho da memoria fisica (paginas de 4 KB)
python3 simulador.py acessos-mat-double-1024x1024.txt.zst 1GB   4KB
python3 simulador.py acessos-mat-double-1024x1024.txt.zst 128MB 4KB
python3 simulador.py acessos-mat-double-1024x1024.txt.zst 16MB  4KB
python3 simulador.py acessos-mat-double-1024x1024.txt.zst 8KB   4KB
```

### Salvando o resultado em arquivo

As mensagens de progresso (`Carregando trace...`, `Simulando Otimo...`) são
escritas em `stderr`. Para guardar apenas o relatório final em um arquivo:

```bash
python3 simulador.py acessos-A0.txt.zst 16MB 4KB > resultado.txt
```

Para salvar também o progresso:

```bash
python3 simulador.py acessos-A0.txt.zst 16MB 4KB > resultado.txt 2>&1
```

---

## 4. Saída esperada

Ao final, o programa imprime exatamente:

```
===== RESULTADOS =====
Quadros na memoria fisica          : <num_frames>
Total de enderecos acessados       : <N>
Faltas de pagina - Otimo           : <opt>
Faltas de pagina - Aging           : <aging>
Aging atingiu XX.XX% do desempenho do Otimo.
```

A eficiência é calculada como `Otimo / Aging * 100`. Como o Ótimo é o
mínimo teórico de faltas, **100%** significa que o Aging empatou com o
Ótimo (o melhor possível).

---

## 5. Como funciona (resumo)

1. **Leitura em streaming**: arquivos `.zst` são descompactados sob demanda
   via `zstandard.ZstdDecompressor.stream_reader`, sem expandir o arquivo
   inteiro em disco nem em RAM.
2. **Conversão endereço → página**: cada endereço é dividido pelo tamanho da
   página (ou deslocado, se for potência de 2).
3. **Armazenamento compacto**: o trace é guardado em um `array.array('Q')` —
   8 bytes por acesso, contra ~28 bytes de uma `list[int]` em CPython.
4. **Ótimo**: pré-computa o vetor `next_use` em uma passada reversa O(N) e
   seleciona vítimas com um *max-heap* + lazy deletion.
5. **Aging**: cada quadro tem um bit `R` e um contador de `--counter-bits`
   bits. A cada acesso, se a página está residente, o bit `R` é marcado em 1.
   A cada `--interrupt-freq` acessos (simulando um tick do SO) todos os
   contadores são deslocados 1 bit à direita e o bit `R` corrente é colocado
   no bit mais significativo (depois `R` é zerado). Em uma falta sem quadros
   livres, a vítima é o quadro com o menor contador.

---

## 6. Solução de problemas

- **`ModuleNotFoundError: No module named 'zstandard'`** → instale com
  `pip install --user zstandard` (veja seção 1).
- **`Arquivo nao encontrado`** → confira o caminho relativo e se o arquivo
  está no diretório atual.
- **`Memoria fisica menor que uma pagina`** → você passou parâmetros em que
  `memoria_fisica < tamanho_pagina`, resultando em zero quadros.
- **Consumo de RAM alto** com o trace grande → esperado: o vetor `next_use`
  do algoritmo Ótimo ocupa 8 bytes por acesso (ex.: 100 milhões de acessos
  ≈ 800 MB só para esse vetor). Use uma máquina com RAM suficiente, ou rode
  apenas o algoritmo do Aging comentando a chamada `optimal_simulate` no
  `main` se quiser economizar memória.
- **Demora muito** no arquivo grande → normal. Rode em background:
  ```bash
  nohup python3 simulador.py acessos-mat-double-1024x1024.txt.zst 16MB 4KB \
      > resultado-mat-16MB.txt 2>&1 &
  ```

---

## 7. Estrutura dos arquivos

```
.
├── simulador.py                              # Programa principal
├── README.md                                 # Este arquivo
├── acessos-Demo0.txt.zst                     # Trace de demonstracao
├── acessos-A0.txt.zst                        # Trace A0
└── acessos-mat-double-1024x1024.txt.zst      # Trace da matriz 1024x1024
```

---

## 8. Comandos prontos para rodar (copiar e colar)

> Execute todos os comandos a partir da pasta que contém o `simulador.py` e os
> arquivos `.zst`. No Linux/WSL, abra um terminal e rode `cd` até essa pasta.

### Passo 1 — Instalar o `zstandard` (apenas na primeira vez)

```bash
pip install --user --break-system-packages zstandard
```

Se estiver em Windows ou macOS sem o erro de "externally-managed-environment":

```bash
pip install --user zstandard
```

### Passo 2 — Teste rápido com o arquivo de demonstração

```bash
python3 simulador.py acessos-Demo0.txt.zst 16MB 4KB
```

### Passo 3 — Modo didático (visualiza Ótimo e Aging passo a passo)

```bash
python3 simulador.py acessos-Demo0.txt.zst 16MB 4KB --didatico 30
```

### Passo 4 — Rodar com o trace A0 variando a memória física

```bash
python3 simulador.py acessos-A0.txt.zst 1GB   4KB
python3 simulador.py acessos-A0.txt.zst 128MB 4KB
python3 simulador.py acessos-A0.txt.zst 16MB  4KB
python3 simulador.py acessos-A0.txt.zst 8KB   4KB
```

### Passo 5 — Rodar com o trace grande (matriz 1024×1024)

```bash
python3 simulador.py acessos-mat-double-1024x1024.txt.zst 1GB   4KB
python3 simulador.py acessos-mat-double-1024x1024.txt.zst 128MB 4KB
python3 simulador.py acessos-mat-double-1024x1024.txt.zst 16MB  4KB
python3 simulador.py acessos-mat-double-1024x1024.txt.zst 8KB   4KB
```

### Passo 6 — Comparar diferentes larguras do contador de aging

```bash
python3 simulador.py acessos-A0.txt.zst 16MB 4KB --counter-bits 3
python3 simulador.py acessos-A0.txt.zst 16MB 4KB --counter-bits 8
python3 simulador.py acessos-A0.txt.zst 16MB 4KB --counter-bits 16
```

### Passo 7 — Comparar diferentes frequências de interrupção do SO

```bash
python3 simulador.py acessos-A0.txt.zst 16MB 4KB --interrupt-freq 100
python3 simulador.py acessos-A0.txt.zst 16MB 4KB --interrupt-freq 1000
python3 simulador.py acessos-A0.txt.zst 16MB 4KB --interrupt-freq 10000
```

### Passo 8 — Estimativa da tabela de páginas (inclui bits do contador)

```bash
python3 simulador.py acessos-mat-double-1024x1024.txt.zst 1GB 4KB \
    --page-table-size --counter-bits 8
```

### Passo 9 — Top-N páginas mais carregadas em cada algoritmo

```bash
python3 simulador.py acessos-A0.txt.zst 16MB 4KB --load-counts 10
```

### Passo 10 — Salvar o resultado em um arquivo

```bash
python3 simulador.py acessos-A0.txt.zst 16MB 4KB > resultado-A0-16MB.txt
```

Para salvar também as mensagens de progresso:

```bash
python3 simulador.py acessos-A0.txt.zst 16MB 4KB > resultado-A0-16MB.txt 2>&1
```

### Passo 11 — Rodar em background (útil para o trace grande)

```bash
nohup python3 simulador.py acessos-mat-double-1024x1024.txt.zst 16MB 4KB \
    > resultado-mat-16MB.txt 2>&1 &
```

Para acompanhar o progresso enquanto roda:

```bash
tail -f resultado-mat-16MB.txt
```

### Passo 12 — Rodar todas as combinações do trabalho de uma vez

```bash
for arquivo in acessos-A0.txt.zst acessos-mat-double-1024x1024.txt.zst; do
  for mem in 1GB 128MB 16MB 8KB; do
    echo "===== $arquivo | RAM=$mem | pagina=4KB =====" \
      >> todos-resultados.txt
    python3 simulador.py "$arquivo" "$mem" 4KB \
      >> todos-resultados.txt 2>&1
    echo "" >> todos-resultados.txt
  done
done
```

No final, todos os resultados ficam no arquivo `todos-resultados.txt`.
# trabalho_2_vinicius
# trabalho_2_vinicius
