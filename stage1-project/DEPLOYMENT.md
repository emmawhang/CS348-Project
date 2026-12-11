# Deploy on Google Compute Engine

Use a dedicated Ubuntu 24.04 LTS Compute Engine VM with a persistent boot disk. SSH in with a user that can run sudo. The script uses Python 3.12 from Ubuntu, Nginx, and Node.js 22.12+ or 24. Install Node separately and confirm `node --version` and `npm --version` before deploying.

```bash
sudo apt update
sudo apt install -y git python3-venv nginx curl
sudo install -d -o "$USER" -m 0755 /opt/coffee-shop
git clone https://github.com/emmawhang/CS348-Project.git /opt/coffee-shop
cd /opt/coffee-shop/stage1-project
./deploy.sh
```

The script builds React, initializes SQLite, starts Gunicorn through systemd, installs the Nginx site, and checks both the static page and API through Nginx. Use a dedicated VM because the supplied Nginx site becomes the default HTTP site. If the repository is private, clone using your authorized GitHub credentials.

SQLite lives at `/var/lib/coffee-shop/coffee_shop.db` on the VM boot disk. Before redeploying, back up existing data with SQLite's backup facility. If data must survive deletion of the VM, retain or snapshot the disk or mount a separately managed persistent disk at the data directory.

For a private demo, open an SSH tunnel from your computer and browse to `http://localhost:8080`.

```bash
gcloud compute ssh VM_NAME --zone ZONE -- -L 8080:127.0.0.1:80 -N
```

For a reviewer-facing URL, configure HTTPS and restrict the Nginx entry point to the intended audience. The API has no login. Keep Gunicorn on loopback and keep TCP 5000 closed in the VPC firewall. [Google Cloud firewall rules](https://docs.cloud.google.com/firewall/docs/firewalls)

## Verify on the VM

```bash
sudo systemctl status coffee-shop nginx --no-pager
curl -fsS http://127.0.0.1/api/options
sudo journalctl -u coffee-shop -n 50 --no-pager
```

In the browser, create and edit a demo order. Run `sudo systemctl restart coffee-shop`, refresh the report, and verify that the order persisted before deleting it.
