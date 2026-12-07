"""Xuất dữ liệu nghiên cứu: một tệp cho mỗi tài khoản + bộ dữ liệu rộng cho SPSS."""
import csv, io, json, zipfile

import db

K = ["content", "organization", "vocabulary", "language_use", "mechanics"]


def f2(x):
    return None if x is None else round(float(x), 2)


def summary_row(u, s):
    m = s.get("m") or {}
    t = m.get("t") or [0, 0, 0]
    ts = sum(t) or 1
    f = m.get("f") or {}
    a, b, po, dr = s.get("d1") or {}, s.get("d2") or {}, s.get("post") or {}, s.get("drafts") or []
    A, B = (dr[0] if dr else None), (dr[-1] if len(dr) > 1 else None)
    o = {"participant": u, "consent": 1 if s.get("consent") else 0, "complete": 1 if po else 0,
         "d1_W_net": a.get("W_net"), "d2_W_net": b.get("W_net"), "dW_revision": b.get("dW_revision"),
         "d1_T_active_s": a.get("T_active_s"), "d1_WPM_norm": a.get("WPM_norm"),
         "pctT_plan": f2(t[0] / ts * 100), "pctT_draft": f2(t[1] / ts * 100), "pctT_review": f2(t[2] / ts * 100),
         "F_socratic": f.get("soc"), "F_microhint": f.get("micro"), "F_5D": f.get("d5"),
         "F_hint": sum(f.get(k, 0) for k in ("soc", "micro", "d5")),
         "d1_N_paste_ext": a.get("N_paste_ext"), "d1_R_paste": a.get("R_paste"), "d2_N_paste_ext": b.get("N_paste_ext"), "d2_R_paste": b.get("R_paste"),
         "SUS": po.get("sus_score"), "PCF_mean": f2(po.get("pcf_mean")), "PSS_mean": f2(po.get("pss_mean")), "FCU_mean": f2(po.get("fcu_mean"))}
    for g in ("sus", "pcf", "pss", "fcu"):
        o.update(po.get(g) or {})
    o["PT1"], o["PT2"] = po.get("PT1"), po.get("PT2")
    for k in K:
        o["ai_d1_" + k] = (A or {}).get("scores", {}).get(k)
        o["ai_d2_" + k] = (B or {}).get("scores", {}).get(k)
    o["ai_d1_total"], o["ai_d2_total"] = (A or {}).get("total"), (B or {}).get("total")
    o["ai_delta"] = B["total"] - A["total"] if A and B else None
    return o


def to_csv(rows):
    cols = list(dict.fromkeys(c for r in rows for c in r))
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow({k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v) for k, v in r.items()})
    return "\ufeff" + buf.getvalue()


def events_rows(evs):
    return [{"ts": e["ts"], "participant": e["username"], "session": e["session"], "event": e["event"],
             "payload": json.dumps(e["payload"], ensure_ascii=False)} for e in evs]


def drafts_rows(states):
    return [{"participant": u, "draft": d, "words": s[d].get("W_net"), "text": s[d].get("text")}
            for u, s in states.items() for d in ("d1", "d2") if s.get(d)]


def user_bundle(u):
    """Tệp JSON đầy đủ của một tài khoản (trạng thái + số liệu tổng hợp + toàn bộ nhật ký)."""
    s = db.load_state(u)
    return json.dumps({"participant": u, "summary": summary_row(u, s), "state": s, "events": db.events(u)}, ensure_ascii=False, indent=2)


def all_zip():
    states, evs = db.all_states(), db.events()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for u in sorted(states):
            z.writestr(f"per_account/{u}.json", json.dumps({"participant": u, "summary": summary_row(u, states[u]), "state": states[u],
                                                            "events": [e for e in evs if e["username"] == u]}, ensure_ascii=False, indent=2))
        z.writestr("research_wide.csv", to_csv([summary_row(u, s) for u, s in sorted(states.items())]))
        z.writestr("events_all.csv", to_csv(events_rows(evs)))
        z.writestr("drafts.csv", to_csv(drafts_rows(states)))
    return buf.getvalue()
