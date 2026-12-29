#!/usr/bin/env python3
"""Apples-to-apples single-user (N=1) benchmark for Gemma-4-31B-it on z390.

Covers BOTH:
  A. z390 standard suite (identical to bench_qwen4.py for direct comparison)
  B. club-3090 canonical narrative + code prompts (3 warmups + N runs with mean/CV)

Works against both vLLM (scrapes /metrics for exact spec-decode tok/step) and
llama.cpp / ik_llama.cpp (reads timings / usage from streaming SSE chunks).
"""
import argparse
import json
import math
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
import uuid


def get_headers(api_key: str) -> dict[str, str]:
    h = {"Content-Type": "application/json"}
    if api_key:
        h["Authorization"] = f"Bearer {api_key}"
    return h


def detect_model(base_url: str, headers: dict[str, str]) -> str:
    req = urllib.request.Request(f"{base_url}/v1/models", headers=headers)
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode())
    models = data.get("data") or []
    if not models:
        raise RuntimeError(f"No models returned by {base_url}/v1/models")
    return models[0]["id"]


def get_vllm_spec_metrics(base_url: str, headers: dict[str, str]) -> dict[str, float]:
    out: dict[str, float] = {}
    try:
        req = urllib.request.Request(f"{base_url}/metrics", headers=headers)
        txt = urllib.request.urlopen(req, timeout=10).read().decode()
        for line in txt.splitlines():
            if line.startswith("#"):
                continue
            for k in (
                "vllm:spec_decode_num_drafts_total",
                "vllm:spec_decode_num_accepted_tokens_total",
                "vllm:spec_decode_num_draft_tokens_total",
            ):
                if line.startswith(k):
                    # Sum across any labels (e.g. model_name="...")
                    val = float(line.split()[-1])
                    out[k] = out.get(k, 0.0) + val
    except Exception:
        pass
    return out


def run_single(
    base_url: str,
    headers: dict[str, str],
    model: str,
    messages: list[dict],
    max_tokens: int = 512,
    temp: float = 0.0,
    top_p: float = 0.95,
    top_k: int = 64,
    thinking: bool = False,
    engine: str = "vllm",
) -> dict:
    m0 = get_vllm_spec_metrics(base_url, headers) if engine == "vllm" else {}
    body: dict = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temp,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if temp > 0.0:
        body["top_p"] = top_p
        if engine == "vllm":
            body["top_k"] = top_k
    if engine == "vllm":
        body["chat_template_kwargs"] = {"enable_thinking": thinking}

    req = urllib.request.Request(
        f"{base_url}/v1/chat/completions",
        json.dumps(body).encode(),
        headers,
    )
    t0 = time.perf_counter()
    first = last = None
    chunk_tokens = 0
    ptok = ctok = 0
    sample_parts: list[str] = []
    full_parts: list[str] = []
    llama_draft_n = 0
    llama_draft_acc = 0

    with urllib.request.urlopen(req, timeout=600) as resp:
        for raw in resp:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line.startswith("data: ") or line == "data: [DONE]":
                continue
            d = json.loads(line[6:])
            if d.get("usage"):
                ptok = d["usage"].get("prompt_tokens") or ptok
                ctok = d["usage"].get("completion_tokens") or ctok
            if d.get("timings"):
                tm = d["timings"]
                ptok = tm.get("prompt_n") or ptok
                ctok = tm.get("predicted_n") or ctok
                llama_draft_n = tm.get("draft_n", llama_draft_n)
                llama_draft_acc = tm.get("draft_n_accepted", llama_draft_acc)
            ch = d.get("choices") or []
            if ch:
                dl = ch[0].get("delta") or {}
                txt = (
                    dl.get("content")
                    or dl.get("reasoning_content")
                    or dl.get("reasoning")
                )
                if txt:
                    now = time.perf_counter()
                    if first is None:
                        first = now
                    last = now
                    chunk_tokens += 1
                    full_parts.append(txt)
                    if len(sample_parts) < 10:
                        sample_parts.append(txt)

    t_end = time.perf_counter()
    m1 = get_vllm_spec_metrics(base_url, headers) if engine == "vllm" else {}

    if ctok == 0:
        ctok = chunk_tokens

    ttft = (first - t0) if first else (t_end - t0)
    wall_s = (last - t0) if last else (t_end - t0)
    dec_s = (last - first) if (first and last and last > first) else 0.0
    dec_tps = (ctok - 1) / dec_s if (dec_s > 0 and ctok > 1) else 0.0
    wall_tps = ctok / wall_s if wall_s > 0 else 0.0
    pf_tps = ptok / ttft if (ttft > 0 and ptok > 0) else 0.0

    drafts = m1.get("vllm:spec_decode_num_drafts_total", 0.0) - m0.get(
        "vllm:spec_decode_num_drafts_total", 0.0
    )
    acc = m1.get("vllm:spec_decode_num_accepted_tokens_total", 0.0) - m0.get(
        "vllm:spec_decode_num_accepted_tokens_total", 0.0
    )
    draft_toks = m1.get("vllm:spec_decode_num_draft_tokens_total", 0.0) - m0.get(
        "vllm:spec_decode_num_draft_tokens_total", 0.0
    )

    if drafts > 0:
        tok_per_step = 1.0 + (acc / drafts)
        acc_rate = (acc / draft_toks * 100.0) if draft_toks > 0 else 0.0
    elif llama_draft_n > 0:
        # Approximate for llama.cpp timings
        acc_rate = llama_draft_acc / llama_draft_n * 100.0
        tok_per_step = 0.0
    else:
        tok_per_step = 1.0
        acc_rate = 0.0

    full_text = "".join(full_parts)
    snippet = "".join(sample_parts).replace("\n", " ")[:60]
    return {
        "ptok": ptok,
        "ctok": ctok,
        "ttft_ms": ttft * 1000.0,
        "pf_tps": pf_tps,
        "dec_tps": dec_tps,
        "wall_tps": wall_tps,
        "tok_per_step": tok_per_step,
        "acc_rate": acc_rate,
        "snippet": snippet,
        "full_text": full_text,
    }


def print_row(name: str, r: dict) -> None:
    print(
        f"{name:30s} | in={r['ptok']:6d} out={r['ctok']:4d} | "
        f"TTFT={r['ttft_ms']:6.0f} ms (pf={r['pf_tps']:6.0f}) | "
        f"decode={r['dec_tps']:6.1f} tok/s (wall={r['wall_tps']:6.1f}) | "
        f"tok/step={r['tok_per_step']:5.2f} | \"{r['snippet']}\"",
        flush=True,
    )


def run_club3090_canonical(
    base_url: str,
    headers: dict[str, str],
    model: str,
    engine: str,
    runs: int = 3,
    warmups: int = 2,
    temp: float = 0.0,
) -> dict:
    narr_prompt = "Write a detailed 800-word essay explaining transformer attention."
    code_prompt = "Write a Python implementation of quicksort with comments explaining each step."

    print(f"\n=== club-3090 Canonical Protocol (temp={temp}, warmups={warmups}, runs={runs}) ===", flush=True)
    for w in range(warmups):
        run_single(
            base_url,
            headers,
            model,
            [{"role": "user", "content": narr_prompt if w % 2 == 0 else code_prompt}],
            max_tokens=256,
            temp=temp,
            engine=engine,
        )

    summary = {}
    for label, prompt, max_tok in [
        ("Canonical Narrative", narr_prompt, 1000),
        ("Canonical Code (Quicksort)", code_prompt, 800),
    ]:
        dec_list = []
        wall_list = []
        tps_step_list = []
        for i in range(runs):
            r = run_single(
                base_url,
                headers,
                model,
                [{"role": "user", "content": prompt}],
                max_tokens=max_tok,
                temp=temp,
                engine=engine,
            )
            print_row(f"{label} [{i+1}/{runs}]", r)
            dec_list.append(r["dec_tps"])
            wall_list.append(r["wall_tps"])
            tps_step_list.append(r["tok_per_step"])
        mean_dec = statistics.mean(dec_list)
        cv_dec = (statistics.stdev(dec_list) / mean_dec * 100.0) if len(dec_list) > 1 and mean_dec > 0 else 0.0
        mean_wall = statistics.mean(wall_list)
        mean_step = statistics.mean(tps_step_list)
        print(
            f"  --> {label:26s} MEAN: decode={mean_dec:6.2f} tok/s (CV={cv_dec:4.1f}%), "
            f"wall={mean_wall:6.2f} tok/s, tok/step={mean_step:4.2f}",
            flush=True,
        )
        summary[label] = {
            "mean_decode_tps": mean_dec,
            "cv_pct": cv_dec,
            "mean_wall_tps": mean_wall,
            "mean_tok_per_step": mean_step,
        }
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default=os.environ.get("PORT", "8030"))
    ap.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    ap.add_argument("--model", default=os.environ.get("MODEL", ""))
    ap.add_argument("--api-key", default=os.environ.get("VLLM_API_KEY", ""))
    ap.add_argument("--engine", choices=["vllm", "llamacpp"], default="vllm")
    ap.add_argument("--canonical-runs", type=int, default=3)
    ap.add_argument("--skip-canonical", action="store_true")
    ap.add_argument("--long", action="store_true", help="Include 75K cold+warm prefill+decode")
    ap.add_argument("--json-out", default="")
    args = ap.parse_args()

    base_url = f"http://{args.host}:{args.port}"
    headers = get_headers(args.api_key)
    model = args.model or detect_model(base_url, headers)
    print(f"Benchmarking {base_url} | model={model} | engine={args.engine}", flush=True)

    # Warmup CUDA graphs
    for _ in range(2):
        run_single(
            base_url,
            headers,
            model,
            [{"role": "user", "content": "Write three sentences about ocean currents."}],
            max_tokens=96,
            temp=0.0,
            engine=args.engine,
        )

    print("\n=== z390 Standard Single-User Suite (N=1) ===", flush=True)
    suite_results = {}

    cases = [
        (
            "1. Prose (temp=0.7)",
            [{"role": "user", "content": "Write a long, richly detailed piece of prose about a lighthouse keeper who finds a message in a bottle. Do not use lists or headings."}],
            512,
            0.7,
            False,
        ),
        (
            "2. Prose (greedy)",
            [{"role": "user", "content": "Write a long, richly detailed piece of prose about how glaciers shape mountain valleys over millennia. Do not use lists or headings."}],
            512,
            0.0,
            False,
        ),
        (
            "3. Prose NL (greedy)",
            [{"role": "user", "content": "Schrijf een uitgebreide, vloeiende tekst in het Nederlands over hoe getijdenstromingen en zandbanken de Waddenzee voortdurend veranderen. Gebruik geen opsommingen of kopjes."}],
            512,
            0.0,
            False,
        ),
        (
            "4. Code gen (Python)",
            [{"role": "user", "content": "Write a complete, well-typed Python implementation of an LRU cache with TTL expiration, thread safety, and unit tests."}],
            512,
            0.0,
            False,
        ),
        (
            "5. Math (thinking ON)",
            [{"role": "user", "content": "Prove that there are infinitely many primes congruent to 3 mod 4, then compute the sum of all such primes below 100."}],
            512,
            0.6,
            True,
        ),
    ]

    code_file = "\n".join(
        [
            f"def compute_metric_{i}(values: list[float], weight: float = {i+1}.0) -> float:\n"
            f'    """Compute weighted normalized metric {i} over non-empty input values."""\n'
            f"    if not values:\n"
            f"        return 0.0\n"
            f"    total = sum(v * weight for v in values)\n"
            f"    return total / len(values)\n"
            for i in range(25)
        ]
    )
    cases.append(
        (
            "6. Code edit (prompt quote)",
            [
                {
                    "role": "user",
                    "content": f"Return the entire Python file below verbatim, except add a `scale: float = 1.0` parameter to every function and multiply the return value by `scale`.\n\n```python\n{code_file}\n```",
                }
            ],
            1024,
            0.0,
            False,
        )
    )

    for name, msgs, mtok, temp, think in cases:
        r = run_single(
            base_url,
            headers,
            model,
            msgs,
            max_tokens=mtok,
            temp=temp,
            thinking=think,
            engine=args.engine,
        )
        print_row(name, r)
        suite_results[name] = {k: v for k, v in r.items() if k != "full_text"}

    if args.long:
        tag = uuid.uuid4().hex
        big_doc = "\n".join(
            f"Log entry {i:05d} [{tag}]: sensor-{i%17} measured {((i*7919)%10000)/10.0:.1f} kPa in sector {i%13} (ref {uuid.uuid4().hex[:12]})."
            for i in range(1100)
        )
        big_doc += "\nSPECIAL_CODE: ALPHA-7391-ZETA\n"
        r6a = run_single(
            base_url,
            headers,
            model,
            [{"role": "user", "content": big_doc + "\nWhat is the SPECIAL_CODE, and write a 200-word summary of the log format?"}],
            max_tokens=256,
            temp=0.0,
            engine=args.engine,
        )
        ok_6a = "ALPHA-7391-ZETA" in r6a["full_text"]
        print_row(f"7a. 75K cold pf+dec [{'OK' if ok_6a else 'MISS'}]", r6a)
        suite_results["7a. 75K cold prefill+decode"] = {
            **{k: v for k, v in r6a.items() if k != "full_text"},
            "needle_ok": ok_6a,
        }

        r6b = run_single(
            base_url,
            headers,
            model,
            [{"role": "user", "content": big_doc + "\nConfirm the SPECIAL_CODE again and write a Python parser for these log lines."}],
            max_tokens=256,
            temp=0.0,
            engine=args.engine,
        )
        ok_6b = "ALPHA-7391-ZETA" in r6b["full_text"]
        print_row(f"7b. 75K warm cache [{'OK' if ok_6b else 'MISS'}]", r6b)
        suite_results["7b. 75K WARM prefix cache"] = {
            **{k: v for k, v in r6b.items() if k != "full_text"},
            "needle_ok": ok_6b,
        }

    canonical_greedy = {}
    canonical_sampled = {}
    if not args.skip_canonical:
        canonical_greedy = run_club3090_canonical(
            base_url, headers, model, args.engine, runs=args.canonical_runs, temp=0.0
        )
        canonical_sampled = run_club3090_canonical(
            base_url, headers, model, args.engine, runs=args.canonical_runs, temp=1.0
        )

    all_dec = [v["dec_tps"] for k, v in suite_results.items() if not k.startswith("6.")]
    print(
        f"\nSummary (excluding prompt-quote edit): min={min(all_dec):.1f} tok/s | "
        f"mean={statistics.mean(all_dec):.1f} tok/s | max={max(all_dec):.1f} tok/s",
        flush=True,
    )

    if args.json_out:
        with open(args.json_out, "w") as f:
            json.dump(
                {
                    "model": model,
                    "engine": args.engine,
                    "suite": suite_results,
                    "canonical_greedy": canonical_greedy,
                    "canonical_sampled": canonical_sampled,
                },
                f,
                indent=2,
            )


if __name__ == "__main__":
    main()
