"""Helper script to authenticate Telegram session."""

import asyncio
from telethon import TelegramClient
from src.config import settings

async def main():
    print("--- Telegram Authentication Helper ---")
    
    if not settings.telegram_api_id or not settings.telegram_api_hash:
        print("Error: TELEGRAM_API_ID or TELEGRAM_API_HASH not found in .env")
        return

    session_path = str(settings.data_dir / settings.telegram_session_name)
    print(f"Session will be saved to: {session_path}")

    client = TelegramClient(
        session_path,
        int(settings.telegram_api_id),
        settings.telegram_api_hash,
    )

    await client.start()
    
    if await client.is_user_authorized():
        me = await client.get_me()
        print(f"\nSuccessfully authorized as: {me.first_name} (@{me.username or 'no_username'})")
        print("You can now run the Telegram collector.")
    else:
        print("\nAuthorization failed.")
    
    await client.disconnect()

if __name__ == "__main__":
    asyncio.run(main())
