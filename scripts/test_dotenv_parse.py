"""Temporary script to verify dotenv parsing of MONITORED_FOLDERS."""
import os
import tempfile
from dotenv import load_dotenv

content = (
    'MONITORED_FOLDERS=[{"mailbox":"","folder":"Plugout Support"},'
    '{"mailbox":"","folder":"Inbox"}]\n'
)
with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
    f.write(content)
    path = f.name

os.environ.pop("MONITORED_FOLDERS", None)
load_dotenv(path)
print("unquoted:", repr(os.getenv("MONITORED_FOLDERS")))
