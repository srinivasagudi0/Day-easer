from openai import OpenAI
import os



def ask_ai(prompt, instructions):
    client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))
    response = client.chat.completions.create(
        model = "gpt-4o-mini",
        messages = [
            {"role": "system", "content": instructions + "please only what is required, no explanations or extra text."},
            {"role": "user", "content": prompt + "please only what is required, no explanations or extra text."}
        ],
        max_tokens = 2000,
    )
    return response.choices[0].message.content