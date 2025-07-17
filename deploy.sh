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
# Delete and recreate processes with environment variables
pm2 delete frugify-ai 2>/dev/null || true
pm2 delete redis-consumer 2>/dev/null || true

pm2 start "bash -c 'source .env && venv/bin/python -m app.main'" --name frugify-ai
pm2 start "bash -c 'source .env && venv/bin/python -m app.consumer.bullmq_consumer'" --name redis-consumer
pm2 save

echo "✅ Deployment complete."