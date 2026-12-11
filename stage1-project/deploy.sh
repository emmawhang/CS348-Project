#!/usr/bin/env bash
set -euo pipefail

project_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
expected_dir=/opt/coffee-shop/stage1-project
data_dir=/var/lib/coffee-shop
web_dir=/var/www/coffee-shop
service_user=coffee-shop

if [[ "$project_dir" != "$expected_dir" || "$EUID" == 0 ]]; then
    printf 'Run as your SSH user from %s on the VM. The script uses sudo where needed.\n' "$expected_dir" >&2
    exit 1
fi

cd "$project_dir"
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
(cd frontend && npm ci && npm run build)

if ! id "$service_user" >/dev/null 2>&1; then
    sudo useradd --system --user-group --no-create-home "$service_user"
fi
sudo install -d -o "$service_user" -g "$service_user" -m 0750 "$data_dir"
sudo install -d -m 0755 "$web_dir"
sudo cp -R frontend/dist/. "$web_dir/"

# Initialize before launching workers. Stop an existing service before migration.
if sudo systemctl is-active --quiet coffee-shop; then
    sudo systemctl stop coffee-shop
fi
sudo -u "$service_user" env COFFEE_SHOP_DATABASE="$data_dir/coffee_shop.db" \
    "$project_dir/.venv/bin/python" -m flask --app backend.app init-db

sudo tee /etc/systemd/system/coffee-shop.service >/dev/null <<EOF_UNIT
[Unit]
Description=CS348 Coffee Shop API
After=network.target
RequiresMountsFor=$data_dir

[Service]
User=$service_user
WorkingDirectory=$project_dir
Environment=COFFEE_SHOP_DATABASE=$data_dir/coffee_shop.db
ExecStart=$project_dir/.venv/bin/python -m gunicorn --workers 1 --bind 127.0.0.1:5000 backend.app:app
Restart=on-failure

[Install]
WantedBy=multi-user.target
EOF_UNIT

sudo systemctl daemon-reload
sudo systemctl enable --now coffee-shop

sudo install -m 0644 nginx.conf /etc/nginx/sites-available/coffee-shop
sudo ln -sfn /etc/nginx/sites-available/coffee-shop /etc/nginx/sites-enabled/coffee-shop
if [[ "$(readlink /etc/nginx/sites-enabled/default || true)" == /etc/nginx/sites-available/default ]]; then
    sudo unlink /etc/nginx/sites-enabled/default
fi
sudo nginx -t
sudo systemctl enable --now nginx
sudo systemctl reload nginx

curl --fail --silent --show-error --retry 5 --retry-connrefused -o /dev/null http://127.0.0.1/
curl --fail --silent --show-error --retry 5 --retry-all-errors -o /dev/null http://127.0.0.1/api/options
printf 'Nginx and /api/options responded successfully on this VM.\n'
