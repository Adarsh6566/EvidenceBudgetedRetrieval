"""Manual commands for the local Ollama provider. Nothing runs on import; every command needs ``EBR_OLLAMA_ENABLE=1`` and a model name.

    python -m ebr_live.ollama_cli check                      # list locally installed models (GET /api/tags); no inference
    python -m ebr_live.ollama_cli analyse "<question>"       # one analyser call
    python -m ebr_live.ollama_cli read <text-file>           # one reader call on the text of a file

Options: ``--model NAME`` (else EBR_OLLAMA_MODEL), ``--num-ctx N`` (default 4096), ``--think off|default`` (default off), ``--timeout SECONDS``, ``--cache FILE`` (load/save the response cache as verified JSONL).
Output is JSON: the result, the ledger entry (tokens, latency, outcome) and nothing else. No request text, no environment is printed.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys

from ebr.llm import cache as cache_mod
from ebr.llm import providers, roles, vocabulary
from ebr.llm.ledger import Ledger
from ebr.llm.types import LLMError
from ebr_live import ollama


def _client(args):
    provider = ollama.OllamaProvider.from_environment(model_id=args.model, timeout_seconds=args.timeout, num_ctx=args.num_ctx, think=args.think)
    cache = cache_mod.ResponseCache.from_jsonl_bytes(open(args.cache, "rb").read()) if args.cache and os.path.exists(args.cache) else cache_mod.ResponseCache()
    return providers.CachedClient(provider, cache, Ledger(ollama.local_prices(provider.config))), provider, cache


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="ebr_live.ollama_cli")
    parser.add_argument("command", choices=["check", "analyse", "read"])
    parser.add_argument("target", nargs="?", help="the question (analyse) or a text file (read)")
    parser.add_argument("--model")
    parser.add_argument("--timeout", type=float, default=ollama.DEFAULT_TIMEOUT_SECONDS)
    parser.add_argument("--num-ctx", type=int, default=4096, help="context window in tokens (default 4096)")
    parser.add_argument("--think", choices=ollama.THINK_MODES, default="off", help="off sends think:false (default); default leaves the model's own behaviour")
    parser.add_argument("--cache")
    args = parser.parse_args(argv)
    try:
        client, provider, cache = _client(args)
        if args.command == "check":
            installed = provider.list_models()
            print(json.dumps({"server": ollama.BASE_URL, "installed_models": installed, "configured_model": provider.config.model_id,
                              "configured_model_installed": provider.config.model_id in installed or f"{provider.config.model_id}:latest" in installed}, indent=2))
            return 0
        if not args.target:
            parser.error(f"{args.command} needs a target")
        attributes = vocabulary.default_attributes()
        if args.command == "analyse":
            result = dataclasses.asdict(roles.LLMAnalyzer(client, attributes).analyse(args.target))
        else:
            text = open(args.target, encoding="utf-8").read()
            result = [dataclasses.asdict(c) for c in roles.LLMReader(client, attributes).candidates("chunk", 0, text)]
        print(json.dumps({"result": result, "ledger": [dataclasses.asdict(e) for e in client.ledger.entries()]}, indent=2))
        if args.cache:
            open(args.cache, "wb").write(cache.to_jsonl_bytes())
        return 0
    except LLMError as exc:
        print(json.dumps({"error": exc.code, "message": exc.message}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
