from __future__ import annotations

import json
import socketserver
import urllib.parse
import webbrowser
from dataclasses import asdict
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler
from pathlib import Path

from .cli import DEFAULT_SOURCES, THEME_PRESETS, RunOptions, collect_papers, export_markdown


BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "realtime_papers_web"


class ThreadingHTTPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    allow_reuse_address = True


class RealtimePapersHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    def log_message(self, format: str, *args):
        return

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/defaults":
            self._write_json(
                {
                    "toolName": "PaperScope 论文雷达",
                    "sources": DEFAULT_SOURCES,
                    "themePresets": list(THEME_PRESETS.keys()),
                    "theme": "",
                    "pubmedQueryPresets": ["医学AI", "围术期", "输血", "脓毒症", "低血压"],
                    "pubmedQuery": "",
                    "maxResults": 8,
                    "dateFrom": "",
                    "llmEnabled": False,
                    "llmBaseUrl": "https://api.openai.com/v1",
                    "llmModel": "gpt-4o-mini",
                    "exportPath": "./outputs/paperscope_latest_papers.md",
                }
            )
            return
        if parsed.path == "/" or not parsed.path:
            self.path = "/index.html"
        return super().do_GET()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/papers":
            self._handle_papers()
            return
        if parsed.path == "/api/export":
            self._handle_export()
            return
        self.send_error(HTTPStatus.NOT_FOUND, "Not Found")

    def _handle_papers(self):
        try:
            payload = self._read_json_payload()
            options = self._build_options(payload)
            top_papers, source_results = collect_papers(options)
            response = {
                "ok": True,
                "options": asdict(options),
                "topPapers": [paper.to_dict() for paper in top_papers],
                "sourceResults": [result.to_dict() for result in source_results],
            }
            self._write_json(response)
        except Exception as exc:
            self._write_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)

    def _handle_export(self):
        try:
            payload = self._read_json_payload()
            options = self._build_options(payload)
            top_papers, source_results = collect_papers(options)
            markdown = export_markdown(options, top_papers, source_results)
            self._write_json(
                {
                    "ok": True,
                    "exportPath": options.export_path,
                    "fileName": Path(options.export_path or "paperscope_latest_papers.md").name,
                    "markdown": markdown,
                    "topPapers": [paper.to_dict() for paper in top_papers],
                }
            )
        except Exception as exc:
            self._write_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)

    def _build_options(self, payload: dict) -> RunOptions:
        source_list = payload.get("sources", DEFAULT_SOURCES)
        if isinstance(source_list, str):
            sources = source_list
        else:
            sources = ",".join(str(item).strip() for item in source_list if str(item).strip())
        return RunOptions(
            llm_enabled=bool(payload.get("llmEnabled", False)),
            api_key=str(payload.get("apiKey", "")).strip(),
            llm_base_url=str(payload.get("llmBaseUrl", "")).strip(),
            llm_model=str(payload.get("llmModel", "")).strip(),
            sources=sources,
            theme=str(payload.get("theme", "")).strip(),
            max_results=int(payload.get("maxResults", 8)),
            date_from=str(payload.get("dateFrom", "")).strip(),
            export_path=str(payload.get("exportPath", "")).strip(),
            pubmed_query=str(payload.get("pubmedQuery", "")).strip(),
        )

    def _read_json_payload(self) -> dict:
        content_length = int(self.headers.get("Content-Length", "0"))
        if content_length <= 0:
            return {}
        raw_body = self.rfile.read(content_length)
        return json.loads(raw_body.decode("utf-8"))

    def _write_json(self, payload: dict, status: HTTPStatus = HTTPStatus.OK):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def run_web_app(host: str = "127.0.0.1", port: int = 8780, open_browser: bool = True) -> None:
    server = ThreadingHTTPServer((host, port), RealtimePapersHandler)
    url = f"http://{host}:{port}"
    print(f"实时论文界面已启动: {url}")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()