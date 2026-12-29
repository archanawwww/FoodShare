# Deploying FoodShare on AWS EC2 (Ubuntu)

This step-by-step guide shows how to deploy **FoodShare** (Flask + PostgreSQL + Prometheus + Grafana) onto an Ubuntu AWS EC2 instance and connect it to the GitHub Actions CI/CD workflow.

---

## 1. Launch an Ubuntu EC2 Instance

1. Sign in to the **AWS Console** and open **EC2 -> Launch Instance**.
2. Choose **Ubuntu Server 24.04 LTS** (or 22.04 LTS), 64-bit (x86).
3. Instance type: **`t3.small`** (recommended for running Flask + Postgres + Prometheus + Grafana smoothly) or **`t2.micro`** (add swap memory in Step 6 if using 1 GB RAM).
4. Create or select an **SSH Key Pair** (`.pem` file) and save it securely on your Mac:
   ```bash
   chmod 400 ~/Downloads/foodshare-key.pem
   ```

---

## 2. Configure AWS Security Group & Ubuntu Firewall

### AWS EC2 Security Group (Inbound Rules)
| Type | Port | Source | Purpose |
|---|---|---|---|
| SSH | 22 | Your IP (`My IP`) | Secure SSH access and GitHub Actions deploy |
| HTTP | 80 | `0.0.0.0/0` | Web traffic (redirected to HTTPS) |
| HTTPS | 443 | `0.0.0.0/0` | Encrypted HTTPS traffic via Nginx + Certbot |
| Custom TCP | 5000 | `0.0.0.0/0` (temporary) | Direct Flask testing before Nginx HTTPS is added |
| Custom TCP | 3000 | `My IP` | Grafana monitoring dashboard (restrict to your IP!) |
| Custom TCP | 9090 | `My IP` | Prometheus UI (restrict to your IP!) |

### Ubuntu UFW Firewall Setup (Optional Extra Layer)
```bash
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw allow 5000/tcp
sudo ufw enable
sudo ufw status
```

---

## 3. Install Docker & Docker Compose on Ubuntu EC2

Connect to your EC2 instance from macOS:
```bash
ssh -i ~/Downloads/foodshare-key.pem ubuntu@<YOUR_EC2_PUBLIC_IP>
```

Install Docker Engine and the Docker Compose plugin:
```bash
sudo apt-get update && sudo apt-get upgrade -y
sudo apt-get install -y ca-certificates curl git

# Add Docker's official GPG key and repository
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc

echo \
  "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu \
  $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | \
  sudo tee /etc/apt/sources.list.d/docker.list > /dev/null

sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

# Allow the 'ubuntu' user to run docker without sudo
sudo usermod -aG docker ubuntu
newgrp docker

# Verify installation
docker --version
docker compose version
```

---

## 4. Clone the Repository & Configure `.env`

```bash
cd ~
git clone https://github.com/<YOUR_GITHUB_USERNAME>/foodshare.git
cd foodshare

cp .env.example .env
nano .env
```

Update `.env` with strong production credentials (never commit `.env` to GitHub):
```env
FLASK_ENV=production
SECRET_KEY=<generate-a-long-random-hex-string>
MAX_UPLOAD_MB=5

POSTGRES_DB=foodshare_db
POSTGRES_USER=foodshare
POSTGRES_PASSWORD=<strong-postgres-password>
DATABASE_URL=postgresql://foodshare:<strong-postgres-password>@db:5432/foodshare_db

GRAFANA_ADMIN_USER=admin
GRAFANA_ADMIN_PASSWORD=<strong-grafana-password>
```

Tip: generate a secure `SECRET_KEY` right on Ubuntu:
```bash
python3 -c "import secrets; print(secrets.token_hex(32))"
```

---

## 5. Start the Application Stack

```bash
docker compose up -d --build
```

Check running containers and health:
```bash
docker compose ps
docker compose logs -f web
curl http://localhost:5000/health
```

Expected response:
```json
{"database": "connected", "status": "healthy"}
```

Visit in your browser:
- App: `http://<YOUR_EC2_PUBLIC_IP>:5000`
- Prometheus: `http://<YOUR_EC2_PUBLIC_IP>:9090`
- Grafana: `http://<YOUR_EC2_PUBLIC_IP>:3000`

---

## 6. Configure HTTPS with Nginx & Let's Encrypt (Recommended)

Point a domain name (e.g., `foodshare.yourdomain.com`) via an **A record** to `<YOUR_EC2_PUBLIC_IP>`, then install Nginx and Certbot:

```bash
sudo apt-get install -y nginx certbot python3-certbot-nginx
```

Create an Nginx reverse proxy config `/etc/nginx/sites-available/foodshare`:
```nginx
server {
    listen 80;
    server_name foodshare.yourdomain.com;

    # Allow 5 MB+ food photo uploads
    client_max_body_size 10M;

    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

Enable the site and issue an automatic free TLS certificate:
```bash
sudo ln -s /etc/nginx/sites-available/foodshare /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx

sudo certbot --nginx -d foodshare.yourdomain.com
```
Certbot automatically renews certificates and configures HTTP-to-HTTPS redirection. Once HTTPS works, you can remove port `5000` from the public EC2 Security Group so all traffic flows encrypted over port `443`.

---

## 7. Connect GitHub Actions CI/CD Secrets

In your GitHub repository, open **Settings -> Secrets and variables -> Actions -> New repository secret** and add:

| Secret Name | Example / Value |
|---|---|
| `AWS_ACCESS_KEY_ID` | IAM user access key ID |
| `AWS_SECRET_ACCESS_KEY` | IAM user secret access key |
| `AWS_REGION` | e.g., `ap-south-1` or `us-east-1` |
| `EC2_HOST` | Public IP or DNS of your EC2 instance |
| `EC2_USER` | `ubuntu` |
| `EC2_SSH_KEY` | Full contents of your `.pem` private key file (`-----BEGIN RSA PRIVATE KEY----- ...`) |
| `EC2_DEPLOY_PATH` | Optional; defaults to `~/foodshare` |

Every push to `main` will now run Pytest, build & smoke-test the Docker image, and automatically deploy the update to EC2!

---

## 8. Low-Memory `t2.micro` Tip (Optional 2 GB Swap)

If running all 4 containers on a 1 GB RAM `t2.micro` instance, add a 2 GB swap file so Docker builds don't run out of memory:
```bash
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```
