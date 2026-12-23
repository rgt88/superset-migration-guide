# CONTOH. Semua nilai rahasia dibaca dari lingkungan (.env), jangan ditulis di sini.
import os

SECRET_KEY = os.environ["SUPERSET_SECRET_KEY"]
if SECRET_KEY.startswith("GANTI"):
    raise RuntimeError("SUPERSET_SECRET_KEY belum diisi")

SQLALCHEMY_DATABASE_URI = (
    f"postgresql+psycopg2://<USER_DB>:{os.environ['DB_PASSWORD']}"
    "@host.docker.internal:5432/<NAMA_DB>"
)

# Kolam koneksi ke database metadata. Bawaan: ukuran 5 dan overflow 10 per proses.
SQLALCHEMY_ENGINE_OPTIONS = {
    "pool_pre_ping": True,
    "pool_recycle": 1800,
    "max_overflow": 15,
    "pool_timeout": 60,
}
PERMANENT_SESSION_LIFETIME = 3600

CACHE_CONFIG = {
    "CACHE_TYPE": "RedisCache",
    "CACHE_DEFAULT_TIMEOUT": 300,
    "CACHE_KEY_PREFIX": "superset_",
    "CACHE_REDIS_URL": "redis://redis:6379/0",
}

FEATURE_FLAGS = {
    "DASHBOARD_RBAC": True,     # role mana boleh melihat dashboard mana
}

# --- Login (lihat bagian 8) ---
from flask_appbuilder.security.manager import AUTH_DB
AUTH_TYPE = AUTH_DB
AUTH_LDAP_SERVER = "ldap://<AD_HOST>:389"
AUTH_LDAP_USE_TLS = True              # StartTLS
AUTH_LDAP_TLS_DEMAND = True
AUTH_LDAP_TLS_CACERTFILE = "/app/superset_home/ldap-ca.crt"
AUTH_LDAP_SEARCH = "<BASE_DN_PENCARIAN>"
AUTH_LDAP_UID_FIELD = "sAMAccountName"
AUTH_LDAP_APPEND_DOMAIN = "<DOMAIN_AD>"
AUTH_LDAP_FIRSTNAME_FIELD = "givenName"
AUTH_LDAP_LASTNAME_FIELD = "sn"
AUTH_LDAP_EMAIL_FIELD = "mail"
AUTH_USER_REGISTRATION = True
AUTH_USER_REGISTRATION_ROLE = "PENDING"   # role kosong, admin memberi role manual
