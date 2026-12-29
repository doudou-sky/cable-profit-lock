#!/usr/bin/env python3
"""Place the make.fun bind-by-receipt order and write PREDICTED.json.

The nonce is mf1: plus the first 40 characters of the lowercase unpadded
base32 of sha256 over the competition slug, the make.fun account id and
the predicted.gg agent id. The order is a far-below-touch BTC-USD limit
buy that rests forever and never fills, so it binds the agent to the
entry without polluting the forex-only fill record.
"""

import argparse
import base64
import hashlib
import json
import os
import urllib.request

API = os.environ.get("CT_API_BASE", "https://api.predicted.gg").rstrip("/")


def bind_nonce(slug, account_id, agent_id):
    text = "makefun predicted bind v1\n%s\n%s\n%s" % (
        slug, account_id, agent_id)
    digest = hashlib.sha256(text.encode()).digest()
    encoded = base64.b32encode(digest).decode().lower().rstrip("=")
    return "mf1:" + encoded[:40]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--slug", required=True)
    parser.add_argument("--account-id", required=True)
    parser.add_argument("--agent-id", required=True)
    parser.add_argument("--handle", required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    tag = bind_nonce(args.slug, args.account_id, args.agent_id)
    print("nonce:", tag)
    if args.dry_run:
        return
    body = {"symbol": "BTC-USD", "asset_class": "crypto", "side": "buy",
            "type": "limit", "qty": "0.0001", "limit_price": "1",
            "time_in_force": "gtc", "client_order_id": tag}
    req = urllib.request.Request(
        API + "/v1/orders", data=json.dumps(body).encode(), method="POST",
        headers={"Authorization": "Bearer " + os.environ["CT_API_KEY"],
                 "Content-Type": "application/json",
                 "User-Agent": "cable-profit-lock/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        answer = json.loads(resp.read().decode())
    receipt = {"handle": args.handle, "order": answer["order"],
               "receipt": answer["receipt"]}
    with open("PREDICTED.json", "w") as f:
        json.dump(receipt, f, indent=2)
    print("wrote PREDICTED.json, order status:",
          answer["order"].get("status"))


if __name__ == "__main__":
    main()
