"""
Camada de web scraping do AgroVision.

Fontes públicas e gratuitas:
  - Clima:   Open-Meteo (api.open-meteo.com) — API aberta, sem chave, sem limite comercial
  - Notícias: Agência Brasil / EBC (agenciabrasil.ebc.gov.br) — órgão público federal,
              feed RSS licenciado sob Creative Commons

Boas práticas aplicadas:
  - Cache em memória com TTL configurável para não sobrecarregar as fontes
  - Timeout em todas as requisições
  - Tratamento de erros granular (timeout, conexão, parsing)
  - User-Agent identificado para o feed RSS
  - Dados retornados em formato JSON estruturado
"""

import time
import xml.etree.ElementTree as ET
import requests
from services import config

# ── Cache em memória ───────────────────────────────────────────────────────────
_cache: dict = {}


def _is_fresh(key: str, ttl: int) -> bool:
    if key not in _cache:
        return False
    return (time.time() - _cache[key]["fetched_at"]) < ttl


def _store(key: str, data) -> None:
    _cache[key] = {"data": data, "fetched_at": time.time()}


# ── Constantes ─────────────────────────────────────────────────────────────────
_TIMEOUT = 10  # segundos por requisição HTTP

_NEWS_KEYWORDS = {
    "agro", "safra", "rural", "soja", "milho", "gado", "pecuária",
    "agricultura", "campo", "fazenda", "colheita", "grão", "commodit",
    "cana", "café", "algodão", "trigo", "arroz", "feijão",
}

_WMO_DESCRICOES = {
    0: "Céu limpo",
    1: "Predominantemente limpo",
    2: "Parcialmente nublado",
    3: "Nublado",
    45: "Neblina",
    48: "Neblina com geada",
    51: "Garoa fraca",
    53: "Garoa moderada",
    55: "Garoa intensa",
    61: "Chuva fraca",
    63: "Chuva moderada",
    65: "Chuva forte",
    71: "Neve fraca",
    73: "Neve moderada",
    75: "Neve forte",
    80: "Pancadas fracas",
    81: "Pancadas moderadas",
    82: "Pancadas fortes",
    95: "Tempestade",
    96: "Tempestade com granizo leve",
    99: "Tempestade com granizo forte",
}


# ── Clima (Open-Meteo) ─────────────────────────────────────────────────────────

def get_weather() -> dict:
    """
    Consulta Open-Meteo para as coordenadas da propriedade configurada em .env.
    Retorna temperatura, vento, condição e precipitação prevista.
    Cache de SCRAPING_WEATHER_TTL segundos (padrão 30 min).
    """
    key = "weather"
    if _is_fresh(key, config.SCRAPING_WEATHER_TTL):
        return _cache[key]["data"]

    url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={config.FARM_LAT}&longitude={config.FARM_LON}"
        "&current_weather=true"
        "&daily=precipitation_sum,temperature_2m_max,temperature_2m_min"
        "&timezone=America%2FSao_Paulo"
        "&forecast_days=1"
    )
    try:
        resp = requests.get(url, timeout=_TIMEOUT)
        resp.raise_for_status()
        raw = resp.json()

        cw = raw.get("current_weather", {})
        daily = raw.get("daily", {})
        code = cw.get("weathercode", -1)

        data = {
            "source": "Open-Meteo (open-meteo.com)",
            "lat": config.FARM_LAT,
            "lon": config.FARM_LON,
            "temperature_c": cw.get("temperature"),
            "windspeed_kmh": cw.get("windspeed"),
            "condition": _WMO_DESCRICOES.get(code, f"Código {code}"),
            "precipitation_mm": (daily.get("precipitation_sum") or [None])[0],
            "temp_max": (daily.get("temperature_2m_max") or [None])[0],
            "temp_min": (daily.get("temperature_2m_min") or [None])[0],
            "error": None,
        }

    except requests.exceptions.Timeout:
        data = {"error": "Timeout ao consultar previsão do tempo.", "source": "Open-Meteo"}
    except requests.exceptions.ConnectionError:
        data = {"error": "Sem conexão com Open-Meteo.", "source": "Open-Meteo"}
    except Exception as e:
        data = {"error": f"Erro inesperado: {e}", "source": "Open-Meteo"}

    _store(key, data)
    return data


# ── Notícias agrícolas (Agência Brasil — RSS) ──────────────────────────────────

def get_agro_news() -> list:
    """
    Busca notícias com tema agrícola no feed RSS público da Agência Brasil (EBC).
    Filtra por palavras-chave do setor. Retorna até 5 itens.
    Cache de SCRAPING_NEWS_TTL segundos (padrão 60 min).
    """
    key = "agro_news"
    if _is_fresh(key, config.SCRAPING_NEWS_TTL):
        return _cache[key]["data"]

    url = "https://agenciabrasil.ebc.gov.br/rss/economia/feed.xml"
    items: list = []

    try:
        resp = requests.get(
            url,
            timeout=_TIMEOUT,
            headers={"User-Agent": "AgroVisionBot/1.0 (monitoramento rural)"},
        )
        resp.raise_for_status()

        root = ET.fromstring(resp.content)
        channel = root.find("channel")
        if channel is None:
            raise ValueError("RSS sem elemento <channel>.")

        for item in channel.findall("item"):
            title = item.findtext("title") or ""
            if not any(kw in title.lower() for kw in _NEWS_KEYWORDS):
                continue
            items.append({
                "title": title,
                "link": item.findtext("link") or "",
                "pubDate": item.findtext("pubDate") or "",
                "description": (item.findtext("description") or "")[:200],
            })
            if len(items) >= 5:
                break

    except requests.exceptions.Timeout:
        items = [{"error": "Timeout ao buscar notícias agro."}]
    except requests.exceptions.ConnectionError:
        items = [{"error": "Sem conexão com Agência Brasil."}]
    except ET.ParseError as e:
        items = [{"error": f"RSS inválido: {e}"}]
    except Exception as e:
        items = [{"error": f"Erro inesperado: {e}"}]

    _store(key, items)
    return items


# ── Ponto de entrada agregado ──────────────────────────────────────────────────

def get_context_data() -> dict:
    """Retorna clima + notícias em um único dict para uso na API e no agente."""
    return {
        "weather": get_weather(),
        "agro_news": get_agro_news(),
    }


def build_weather_context(weather: dict) -> str:
    """Formata o clima em texto para inserir no contexto do agente de IA."""
    if weather.get("error"):
        return f"Clima: indisponível ({weather['error']})"
    return (
        f"Condições climáticas atuais na propriedade "
        f"(lat {weather.get('lat')}, lon {weather.get('lon')}):\n"
        f"- Temperatura: {weather.get('temperature_c')}°C "
        f"(máx {weather.get('temp_max')}°C / mín {weather.get('temp_min')}°C)\n"
        f"- Condição: {weather.get('condition')}\n"
        f"- Vento: {weather.get('windspeed_kmh')} km/h\n"
        f"- Precipitação prevista: {weather.get('precipitation_mm', 0)} mm\n"
        f"Fonte: {weather.get('source')}"
    )
