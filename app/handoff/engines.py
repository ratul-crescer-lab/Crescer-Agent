"""AI engines. One function answers: complete(engine, system, messages) -> text.
  vllm    the company's own model server. Address in config.json. Nothing leaves our machines.
  local   any other model server on our network (Ollama, vLLM, LM Studio). Address pasted on the Connect page.
  claude  Claude, with a company API key.        codex   OpenAI, with a company API key.
  mock    a stand-in that echoes, so the app can be tried without any AI.
Outside engines (claude, codex) only ever receive staff-level material: cap() is the one place that says so."""
import json, re, threading, time

from . import core, net, people as pp

ENGINES = {
    "vllm": {"label": "Company model", "external": False, "about": "Runs on our own server. Nothing leaves the company."},
    "local": {"label": "Model on our network", "external": False, "about": "Ollama, vLLM or LM Studio on a company machine."},
    "claude": {"label": "Claude", "external": True, "host": "api.anthropic.com", "about": "Anthropic. Needs a company API key.", "default": "claude-opus-5-5"},
    "codex": {"label": "OpenAI", "external": True, "host": "api.openai.com", "about": "OpenAI. Needs a company API key.", "default": ""},
    "mock": {"label": "Demo (no AI)", "external": False, "about": "Echoes what it was given. For trying things out."},
}
_seen, _guard = {}, threading.Lock()          # engine -> (time, status): checking a server on every click would be slow
FRESH = 45


def cap(engine: str) -> int:
    """The most sensitive level this engine may be shown."""
    return core.LEVELS["staff"] if ENGINES[engine]["external"] else core.LEVELS["exec-only"]


def _conf(engine) -> dict:
    return core.settings().get("engines", {}).get(engine, {})


def _base(engine) -> str:
    if engine == "vllm":
        return (core.config().get("allowed_endpoints") or [""])[0].rstrip("/")
    return _conf("local").get("url", "").rstrip("/")


def _headers(engine, key=None) -> dict:
    key = key or core.read_secret("engine-" + engine).get("api_key", "")
    if engine == "claude":
        return {"x-api-key": key, "anthropic-version": "2023-06-01"}
    return {"Authorization": "Bearer " + key} if key else {}


def _models(engine, key=None) -> list:
    """Ask the server which models it has. Also proves the address and the key work."""
    e = ENGINES[engine]
    if e["external"]:
        r = net.request(f"https://{e['host']}/v1/models?limit=100" if engine == "claude" else f"https://{e['host']}/v1/models", headers=_headers(engine, key), hosts={e["host"]}, timeout=15)
        ids = [m["id"] for m in sorted(r.get("data", []), key=lambda m: str(m.get("created_at") or m.get("created") or ""), reverse=True)]
        skip = re.compile(r"audio|image|realtime|transcri|tts|embed|moderation|whisper|dall|search|instruct|sora")
        return [i for i in ids if engine == "claude" or (i.startswith("gpt-") and not skip.search(i))][:30]
    return [m["id"] for m in net.request(_base(engine) + "/v1/models", timeout=4).get("data", [])]


def status(engine, fresh=False) -> dict:
    e, c = ENGINES[engine], _conf(engine)
    out = {"id": engine, "label": e["label"], "about": e["about"], "external": e["external"], "ready": False, "why": "", "model": "", "models": []}
    if engine == "mock":
        return out | {"ready": True, "model": "demo"}
    if e["external"] and not (c.get("on") and core.has_secret("engine-" + engine)):
        return out | {"why": "not connected"}
    if not e["external"] and not _base(engine):
        return out | {"why": "no address set"}
    with _guard:
        hit = _seen.get(engine)
    if fresh or not hit or time.time() - hit[0] > FRESH:
        try:
            hit = (time.time(), _models(engine), "")
        except net.NetError as ex:
            hit = (time.time(), [], net.redact(str(ex), core.read_secret("engine-" + engine)))
        with _guard:
            _seen[engine] = hit
    models = hit[1]
    model = c.get("model") if c.get("model") in models else (e.get("default") if e.get("default") in models else (models[0] if models else ""))
    return out | {"ready": bool(model), "why": hit[2] or ("" if model else "the server has no model loaded"), "model": model, "models": models}


def all_status(fresh=False) -> list:
    return [status(k, fresh) for k in ENGINES if k != "mock"]


def default() -> str:
    """The engine used when nobody picked one: the C-suite's choice, else the first that answers, our own first."""
    want = core.settings().get("engine_default")
    order = ([want] if want in ENGINES else []) + ["vllm", "local", "claude", "codex"]
    return next((e for e in order if status(e)["ready"]), "")


def complete(engine, system, messages, max_tokens=1500, timeout=300, model="") -> str:
    """messages: [{role: user|assistant, content: text}]. Raises NetError with a readable reason."""
    if engine == "mock":
        return "[demo reply] I received: " + messages[-1]["content"][:300]
    st = status(engine)
    model = model if model in st["models"] else st["model"]
    if not model:
        raise net.NetError(f"{ENGINES[engine]['label']} is not available: {st['why']}")
    e = ENGINES[engine]
    if engine == "claude":
        r = net.request(f"https://{e['host']}/v1/messages", {"model": model, "max_tokens": max(max_tokens, 8000), "messages": messages,
                        "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]}, _headers(engine), timeout=timeout, hosts={e["host"]})
        text = "".join(b.get("text", "") for b in r.get("content", []) if b.get("type") == "text")
        if not text.strip():
            raise net.NetError("Claude returned no answer" + (" (it declined)" if r.get("stop_reason") == "refusal" else ""))
        return text
    body = {"model": model, "messages": [{"role": "system", "content": system}] + messages}
    if e["external"]:
        r = net.request(f"https://{e['host']}/v1/chat/completions", body | {"max_completion_tokens": max(max_tokens, 8000)}, _headers(engine), timeout=timeout, hosts={e["host"]})
    else:
        r = net.request(_base(engine) + "/v1/chat/completions", body | {"max_tokens": max_tokens} | ({"reasoning_effort": "none"} if engine == "vllm" else {}), timeout=timeout)
    try:
        text = r["choices"][0]["message"].get("content") or ""
    except (KeyError, IndexError, TypeError):
        raise net.NetError("unexpected reply from the model server")
    text = re.sub(r"<think>.*?(</think>|\Z)", "", text, flags=re.S).strip()
    if not text:
        raise net.NetError("the model returned an empty answer")
    return text


# ---- set-up, C-suite only ----
def _need(by):
    if not pp.can(by, "manage_bots"):
        raise PermissionError("only the C-suite can change which AI is used")


def connect(by, engine, d) -> dict:
    """Connect an engine in one step: check that it answers, then save. A key is stored owner-only and never shown again."""
    _need(by)
    if engine not in ENGINES or engine == "mock":
        raise KeyError(engine)
    e, model = ENGINES[engine], (d.get("model") or "").strip()
    if e["external"]:
        if not d.get("agree"):
            raise ValueError(f"tick the box to confirm that staff-level questions and material will be sent to {e['label']}")
        key = (d.get("api_key") or "").strip()
        if key:
            _try(lambda: _models(engine, key), key)
            core.write_secret("engine-" + engine, {"api_key": key})
        elif not core.has_secret("engine-" + engine):
            raise ValueError("paste the API key")
    elif engine == "local":
        url = (d.get("url") or "").strip().rstrip("/")
        url = re.sub(r"/v1(/.*)?$", "", url if "://" in url else "http://" + url)
        if not net.is_private(url):
            raise ValueError("use the address of a model server on our own network, for example http://<tailscale-ip>:11434")
        _try(lambda: net.request(url + "/v1/models", timeout=6), "")
        core.update_settings(lambda s: s.setdefault("engines", {}).setdefault("local", {}).update(url=url))
    with _guard:
        _seen.pop(engine, None)
    core.update_settings(lambda s: s.setdefault("engines", {}).setdefault(engine, {}).update(on=True, model=model, by=by["id"], when=core.now_iso()))
    core.audit(by["id"], "engine.connect", engine + (" model=" + model if model else ""))
    return status(engine)


def _try(fn, key):
    try:
        return fn()
    except net.NetError as ex:
        msg = net.redact(str(ex), {"k": key})
        raise ValueError("That key was not accepted. Check that you copied all of it." if "HTTP 401" in msg or "HTTP 403" in msg else "It did not answer: " + msg)


def disconnect(by, engine) -> dict:
    _need(by)
    if engine not in ("claude", "codex", "local"):
        raise ValueError("the company model is set in config.json")
    core.delete_secret("engine-" + engine)
    core.update_settings(lambda s: (s.get("engines", {}).pop(engine, None), s.pop("engine_default", None) if s.get("engine_default") == engine else None))
    with _guard:
        _seen.pop(engine, None)
    core.audit(by["id"], "engine.disconnect", engine)
    return status(engine)


def set_default(by, engine) -> dict:
    _need(by)
    if engine not in ENGINES:
        raise KeyError(engine)
    core.update_settings(lambda s: s.__setitem__("engine_default", engine))
    core.audit(by["id"], "engine.default", engine)
    return {"default": engine}
