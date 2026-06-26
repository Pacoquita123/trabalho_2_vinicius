#!/usr/bin/env python3
"""
Simulador de Gerenciamento de Memoria.

Le um arquivo de log de acessos a memoria (um endereco hexadecimal por linha,
no formato 0x...), agrupa os acessos em paginas e simula a substituicao de
paginas usando dois algoritmos:

  - Otimo (Belady): remove a pagina cuja proxima referencia esta mais distante
    no futuro.
  - Aging (Envelhecimento): simula LRU via contadores de bits. A cada intervalo
    de interrupcao, o contador sofre shift para a direita e o bit R entra no MSB.
    Na falta de pagina, a vitima e a de menor contador.

Suporta arquivos texto puros (.txt) e tambem comprimidos com zstd (.zst),
para evitar descompactar o arquivo todo em disco.

Uso:
    python3 simulador.py <arquivo> <memoria_fisica> <tamanho_pagina> [opcoes]

Exemplos:
    python3 simulador.py acessos.txt 16MB 4KB
    python3 simulador.py acessos.txt.zst 1GB 4096 --interrupt-freq 500 --counter-bits 8
"""

from __future__ import annotations

import argparse
import array
import heapq
import io
import math
import os
import re
import sys
from collections import Counter
from typing import Iterator


# ---------------------------------------------------------------------------
# Parsing de tamanhos (1GB, 128MB, 4KB, 4096...)
# ---------------------------------------------------------------------------

_UNIT_MULTIPLIERS = {
    "": 1,
    "B": 1,
    "K": 1024,
    "KB": 1024,
    "M": 1024 ** 2,
    "MB": 1024 ** 2,
    "G": 1024 ** 3,
    "GB": 1024 ** 3,
}


def parse_size(text: str) -> int:
    """Converte strings como '1GB', '128 MB', '8KB', '4096' em bytes."""
    s = text.strip().upper().replace(" ", "")
    m = re.fullmatch(r"(\d+)([KMGB]{0,2})", s)
    if not m:
        raise ValueError(f"Tamanho invalido: {text!r}")
    value, unit = m.group(1), m.group(2)
    if unit not in _UNIT_MULTIPLIERS:
        raise ValueError(f"Unidade desconhecida em {text!r}")
    return int(value) * _UNIT_MULTIPLIERS[unit]


def fmt_bytes(n: int) -> str:
    """Formata bytes em uma string legivel (B, KB, MB, GB, TB, PB)."""
    if n < 1024:
        return f"{n} B"
    value = float(n)
    for unit in ("KB", "MB", "GB", "TB", "PB"):
        value /= 1024
        if value < 1024 or unit == "PB":
            return f"{value:.2f} {unit} ({n} B)"
    return f"{n} B"


# ---------------------------------------------------------------------------
# Leitura do arquivo (suporta .zst transparentemente)
# ---------------------------------------------------------------------------

_HEX_RE = re.compile(rb"0[xX]([0-9a-fA-F]+)")


def open_text_stream(path: str):
    """Abre o arquivo como stream binario, descomprimindo .zst se necessario."""
    if path.endswith(".zst"):
        try:
            import zstandard as zstd  # type: ignore
        except ImportError as exc:
            raise SystemExit(
                "Arquivo .zst informado, mas o modulo 'zstandard' nao esta "
                "instalado. Rode: pip install --user zstandard"
            ) from exc
        raw = open(path, "rb")
        # Janela de memoria grande para nao quebrar em arquivos gigantes
        dctx = zstd.ZstdDecompressor(max_window_size=2147483648)
        return dctx.stream_reader(raw)
    return open(path, "rb")


def iter_addresses_and_pages(
    path: str, page_size: int
) -> Iterator[tuple[int, int]]:
    """Itera o arquivo produzindo pares (endereco_bruto, numero_da_pagina)."""
    shift: int | None = None
    if page_size > 0 and (page_size & (page_size - 1)) == 0:
        shift = page_size.bit_length() - 1

    stream = open_text_stream(path)
    try:
        reader = io.BufferedReader(stream, buffer_size=1 << 20)
        for line in reader:
            m = _HEX_RE.search(line)
            if not m:
                continue
            addr = int(m.group(1), 16)
            if shift is not None:
                yield addr, addr >> shift
            else:
                yield addr // page_size
    finally:
        try:
            stream.close()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Carga do trace em memoria compacta
# ---------------------------------------------------------------------------

def load_trace(
    path: str, page_size: int
) -> tuple["array.array", int]:
    """Carrega o trace em um array compacto. Retorna (trace, max_address)."""
    trace: array.array = array.array("Q")
    max_addr = 0
    for addr, pg in iter_addresses_and_pages(path, page_size):
        trace.append(pg)
        if addr > max_addr:
            max_addr = addr
    return trace, max_addr


# ---------------------------------------------------------------------------
# Algoritmo OTIMO (Belady)
# ---------------------------------------------------------------------------

def optimal_simulate(
    trace: "array.array",
    num_frames: int,
    load_counts: Counter | None = None,
    didatico_callback=None,
) -> int:
    """Simula o algoritmo Otimo e retorna o numero de faltas de pagina."""
    n = len(trace)
    if num_frames <= 0 or n == 0:
        return n

    next_use = array.array("Q", bytes(8 * n))
    last_seen: dict[int, int] = {}
    
    # Progresso varredura reversa
    print("      [Progresso] Mapeando o futuro (Passo 1/2)...", file=sys.stderr)
    for i in range(n - 1, -1, -1):
        page = trace[i]
        next_use[i] = last_seen.get(page, n)
        last_seen[page] = i
    del last_seen

    resident: set[int] = set()
    current_next: dict[int, int] = {}
    heap: list[tuple[int, int]] = []
    
    # Otimizacoes locais de funcoes para ganhar velocidade em CPython
    _heappush = heapq.heappush
    _heappop = heapq.heappop

    # Limite maximo do heap para evitar estouro de memoria (Garbage Collection)
    HEAP_MAX_SIZE = max(100000, num_frames * 4)

    faults = 0
    print("      [Progresso] Calculando falhas (Passo 2/2)...", file=sys.stderr)
    for i in range(n):
        # Exibe progresso a cada 5 milhoes de acessos para mostrar que nao travou
        if i % 5_000_000 == 0 and i > 0:
            print(f"      [Progresso] {i / n * 100:.1f}% concluído ({i:,} / {n:,} acessos)", file=sys.stderr)

        page = trace[i]
        nxt = next_use[i]
        victim = None
        hit = page in resident

        if hit:
            current_next[page] = nxt
            _heappush(heap, (-nxt, page))
        else:
            faults += 1
            if load_counts is not None:
                load_counts[page] += 1
            if len(resident) < num_frames:
                resident.add(page)
                current_next[page] = nxt
                _heappush(heap, (-nxt, page))
            else:
                while True:
                    neg_use, cand = _heappop(heap)
                    if cand in resident and current_next.get(cand) == -neg_use:
                        victim = cand
                        break
                resident.discard(victim)
                current_next.pop(victim, None)
                resident.add(page)
                current_next[page] = nxt
                _heappush(heap, (-nxt, page))

        # --- Limpeza do Heap para nao estourar a memoria RAM ---
        if len(heap) > HEAP_MAX_SIZE:
            heap = [(-current_next[p], p) for p in resident]
            heapq.heapify(heap)

        if didatico_callback is not None:
            didatico_callback(i, page, hit, resident, victim)

    return faults


# ---------------------------------------------------------------------------
# Algoritmo de ENVELHECIMENTO (Aging)
# ---------------------------------------------------------------------------

def aging_simulate(
    trace: "array.array",
    num_frames: int,
    counter_bits: int,
    interrupt_freq: int,
    load_counts: Counter | None = None,
    didatico_callback=None,
) -> int:
    """Simula o algoritmo Aging (Envelhecimento) e retorna as faltas de pagina."""
    n = len(trace)
    if num_frames <= 0 or n == 0:
        return n

    frames_page: list[int] = [-1] * num_frames
    frames_ref: bytearray = bytearray(num_frames)
    frames_counter: list[int] = [0] * num_frames
    page_to_frame: dict[int, int] = {}
    filled = 0
    faults = 0

    # Mascara para inserir o bit R na posicao mais a esquerda do contador
    msb_mask = 1 << (counter_bits - 1)

    print("      [Progresso] Calculando falhas...", file=sys.stderr)
    for i in range(n):
        # Exibe progresso a cada 5 milhoes de acessos
        if i % 5_000_000 == 0 and i > 0:
            print(f"      [Progresso] {i / n * 100:.1f}% concluído ({i:,} / {n:,} acessos)", file=sys.stderr)

        page = trace[i]
        idx = page_to_frame.get(page, -1)
        victim = None

        # 1. Processa o acesso atual
        if idx != -1:
            frames_ref[idx] = 1
            hit = True
        else:
            hit = False
            faults += 1
            if load_counts is not None:
                load_counts[page] += 1

            if filled < num_frames:
                slot = filled
                frames_page[slot] = page
                frames_ref[slot] = 1
                frames_counter[slot] = 0
                page_to_frame[page] = slot
                filled += 1
            else:
                # Escolhe a vitima: a pagina com o menor contador
                min_val = float('inf')
                victim_slot = -1
                for s in range(num_frames):
                    if frames_counter[s] < min_val:
                        min_val = frames_counter[s]
                        victim_slot = s

                victim = frames_page[victim_slot]
                del page_to_frame[victim]

                frames_page[victim_slot] = page
                frames_ref[victim_slot] = 1
                frames_counter[victim_slot] = 0
                page_to_frame[page] = victim_slot

        # 2. Verifica se ocorreu uma interrupcao de relogio (do SO)
        is_interrupt = ((i + 1) % interrupt_freq) == 0
        if is_interrupt:
            for s in range(filled):
                frames_counter[s] >>= 1
                if frames_ref[s] == 1:
                    frames_counter[s] |= msb_mask
                    frames_ref[s] = 0

        if didatico_callback is not None:
            didatico_callback(i, page, hit, frames_page, frames_ref, frames_counter, victim, is_interrupt)

    return faults


# ---------------------------------------------------------------------------
# Estimativa do tamanho da tabela de paginas
# ---------------------------------------------------------------------------

def estimate_page_table_size(
    max_address: int, page_size: int, pte_bytes: int = 8
) -> tuple[int, int, int]:
    """Estima o tamanho da tabela de paginas para um espaco de enderecamento."""
    if max_address < 0 or page_size <= 0:
        return 0, 0, 0
    addr_space = max_address + 1
    num_entries = (addr_space + page_size - 1) // page_size
    bits = max(1, math.ceil(math.log2(addr_space))) if addr_space > 1 else 1
    return num_entries, num_entries * pte_bytes, bits


# ---------------------------------------------------------------------------
# Modo didatico: callbacks que imprimem o estado da memoria
# ---------------------------------------------------------------------------

def make_optimal_didatico(max_steps: int):
    """Cria um callback didatico para o algoritmo Otimo."""
    count = [0]
    def cb(i, page, hit, resident, victim):
        if count[0] >= max_steps:
            return
        count[0] += 1
        status = "HIT " if hit else "MISS"
        extra = f" | vitima removida: 0x{victim:x}" if victim is not None else ""
        mem = ", ".join(f"0x{p:x}" for p in sorted(resident))
        print(f"  [Otimo passo {i+1:>5}] acesso 0x{page:x}  {status}{extra}\n      Memoria: [{mem}]")
        if count[0] == max_steps:
            print(f"  ... (mostrando apenas os {max_steps} primeiros acessos)")
    return cb


def make_aging_didatico(max_steps: int, counter_bits: int):
    """Cria um callback didatico para o algoritmo Aging."""
    count = [0]
    def cb(i, page, hit, frames_page, frames_ref, frames_counter, victim, is_interrupt):
        if count[0] >= max_steps:
            return
        count[0] += 1
        status = "HIT " if hit else "MISS"
        extra = f" | vitima removida: 0x{victim:x}" if victim is not None else ""
        
        parts = []
        for idx, pg in enumerate(frames_page):
            if pg == -1:
                parts.append("[----]")
            else:
                c_bin = f"{frames_counter[idx]:0{counter_bits}b}"
                parts.append(f"[0x{pg:x}: R={frames_ref[idx]}, C={c_bin}]")
        
        print(f"  [Aging passo {i+1:>5}] acesso 0x{page:x}  {status}{extra}")
        if is_interrupt:
            print("      [!] Tick do SO: Contadores deslocados e Bits R zerados")
        print("      Memoria: " + " ".join(parts))
        
        if count[0] == max_steps:
            print(f"  ... (mostrando apenas os {max_steps} primeiros acessos)")
    return cb


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def build_argparser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="simulador.py",
        description="Simulador de gerenciamento de memoria (Otimo vs Aging).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("arquivo", help="Caminho do log (.txt ou .zst).")
    p.add_argument("memoria_fisica", help="Tamanho da RAM (ex.: 16MB, 1GB).")
    p.add_argument("tamanho_pagina", help="Tamanho da pagina (ex.: 4KB).")
    p.add_argument("--load-counts", type=int, metavar="N", default=0,
                   help="Mostra as N paginas mais carregadas em cada algoritmo.")
    p.add_argument("--page-table-size", action="store_true",
                   help="Estima o tamanho da tabela de paginas em bytes.")
    p.add_argument("--pte-bytes", type=int, default=8,
                   help="Tamanho de cada entrada da tabela em bytes (default: 8).")
    p.add_argument("--didatico", nargs="?", const=50, type=int, default=None, metavar="PASSOS",
                   help="Modo didatico: imprime o estado da memoria a cada acesso (default 50).")
    p.add_argument("--counter-bits", type=int, default=8, metavar="B",
                   help="Largura (em bits) do contador de envelhecimento (default: 8).")
    p.add_argument("--interrupt-freq", type=int, default=1000, metavar="I",
                   help="Frequencia da interrupcao de relogio em qtd de acessos (default: 1000).")
    return p


def print_load_counts(name: str, counts: Counter, top_n: int) -> None:
    print(f"\n--- Paginas mais carregadas ({name}) - top {top_n} ---")
    print(f"  Paginas distintas carregadas: {len(counts)}")
    if not counts:
        return
    for rank, (page, n) in enumerate(counts.most_common(top_n), 1):
        print(f"  {rank:>3}. pagina 0x{page:x}  -> carregada {n}x")


def main(argv: list[str]) -> int:
    args = build_argparser().parse_args(argv[1:])

    try:
        mem_bytes = parse_size(args.memoria_fisica)
        page_bytes = parse_size(args.tamanho_pagina)
    except ValueError as e:
        print(f"Erro: {e}", file=sys.stderr)
        return 2

    if page_bytes <= 0:
        print("Tamanho de pagina deve ser positivo.", file=sys.stderr)
        return 2
    if mem_bytes < page_bytes:
        print("Memoria fisica menor que uma pagina: nao ha quadros.", file=sys.stderr)
        return 2
    if not os.path.exists(args.arquivo):
        print(f"Arquivo nao encontrado: {args.arquivo}", file=sys.stderr)
        return 2

    num_frames = mem_bytes // page_bytes

    print(f"Carregando trace de {args.arquivo} ...", file=sys.stderr)
    trace, max_addr = load_trace(args.arquivo, page_bytes)
    total = len(trace)
    print(f"  {total:,} acessos lidos.", file=sys.stderr)

    opt_counts: Counter | None = Counter() if args.load_counts > 0 else None
    aging_counts: Counter | None = Counter() if args.load_counts > 0 else None

    opt_cb = make_optimal_didatico(args.didatico) if args.didatico else None
    aging_cb = make_aging_didatico(args.didatico, args.counter_bits) if args.didatico else None

    if args.didatico:
        print("\n========== MODO DIDATICO: OTIMO ==========")
    else:
        print("\nSimulando Otimo ...", file=sys.stderr)
    opt = optimal_simulate(trace, num_frames, opt_counts, opt_cb)
    print(f"  {opt:,} faltas.", file=sys.stderr)

    if args.didatico:
        print("\n========== MODO DIDATICO: AGING (ENVELHECIMENTO) ==========")
    else:
        print("\nSimulando Aging ...", file=sys.stderr)
    aging_faults = aging_simulate(trace, num_frames, args.counter_bits, args.interrupt_freq, aging_counts, aging_cb)
    print(f"  {aging_faults:,} faltas.", file=sys.stderr)

    eff = (opt / aging_faults * 100.0) if aging_faults > 0 else 100.0

    print("\n===== RESULTADOS =====")
    print(f"Quadros na memoria fisica          : {num_frames:,}")
    print(f"Total de enderecos acessados       : {total:,}")
    print(f"Faltas de pagina - Otimo           : {opt:,}")
    print(f"Faltas de pagina - Aging           : {aging_faults:,}")
    print(f"Aging atingiu {eff:.2f}% do desempenho do Otimo.")

    if args.page_table_size:
        extra_bytes = (args.counter_bits + 7) // 8
        pte_total = args.pte_bytes + extra_bytes
        num_entries, table_bytes, bits = estimate_page_table_size(max_addr, page_bytes, pte_total)
        print("\n--- Estimativa da tabela de paginas ---")
        print(f"  Maior endereco observado    : 0x{max_addr:x} ({bits} bits)")
        print(f"  Tamanho da pagina           : {fmt_bytes(page_bytes)}")
        print(f"  Tamanho de cada PTE         : {pte_total} B ({args.pte_bytes} base + {extra_bytes} p/ contador)")
        print(f"  Numero de entradas (1 nivel): {num_entries:,}")
        print(f"  Tamanho total estimado      : {fmt_bytes(table_bytes)}")

    if args.load_counts > 0:
        print_load_counts("Otimo", opt_counts, args.load_counts) # type: ignore[arg-type]
        print_load_counts("Aging", aging_counts, args.load_counts) # type: ignore[arg-type]

    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv))