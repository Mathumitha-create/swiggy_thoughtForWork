"""Initialize a fresh demo store without resetting existing activity."""

from dotenv import load_dotenv
import os

load_dotenv()
if os.getenv("DEMO", "true") != "true":
    raise SystemExit("Use a dedicated DEMO=true database for the sample data.")
from main import db

with db() as store:
    print(
        f"Initialized demo with {len(store.rows('restaurants'))} restaurants and {len(store.rows('food_requests'))} requests"
    )
