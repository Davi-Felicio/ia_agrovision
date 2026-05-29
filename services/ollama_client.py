import json
import requests
from services import config


def is_available() -> bool:
    try:
        r = requests.get(f"{config.OLLAMA_BASE_URL}/api/tags", timeout=3)
        return r.status_code == 200
    except Exception:
        return False


def warmup():
    try:
        print(f"[OLLAMA] Aquecendo modelo {config.OLLAMA_MODEL}...")
        requests.post(
            config.OLLAMA_URL,
            json={
                "model": config.OLLAMA_MODEL,
                "messages": [{"role": "user", "content": "ok"}],
                "stream": False,
                "keep_alive": config.OLLAMA_KEEP_ALIVE,
            },
            timeout=60,
        )
        print(f"[OLLAMA] Modelo {config.OLLAMA_MODEL} pronto.")
    except Exception as e:
        print(f"[OLLAMA] Warmup falhou (Ollama pode não estar rodando): {e}")


def chat_stream(messages: list):
    payload = {
        "model": config.OLLAMA_MODEL,
        "messages": messages,
        "stream": True,
        "keep_alive": config.OLLAMA_KEEP_ALIVE,
    }
    try:
        with requests.post(
            config.OLLAMA_URL,
            json=payload,
            stream=True,
            timeout=config.OLLAMA_TIMEOUT,
        ) as resp:
            resp.raise_for_status()
            for line in resp.iter_lines():
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    chunk = data.get("message", {}).get("content", "")
                    if chunk:
                        yield chunk
                    if data.get("done"):
                        break
                except json.JSONDecodeError:
                    continue
    except requests.exceptions.ConnectionError:
        yield "\n\n[Ollama não está rodando. Inicie com: ollama serve]"
    except requests.exceptions.Timeout:
        yield "\n\n[Timeout ao aguardar resposta do Ollama.]"
    except Exception as e:
        yield f"\n\n[Erro ao conectar ao Ollama: {e}]"
