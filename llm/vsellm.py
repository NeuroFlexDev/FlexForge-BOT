import os
from openai import OpenAI

VSELLM_API_KEY = os.getenv("VSELLM_API_KEY")
VSELLM_BASE_URL = os.getenv("VSELLM_BASE_URL", "https://api.vsellm.ru/v1")
VSELLM_MODEL = os.getenv("VSELLM_MODEL", "openai/gpt-4o")

if not VSELLM_API_KEY:
    raise ValueError("VSELLM_API_KEY is not set. Please configure it in your environment.")

client = OpenAI(
    api_key=VSELLM_API_KEY,
    base_url=VSELLM_BASE_URL,
)

__all__ = ("client", "VSELLM_MODEL")
