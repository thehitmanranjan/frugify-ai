```bash
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt

python -m app.main
python -m app.consumer.bullmq_consumer
```
Run the above command to start the application.

## PM2 Process Setup (EC2 Instance)

To start PM2 processes on EC2 instance with environment variables:

```bash
pm2 start "bash -c 'source .env && venv/bin/python -m app.main'" --name frugify-ai
pm2 start "bash -c 'source .env && venv/bin/python -m app.consumer.bullmq_consumer'" --name redis-consumer
```