from django.apps import AppConfig


def _enable_sqlite_wal(sender, connection, **kwargs):
    if getattr(connection, 'vendor', None) != 'sqlite':
        return
    db_name = str(connection.settings_dict.get('NAME', '') or '')
    if not db_name or ':memory:' in db_name or db_name.startswith('file:memorydb'):
        return
    try:
        with connection.cursor() as cursor:
            cursor.execute('PRAGMA journal_mode=WAL;')
            cursor.execute('PRAGMA synchronous=NORMAL;')
            cursor.execute('PRAGMA busy_timeout=25000;')
            cursor.execute('PRAGMA temp_store=MEMORY;')
            cursor.execute('PRAGMA cache_size=-16000;')
    except Exception:
        pass


class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'core'
    verbose_name = 'ระบบจัดการเรียนการสอน COMSC4 โรงเรียนเทพศิรินทร์'

    def ready(self):
        from django.db.backends.signals import connection_created
        connection_created.connect(_enable_sqlite_wal)
        from .context_processors import register_context_cache_signals
        register_context_cache_signals()
