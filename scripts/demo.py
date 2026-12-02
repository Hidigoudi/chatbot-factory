#!/usr/bin/env python3
"""Pose une question en streaming, affiche la réponse au fil de l'eau, puis le TTFT et le débit en jetons/s.

Appelé par `bash scripts/k3.sh tester`, qui ouvre un tunnel (kubectl port-forward) vers le service llama.cpp et exporte
LLM_URL, LLM_KEY (factice : llama.cpp tourne sans clé) et LLM_MODEL. À la main, tunnel ouvert :
  LLM_URL=http://127.0.0.1:18080 LLM_KEY=sans-cle LLM_MODEL=qwen3-4b python3 -I scripts/demo.py "Une question"
Bibliothèque standard uniquement.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request


def main() -> int:
    try:
        url = os.environ["LLM_URL"].rstrip("/")
        key = os.environ["LLM_KEY"]
    except KeyError as e:
        print(f"Variable manquante : {e.args[0]} (voir l'en-tête de ce script)", file=sys.stderr)
        return 2
    model = os.environ.get("LLM_MODEL", "qwen3-8b")
    question = " ".join(sys.argv[1:]) or "Explique en trois phrases simples ce qu'est un GPU."

    body = json.dumps({
        "model": model,
        "stream": True,
        "max_tokens": 300,
        "messages": [{"role": "user", "content": question}],
        # Qwen3 réfléchit par défaut ; coupé pour une réponse courte.
        "chat_template_kwargs": {"enable_thinking": False},
        "stream_options": {"include_usage": True},
    }).encode()
    req = urllib.request.Request(
        url + "/v1/chat/completions",
        data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
    )

    print(f"\n» {question}\n", flush=True)
    t0 = time.perf_counter()
    first = None
    pieces = 0
    usage_tokens = 0
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            for raw in resp:
                line = raw.decode("utf-8").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                chunk = json.loads(data)
                if chunk.get("usage"):
                    usage_tokens = chunk["usage"].get("completion_tokens", 0)
                for choice in chunk.get("choices", []):
                    piece = choice.get("delta", {}).get("content")
                    if piece:
                        if first is None:
                            first = time.perf_counter()
                        pieces += 1
                        print(piece, end="", flush=True)
    except urllib.error.HTTPError as e:
        print(f"\nErreur HTTP {e.code} : {e.reason}", file=sys.stderr)
        return 1
    except urllib.error.URLError as e:
        print(f"\nConnexion impossible : {e.reason}", file=sys.stderr)
        return 1

    end = time.perf_counter()
    if first is None:
        print("\nAucun token reçu.", file=sys.stderr)
        return 1
    tokens = usage_tokens or pieces
    approx = "" if usage_tokens else "≈ "
    gen = max(end - first, 1e-9)
    print(f"\n\n— premier mot après {first - t0:.2f} s · {approx}{tokens} tokens en {gen:.1f} s"
          f" · {approx}{tokens / gen:.1f} tokens/s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
