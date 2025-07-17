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
# Function to restart PM2 process with env loading
restart_with_env() {
    local process_name=$1
    local script_path=$2
    
    # Check if process exists
    if pm2 list | grep -q "$process_name"; then
        echo "Restarting existing process: $process_name"
        pm2 delete "$process_name"
        pm2 start "bash -c 'source .env && venv/bin/python -m $script_path'" --name "$process_name"
    else
        echo "Creating new process: $process_name"
        pm2 start "bash -c 'source .env && venv/bin/python -m $script_path'" --name "$process_name"
    fi
}

# Restart both processes
restart_with_env "frugify-ai" "app.main"
restart_with_env "redis-consumer" "app.consumer.bullmq_consumer"
pm2 save

echo "✅ Deployment complete."