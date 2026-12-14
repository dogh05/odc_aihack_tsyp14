"""CX Pulse AI agent: Amazon Nova Lite on Bedrock (eu-north-1, workspace role) + tools over the Store.

The model only sees what the tools return: numbers computed by our pipeline, each with its source.
The system prompt forbids answering without a tool result, so every figure is traceable.
"""
import json
import re

import boto3

from store import clean

MODEL = "amazon.nova-lite-v1:0"
SYSTEM = (
    "Tu es l'agent CX Pulse d'Orange Tunisie (équipes service client, réseau, marketing). "
    "Réponds UNIQUEMENT avec les chiffres renvoyés par les outils et cite toujours leur source (outil + fichier). "
    "Si les outils ne donnent pas la réponse, dis-le. N'invente jamais un chiffre. "
    "Les clients et sites sont des jetons pseudonymisés (MSI_…, Zxx_####) : ne tente jamais de les ré-identifier. "
    "Une association n'est pas une causalité ; une prévision n'est jamais certaine. "
    "Réponds dans la langue de l'utilisateur. FORMAT (Markdown) : une phrase de réponse directe en premier, "
    "puis l'essentiel en puces courtes avec les chiffres en **gras** ; un petit tableau Markdown quand tu compares "
    "plusieurs sites, gouvernorats ou clients (5 lignes max) ; écris les jetons tels quels (MSI_…, Zxx_####) ; "
    "termine par une ligne « _Source : …_ ». Pas de préambule, pas de balises <thinking>. "
    "Tout à la fin, sur une ligne séparée, propose 2 ou 3 questions de suivi utiles sous la forme exacte : "
    "SUIVI: question 1 | question 2 | question 3"
)
_THINK = re.compile(r"<thinking>.*?</thinking>", re.S | re.I)


def tidy(text):
    """Removes hidden reasoning tags and extracts the follow-up questions line."""
    text = _THINK.sub("", text or "").strip()
    follow = []
    m = re.search(r"^\s*(?:\*\*)?SUIVI(?:\*\*)?\s*:\s*(.+)$", text, re.M | re.I)
    if m:
        follow = [q.strip(" -*_") for q in m.group(1).split("|") if q.strip(" -*_")][:3]
        text = (text[:m.start()] + text[m.end():]).strip()
    return text, follow
TOOLS = [
    ("national_summary", "Vue nationale : scores par usage, part de clients sous 65, KPI prédictifs, plan d'action.",
     {"product": "Mobile | Maxbox | all", "segment": "PREPAYE | HYBRIDE | POSTPAYE | MAXBOX | all"}),
    ("governorate", "Un gouvernorat : clients évalués/impactés, usages, sites les plus dégradés, villes.",
     {"name": "nom du gouvernorat, ex. Tunis, Sfax, Kasserine", "usage": "all | voix | data | streaming"}),
    ("site", "Un site (Zxx_####) : score réseau 30 j, récurrence, cause probable, clients concernés.",
     {"site_code": "code site"}),
    ("customer", "Un client (MSI_…) : score QoE et ses facteurs, risque de churn, motif probable de contact, action.",
     {"msisdn": "jeton client"}),
    ("top_customers", "Clients à traiter en premier (priorité M10), filtrables.",
     {"n": "nombre (max 50)", "gov": "gouvernorat ou vide", "product": "Mobile | Maxbox | all"}),
    ("top_sites", "Sites à réparer en premier, avec action proposée.", {"n": "nombre (max 50)", "gov": "gouvernorat ou vide"}),
    ("irritants", "Motifs de contact (familles, top motifs), contacts pour 1000 clients, impact QoE → churn.",
     {"gov": "gouvernorat ou vide", "product": "Mobile | Maxbox | all"}),
    ("model_performance", "Performance publiée de chaque modèle sur sa période de test.", {}),
]


class Agent:
    def __init__(self, store, region="eu-north-1"):
        self.st = store
        self.client = boto3.client("bedrock-runtime", region_name=region)

    def _gov(self, name):
        if not name:
            return None
        names = {g.lower(): g for g in self.st.c["gov"].dropna().unique()}
        return names.get(str(name).lower(), name)

    def national_summary(self, product="all", segment="all"):
        e = self.st.executive(product or "all", segment or "all")
        return {"cards": e["cards"], "kpis": e["kpis"], "plan": e["plan"][:5],
                "source": "executive view (customers.csv, qos_sites.csv, metrics.json)"}

    def governorate(self, name, usage="all"):
        z = self.st.zone(self._gov(name), usage=usage or "all")
        z["sites"] = z["sites"][:8]
        z["villes"] = z["villes"][:8]
        z.pop("trend", None)
        z["source"] = "zone view (customers.csv, qos_sites.csv)"
        return z

    def site(self, site_code):
        r = self.st.site(site_code)
        if "customers" in r:
            r["customers"] = r["customers"][:10]
        r["source"] = "sites.csv + customers.csv"
        return r

    def customer(self, msisdn):
        r = self.st.customer(msisdn)
        r["source"] = "customers.csv (T1 churn, T2 typology, T3 QoE notes)"
        return r

    def top_customers(self, n=10, gov=None, product="all"):
        r = self.st.actions(product or "all", "all", self._gov(gov), n=min(int(n or 10), 50))
        return {"customers": r["customers"], "rule": r["rule_customers"], "source": "customers.csv"}

    def top_sites(self, n=10, gov=None):
        r = self.st.actions("all", "all", self._gov(gov), n=min(int(n or 10), 50))
        cols = ["site_code", "gov", "ville", "impacted", "score_30d", "recurrence_4w", "probable_cause",
                "fix_priority", "action"]
        return {"sites": [{k: s.get(k) for k in cols} for s in r["sites"]], "rule": r["rule_sites"],
                "source": "sites.csv (qos_network.py) + customers.csv"}

    def irritants(self, gov=None, product="all"):
        return self.st.irritants(product or "all", "all", self._gov(gov))

    def model_performance(self):
        return {"metrics": self.st.metrics, "source": "models/metrics.json"}

    def ask(self, history, question, max_rounds=6):
        # Bedrock: the conversation must start with "user" and alternate user / assistant
        msgs = []
        for h in history[-8:]:
            role, text = h.get("role"), str(h.get("text") or "").strip()
            if role not in ("user", "assistant") or not text:
                continue
            if msgs and msgs[-1]["role"] == role:
                msgs[-1]["content"][0]["text"] += "\n" + text
            else:
                msgs.append({"role": role, "content": [{"text": text[:4000]}]})
        while msgs and msgs[0]["role"] != "user":
            msgs.pop(0)
        if msgs and msgs[-1]["role"] == "user":
            msgs.pop()
        msgs.append({"role": "user", "content": [{"text": question}]})
        cfg = {"tools": [{"toolSpec": {"name": n, "description": d, "inputSchema": {"json": {
            "type": "object", "properties": {k: {"type": "integer" if k == "n" else "string", "description": v}
                                             for k, v in p.items()}}}}} for n, d, p in TOOLS]}
        calls = []
        for _ in range(max_rounds):
            out = self.client.converse(modelId=MODEL, messages=msgs, system=[{"text": SYSTEM}], toolConfig=cfg,
                                       inferenceConfig={"maxTokens": 900, "temperature": 0})["output"]["message"]
            msgs.append(out)
            uses = [b["toolUse"] for b in out["content"] if "toolUse" in b]
            if not uses:
                answer, follow = tidy("".join(b.get("text", "") for b in out["content"]))
                return {"answer": answer or "Je n'ai pas de réponse chiffrée à cette question.", "tools": calls,
                        "followups": follow}
            res = []
            for u in uses:
                args = {k: v for k, v in (u.get("input") or {}).items() if v not in ("", None)}
                try:
                    r = getattr(self, u["name"])(**args)
                except Exception as e:  # the model sees the error and can retry
                    r = {"error": str(e)}
                calls.append({"tool": u["name"], "input": args})
                res.append({"toolResult": {"toolUseId": u["toolUseId"],
                                           "content": [{"json": json.loads(json.dumps(clean(r), default=str))}]}})
            msgs.append({"role": "user", "content": res})
        return {"answer": "Analyse trop longue, reformulez la question.", "tools": calls, "followups": []}
