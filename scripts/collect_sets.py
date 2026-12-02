"""Parte 2: monta os conjuntos de referência, controle e produção e os envia ao POST /classify,
um pedido por vez, medindo o tempo de resposta NO CLIENTE (o que um SLA mede).

Conjuntos (todos só com pedidos válidos, semente fixa, montados em memória antes do envio):
- reference:  "inputs ideais" = variações leves das 7 fotos reais de samples/;
- control:    mesma receita da referência, outra semente (mede o ruído de KS/PSI sem drift);
              vai ao servidor com X-Scenario "normal", cenário que já existia na Parte 1;
- production: mistura realista (ver PRODUCTION_MIX).

Saída: results/<conjunto>.csv, uma linha por pedido (tempo no cliente, request_id e a resposta).
O log do servidor (logs/inference.jsonl) é cruzado depois pelo request_id.

Uso:
    uv run python scripts/collect_sets.py                        # 3 conjuntos x 300 pedidos
    uv run python scripts/collect_sets.py --sets production --n 100
"""

import argparse
import csv
import io
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
from PIL import Image, ImageEnhance, ImageFilter

from generate_load import IMAGE_EXTENSIONS, SAMPLES, normal_variation  # variações leves da Parte 1

RESULTS = Path(__file__).resolve().parent.parent / "results"
NOISE_IMAGE = "05_ruido_sintetico.png"  # fora da referência (não é "ideal"); vira o "sem conteúdo"
WARMUP = 10                             # pedidos de aquecimento: sem X-Scenario e fora do CSV
SHUFFLE_SEED = 2026                     # ordem de envio sorteada (e reproduzível) entre os conjuntos

# conjunto -> (valor do cabeçalho X-Scenario, semente)
SETS = {
    "reference": ("reference", 101),
    "control": ("normal", 202),
    "production": ("production", 404),
}

# Produção: o app passou a ser usado também à noite e em ambientes internos.
# Tipo de pedido -> probabilidade (soma 1). Um problema por foto, intensidade moderada.
PRODUCTION_MIX = {
    "normal": 0.57,        # como a referência
    "pouca_luz": 0.20,     # brilho x0,40-0,70
    "borrada": 0.067,      # desfoque gaussiano r 1,0-2,5
    "comprimida": 0.067,   # JPEG qualidade 15-40
    "baixa_res": 0.066,    # maior lado 96-200 px
    "sem_conteudo": 0.03,  # ruído sintético (lente tampada, foto sem assunto)
}
CSV_FIELDS = ["conjunto", "ordem", "envio", "tipo", "request_id", "http_status",
              "client_ms", "inference_ms", "top1_label", "top1_score"]


def make_image(kind: str, photos: list, noise: Image.Image, rng: random.Random) -> bytes:
    """Aplica a receita do tipo de pedido e devolve o JPEG (em memória; nada vai a disco)."""
    quality = rng.randint(75, 95)
    img = normal_variation(noise if kind == "sem_conteudo" else rng.choice(photos), rng)
    if kind == "pouca_luz":
        img = ImageEnhance.Brightness(img).enhance(rng.uniform(0.40, 0.70))
    elif kind == "borrada":
        img = img.filter(ImageFilter.GaussianBlur(rng.uniform(1.0, 2.5)))
    elif kind == "comprimida":
        quality = rng.randint(15, 40)
    elif kind == "baixa_res":
        side = rng.randint(96, 200)
        img.thumbnail((side, side), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def build_set(name: str, n: int) -> list[dict]:
    """Monta TODOS os pedidos do conjunto antes do envio: conteúdo reproduzível pela semente."""
    rng = random.Random(SETS[name][1])
    paths = sorted(p for p in SAMPLES.iterdir() if p.suffix.lower() in IMAGE_EXTENSIONS)
    photos = [Image.open(p).convert("RGB") for p in paths if p.name != NOISE_IMAGE]
    noise = Image.open(SAMPLES / NOISE_IMAGE).convert("RGB")
    kinds, weights = list(PRODUCTION_MIX), list(PRODUCTION_MIX.values())
    requests = []
    for i in range(n):
        kind = rng.choices(kinds, weights)[0] if name == "production" else "normal"
        requests.append({"ordem": i, "tipo": kind, "content": make_image(kind, photos, noise, rng)})
    return requests



def send(client: httpx.Client, url: str, content: bytes, scenario: str | None) -> tuple[httpx.Response, float]:
    """Envia um pedido e mede a ida e volta no cliente, em ms."""
    headers = {"X-Scenario": scenario} if scenario else {}
    t0 = time.perf_counter()
    resp = client.post(url, files={"image": ("img.jpg", content, "image/jpeg")},
                       data={"top_k": "5"}, headers=headers)
    return resp, (time.perf_counter() - t0) * 1000


def to_row(name: str, req: dict, resp: httpx.Response, client_ms: float) -> dict:
    """Uma linha do CSV: identificação, tempo no cliente e a resposta do modelo (top-1)."""
    ok = resp.status_code == 200
    body = resp.json() if ok else {}
    top1 = body["predictions"][0] if ok else {}
    return {
        "conjunto": name, "ordem": req["ordem"], "tipo": req["tipo"],
        "request_id": resp.headers.get("x-request-id"), "http_status": resp.status_code,
        "client_ms": round(client_ms, 3), "inference_ms": body.get("inference_ms"),
        "top1_label": top1.get("label"), "top1_score": top1.get("score"),
    }


def run_all(client: httpx.Client, url: str, names: list[str], n: int, workers: int) -> dict[str, list[dict]]:
    """Monta os conjuntos, envia INTERCALADOS em ordem sorteada e grava results/<conjunto>.csv."""
    for name in names:
        print(f"[{name}] montando {n} pedidos (semente {SETS[name][1]})...", flush=True)
    jobs = [(name, req) for name in names for req in build_set(name, n)]
    # Intercala os conjuntos: aquecimento da CPU e outros efeitos de tempo atingem todos por igual
    random.Random(SHUFFLE_SEED).shuffle(jobs)
    # Aquecimento IMEDIATAMENTE antes da medição: a conexão já aberta e o serviço já "quente"
    print(f"Aquecimento: {WARMUP} pedidos (fora da análise)...", flush=True)
    for req in build_set("reference", WARMUP):
        send(client, url, req["content"], scenario=None)
    rows = {name: [] for name in names}
    with ThreadPoolExecutor(max_workers=workers) as pool:  # workers=1: um pedido por vez
        results = pool.map(lambda job: send(client, url, job[1]["content"], SETS[job[0]][0]), jobs)
        for envio, ((name, req), (resp, client_ms)) in enumerate(zip(jobs, results)):
            rows[name].append({**to_row(name, req, resp, client_ms), "envio": envio})
            if (envio + 1) % 100 == 0 or envio + 1 == len(jobs):
                print(f"{envio + 1}/{len(jobs)} enviados", flush=True)
    RESULTS.mkdir(exist_ok=True)
    for name in names:
        with (RESULTS / f"{name}.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
            writer.writeheader()
            writer.writerows(sorted(rows[name], key=lambda r: r["ordem"]))
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Coleta os conjuntos da Parte 2 (referência, controle, produção).")
    parser.add_argument("--sets", nargs="+", choices=list(SETS), default=list(SETS), help="conjuntos a enviar")
    parser.add_argument("--n", type=int, default=300, help="pedidos por conjunto (padrão: 300; mínimo exigido: 100)")
    parser.add_argument("--workers", type=int, default=1, help="pedidos simultâneos (padrão: 1 = um por vez)")
    # 127.0.0.1 e não "localhost": no Windows, "localhost" tenta IPv6 (::1) primeiro e, como o
    # serviço escuta só em IPv4, cada conexão nova pode atrasar ~2 s até cair para IPv4
    parser.add_argument("--url", default="http://127.0.0.1:3000", help="endereço do serviço")
    args = parser.parse_args()

    try:  # falha cedo, com mensagem clara, se o serviço não estiver no ar
        httpx.get(f"{args.url}/readyz", timeout=5).raise_for_status()
    except httpx.HTTPError:
        sys.exit(f"Serviço indisponível em {args.url}. Suba-o antes, em outro terminal: just serve")

    url = f"{args.url}/classify"
    with httpx.Client(timeout=60) as client:
        rows = run_all(client, url, args.sets, args.n, args.workers)
    failed = 0
    for name, set_rows in rows.items():
        bad = sum(r["http_status"] != 200 for r in set_rows)
        failed += bad
        ms = sorted(r["client_ms"] for r in set_rows)
        print(f"[{name}] {len(set_rows) - bad} válidos, {bad} com erro; mediana no cliente: "
              f"{ms[len(ms) // 2]:.0f} ms -> {RESULTS / (name + '.csv')}")
    if failed:  # os conjuntos devem ter só pedidos válidos: erro aqui é problema, não amostra
        sys.exit(f"ATENÇÃO: {failed} pedido(s) sem status 200. Veja a coluna http_status nos CSVs.")
    print("Coleta concluída. Log do servidor em: logs/inference.jsonl")


if __name__ == "__main__":
    main()
