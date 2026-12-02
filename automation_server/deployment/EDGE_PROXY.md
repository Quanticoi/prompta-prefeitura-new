# Deploy with the VPS edge proxy

Target domain:

```text
automacao-prompta.vps-quanticoi.cloud
```

Use a hyphenated DNS name. If you already created
`automacao_prompta.vps-quanticoi.cloud`, replace that DNS record with
`automacao-prompta.vps-quanticoi.cloud` because underscores are not valid
hostname labels for browser HTTPS.

## DNS

Create this record for `vps-quanticoi.cloud`:

```text
Type: A
Name: automacao-prompta
Value: 187.77.42.82
TTL: 14400
```

## App stack

On the VPS:

```bash
cd /opt/quantico/server-automacao
git pull origin main
cp automation_server/deployment/.env.edge.example automation_server/.env
nano automation_server/.env
cd automation_server/deployment
docker compose -f docker-compose.edge.yml up -d --build
docker compose -f docker-compose.edge.yml ps
```

The app publishes no host ports in this production compose. Only
`automacao-frontend:80` is visible to the shared edge-proxy Docker network.

If the edge proxy network has another name, set it in `automation_server/.env`:

```bash
EDGE_NETWORK=actual-docker-network-name
```

You can discover the current network with:

```bash
docker network ls
docker inspect edge-proxy --format '{{json .NetworkSettings.Networks}}'
```

## Edge proxy variables

Add these variables to `/opt/quantico/edge-proxy/.env` or to
`setup-edge-proxy.sh` next to the N8N/Hermes variables:

```bash
AUTOMACAO_DOMAIN="automacao-prompta.vps-quanticoi.cloud"
AUTOMACAO_UPSTREAM_HOST="automacao-frontend"
AUTOMACAO_UPSTREAM_PORT="80"
```

Make sure the edge proxy container is attached to the same Docker network used
by `docker-compose.edge.yml`.

## Nginx server block

Add a server block equivalent to this in the edge proxy Nginx config generated
by `/opt/quantico/edge-proxy/setup-edge-proxy.sh`:

```nginx
server {
    listen 80;
    server_name automacao-prompta.vps-quanticoi.cloud;

    location /.well-known/acme-challenge/ {
        root /var/www/certbot;
    }

    location / {
        return 301 https://$host$request_uri;
    }
}

server {
    listen 443 ssl http2;
    server_name automacao-prompta.vps-quanticoi.cloud;

    ssl_certificate /etc/letsencrypt/live/automacao-prompta.vps-quanticoi.cloud/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/automacao-prompta.vps-quanticoi.cloud/privkey.pem;

    client_max_body_size 50m;

    location / {
        proxy_pass http://automacao-frontend:80;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
        proxy_connect_timeout 300s;
        proxy_send_timeout 300s;
        proxy_read_timeout 300s;
    }
}
```

Then reload:

```bash
cd /opt/quantico/edge-proxy
docker compose up -d
docker compose exec nginx nginx -t
docker compose exec nginx nginx -s reload
```

If your edge proxy script uses a different service name than `nginx`, replace it
in the two commands above.
