#!/bin/bash

echo "📥 Pulling latest code..."
git pull origin development

echo "🐍 Creating/activating virtual environment..."
if [ ! -d "venv" ]; then
  python3 -m venv venv
fi
source venv/bin/activate

echo "📦 Installing dependencies..."
pip install -r requirements.txt

echo "🔁 Restarting PM2 process..."
pm2 start ecosystem.config.js --update-env
pm2 save

echo "✅ Deployment complete."