#!/usr/bin/env bash
# Run once on the droplet to install all dependencies.
# Usage: bash setup_droplet.sh
set -e

echo "=== AIDonatePage droplet setup ==="

apt-get update -q
apt-get install -y -q ffmpeg python3 python3-pip python3-venv fonts-dejavu-core

python3 -m venv .venv
source .venv/bin/activate

pip install --upgrade pip -q
pip install -r requirements.txt -q

mkdir -p output credentials

echo ""
echo "=== Setup complete ==="
echo "Next steps:"
echo "  1. Copy your QR code:  cp /path/to/qr.png assets/qr.png"
echo "  2. Add YouTube creds:  credentials/client_secret.json"
echo "  3. Test one render:    source .venv/bin/activate && python scripts/render_shorts.py --day 1"
echo "  4. Scan output/day_001.mp4 with your phone to verify QR scans"
echo "  5. Upload + schedule:  python scripts/upload_youtube.py"
