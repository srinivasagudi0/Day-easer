from openai import OpenAI
import os



def ask_ai(prompt, instructions):
    client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))
    response = client.chat.completions.create(
        model = "gpt-4o-mini",
        messages = [
            {"role": "system", "content": instructions},
            {"role": "user", "content": prompt}
        ],
        max_tokens = 2000,
    )
    return response.choices[0].message.content