# Claude Python MCP

Claude uyumlu (Anthropic Model Context Protocol) Python kod çalıştırma sunucusu.

> **Önemli:** GitHub Pages sadece statik içerik sunar. Bu sayfa bilgilendirme amaçlıdır. Gerçek sunucuyu Fly.io veya kendi sunucunuzda çalıştırmanız gerekir.

## Özellikler

- `exec_python` – izole Python kodu çalıştırma
- `pip_install_packages` – session bazlı paket kurulumu
- `list_installed_packages` / `get_python_environment`
- Session izolasyonu (`user_id` + `session_id`)
- Streamable HTTP transport

## Kurulum

```bash
git clone https://github.com/YOUR_USERNAME/claude-python-mcp.git
cd claude-python-mcp
pip install -e .
claude-python-mcp
```

Claude’a eklemek için:

```bash
claude mcp add --transport http python-exec http://127.0.0.1:8000/mcp
```

## Fly.io Deploy

```bash
fly apps create claude-python-mcp
fly volumes create sessions_data --region fra --size 1
fly secrets set SECRET_KEY=$(openssl rand -hex 32)
fly deploy
```
