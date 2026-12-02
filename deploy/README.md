# Deploying Talvetta (talvetta.vrixlabs.com)

Runs as a Docker container on any Linux VM (Oracle Cloud Always Free recommended),
exposed through a free Cloudflare Tunnel — no open ports, free HTTPS.

1. Cloudflare: add `vrixlabs.com`, then set the two Cloudflare nameservers at Hostinger.
2. Cloudflare Zero Trust → Networks → Tunnels → Create tunnel (cloudflared) → copy the token.
   Public hostname: `talvetta.vrixlabs.com` → `http://talvetta:8000`.
3. On the VM (Ubuntu):
   ```bash
   curl -fsSL https://get.docker.com | sh
   git clone https://github.com/Sudhanshu-Mishra01/hiretalent-ai.git && cd hiretalent-ai/deploy
   cp talvetta.env.example talvetta.env   # set SECRET_KEY, GROQ_API_KEY
   echo "TUNNEL_TOKEN=<token>" > .env
   sudo docker compose up -d --build
   sudo docker compose exec talvetta python manage.py seed_demo
   ```
4. Adding another demo app (any stack): add a service to `docker-compose.yml`,
   then add a public hostname `<app>.vrixlabs.com` → `http://<service>:<port>` in the same tunnel.
