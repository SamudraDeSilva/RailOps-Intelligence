"""Early configuration; shell environment wins over the private root .env."""
import os
from pathlib import Path
from dotenv import load_dotenv, dotenv_values
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parent.parent


def load_config():
    path = ROOT / '.env'
    # Desktop launchers deliberately use the saved configuration, not stale
    # exported values left over from an earlier migration session.
    if os.getenv('OI_DESKTOP_SAVED_DATABASE') == '1':
        values = dotenv_values(path, interpolate=False)
        os.environ['OI_DATABASE_MODE'] = values.get('OI_DATABASE_MODE') or ('postgresql' if values.get('DATABASE_URL') else 'sqlite')
        if values.get('DATABASE_URL'):
            os.environ['DATABASE_URL'] = values['DATABASE_URL']
        else:
            os.environ.pop('DATABASE_URL', None)
    load_dotenv(path, override=False, interpolate=False)


def normalized_url(value):
    value = value.strip()
    if value.startswith('postgres://'):
        value = 'postgresql://' + value[len('postgres://'):]
    if value.startswith('postgresql://'):
        value = 'postgresql+psycopg://' + value[len('postgresql://'):]
    return value


def database_url(data_dir):
    mode = os.getenv('OI_DATABASE_MODE', '').strip().lower()
    value = os.getenv('DATABASE_URL', '').strip()
    if mode not in ('', 'sqlite', 'postgresql'):
        raise RuntimeError('OI_DATABASE_MODE must be sqlite or postgresql.')
    if mode == 'sqlite':
        return f'sqlite:///{data_dir / "web_pilot.db"}'
    if mode == 'postgresql' and not value:
        raise RuntimeError('PostgreSQL mode requires DATABASE_URL; refusing SQLite fallback.')
    url = normalized_url(value) if value else f'sqlite:///{data_dir / "web_pilot.db"}'
    try:
        parsed = make_url(url)
    except Exception:
        raise RuntimeError('Invalid DATABASE_URL; check private configuration.') from None
    if parsed.drivername not in ('sqlite', 'sqlite+pysqlite', 'postgresql+psycopg'):
        raise RuntimeError('Use SQLite or PostgreSQL with the psycopg driver.')
    if mode == 'postgresql' and parsed.get_backend_name() != 'postgresql':
        raise RuntimeError('PostgreSQL mode requires a PostgreSQL connection URL.')
    return url
