"""One GFW request to check the token still works. Prints no token. Usage: python check_gfw_token.py"""
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from hyperion import gfw  # noqa: E402

IMO = "9321172"  # any merchant vessel IMO; this lookup is a single vessel search


async def main():
    client = gfw.client_from_env()
    gfw.LIMITS["max_consecutive_rate_limits"] = 1
    try:
        res = await gfw._with_retry(lambda: client.vessels.search_vessels(where=f"imo = '{IMO}'", limit=1), tries=1)
        print(f"Token works: GFW answered the vessel search ({len(gfw._dump(res.data()))} record(s) returned).")
    except gfw.GFWStop as stop:
        print(f"Do not run the pipeline: {stop}")
    except Exception as exc:
        code = gfw._status(exc)
        print(f"GFW request failed ({type(exc).__name__}{', HTTP ' + str(code) if code else ''}): {str(exc)[:200]}")

asyncio.run(main())
