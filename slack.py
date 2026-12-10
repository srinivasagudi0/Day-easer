import os
from slack_sdk import WebClient

client = WebClient(
    token=os.environ.get("SLACK_USER_TOKEN")
)

response = client.auth_test()
print(response["user"])
print(response["team"])