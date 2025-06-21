```bash
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt

python -m app.main
python -m app.consumer.bullmq_consumer
```
Run the above command to start the application.