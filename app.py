import difflib, hashlib, hmac, html, json, os, re, secrets, time, uuid
from pathlib import Path

import plotly.graph_objects as go
import requests
import streamlit as st
import streamlit.components.v1 as components

import db, export, items as I, prompts as P

st.set_page_config(page_title="HUFLIT Writing Studio", page_icon="✍️", layout="wide")
S = st.session_state
STEPS = ["1. Lập kế hoạch", "2. Viết nháp", "3. Rà soát"]
BUD = [10, 30, 10]
LABELS = {"content": "Content", "organization": "Organization", "vocabulary": "Vocabulary", "language_use": "Language Use", "mechanics": "Mechanics"}
GENRES = ["argumentative", "opinion", "cause-effect", "compare-contrast", "descriptive"]
PERSIST = ["consent", "topic", "audience", "purpose", "genre", "target", "goals", "outline", "mode", "chat", "draft", "drafts", "m",
           "d1", "d2", "d2draft", "post", "done", "step", "pause_sec"]
_editor = components.declare_component("essay_editor", path=str(Path(__file__).parent / "editor"))
st.markdown("<style>mark{background:#FBD9D2;border-bottom:2px solid #B3412F}ins{background:#DDF2E6;text-decoration:none}del{background:#FBE9E5;color:#B3412F}"
            ".box{white-space:pre-wrap;font:16px/1.8 Georgia,serif;max-height:320px;overflow:auto;border:1px solid #D6DFDC;border-radius:6px;padding:.7rem}</style>",
            unsafe_allow_html=True)


def cfg(k, d=""):
    try:
        return st.secrets[k]
    except Exception:
        return os.environ.get(k, d)


def new_m():
    return {"t": [0, 0, 0], "f": {"soc": 0, "micro": 0, "d5": 0}, "d1": {"tot": 0, "pau": 0},
            "p": [{"n": 0, "c": 0, "ni": 0}, {"n": 0, "c": 0, "ni": 0}], "first": None}


for k, v in dict(auth=None, role=None, sid="", step=STEPS[0], prev=None, consent=0, topic="", audience="", purpose="", genre=GENRES[0],
                 target=300, goals=[], outline="", mode="generate", chat=[], draft="", hint="", last_idle=0, pause_sec=15, drafts=[],
                 d1=None, d2=None, d2draft="", post=None, done=False, flash="", last_run=0.0, saved_h="", bundle=None).items():
    S.setdefault(k, v)
S.setdefault("m", new_m())
for k in ("topic", "audience", "purpose", "genre", "target", "outline", "mode", "pause_sec"):
    S[k] = S[k]  # giữ giá trị widget khi chuyển bước


def log(event, **payload):
    if S.role == "student":
        try:
            db.add_event(S.auth, S.sid, event, payload)
        except Exception:
            pass


def persist():
    if S.role != "student":
        return
    data = json.dumps({k: S[k] for k in PERSIST}, ensure_ascii=False, default=str)
    h = hashlib.md5(data.encode()).hexdigest()
    if h != S.saved_h:
        db.save_state(S.auth, data)
        S.saved_h = h


def llm(model, messages, temperature=0.7, as_json=False, max_tokens=600):
    key = cfg("OPENROUTER_API_KEY")
    if not key:
        raise RuntimeError("Thiếu OPENROUTER_API_KEY trong Secrets.")
    body = {"model": model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
    if as_json:
        body["response_format"] = {"type": "json_object"}
    r = requests.post("https://openrouter.ai/api/v1/chat/completions", json=body, timeout=60, headers={
        "Authorization": f"Bearer {key}", "HTTP-Referer": cfg("APP_URL", "https://streamlit.app"), "X-Title": "HUFLIT Academic Writing Assistant"})
    if r.status_code == 429:
        raise RuntimeError("Hệ thống AI đang quá tải hoặc hết lượt. Hãy đợi khoảng 1 phút rồi thử lại.")
    d = r.json()
    if not r.ok:
        raise RuntimeError(d.get("error", {}).get("message", f"OpenRouter lỗi {r.status_code}"))
    return (d["choices"][0]["message"]["content"] or "").strip()


def guarded(reply, endpoint):
    g = P.guard_reply(reply)
    if g["blocked"]:
        log("guardrail_blocked", endpoint=endpoint)
    return g["text"]


def ctx_block():
    g = "\n".join(f"- [{x['type']}] {x['text'][:200]}" for x in S.goals) or "(chưa có)"
    return (f"STUDENT CONTEXT\nTopic/prompt: {S.topic[:400] or '(chưa nêu)'}\nAudience: {S.audience[:200] or '(chưa nêu)'}\nPurpose: {S.purpose[:200] or '(chưa nêu)'}\n"
            f"Genre: {S.genre}\nTarget length: {int(S.target)} words\nIdea notes / outline:\n{S.outline[:1500] or '(trống)'}\nGoals set by the student:\n{g}")


def go_step(i):
    S.step = STEPS[i]


# ======================= ĐĂNG NHẬP =======================
def do_login(u, role):
    S.auth, S.role, S.sid = u, role, uuid.uuid4().hex[:12]
    if role == "student":
        for k, v in db.load_state(u).items():
            if k in PERSIST:
                S[k] = v
        log("login")


if not S.auth:
    st.title("HUFLIT Writing Studio")
    with st.form("login"):
        u = st.text_input("Tên đăng nhập (mã tham gia, ví dụ SV01)").strip().upper()
        pw = st.text_input("Mật khẩu", type="password")
        if st.form_submit_button("Đăng nhập", type="primary"):
            ap = cfg("ADMIN_PASSWORD")
            if u == "ADMIN" and ap and hmac.compare_digest(pw, ap):
                do_login("ADMIN", "admin"); st.rerun()
            elif u != "ADMIN" and u and db.check_user(u, pw):
                do_login(u, "student"); st.rerun()
            else:
                st.error("Sai tên đăng nhập hoặc mật khẩu.")
    st.caption("Tài khoản do nhà nghiên cứu cấp. Mỗi tài khoản có nhật ký và dữ liệu riêng.")
    st.stop()


# ======================= QUẢN TRỊ =======================
def admin_view():
    st.title("Quản trị nghiên cứu")
    t1, t2, t3 = st.tabs(["Tài khoản", "Dữ liệu và xuất tệp", "Từng tài khoản"])
    with t1:
        st.subheader("Tạo tài khoản hàng loạt")
        c1, c2, c3 = st.columns(3)
        prefix = c1.text_input("Tiền tố", "SV").strip().upper()
        n = c2.number_input("Số tài khoản", 1, 200, 40)
        start = c3.number_input("Bắt đầu từ số", 1, 999, 1)
        if st.button("Tạo tài khoản"):
            rows = []
            for i in range(int(start), int(start) + int(n)):
                u, pw = f"{prefix}{i:02d}", "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(7))
                if db.create_user(u, pw):
                    rows.append({"username": u, "password": pw})
            S.new_accounts = rows
        if S.get("new_accounts"):
            st.warning("Mật khẩu chỉ hiện một lần. Hãy tải về và phát cho sinh viên.")
            st.dataframe(S.new_accounts, use_container_width=True)
            st.download_button("Tải danh sách tài khoản (CSV)", export.to_csv(S.new_accounts), "accounts.csv")
        st.subheader("Đặt lại mật khẩu")
        users = db.list_users()
        a, b = st.columns(2)
        who = a.selectbox("Tài khoản", users) if users else None
        newpw = b.text_input("Mật khẩu mới")
        if st.button("Đặt lại") and who and len(newpw) >= 4:
            db.set_password(who, newpw); st.success(f"Đã đặt lại mật khẩu cho {who}.")
        st.caption(f"Tổng số tài khoản: {len(users)}")
    with t2:
        states = db.all_states()
        rows = [export.summary_row(u, s) for u, s in sorted(states.items())]
        st.dataframe(rows, use_container_width=True)
        st.download_button("Bộ dữ liệu SPSS (CSV, mỗi sinh viên một dòng)", export.to_csv(rows), "research_wide.csv")
        st.download_button("Toàn bộ nhật ký sự kiện (CSV)", export.to_csv(export.events_rows(db.events())), "events_all.csv")
        st.download_button("Bài viết Draft 1/Draft 2 (CSV)", export.to_csv(export.drafts_rows(states)), "drafts.csv")
        st.download_button("Gói ZIP: một tệp JSON cho mỗi tài khoản + CSV tổng hợp", export.all_zip(), "research_export.zip")
    with t3:
        users = db.list_users()
        if users:
            u = st.selectbox("Chọn tài khoản", users, key="pick")
            evs = db.events(u)
            st.caption(f"{len(evs)} sự kiện")
            st.dataframe(export.events_rows(evs), use_container_width=True)
            st.download_button(f"Tải dữ liệu của {u} (JSON)", export.user_bundle(u), f"{u}.json")
            st.download_button(f"Tải nhật ký của {u} (CSV)", export.to_csv(export.events_rows(evs)), f"{u}_events.csv")


st.sidebar.write(f"Tài khoản: **{S.auth}**")
if S.role == "admin":
    if st.sidebar.button("Đăng xuất"):
        for k in list(S.keys()):
            del S[k]
        st.rerun()
    admin_view()
    st.stop()

# ======================= SINH VIÊN =======================
if not S.consent:
    st.title("Phiếu đồng ý tham gia nghiên cứu")
    st.markdown(I.CONSENT_HTML, unsafe_allow_html=True)
    ok = st.checkbox("Tôi đã đọc, hiểu và đồng ý tham gia.")
    if st.button("Tiếp tục", type="primary", disabled=not ok):
        S.consent = time.time(); log("consent_given"); persist(); st.rerun()
    st.stop()

if S.done:
    st.success("Bạn đã hoàn thành phiên. Cảm ơn bạn đã tham gia!")
st.title("HUFLIT Writing Studio")
if S.flash:
    st.warning(S.flash); S.flash = ""
with st.sidebar:
    left = BUD[STEPS.index(S.step)] * 60 - S.m["t"][STEPS.index(S.step)]
    st.caption(f"Thời lượng gợi ý bước này: {BUD[STEPS.index(S.step)]} phút · {'còn' if left >= 0 else 'quá'} {abs(int(left)) // 60:02d}:{abs(int(left)) % 60:02d}")
    if st.button("Chuẩn bị tệp dữ liệu của tôi"):
        persist(); S.bundle = export.user_bundle(S.auth)
    if S.bundle:
        st.download_button("Tải dữ liệu phiên (JSON)", S.bundle, f"{S.auth}.json")
    if st.button("Đăng xuất"):
        persist()
        for k in list(S.keys()):
            del S[k]
        st.rerun()

st.radio("Quy trình", STEPS, key="step", horizontal=True, label_visibility="collapsed")
if S.prev != S.step:
    log("step_change", **{"from": S.prev, "to": S.step}); S.prev = S.step
now = time.time()
if S.last_run and now - S.last_run < 60 and not S.done:   # thời gian hoạt động ở từng module (xấp xỉ theo lần tương tác)
    S.m["t"][STEPS.index(S.step)] += now - S.last_run
S.last_run = now


# ---------------- Bước 1: Planning Hub ----------------
def ask_plan(user):
    if user:
        S.chat.append({"role": "user", "content": user})
    S.m["f"]["soc"] += 1
    sys = f"{P.PLAN_SYSTEM}\n\nCURRENT FOCUS: {P.MODE_GUIDE[S.mode]}\n\n{ctx_block()}"
    hist = [{"role": m["role"], "content": m["content"][:2000]} for m in S.chat[-12:]] or \
           [{"role": "user", "content": "Hãy bắt đầu bằng một câu hỏi gợi mở dựa trên đề bài của tôi."}]
    try:
        with st.spinner("AI đang suy nghĩ..."):
            r = llm(cfg("MODEL_CHAT", "openai/gpt-4o-mini"), [{"role": "system", "content": sys}] + hist, max_tokens=250)
        S.chat.append({"role": "assistant", "content": guarded(r, "plan")})
        log("plan_turn", mode=S.mode)
    except Exception as e:
        st.error(str(e))


def page_plan():
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Bài toán viết của bạn")
        st.text_area("Đề bài / chủ đề", key="topic", height=90, placeholder="VD: Should universities ban smartphones in classrooms?")
        a, b = st.columns(2)
        a.text_input("Người đọc", key="audience"); b.text_input("Mục đích", key="purpose", placeholder="Thuyết phục / giải thích...")
        a, b = st.columns(2)
        a.selectbox("Thể loại", GENRES, key="genre"); b.number_input("Số từ mục tiêu", 50, 1000, step=10, key="target")
        st.markdown("**Mục tiêu của tôi**")
        with st.form("goal_f", clear_on_submit=True):
            t = st.selectbox("Loại", ["content", "process"], format_func=lambda x: "Nội dung" if x == "content" else "Cách làm")
            g = st.text_input("Mục tiêu")
            if st.form_submit_button("Thêm") and g.strip():
                S.goals.append({"type": t, "text": g.strip()}); log("goal_add", type=t, text=g.strip())
        for i, g in enumerate(S.goals):
            x, y = st.columns([8, 1])
            x.write(("🎯 " if g["type"] == "content" else "🧭 ") + g["text"])
            y.button("✕", key=f"rg{i}", on_click=lambda i=i: S.goals.pop(i))
    with c2:
        st.subheader("Trò chuyện gợi mở")
        st.radio("Trọng tâm", ["generate", "organize", "goal"], key="mode", horizontal=True,
                 format_func={"generate": "Phát triển ý", "organize": "Sắp xếp ý", "goal": "Đặt mục tiêu"}.get)
        box = st.container(height=320)
        with st.form("chat_f", clear_on_submit=True):
            msg = st.text_area("Trả lời AI", height=70, label_visibility="collapsed", placeholder="Trả lời câu hỏi của AI (tiếng Việt hoặc tiếng Anh)")
            sent = st.form_submit_button("Gửi")
        if sent and msg.strip():
            ask_plan(msg.strip())
        elif not S.chat and st.button("AI hãy đặt câu hỏi đầu tiên"):
            ask_plan(None)
        for m in S.chat:
            box.chat_message(m["role"]).write(m["content"])
    st.subheader("Ghi chú ý tưởng và dàn ý")
    st.text_area("Dàn ý", key="outline", height=150, label_visibility="collapsed", placeholder="Ghi nhanh ý, ví dụ, thứ tự đoạn... Có thể ghi tiếng Việt.")
    st.button("Sang bước viết nháp →", type="primary", on_click=go_step, args=(1,))


# ---------------- Bước 2: Drafting ----------------
def get_hint(mode, sel=""):
    user = (f"{ctx_block()}\n\nDRAFT SO FAR (last part):\n\"\"\"{S.draft[-1200:] or '(chưa viết gì - học sinh đang nhìn trang trống)'}\"\"\"\n"
            + (f'SELECTED: "{sel[:80]}"' if mode == "vocab" else ""))
    try:
        with st.spinner("Đang tìm gợi ý..."):
            r = llm(cfg("MODEL_CHAT", "openai/gpt-4o-mini"), [{"role": "system", "content": f"{P.HINT_SYSTEM}\n\nTASK: {P.HINT_MODES[mode]}"},
                                                             {"role": "user", "content": user}], 0.6, max_tokens=150)
        S.hint = guarded(r, "hint"); log("hint_shown", mode=mode)
    except Exception as e:
        st.error(str(e))


def hint_feedback(useful):
    log("hint_feedback", useful=useful); S.hint = ""


def submit_d1():
    text = S.draft.strip()
    if len(text.split()) < 30:
        S.flash = "Cần ít nhất 30 từ để nộp Draft 1."; return
    m, p, W = S.m["d1"], S.m["p"][0], len(text.split())
    T = max(1, m["tot"] - m["pau"])
    S.d1 = {"text": text, "ts": time.time(), "W_net": W, "T_total_s": m["tot"], "T_paused_s": m["pau"], "T_active_s": T, "WPM_norm": round(W / (T / 60), 2),
            "N_paste_ext": p["n"], "C_pasted_ext": p["c"], "N_paste_int": p["ni"], "R_paste": round(p["c"] / max(1, len(text)) * 100, 2), "first_latency_ms": S.m["first"]}
    S.m["f"]["d5"] += 1
    log("draft_submitted", k=1, **{k: v for k, v in S.d1.items() if k != "text"})
    S.step = STEPS[2]; persist()


def page_draft():
    if S.d1:
        st.success("Draft 1 đã nộp và được khóa. Hãy sang bước Rà soát để xem chẩn đoán và sửa thành Draft 2.")
        st.text_area("Draft 1", S.d1["text"], height=300, disabled=True)
        st.button("Sang rà soát →", type="primary", on_click=go_step, args=(2,))
        return
    side, main = st.columns([1, 3])
    with side:
        st.markdown("**Nhắc lại kế hoạch**"); st.caption(S.topic or "(chưa có đề bài)"); st.text(S.outline or "(chưa có dàn ý)")
        for g in S.goals:
            st.write(("🎯 " if g["type"] == "content" else "🧭 ") + g["text"])
        st.button("← Chỉnh kế hoạch", on_click=go_step, args=(0,))
    with main:
        st.selectbox("Gợi ý khi dừng quá (giây, 0 = tắt)", [0, 10, 15, 25], key="pause_sec")
        m, p = S.m["d1"], S.m["p"][0]
        v = _editor(initial=S.draft, pause_sec=int(S.pause_sec), placeholder="Bắt đầu viết ở đây. Cứ viết ý trước, sửa câu chữ sau.", mode="d1",
                    internal_ref=S.outline, base={"tot": m["tot"], "pau": m["pau"], "pn": p["n"], "pc": p["c"], "pni": p["ni"], "first": S.m["first"]},
                    key="editor", default=None)
        if v:
            S.draft = v["text"]; S.m["d1"] = {"tot": v["tot_s"], "pau": v["pau_s"]}
            S.m["p"][0] = {"n": v["pn"], "c": v["pc"], "ni": v["pni"]}; S.m["first"] = v["first_ms"]
            if v.get("idle") and v["nonce"] != S.last_idle:
                S.last_idle = v["nonce"]
                log("pause_detected", seconds=int(S.pause_sec), words=v["words"]); get_hint("stuck")
            st.progress(min(v["words"] / int(S.target), 1.0), text=f"{v['words']} / {int(S.target)} từ")
        c1, c2, c3 = st.columns(3)
        if c1.button("Tôi đang bí ý"):
            S.m["f"]["micro"] += 1; log("hint_requested", mode="stuck"); get_hint("stuck")
        if c2.button("Gợi ý từ nối"):
            S.m["f"]["micro"] += 1; log("hint_requested", mode="transition"); get_hint("transition")
        sel = c3.text_input("Từ cần thay thế", label_visibility="collapsed", placeholder="Từ/cụm cần thay thế")
        if c3.button("Tìm từ thay thế") and sel.strip():
            S.m["f"]["micro"] += 1; log("hint_requested", mode="vocab"); get_hint("vocab", sel.strip())
        if S.hint:
            st.warning(S.hint)
            a, b, _ = st.columns([1, 1, 4])
            a.button("Hữu ích", on_click=hint_feedback, args=(True,)); b.button("Bỏ qua", on_click=hint_feedback, args=(False,))
        sure = st.checkbox("Tôi xác nhận nộp Draft 1 (sau khi nộp không sửa được)")
        st.button("Nộp Draft 1 và nhận chẩn đoán", type="primary", disabled=not sure, on_click=submit_d1)


# ---------------- Bước 3: Reviewing ----------------
def marked(text, issues):
    spans = sorted((text.find(i["quote"]), text.find(i["quote"]) + len(i["quote"])) for i in issues if i["quote"] in text)
    out, pos = [], 0
    for a, b in spans:
        if a < pos:
            continue
        out += [html.escape(text[pos:a]), f"<mark>{html.escape(text[a:b])}</mark>"]; pos = b
    return "".join(out + [html.escape(text[pos:])])


def diff_html(a, b):
    A, B = re.findall(r"\s+|\S+", a), re.findall(r"\s+|\S+", b)
    l, r = [], []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, A, B, autojunk=False).get_opcodes():
        x, y = html.escape("".join(A[i1:i2])), html.escape("".join(B[j1:j2]))
        if tag == "equal":
            l.append(x); r.append(y)
        else:
            if x: l.append(f"<del>{x}</del>")
            if y: r.append(f"<ins>{y}</ins>")
    return "".join(l), "".join(r)


def score(text):
    words = len(text.split())
    try:
        with st.spinner("Đang chấm theo thang Jacobs et al. (1981)..."):
            raw = llm(cfg("MODEL_SCORE", "openai/gpt-4o-mini"), [{"role": "system", "content": P.REVIEW_SYSTEM},
                      {"role": "user", "content": f"Task/prompt: {S.topic[:400] or '(không nêu)'}\nAudience: {S.audience[:200]}\nGenre: {S.genre}\nTarget length: {int(S.target)} words\n"
                       f"Actual length: {words} words\n\nESSAY:\n\"\"\"{text[:9000]}\"\"\""}], 0.2, True, 1800)
    except Exception as e:
        st.error(str(e)); return False
    d = P.safe_json(raw)
    if not d or "scores" not in d:
        st.error("AI trả về định dạng không hợp lệ. Hãy bấm chấm lại."); return False
    sc = {}
    for k, (lo, hi) in P.CRITERIA.items():
        try:
            v = round(float(d["scores"][k]))
        except Exception:
            v = lo
        sc[k] = max(lo, min(hi, v))
    S.drafts.append({"label": f"Draft {len(S.drafts) + 1}", "text": text, "scores": sc, "total": sum(sc.values()), "words": words, "comments": d.get("comments", {}),
                     "issues": [i for i in d.get("issues", []) if isinstance(i, dict) and i.get("quote") and i["quote"] in text][:12],
                     "top": d.get("top_priorities", []), "refl": d.get("reflection_questions", [])})
    log("review_scored", draft=len(S.drafts), scores=sc, total=sum(sc.values()), words=words)
    return True


def show_result(r):
    c1, c2 = st.columns(2)
    keys = list(LABELS)
    with c1:
        vals = [r["scores"][k] / P.CRITERIA[k][1] * 100 for k in keys]
        fig = go.Figure(go.Scatterpolar(r=vals + vals[:1], theta=[LABELS[k] for k in keys] + [LABELS[keys[0]]], fill="toself", line_color="#0E6B63"))
        fig.update_layout(polar=dict(radialaxis=dict(range=[0, 100], ticksuffix="%")), showlegend=False, margin=dict(t=20, b=20))
        st.plotly_chart(fig, use_container_width=True)
    with c2:
        st.metric(f"{r['label']} · tổng điểm /100", r["total"], delta=r["total"] - S.drafts[0]["total"] if len(S.drafts) > 1 else None)
        for k, (lo, hi) in P.CRITERIA.items():
            st.progress(r["scores"][k] / hi, text=f"{LABELS[k]}: {r['scores'][k]}/{hi}"); st.caption(r["comments"].get(k, ""))
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Việc nên làm trước**")
        for i, t in enumerate(r["top"], 1): st.write(f"{i}. {t}")
        st.markdown("**Câu hỏi để tự sửa bài**")
        for q in r["refl"]: st.write(f"- {q}")
    with c2:
        st.markdown("**Vị trí cần xem lại**")
        st.markdown(f"<div class='box'>{marked(r['text'], r['issues'])}</div>", unsafe_allow_html=True)
        for i in r["issues"]:
            st.write(f"“{i['quote']}” ({LABELS.get(i.get('criterion'), '')}): {i.get('problem', '')} → {i.get('suggestion', '')}")


def survey_form():
    st.subheader("Bảng hỏi sau nhiệm vụ")
    with st.form("post"):
        st.caption("1 = Strongly disagree … 5 = Strongly agree. Trả lời hết các câu.")
        ans = {}
        for title, its in (("Part A: System Usability", I.SUS), ("Part B1: Perceived Cognitive Fluency", I.PCF),
                           ("Part B2: Socratic Scaffolding & Self-Monitoring", I.PSS), ("Part B3: Feedback Clarity, Trust & Uptake", I.FCU)):
            st.markdown(f"**{title}**")
            for id_, t in its:
                ans[id_] = st.radio(t, [1, 2, 3, 4, 5], index=None, horizontal=True, key="q_" + id_)
        st.markdown("**Part C**")
        pt = {id_: st.text_area(t, key="q_" + id_) for id_, t in I.PT}
        if st.form_submit_button("Gửi bảng hỏi", type="primary"):
            if any(v is None for v in ans.values()):
                st.error("Bạn chưa trả lời hết các câu Likert."); return
            g = lambda its: {i: ans[i] for i, _ in its}
            mean = lambda d: sum(d.values()) / len(d)
            sus = g(I.SUS)
            S.post = {"ts": time.time(), "sus": sus, "sus_score": I.sus_score(sus), "pcf": g(I.PCF), "pss": g(I.PSS), "fcu": g(I.FCU),
                      "pcf_mean": mean(g(I.PCF)), "pss_mean": mean(g(I.PSS)), "fcu_mean": mean(g(I.FCU)), "PT1": pt["PT1"].strip(), "PT2": pt["PT2"].strip()}
            S.done = True; log("post_survey_done", sus=S.post["sus_score"]); persist(); st.rerun()


def submit_d2(text):
    if len(text.split()) < 30:
        st.error("Cần ít nhất 30 từ để nộp Draft 2."); return
    if S.drafts[-1]["text"] != text and not score(text):
        return
    p, W = S.m["p"][1], len(text.split())
    S.d2 = {"text": text, "ts": time.time(), "W_net": W, "dW_revision": W - S.d1["W_net"], "N_paste_ext": p["n"], "C_pasted_ext": p["c"], "N_paste_int": p["ni"],
            "R_paste": round(p["c"] / max(1, len(text)) * 100, 2)}
    log("draft_submitted", k=2, **{k: v for k, v in S.d2.items() if k != "text"}); persist(); st.rerun()


def page_review():
    if not S.d1:
        st.info("Hãy nộp Draft 1 ở bước Viết nháp trước."); return
    if not S.drafts and not score(S.d1["text"]):
        return
    show_result(S.drafts[-1])
    if len(S.drafts) > 1:
        st.subheader("So sánh bản nháp đầu và bản hiện tại")
        l, r = diff_html(S.drafts[0]["text"], S.drafts[-1]["text"])
        a, b = st.columns(2)
        a.markdown(f"**Draft 1** ({S.drafts[0]['total']} điểm)<div class='box'>{l}</div>", unsafe_allow_html=True)
        b.markdown(f"**{S.drafts[-1]['label']}** ({S.drafts[-1]['total']} điểm)<div class='box'>{r}</div>", unsafe_allow_html=True)
    if S.d2 and not S.post:
        survey_form()
    elif not S.d2:
        st.subheader("Bản sửa (Draft 2)")
        p = S.m["p"][1]
        v = _editor(initial=S.d2draft or S.d1["text"], pause_sec=0, mode="d2", internal_ref=S.outline + "\n" + S.d1["text"],
                    base={"pn": p["n"], "pc": p["c"], "pni": p["ni"]}, key="editor2", default=None)
        if v:
            S.d2draft = v["text"]; S.m["p"][1] = {"n": v["pn"], "c": v["pc"], "ni": v["pni"]}
        text = (S.d2draft or S.d1["text"]).strip()
        a, b, _ = st.columns([1, 1, 3])
        if a.button("Chấm lại bản sửa"):
            S.m["f"]["d5"] += 1
            if len(text.split()) >= 30 and score(text):
                st.rerun()
        if b.button("Nộp Draft 2 (bản cuối)", type="primary"):
            submit_d2(text)


{STEPS[0]: page_plan, STEPS[1]: page_draft, STEPS[2]: page_review}[S.step]()
persist()
