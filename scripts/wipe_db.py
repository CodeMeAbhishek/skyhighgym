"""Drop all tables in the public schema and re-create via migrate."""
import os, sys
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'gym_manager.settings')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import django
django.setup()

import psycopg2
from django.conf import settings

db = settings.DATABASES['default']
dsn = db.get('OPTIONS', {}).get('dsn') or os.environ.get('DATABASE_URL')
if not dsn:
    host = db['HOST']; port = db['PORT']; name = db['NAME']
    user = db['USER']; pw = db['PASSWORD']
    dsn = f"host={host} port={port} dbname={name} user={user} password={pw} sslmode=require"

conn = psycopg2.connect(dsn)
conn.autocommit = True
cur = conn.cursor()

cur.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'")
tables = [r[0] for r in cur.fetchall()]
if tables:
    cur.execute('DROP TABLE IF EXISTS ' + ', '.join(f'"{t}"' for t in tables) + ' CASCADE')
    print(f'Dropped {len(tables)} tables: {", ".join(tables[:5])}{"..." if len(tables)>5 else ""}')
else:
    print('No tables to drop.')

conn.close()
print('Done. Run migrate next.')
