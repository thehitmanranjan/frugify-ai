module.exports = {
  apps: [
    {
      name: 'frugify-ai',
      script: 'venv/bin/python',
      args: '-m app.main',
      env_file: '.env',
      autorestart: true,
      watch: false,
      max_memory_restart: '1G',
      error_file: './logs/frugify-ai-error.log',
      out_file: './logs/frugify-ai-out.log',
      log_file: './logs/frugify-ai-combined.log',
      time: true
    },
    {
      name: 'redis-consumer',
      script: 'venv/bin/python',
      args: '-m app.consumer.bullmq_consumer',
      env_file: '.env',
      autorestart: true,
      watch: false,
      max_memory_restart: '1G',
      error_file: './logs/redis-consumer-error.log',
      out_file: './logs/redis-consumer-out.log',
      log_file: './logs/redis-consumer-combined.log',
      time: true
    }
  ]
};
