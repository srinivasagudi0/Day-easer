import os
from slack_sdk import WebClient

client = WebClient(
    token=os.environ.get("SLACK_USER_TOKEN")
)

response = client.auth_test()

def get_conversations():
    
    response = client.users_conversations(
        types="public_channel,private_channel,im,mpim", exclude_archived=True, limit=200
    )
    conversations = response["channels"]
    for conversation in conversations:
        print(f"ID: {conversation['id']}, Name: {conversation['name']}, Type: {conversation['is_channel']}")

get_conversations()
