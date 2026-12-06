# Claude Python MCP Server

Claude uyumlu (Anthropic Model Context Protocol) Python kod çalıştırma sunucusu.

Claude’un `bash_tool` kısıtlamalarını ve native Python + internet eksikliğini aşmak için tasarlandı.

## Özellikler (v0.1)

- **Streamable HTTP** transport (Claude Desktop / remote MCP için)
- **Session izolasyonu**: `user_id` + `session_id` bazlı ayrı virtualenv
- **Ana tool**: `exec_python` – `code` alanındaki Python kodunu çalıştırır
- `pip_install_packages`, `list_installed_packages`, `get_python_environment`
- Internet erişimi tool parametresi ile kontrol edilebilir (`allow_internet`)
- Fly.io deploy hazır (`fly.toml` + Dockerfile)

## Tool’lar

### `exec_python`
```json
{
  "code": "print(1 + 1)\nimport sys\nprint(sys.version)",
  "session_id": "chat-abc123",
  "user_id": "user-xyz",
  "timeout": 30,
  "allow_internet": false
}
```

### `pip_install_packages`
```json
{
  "packages": ["requests", "httpx"],
  "session_id": "chat-abc123",
  "allow_internet": true
}
```

### `list_installed_packages` / `get_python_environment`
Aynı `session_id` ile çağırın.

## Hızlı Başlangıç (Lokal)

```bash
# Bağımlılıklar
uv sync
# veya
pip install -e .

# Sunucuyu başlat
claude-python-mcp
# → http://127.0.0.1:8000/mcp
```

Claude Code / Desktop’a eklemek için:

```bash
claude mcp add --transport http python-exec http://127.0.0.1:8000/mcp
```

## Fly.io Deploy

```bash
# 1. App oluştur
fly apps create claude-python-mcp   # ismini değiştir

# 2. Volume (session verileri için)
fly volumes create sessions_data --region fra --size 1

# 3. Secrets (önerilir)
fly secrets set SECRET_KEY=$(openssl rand -hex 32)
fly secrets set API_KEYS="your-secret-key-here"

# 4. Deploy
fly deploy
```

Deploy sonrası MCP URL’niz:
`https://claude-python-mcp.fly.dev/mcp`

## Önemli Notlar (v0.1)

1. **Docker izolasyonu henüz aktif değil**  
   Şu an process + virtualenv izolasyonu kullanılıyor. `USE_DOCKER=true` ile Docker desteği eklenecek (Fly.io’da nested Docker zor olduğu için ileride Fly Machines API tercih edilecek).

2. **Auth**  
   Şu an basit API key desteği var (`API_KEYS` env). Tam GitHub OAuth + lokal hesap sistemi sonraki sürümde gelecek.

3. **Session ID**  
   Claude MCP protokolü otomatik conversation_id göndermez.  
   Aynı sohbette tutarlı `session_id` kullanmanız gerekir (Claude’a “bu sohbet için session_id = xxx kullan” diye söyleyebilirsiniz).

4. **Güvenlik**  
   - Kod çalıştırma risklidir. Production’da mutlaka auth + resource limit + network namespace kullanın.
   - `allow_internet=false` sadece best-effort’tur (gerçek izolasyon için network namespace / Docker gerekir).

## Geliştirme Yol Haritası

- [ ] Gerçek Docker / nsjail / bubblewrap izolasyonu
- [ ] Fly Machines API ile ephemeral runner
- [ ] GitHub OAuth + lokal hesap sistemi
- [ ] Session state’in Redis / DB’de tutulması
- [ ] Resource limitleri (CPU, memory, disk)
- [ ] Tool sonucu streaming / progress

## Lisans

MIT (veya Unlicense – tercihini söyle)
