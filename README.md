```markdown
```bash
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt

python -m app.main
python -m app.consumer.bullmq_consumer
```
Run the above command to start the application.

## AI provider

The service uses the OpenCode Console OpenAI-compatible inference API. Configure it in `.env`:

```env
OPENCODE_API_KEY=oc_sk_...
OPENCODE_BASE_URL=https://opencode.ai/inference/openai/v1
OPENCODE_SESSION_ID=frugify-ai-backend
AI_MODEL=deepseek-v4.1-flash
AI_EMBEDDING_MODEL=text-embedding-3-small
```

`AI_CHAT_MODEL` and `AI_EXTRACTION_MODEL` can override `AI_MODEL` separately.

If you use an OpenCode Go subscription, set:

```env
OPENCODE_BASE_URL=https://opencode.ai/inference/go/openai/v1
```

The client sends the required `x-opencode-session` and `User-Agent` headers automatically.

If you change `AI_EMBEDDING_MODEL`, rebuild the Upstash Vector embeddings:

```bash
python -m app.reindex_vectors
```

Free-tier OpenCode models only work inside the OpenCode client, so this backend needs a paid Console model or an OpenCode Go plan.

## PM2 Process Setup (EC2 Instance)

To start PM2 processes on EC2 instance with environment variables:

```bash
pm2 start "bash -c 'source .env && venv/bin/python -m app.main'" --name frugify-ai
pm2 start "bash -c 'source .env && venv/bin/python -m app.consumer.bullmq_consumer'" --name redis-consumer
```

## Running on EC2 with PM2

1. **Clone the repo and set up your virtual environment:**
   ```bash
   git pull origin development
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```

2. **Configure your `.env` file** in the project root (same directory as `ecosystem.config.js`).

3. **Start or reload your PM2 processes using the ecosystem file:**
   ```bash
   pm2 delete all  # (optional, to clear old processes)
   pm2 start ecosystem.config.js --update-env
   pm2 save
   ```

- This will start both the FastAPI app and the consumer with stable process IDs and always load the latest environment variables from `.env`.
- Make sure you are in the project root directory when running these commands.
- Logs can be found in the `logs/` directory as configured in `ecosystem.config.js`.
```