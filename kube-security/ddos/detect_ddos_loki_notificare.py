#!/usr/bin/env python3
import argparse, time, requests, re, subprocess
from collections import Counter

MAX_LIMIT = 4500
IP_JSON_RE = re.compile(r'"client_ip":"(\d{1,3}(?:\.\d{1,3}){3})"')

def send_discord_message(webhook_url, message):
    """Trimite notificare pe Discord webhook."""
    if not webhook_url:
        return
    try:
        payload = {"content": message}
        r = requests.post(webhook_url, json=payload, timeout=10)
        if r.status_code >= 300:
            print(f"⚠️ Discord webhook error {r.status_code}: {r.text}")
    except Exception as e:
        print("⚠️ Discord notification failed:", e)

def epoch_nanos(ts=None):
    return int((ts or time.time()) * 1e9)

def query_loki(loki_url, loki_ns, start_ns, end_ns, host_filter, limit=MAX_LIMIT):
    # 🔹 Include doar logurile pentru site-ul specific
    q = '{namespace="%s"} |= "client_ip" |= "%s"' % (loki_ns, host_filter)
    params = {
        "query": q,
        "start": str(start_ns),
        "end": str(end_ns),
        "limit": str(limit),
        "direction": "BACKWARD"
    }
    url = loki_url.rstrip("/") + "/loki/api/v1/query_range"
    resp = requests.get(url, params=params, timeout=30)
    resp.raise_for_status()
    return resp.json()

def extract_ips_from_streams(loki_json):
    cnt = Counter()
    for stream in loki_json.get("data", {}).get("result", []):
        for _, line in stream.get("values", []):
            for ip in IP_JSON_RE.findall(line):
                cnt[ip] += 1
    return cnt

def build_policy_yaml(ip, selector_namespace):
    name = "block-" + ip.replace(".", "-")
    return f"""apiVersion: crd.projectcalico.org/v1
kind: GlobalNetworkPolicy
metadata:
  name: {name}
spec:
  selector: projectcalico.org/namespace == "{selector_namespace}"
  types:
    - Ingress
  ingress:
    - action: Deny
      source:
        nets:
          - {ip}/32
    - action: Allow
"""

def apply_policy(yaml_text):
    p = subprocess.run(["kubectl", "apply", "-f", "-"],
                       input=yaml_text.encode("utf-8"),
                       capture_output=True,
                       timeout=15)
    return p.returncode, p.stdout.decode(), p.stderr.decode()

def main():
    ap = argparse.ArgumentParser(description="Detector DDoS pe baza logurilor Loki + Calico blocklist")
    ap.add_argument("--loki-url", default="http://localhost:3100", help="URL-ul serverului Loki")
    ap.add_argument("--loki-namespace", default="ingress-nginx", help="Namespace-ul în care rulează ingress-ul")
    ap.add_argument("--duration", type=int, default=120, help="Durata (secunde) pentru fereastra de analiză")
    ap.add_argument("--threshold", type=int, default=50, help="Numărul minim de cereri/IP pentru a fi considerat suspect")
    ap.add_argument("--selector-namespace", default="ingress-nginx", help="Namespace selector pentru Calico policy")
    ap.add_argument("--filter-host", default="cosmin-concedii.bench.az.am-isd.com", help="Host-ul de filtrat din logurile Loki")
    ap.add_argument("--apply", action="store_true", help="Aplică politica Calico automat")
    ap.add_argument("--discord-webhook", default=None, help="Webhook Discord pentru notificări")
    ap.add_argument("--dry-run", action="store_true", help="Simulare fără aplicare efectivă")
    ap.add_argument("--top", type=int, default=5, help="Număr maxim de IP-uri afișate în top")
    args = ap.parse_args()

    start_ns, end_ns = epoch_nanos(time.time() - args.duration), epoch_nanos()
    print(f"🔍 Querying Loki {args.loki_url}")
    print(f"   Namespace = {args.loki_namespace}")
    print(f"   Host filter = {args.filter_host}")
    print(f"   Window = {args.duration}s")

    try:
        j = query_loki(args.loki_url, args.loki_namespace, start_ns, end_ns, args.filter_host)
    except Exception as e:
        msg = f"❌ Eroare la interogarea Loki: {e}"
        print(msg)
        send_discord_message(args.discord_webhook, msg)
        return 2

    counts = extract_ips_from_streams(j)
    if not counts:
        print("✅ Niciun IP detectat în loguri pentru acel interval.")
        return 0

    offenders = [ip for ip, c in counts.items() if c >= args.threshold]
    if not offenders:
        print(f"✅ Niciun IP peste pragul {args.threshold}.")
        return 0

    print(f"🚫 IP-uri suspecte (peste {args.threshold} cereri): {offenders}")
    send_discord_message(args.discord_webhook, f"🚫 IP-uri blocate pe {args.filter_host}: {', '.join(offenders)}")

    for ip in offenders:
        yaml_text = build_policy_yaml(ip, args.selector_namespace)
        print("\n--- POLICY ---\n", yaml_text)
        if args.apply and not args.dry_run:
            rc, out, err = apply_policy(yaml_text)
            print(f"kubectl rc={rc}")
            if rc == 0:
                send_discord_message(args.discord_webhook, f"✅ Blocare reușită pentru {ip}")
            else:
                send_discord_message(args.discord_webhook, f"❌ Eroare la blocarea {ip}: {err}")

if __name__ == "__main__":
    main()
