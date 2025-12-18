# app_ui.py
import streamlit as st
import requests
import plotly.express as px
import pandas as pd
from datetime import datetime, timedelta
import json

# ---------------------------
# تنظیمات پایه
# ---------------------------
API_BASE_URL = "http://localhost:8000"  # در صورت نیاز تغییر بده
st.set_page_config(page_title="🎬 چت‌بات توصیه‌گر فیلم", layout="wide")

# فونت فارسی (Vazir) از CDN — شبیه یکان
st.markdown("""
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/rastikerdar/vazir-font@v30.0.0/dist/font-face.css">
<style>
  html, body, [class*="css"] { font-family: Vazir, Tahoma, Arial, sans-serif; }
  .chat-window { max-height: 60vh; overflow-y: auto; padding: 12px; border-radius: 8px; }
  .msg-user { display:block; margin:8px 0; text-align:right; }
  .msg-bubble-user { display:inline-block; background: linear-gradient(180deg,#7b2bf8,#5b3ef0); color:#fff; padding:10px 14px; border-radius:14px; max-width:80%; word-wrap:break-word; }
  .msg-bubble-bot { display:inline-block; background:#f1f3f8; color:#0b0b0b; padding:10px 14px; border-radius:14px; max-width:80%; word-wrap:break-word; }
  .meta { font-size:12px; color:#6b7280; margin-bottom:6px; }
  .input-row { position: sticky; bottom: 0; background: transparent; padding-top:8px; }
  .send-button { background-color:#6b21a8; color:white; border-radius:8px; padding:8px 14px; }
  .send-button:hover { background-color:#4c148c; }
  .stApp { background-color: #ffffff; }
</style>
""", unsafe_allow_html=True)

# ---------------------------
# state init (امن)
# ---------------------------
if "token" not in st.session_state:
    st.session_state.token = None
if "username" not in st.session_state:
    st.session_state.username = None
if "role" not in st.session_state:
    st.session_state.role = None
if "history" not in st.session_state:
    st.session_state.history = []
# ورودی‌ها را مقداردهی اولیه کن (کلیدهای widget)
if "chat_input" not in st.session_state:
    st.session_state.chat_input = ""
if "admin_chat_input" not in st.session_state:
    st.session_state.admin_chat_input = ""
# برای نمایش منابع آخرین پاسخ (اختیاری)
if "last_sources" not in st.session_state:
    st.session_state.last_sources = []

# ---------------------------
# Helpers
# ---------------------------
def api_request(endpoint, method="GET", data=None, token=None, timeout=10):
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    url = f"{API_BASE_URL}{endpoint}"
    try:
        if method == "POST":
            resp = requests.post(url, json=data, headers=headers, timeout=timeout)
        else:
            resp = requests.get(url, headers=headers, timeout=timeout)
        resp.raise_for_status()
        return resp.json()
    except requests.exceptions.HTTPError as e:
        status = e.response.status_code if e.response is not None else None
        return {"_error": True, "status": status, "text": e.response.text if e.response is not None else str(e)}
    except requests.exceptions.RequestException as e:
        return {"_error": True, "status": None, "text": str(e)}

def is_error(resp):
    return isinstance(resp, dict) and resp.get("_error", False) is True

def safe_parse_iso(dt_str):
    if not dt_str:
        return None
    try:
        s = dt_str.replace("Z", "+00:00")
        return datetime.fromisoformat(s)
    except Exception:
        try:
            return datetime.strptime(dt_str.split(".")[0], "%Y-%m-%dT%H:%M:%S")
        except Exception:
            return None

def load_history_from_server():
    """یکبار در لاگین اجرا شود تا تاریخچه‌ی کامل کاربر را بگیریم."""
    if st.session_state.token and st.session_state.username:
        resp = api_request("/me/history", token=st.session_state.token)
        if not is_error(resp) and isinstance(resp, list):
            st.session_state.history = resp

# ---------------------------
# Callbacks (برای جلوگیری از خطای Streamlit)
# ---------------------------
def submit_user_chat():
    q = st.session_state.get("chat_input", "").strip()
    if not q:
        # پیام خطاییش رو داخل UI نشون میدیم (widget جداگانه)
        st.session_state["_chat_err"] = "پیامی وارد نشده."
        return
    # ارسال به API /ask (backend خودش پیام‌ها را ذخیره می‌کند)
    res = api_request("/ask", method="POST", data={"question": q}, token=st.session_state.token)
    if is_error(res):
        st.session_state["_chat_err"] = f"خطا در ارتباط با سرور: {res.get('text')}"
        return
    # سریعاً به تاریخچهٔ محلی اضافه کن (برای تجربهٔ روان)
    now = datetime.utcnow().isoformat()
    st.session_state.history.append({"role":"user","message":q,"created_at":now})
    st.session_state.history.append({"role":"assistant","message":res.get("answer","پاسخی پیدا نشد."),"created_at":now})
    st.session_state.last_sources = res.get("sources", []) or []
    # پاکسازی ورودی در درون callback امن است
    st.session_state.chat_input = ""
    # توجه: برای کاهش ترافیک، اینجا تاریخچه را از سرور دوباره fetch نمیکنیم؛ فقط هنگام لاگین یا refresh کامل بارگذاری می‌کنیم.

def submit_admin_chat():
    q = st.session_state.get("admin_chat_input", "").strip()
    if not q:
        st.session_state["_chat_err"] = "پیامی وارد نشده."
        return
    res = api_request("/ask", method="POST", data={"question": q}, token=st.session_state.token)
    if is_error(res):
        st.session_state["_chat_err"] = f"خطا در ارتباط با سرور: {res.get('text')}"
        return
    now = datetime.utcnow().isoformat()
    st.session_state.history.append({"role":"user","message":q,"created_at":now})
    st.session_state.history.append({"role":"assistant","message":res.get("answer","پاسخی پیدا نشد."),"created_at":now})
    st.session_state.last_sources = res.get("sources", []) or []
    st.session_state.admin_chat_input = ""

# ---------------------------
# Pages
# ---------------------------
def login_register_page():
    st.title("🎥 چت‌بات توصیه‌گر فیلم")
    st.markdown("**ورود یا ثبت‌نام کنید تا با ربات فیلم‌محور ما گپ بزنید!**")
    tab1, tab2 = st.tabs(["🔑 ورود", "📝 ثبت‌نام"])

    with tab1:
        with st.form("login_form"):
            username = st.text_input("نام کاربری", key="login_username")
            password = st.text_input("رمز عبور", type="password", key="login_password")
            submitted = st.form_submit_button("ورود")
            if submitted:
                if not username or not password:
                    st.error("نام کاربری و رمز عبور را وارد کنید.")
                else:
                    resp = api_request("/login", method="POST", data={"username": username, "password": password})
                    if is_error(resp):
                        if resp.get("status") == 401:
                            st.error("نام کاربری یا رمز عبور اشتباه است.")
                        else:
                            st.error(f"خطا در اتصال: {resp.get('text')}")
                    else:
                        token = resp.get("access_token")
                        if token:
                            st.session_state.token = token
                            st.session_state.username = username.strip().lower()
                            # فقط یکبار تاریخچه و نقش را بارگذاری کن
                            admin_resp = api_request("/admin/users", token=st.session_state.token)
                            st.session_state.role = "admin" if (not is_error(admin_resp) and isinstance(admin_resp, list)) else "user"
                            load_history_from_server()
                            st.experimental_rerun()
                        else:
                            st.error("پاسخ نامعتبر از سرور.")

    with tab2:
        with st.form("register_form"):
            r_username = st.text_input("نام کاربری جدید", key="reg_username")
            r_password = st.text_input("رمز عبور جدید", type="password", key="reg_password")
            submitted = st.form_submit_button("ثبت‌نام")
            if submitted:
                if not r_username or not r_password:
                    st.error("نام کاربری و رمز عبور را وارد کنید.")
                else:
                    resp = api_request("/register", method="POST", data={"username": r_username, "password": r_password})
                    if is_error(resp):
                        st.error(f"خطا در ثبت‌نام: {resp.get('text')}")
                    else:
                        st.success(f"ثبت‌نام موفق! نقش شما: {resp.get('role','user')}. حالا وارد شوید.")

def render_chat_panel():
    """نمایش پنل چت (پیام‌ها از بالا به پایین نمایش می‌شوند؛ ورودی پایین قرار دارد)"""
    st.markdown("**گفت‌وگوهای اخیر**")
    # chat window (قاب اسکرولی)
    chat_html = '<div class="chat-window">'
    for msg in st.session_state.history[-200:]:
        role = msg.get("role","user")
        text = msg.get("message","")
        created = msg.get("created_at","")
        dt = safe_parse_iso(created)
        timestr = dt.strftime("%Y-%m-%d %H:%M") if dt else ""
        if role == "user":
            chat_html += f'<div class="msg-user" style="text-align:right;"><div class="meta">شما — {timestr}</div><div class="msg-bubble-user">{text}</div></div>'
        else:
            chat_html += f'<div class="msg-user" style="text-align:left;"><div class="meta">ربات — {timestr}</div><div class="msg-bubble-bot">{text}</div></div>'
    chat_html += '</div>'
    st.markdown(chat_html, unsafe_allow_html=True)
    # منابع آخرین پاسخ (اگر وجود داشته باشد)
    if st.session_state.last_sources:
        with st.expander("📚 منابع آخرین پاسخ"):
            for s in st.session_state.last_sources:
                st.write(f"- {s}")

def user_page():
    st.title(f"🎬 خوش آمدید، {st.session_state.username}!")
    left, right = st.columns([3, 1.2])

    with left:
        render_chat_panel()
        # ورودی پایین (از callback استفاده می‌کنیم)
        with st.form("user_send_form", clear_on_submit=False):
            st.text_input("", placeholder="مثال: فیلم‌های اکشن 2023", key="chat_input")
            st.form_submit_button("ارسال", on_click=submit_user_chat)
        # نمایش خطای موقتی اگر وجود دارد
        if st.session_state.get("_chat_err"):
            st.error(st.session_state.pop("_chat_err"))

    with right:
        st.subheader("📜 تاریخچه (فیلتر)")
        filter_opt = st.selectbox("فیلتر تاریخچه", ["همه", "امروز", "هفته اخیر"], key="filter_box")
        today = datetime.utcnow().date()
        filtered = []
        for msg in st.session_state.history:
            dt = safe_parse_iso(msg.get("created_at",""))
            if dt is None:
                continue
            d = dt.date()
            if filter_opt == "همه" or (filter_opt == "امروز" and d == today) or (filter_opt == "هفته اخیر" and d >= today - timedelta(days=7)):
                filtered.append(msg)
        for msg in filtered[-100:]:
            who = "شما" if msg["role"] == "user" else "ربات"
            dt = safe_parse_iso(msg.get("created_at",""))
            timestr = dt.strftime("%Y-%m-%d %H:%M") if dt else ""
            st.write(f"**{who} ({timestr}):** {msg['message']}")
        st.markdown("---")
        if st.button("🚪 خروج"):
            st.session_state.token = None
            st.session_state.username = None
            st.session_state.role = None
            st.session_state.history = []
            st.session_state.last_sources = []
            st.experimental_rerun()

def admin_page():
    st.title(f"🛠️ پنل مدیریت - {st.session_state.username}")
    tab_chat, tab_users, tab_history = st.tabs(["💬 چت (ادمین)", "👥 کاربران", "📊 تاریخچه چت"])

    with tab_chat:
        render_chat_panel()
        # فرم ادمین (callback)
        with st.form("admin_send_form", clear_on_submit=False):
            st.text_input("", placeholder="مثال: فیلم کمدی برای آخر هفته؟", key="admin_chat_input")
            st.form_submit_button("ارسال", on_click=submit_admin_chat)
        if st.session_state.get("_chat_err"):
            st.error(st.session_state.pop("_chat_err"))

    with tab_users:
        resp = api_request("/admin/users", token=st.session_state.token)
        if is_error(resp):
            st.error("خطا یا دسترسی ندارید.")
        else:
            df = pd.DataFrame(resp)
            if not df.empty:
                counts = df["role"].value_counts().reset_index()
                counts.columns = ["نقش", "تعداد"]
                fig = px.pie(counts, names="نقش", values="تعداد", title="توزیع نقش‌ها")
                st.plotly_chart(fig, use_container_width=True)
                st.dataframe(df[["username","role"]], use_container_width=True)
            else:
                st.info("کاربری یافت نشد.")

    with tab_history:
        search_user = st.text_input("نام کاربری برای مشاهده تاریخچه:", key="admin_search_username")
        if st.button("نمایش تاریخچه"):
            if not search_user:
                st.warning("نام کاربری را وارد کنید.")
            else:
                resp = api_request(f"/admin/history/{search_user}", token=st.session_state.token)
                if is_error(resp):
                    st.error("خطا یا دسترسی ندارید.")
                else:
                    if not resp:
                        
                        st.info("هیچ پیامی برای این کاربر یافت نشد.")
                    else:
                        # import های محلی برای این بلاک
                        from collections import Counter
                        import re

                        # ساخت DataFrame و آماده‌سازی
                        df_hist = pd.DataFrame(resp)
                        expected_cols = {"role", "message", "created_at"}
                        if not expected_cols.issubset(df_hist.columns):
                            st.error("ساختار تاریخچه نامعتبر است. ستون‌های لازم: role, message, created_at")
                        else:
                            df_hist["who"] = df_hist["role"].map({"user": "کاربر", "assistant": "ربات"}).fillna(df_hist["role"])
                            df_hist["created_at"] = pd.to_datetime(df_hist["created_at"], errors="coerce")

                            # 1) نمایش پیام‌ها به ترتیب زمان
                            st.markdown("### 💬 پیام‌ها")
                            for _, row in df_hist.sort_values("created_at").iterrows():
                                dt = safe_parse_iso(str(row["created_at"]))
                                timestr = dt.strftime("%Y-%m-%d %H:%M") if dt else ""
                                who = "کاربر" if row["role"] == "user" else "ربات"
                                st.write(f"**{who} ({timestr}):** {row['message']}")

                            st.markdown("---")
                            st.subheader("📊 گزارش تحلیلی")

                            # 2) نمودار میله‌ای تعداد پیام‌های کاربر و ربات
                            counts = df_hist["who"].value_counts().reset_index()
                            counts.columns = ["نقش", "تعداد پیام"]
                            fig1 = px.bar(
                                counts,
                                x="نقش",
                                y="تعداد پیام",
                                text="تعداد پیام",
                                color="نقش",
                                color_discrete_sequence=["#7b2bf8", "#aaaaff"],
                                title="تعداد پیام‌های کاربر و ربات"
                            )
                            fig1.update_traces(textposition="outside")
                            fig1.update_layout(xaxis_title="", yaxis_title="")
                            st.plotly_chart(fig1, use_container_width=True)

                            # 3) پرمصرف‌ترین کلمات کاربر
                            user_msgs = (
                                df_hist.loc[df_hist["role"] == "user", "message"]
                                .dropna().astype(str).tolist()
                            )
                            all_text = " ".join(user_msgs).lower()
                            # حذف علائم و نرمال‌سازی ساده
                            all_text = re.sub(r"[^0-9a-zA-Z\u0600-\u06FF\s]", " ", all_text)
                            words = [w for w in all_text.split() if len(w) > 1]

                            stopwords = set([
                                # فارسی
                                "از","و","که","در","به","با","را","برای","این","آن","یا","اما","یک",
                                "من","تو","ما","شما","او","ایشان","شان","های","ها","است","هست","بود","می","اگر","تا","هم",
                                # انگلیسی
                                "the","and","for","with","this","that","are","is","was","to","of","in","on","at","a","an","it","its","you","your","i"
                            ])
                            words = [w for w in words if w not in stopwords]

                            top_n = 15
                            if words:
                                freq = Counter(words)
                                top_words = pd.DataFrame(freq.most_common(top_n), columns=["کلمه","تعداد"])
                                fig2 = px.bar(
                                    top_words,
                                    x="کلمه",
                                    y="تعداد",
                                    text="تعداد",
                                    title="📚 پرمصرف‌ترین کلمات کاربر",
                                    color="تعداد",
                                    color_continuous_scale="Purples"
                                )
                                fig2.update_traces(textposition="outside")
                                st.plotly_chart(fig2, use_container_width=True)
                            else:
                                st.info("واژهٔ معناداری برای کاربر یافت نشد.")

                            # 4) تحلیل زمانی فعالیت کاربر (بر اساس ساعت UTC)
                            user_df = df_hist[df_hist["role"] == "user"].copy()
                            user_df = user_df[user_df["created_at"].notna()]
                            if not user_df.empty:
                                user_df["hour"] = user_df["created_at"].dt.hour
                                hourly = user_df.groupby("hour").size().reset_index(name="تعداد")
                                fig3 = px.bar(
                                    hourly,
                                    x="hour",
                                    y="تعداد",
                                    title="⏰ فعالیت زمانی کاربر بر اساس ساعت (UTC)",
                                    labels={"hour": "ساعت", "تعداد": "تعداد پیام"}
                                )
                                st.plotly_chart(fig3, use_container_width=True)
                            else:
                                st.info("پیام کاربری دارای زمان معتبر یافت نشد.")
                    

    if st.button("🚪 خروج (ادمین)"):
        st.session_state.token = None
        st.session_state.username = None
        st.session_state.role = None
        st.session_state.history = []
        st.session_state.last_sources = []
        st.experimental_rerun()

# ---------------------------
# main
# ---------------------------
def main():
    # صفحه لاگین/ثبت‌نام یا صفحات بعد از احراز هویت
    if st.session_state.token is None:
        login_register_page()
    else:
        # اگر نقش هنوز معلوم نیست، یکبار امن آنرا بگیر
        if st.session_state.role is None:
            admin_resp = api_request("/admin/users", token=st.session_state.token)
            st.session_state.role = "admin" if (not is_error(admin_resp) and isinstance(admin_resp, list)) else "user"
            # بارگذاری تاریخچه اولیه از سرور
            load_history_from_server()
        if st.session_state.role == "admin":
            admin_page()
        else:
            user_page()

if __name__ == "__main__":
    main()