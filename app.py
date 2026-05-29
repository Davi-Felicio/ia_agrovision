import threading
import cv2
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from services import config, video_monitor, ollama_client, monitoring_agent, scraping_service
from services.schemas import ChatRequest
from services.event_repository import init_db, list_events

app = FastAPI(title="AgroVision AI")

app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")


@app.on_event("startup")
def startup_event():
    init_db()
    threading.Thread(target=video_monitor.process_stream, daemon=True).start()
    threading.Thread(target=ollama_client.warmup, daemon=True).start()


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    events = list_events(20)
    return templates.TemplateResponse("index.html", {"request": request, "events": events})


@app.get("/health")
def health():
    return {"status": "ok", "service": "AgroVision AI", "ollama": ollama_client.is_available()}


@app.get("/events")
def get_events():
    return JSONResponse(content=list_events(50))


@app.get("/frame")
def get_frame():
    frame = video_monitor.get_last_frame()
    if frame is None:
        return JSONResponse(content={"message": "Sem frame disponível."}, status_code=503)
    ok, buffer = cv2.imencode(".jpg", frame)
    if not ok:
        return JSONResponse(content={"message": "Erro ao converter frame."}, status_code=500)
    return Response(content=buffer.tobytes(), media_type="image/jpeg")


@app.get("/video_feed")
def video_feed():
    return StreamingResponse(
        video_monitor.generate_mjpeg(),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )


@app.get("/camera/status")
def camera_status():
    return JSONResponse(content=video_monitor.get_status())


@app.get("/agent/status")
def agent_status():
    events = list_events(config.AGENT_EVENT_LIMIT)
    return JSONResponse(content=monitoring_agent.get_status(events))


@app.get("/context")
def get_context():
    """Retorna dados externos (clima + notícias agro) coletados pela camada de scraping."""
    return JSONResponse(content=scraping_service.get_context_data())


@app.post("/reset")
def reset():
    video_monitor.reset_detection()
    return JSONResponse(content={"status": "reset"})


@app.post("/chat")
def chat(body: ChatRequest):
    events = list_events(config.AGENT_EVENT_LIMIT)
    weather = scraping_service.get_weather()
    history = [m.model_dump() for m in body.history] if body.history else []
    weather_ctx = scraping_service.build_weather_context(weather)
    messages = monitoring_agent.build_agent_messages(body.message, history, events, weather_ctx)

    def stream():
        for chunk in ollama_client.chat_stream(messages):
            yield chunk

    return StreamingResponse(stream(), media_type="text/plain; charset=utf-8")
