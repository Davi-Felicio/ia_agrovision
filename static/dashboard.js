let chatHistory = [];

// ── Utilitário: escapa HTML para prevenir XSS ──────────────────────────────────
// Problema original: innerHTML era populado diretamente com dados do banco,
// permitindo injeção de HTML/scripts caso um label fosse manipulado.
// Solução: escapar todos os valores vindos de fontes externas antes de inserir no DOM.
function escapeHtml(str) {
    return String(str ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
}

// ── Camera status ──────────────────────────────────────────────────────────────
async function refreshCameraStatus() {
    try {
        const res  = await fetch("/camera/status");
        const data = await res.json();
        const dot  = document.getElementById("cam-dot");
        const lbl  = document.getElementById("cam-label");
        if (data.connected) {
            dot.className  = "cam-dot online";
            lbl.textContent = "Câmera conectada";
        } else {
            dot.className  = "cam-dot offline";
            lbl.textContent = data.online ? "Reconectando…" : "Câmera offline";
        }
    } catch (_) {}
}
setInterval(refreshCameraStatus, 10000);
refreshCameraStatus();

// ── Events table ───────────────────────────────────────────────────────────────
// Melhoria: usa escapeHtml() em todos os campos vindos do banco para evitar XSS.
async function refreshEvents() {
    try {
        const res    = await fetch("/events");
        const events = await res.json();
        const tbody  = document.getElementById("events-tbody");
        if (!tbody) return;
        tbody.innerHTML = events.slice(0, 20).map(e => `
            <tr>
                <td>${escapeHtml(e.event_time)}</td>
                <td><span class="badge">${escapeHtml(e.label)}</span></td>
                <td>${Number(e.confidence).toFixed(2)}</td>
                <td><a href="${escapeHtml(e.image_path)}" target="_blank" rel="noopener">Abrir</a></td>
            </tr>
        `).join("");
    } catch (_) {}
}
setInterval(refreshEvents, 5000);

// ── R key — reset detection ────────────────────────────────────────────────────
document.addEventListener("keydown", async function (e) {
    const tag = document.activeElement.tagName;
    if (tag === "INPUT" || tag === "TEXTAREA") return;
    if (e.key !== "r" && e.key !== "R") return;

    const hint = document.getElementById("reset-hint");
    hint.textContent = "Resetando…";
    try {
        await fetch("/reset", { method: "POST" });
        await refreshEvents();
        hint.textContent = "Nova marcação habilitada ✓";
    } catch (_) {
        hint.textContent = "Erro ao resetar.";
    }
    setTimeout(() => { hint.textContent = ""; }, 3000);
});

// ── Contexto externo: clima + notícias agro ────────────────────────────────────
async function refreshContext() {
    try {
        const res  = await fetch("/context");
        const data = await res.json();

        // Clima
        const weatherEl = document.getElementById("weather-content");
        if (weatherEl) {
            const w = data.weather || {};
            if (w.error) {
                weatherEl.innerHTML = `<p class="ctx-error">Clima indisponível: ${escapeHtml(w.error)}</p>`;
            } else {
                weatherEl.innerHTML = `
                    <div class="weather-grid">
                        <div class="weather-item">
                            <span class="weather-label">Temperatura</span>
                            <span class="weather-value">${escapeHtml(w.temperature_c)}°C</span>
                        </div>
                        <div class="weather-item">
                            <span class="weather-label">Máx / Mín</span>
                            <span class="weather-value">${escapeHtml(w.temp_max)}° / ${escapeHtml(w.temp_min)}°</span>
                        </div>
                        <div class="weather-item">
                            <span class="weather-label">Condição</span>
                            <span class="weather-value">${escapeHtml(w.condition)}</span>
                        </div>
                        <div class="weather-item">
                            <span class="weather-label">Vento</span>
                            <span class="weather-value">${escapeHtml(w.windspeed_kmh)} km/h</span>
                        </div>
                        <div class="weather-item">
                            <span class="weather-label">Precipitação</span>
                            <span class="weather-value">${escapeHtml(w.precipitation_mm ?? 0)} mm</span>
                        </div>
                    </div>
                    <p class="ctx-source">Fonte: ${escapeHtml(w.source)}</p>
                `;
            }
        }

        // Notícias agro
        const newsEl = document.getElementById("news-content");
        if (newsEl) {
            const news = data.agro_news || [];
            const valid = news.filter(n => !n.error);
            if (valid.length === 0) {
                const err = news[0]?.error;
                newsEl.innerHTML = err
                    ? `<p class="ctx-error">Notícias indisponíveis: ${escapeHtml(err)}</p>`
                    : `<p class="ctx-error">Nenhuma notícia agro encontrada.</p>`;
            } else {
                newsEl.innerHTML = `
                    <h3 class="news-title">Notícias do Agro</h3>
                    <ul class="news-list">
                        ${valid.map(n => `
                            <li>
                                <a href="${escapeHtml(n.link)}" target="_blank" rel="noopener">
                                    ${escapeHtml(n.title)}
                                </a>
                                <span class="news-date">${escapeHtml(n.pubDate.slice(0, 16))}</span>
                            </li>
                        `).join("")}
                    </ul>
                    <p class="ctx-source">Fonte: Agência Brasil / EBC (agenciabrasil.ebc.gov.br)</p>
                `;
            }
        }
    } catch (_) {}
}

// Atualiza contexto a cada 30 min (mesmo TTL do cache do servidor)
setInterval(refreshContext, 1800000);
refreshContext();

// ── Chat ───────────────────────────────────────────────────────────────────────
function appendBubble(role, text) {
    const container = document.getElementById("chat-messages");
    const div = document.createElement("div");
    div.className = `msg ${role}`;
    div.textContent = text;
    container.appendChild(div);
    container.scrollTop = container.scrollHeight;
    return div;
}

async function sendMessage() {
    const input   = document.getElementById("chat-input");
    const btn     = document.getElementById("chat-btn");
    const message = input.value.trim();
    if (!message) return;

    input.value    = "";
    input.disabled = true;
    btn.disabled   = true;

    appendBubble("user", message);
    const assistantBubble = appendBubble("assistant", "");
    assistantBubble.classList.add("typing");

    let fullResponse = "";

    try {
        const res = await fetch("/chat", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ message, history: chatHistory }),
        });

        if (!res.ok) throw new Error("HTTP " + res.status);

        const reader  = res.body.getReader();
        const decoder = new TextDecoder();
        assistantBubble.classList.remove("typing");

        while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            fullResponse += decoder.decode(value, { stream: true });
            assistantBubble.textContent = fullResponse;
            const c = document.getElementById("chat-messages");
            c.scrollTop = c.scrollHeight;
        }

        chatHistory.push({ role: "user",      content: message      });
        chatHistory.push({ role: "assistant",  content: fullResponse });

    } catch (err) {
        assistantBubble.classList.remove("typing");
        assistantBubble.textContent = "[Erro ao obter resposta do agente.]";
        console.error(err);
    }

    input.disabled = false;
    btn.disabled   = false;
    input.focus();
}

// Enter para enviar, Shift+Enter para nova linha
document.getElementById("chat-input").addEventListener("keydown", function (e) {
    if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        sendMessage();
    }
});
