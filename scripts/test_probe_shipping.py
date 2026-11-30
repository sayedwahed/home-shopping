#!/usr/bin/env python3
"""Tests for scripts/probe_shipping.py (Affiliate shipping probe).

The probe imports refresh_prices, which imports db — and importing
db binds db.DB_PATH at import time. So, like the SEO and merchant
feed tests, everything runs in a worker subprocess with a fresh
interpreter (see test_seo_small_items.py): importing the probe in
this process would break test_product_video's temp-DB setup when
discovery order puts this file first.

The probe never touches the network in tests: api_call is mocked.
It verifies the method/params sent, the response parsing, and the
missing-environment exit code.

Run:  python -m unittest discover -s scripts -p "test_*.py"
Standard library only. No network, no secrets.
"""

import os
import subprocess
import sys
import tempfile
import unittest

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
THIS_FILE = os.path.abspath(__file__)
sys.path.insert(0, BASE_DIR)

METHOD = "aliexpress.affiliate.product.shipping.get"

GOOD_RESPONSE = {
    "aliexpress_affiliate_product_shipping_get_response": {
        "resp_result": {
            "result": {
                "shipping_options": [
                    {
                        "shipping_method":
                            "AliExpress Selection Standard Shipping",
                        "shipping_fee": 0.0,
                        "delivery_days_min": 8,
                        "delivery_days_max": 13,
                    },
                    {
                        "shipping_method": "DHL",
                        "shipping_fee": 12.5,
                        "delivery_days_min": 3,
                        "delivery_days_max": 5,
                    },
                ]
            }
        }
    }
}

ERROR_RESPONSE = {
    "aliexpress_affiliate_product_shipping_get_response": {
        "error_response": {"code": 15, "msg": "Invalid app key"},
    }
}


def _run_worker(scenario):
    """Run one scenario in a fresh interpreter with a temp DB path."""
    tmp = tempfile.mkdtemp(prefix="hs-probe-test-")
    env = dict(os.environ)
    env["HS_PROBE_WORKER"] = scenario
    env["STORE_DB_PATH"] = os.path.join(tmp, "store.db")
    env.pop("DATABASE_URL", None)
    env.pop("BASE_URL", None)
    if scenario == "missing_env":
        for key in list(env):
            if key.startswith("ALIEXPRESS_"):
                env.pop(key)
    proc = subprocess.run(
        [sys.executable, THIS_FILE],
        env=env, capture_output=True, text=True, timeout=180)
    return proc


class TestProbeShipping(unittest.TestCase):
    def _assert_worker(self, scenario):
        proc = _run_worker(scenario)
        self.assertEqual(
            proc.returncode, 0,
            "worker %s failed:\nSTDOUT:\n%s\nSTDERR:\n%s"
            % (scenario, proc.stdout, proc.stderr))
        self.assertIn("PASS %s" % scenario, proc.stdout)

    def test_fetch_params(self):
        self._assert_worker("fetch_params")

    def test_summarize(self):
        self._assert_worker("summarize")

    def test_missing_env(self):
        self._assert_worker("missing_env")


# ---------------------------------------------------------------------------
# Worker: runs in the subprocess (HS_PROBE_WORKER=<scenario>).
# ---------------------------------------------------------------------------

def _worker_fetch_params():
    sys.path.insert(0, BASE_DIR)
    sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))
    from unittest import mock
    import probe_shipping as probe_mod
    with mock.patch("refresh_prices.api_call",
                    return_value=GOOD_RESPONSE) as fake:
        probe_mod.fetch_shipping(
            "2261799821639032", 3.01, "US", "KEY", "SECRET", "TRACK")
    assert fake.call_count == 1, fake.call_count
    method, biz, key, secret = fake.call_args.args
    assert method == METHOD, method
    assert biz["product_id"] == "2261799821639032", biz
    assert biz["target_sale_price"] == 3.01, biz
    assert biz["ship_to_country"] == "US", biz
    assert biz["target_currency"] == "USD", biz
    assert biz["tracking_id"] == "TRACK", biz
    assert (key, secret) == ("KEY", "SECRET"), (key, secret)


def _worker_summarize():
    sys.path.insert(0, BASE_DIR)
    sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))
    import probe_shipping as probe_mod
    options, error = probe_mod.summarize(GOOD_RESPONSE)
    assert error is None, error
    assert len(options) == 2, options
    assert options[0]["fee"] == 0.0, options[0]
    assert options[0]["days_min"] == 8, options[0]
    assert options[0]["days_max"] == 13, options[0]
    assert options[1]["method"] == "DHL", options[1]
    options, error = probe_mod.summarize(ERROR_RESPONSE)
    assert options == [] and "Invalid app key" in error, (options, error)
    options, error = probe_mod.summarize({})
    assert options == [] and error is None, (options, error)


def _worker_missing_env():
    sys.path.insert(0, BASE_DIR)
    sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))
    import probe_shipping as probe_mod
    assert probe_mod.main([]) == 2, "main should exit 2 without env"


_WORKERS = {
    "fetch_params": _worker_fetch_params,
    "summarize": _worker_summarize,
    "missing_env": _worker_missing_env,
}


def _worker_main(scenario):
    sys.path.insert(0, BASE_DIR)
    sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))
    _WORKERS[scenario]()
    print("PASS %s" % scenario)


if os.environ.get("HS_PROBE_WORKER"):
    _worker_main(os.environ["HS_PROBE_WORKER"])
    raise SystemExit(0)


if __name__ == "__main__":
    unittest.main()
