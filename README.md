# Claude Python MCP Server

Claude uyumlu (Anthropic Model Context Protocol) Python kod çalıştırma sunucusu.

**Barındırma:** Bu proje bir MCP sunucusu olarak çalışır; tüm yürütme, UI ve oturum kontrolü sunucu (admin) tarafındadır.

## Özellikler (v0.2)

- Streamable HTTP transport
- İzolasyon: local / bwrap / nsjail / docker / fly (ephemeral Machines)
- Session state: memory veya Redis
- Tool progress / streaming
- open_ui + get (popup UI)
- Fly.io deploy hazır

## Tool’lar

- `exec_python` — `isolation`, `open_ui` destekler
- `pip_install_packages` / `list_installed_packages` / `get_python_environment`
- `open_ui` — geçici UI (popup)
- `get` — `action=ui|session`

## Hızlı başlangıç

```bash
pip install -e ".[redis]"
export API_KEYS=$(python -c 'import secrets;print(secrets.token_urlsafe(32))')
echo $API_KEYS   # Claude'da ek başlık: X-API-Key
claude-python-mcp
# http://127.0.0.1:8000/mcp
```

## Ortam

`.env.example` dosyasına bakın. Önemli: `ISOLATION_BACKEND`, `SESSION_STORE`, `FLY_API_TOKEN`, `UI_ENABLED`.
