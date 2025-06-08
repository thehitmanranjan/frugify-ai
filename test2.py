from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
import torch

# Load the model and tokenizer
model_name = "google/flan-t5-small"
tokenizer = AutoTokenizer.from_pretrained(model_name)
model = AutoModelForSeq2SeqLM.from_pretrained(model_name)

# Example input text
input_text = """
Today I spent 500 rupees on food at Zomato and 300 rupees on groceries at Big Bazaar.
I also paid 1500 rupees for electricity bill.
"""

# Define categories you support
categories = ["Food", "Groceries", "Utilities", "Transport", "Entertainment", "Others"]

# Format the prompt
prompt = f"""
Extract all transactions mentioned in the input text.

For each transaction, return:
- transaction_date (if not mentioned, return "today")
- description
- amount (in rupees)
- category (one of: {', '.join(categories)})

Return output as a JSON array.

Text: {input_text}
"""

# Tokenize and generate
inputs = tokenizer(prompt, return_tensors="pt", truncation=True)
outputs = model.generate(**inputs, max_new_tokens=256)

# Decode and print output
decoded = tokenizer.decode(outputs[0], skip_special_tokens=True)
print(decoded)
