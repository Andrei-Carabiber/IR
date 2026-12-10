"""Where Solr lives. Override with the SOLR_URL environment variable."""

import os

SOLR_URL = os.environ.get("SOLR_URL", "http://localhost:8983/solr")
CORE = os.environ.get("SOLR_CORE", "vehicles")
CORE_URL = f"{SOLR_URL}/{CORE}"
