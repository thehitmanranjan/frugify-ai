import asyncio
import json
import logging
import os
import redis.asyncio as redis
from dotenv import load_dotenv

# Load environment variables first
load_dotenv()

from app.db.session import SessionLocal
from app.models.transaction import Transaction
from app.services.vector_store_service import VectorStoreService
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")
QUEUE_PREFIX = "bull:transaction-vector-sync"

async def handle_job(job_data):
    try:
        logger.info("Starting job handler.")
        db = SessionLocal()
        service = VectorStoreService(db)

        data = json.loads(job_data["data"])
        action = data.get("action")
        user_id = data.get("user_id")
        transaction_data = data.get("transaction")

        logger.debug(f"Job action: {action}, user_id: {user_id}, transaction_data: {transaction_data}")

        if not user_id or not transaction_data:
            logger.warning("Missing user_id or transaction in job data.")
            return

        transaction = Transaction(**transaction_data)

        if action == "create":
            logger.info(f"Adding transaction to store for user {user_id}.")
            service.add_transaction_to_store(transaction, user_id)
        elif action == "update":
            logger.info(f"Updating transaction in store for user {user_id}.")
            service.update_transaction_in_store(transaction, user_id)
        elif action == "delete":
            logger.info(f"Deleting transaction from store for user {user_id}.")
            service.delete_transaction_from_store(transaction.id, user_id)
        else:
            logger.warning(f"Unknown action: {action}")

        db.close()
        logger.info("Job handler completed.")
    except Exception as e:
        logger.error(f"Error handling job: {e}")

async def consume_jobs():
    logger.info("Starting job consumer loop.")
    redis_conn = redis.from_url(REDIS_URL)

    while True:
        try:
            # Get the next job ID from the wait list
            job_ids = await redis_conn.zrange(f"{QUEUE_PREFIX}:prioritized", 0, 0)
            if job_ids:
                job_id = job_ids[0].decode()
                job_key = f"{QUEUE_PREFIX}:{job_id}"

                logger.info(f"Found job ID: {job_id}")
                # Fetch job details from the hash
                job_data = await redis_conn.hgetall(job_key)
                job_data = {k.decode(): v.decode() for k, v in job_data.items()}

                if "data" in job_data:
                    logger.info(f"Processing job {job_id}")
                    await handle_job(job_data)
                    
                    # Remove the job from both queues and delete the job data
                    await redis_conn.zrem(f"{QUEUE_PREFIX}:prioritized", job_id)
                    await redis_conn.zrem(f"{QUEUE_PREFIX}:wait", job_id)
                    await redis_conn.delete(job_key)
                    logger.info(f"Job {job_id} processed and removed from queue.")
                else:
                    logger.warning(f"Job {job_id} has no 'data' field, removing from queue")
                    # Remove malformed job from both queues
                    await redis_conn.zrem(f"{QUEUE_PREFIX}:prioritized", job_id)
                    await redis_conn.zrem(f"{QUEUE_PREFIX}:wait", job_id)
                    await redis_conn.delete(job_key)
                    logger.info(f"Malformed job {job_id} removed from queue.")

            await asyncio.sleep(5)
        except Exception as e:
            logger.error(f"Error in job consumption loop: {e}")
            await asyncio.sleep(5)

if __name__ == "__main__":
    logger.info("Starting BullMQ consumer script.")
    asyncio.run(consume_jobs())
