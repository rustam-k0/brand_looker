import asyncio
import sys
from pathlib import Path

from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
from sqlalchemy import select, text

# Add project root to path so we can import src
sys.path.append(str(Path(__file__).parent.parent))

from src.storage.models import Base
from src.config import settings

async def migrate():
    # 1. Setup Source (SQLite)
    sqlite_db_path = settings.data_dir / settings.database_filename
    if not sqlite_db_path.exists():
        sqlite_db_path = Path("./brand_looker.db")
    
    if not sqlite_db_path.exists():
        print(f"Error: SQLite database not found at {sqlite_db_path}")
        return

    sqlite_url = f"sqlite+aiosqlite:///{sqlite_db_path}"
    sqlite_engine = create_async_engine(sqlite_url)
    SqliteSession = sessionmaker(sqlite_engine, class_=AsyncSession, expire_on_commit=False)

    # 2. Setup Target (PostgreSQL)
    pg_url = settings.database_url
    if not pg_url:
        print("Error: DATABASE_URL not found in environment or .env file.")
        return

    if not pg_url.startswith("postgresql+asyncpg://"):
        if pg_url.startswith("postgres://"):
            pg_url = pg_url.replace("postgres://", "postgresql+asyncpg://")
        elif pg_url.startswith("postgresql://"):
            pg_url = pg_url.replace("postgresql://", "postgresql+asyncpg://")

    print(f"Migrating from: {sqlite_url}")
    print(f"Migrating to:   {pg_url}")

    pg_engine = create_async_engine(pg_url)
    PgSession = sessionmaker(pg_engine, class_=AsyncSession, expire_on_commit=False)

    # 3. Create schema on target
    print("Dropping and creating tables on PostgreSQL...")
    async with pg_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    # Cache for valid IDs to handle orphaned FKs
    valid_ids = {} # {table_name: set(ids)}

    # 4. Copy data
    async with SqliteSession() as sqlite_session:
        async with PgSession() as pg_session:
            # Get tables in dependency order
            tables = Base.metadata.sorted_tables

            for table in tables:
                print(f"Migrating table: {table.name}...", end=" ", flush=True)
                
                # Fetch all rows from sqlite
                result = await sqlite_session.execute(table.select())
                rows = result.all()
                if not rows:
                    print("0 rows (skipped)")
                    valid_ids[table.name] = set()
                    continue
                
                # Filter data to ensure FK integrity
                filtered_data = []
                for row in rows:
                    item = dict(row._mapping)
                    is_valid = True
                    
                    # Check foreign keys
                    for fk in table.foreign_keys:
                        target_table = fk.column.table.name
                        fk_value = item.get(fk.parent.name)
                        
                        if fk_value is not None:
                            if target_table in valid_ids and fk_value not in valid_ids[target_table]:
                                is_valid = False
                                break
                    
                    if is_valid:
                        filtered_data.append(item)
                
                if not filtered_data:
                    print(f"0 rows after filtering {len(rows)} orphaned (skipped)")
                    valid_ids[table.name] = set()
                    continue
                
                # Insert into postgres
                await pg_session.execute(table.insert(), filtered_data)
                
                # Update valid_ids cache if 'id' column exists
                if 'id' in table.columns:
                    valid_ids[table.name] = {item['id'] for item in filtered_data}
                
                print(f"{len(filtered_data)} rows copied (filtered {len(rows) - len(filtered_data)} orphaned).")

            await pg_session.commit()
            print("\nData migration successful!")

            # 5. Fix PostgreSQL sequences (auto-increment)
            print("Updating PostgreSQL sequences...")
            for table in tables:
                if 'id' in table.columns:
                    seq_query = text(f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), coalesce(max(id), 1), max(id) IS NOT null) FROM {table.name};")
                    await pg_session.execute(seq_query)
            
            await pg_session.commit()
            print("Sequences updated.")

    await sqlite_engine.dispose()
    await pg_engine.dispose()

if __name__ == "__main__":
    asyncio.run(migrate())
