"""One module per website. Each exposes NAME, urls(fetcher) and parse(url, html)."""

from . import avis, hertz, lurento, sixt

SITES = {"sixt": sixt, "hertz": hertz, "avis": avis, "lurento": lurento}
