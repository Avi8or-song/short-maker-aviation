import json
import os
from pathlib import Path

import streamlit as st

import shortsmaker as sm

st.set_page_config(page_title="Shorts Maker Aviation", page_icon="✈️", layout="centered")

try:
    if "ANTHROPIC_API_KEY" in st.secrets:
        os.environ["ANTHROPIC_API_KEY"] = st.secrets["ANTHROPIC_API_KEY"]
except Exception:
    pass

try:
    pw = st.secrets.get("APP_PASSWORD", "")
except Exception:
    pw = ""
if pw and not st.session_state.get("ok"):
    entered = st.text_input("비밀번호", type="password")
    if entered == pw:
        st.session_state["ok"] = True
        st.rerun()
    st.stop()

st.title("✈️ Shorts Maker Aviation")
tab_lib, tab_add, tab_set = st.tabs(["📚 주제", "➕ 주제 추가", "⚙️ 설정"])

with tab_set:
    st.subheader("라이브러리 백업")
    st.caption("클라우드 서버는 가끔 초기화돼요. 가끔 백업을 받아두세요.")
    st.download_button("library.json 받기", sm.LIB.read_bytes(), "library.json", "application/json")
    st.subheader("설명란 문구")
    st.text(sm.EDU_NOTE)

with tab_add:
    with st.form("add", clear_on_submit=True):
        topic = st.text_input("주제 (필수)")
        kicker = st.text_input("상단 문구 (예: INSTRUMENT FLIGHT · BASICS)")
        narr = st.text_area("영어 대본 (비우면 API 키가 있을 때 Claude가 작성)", height=140)
        tags = st.text_input("해시태그 (영어, 쉼표로 구분)", "aviation,pilot,flighttraining,CFI")
        if st.form_submit_button("추가") and topic.strip():
            new_id = sm.add_idea(topic.strip(), "", "", tags.strip(), "", "", script_en=narr.strip())
            sm.update_idea(new_id, kicker=kicker.strip())
            st.success("추가했어요. 주제 탭에서 영상을 만들어 보세요.")

with tab_lib:
    items = sm.load_lib()
    if not items:
        st.info("주제가 없어요. '주제 추가' 탭에서 넣어보세요.")
    for i in items:
        iid = i["id"]
        badge = "✅" if i["status"] == "made" else "🆕"
        with st.expander(f"{badge} #{iid}  {i['topic']}"):
            avail = [l for l, ok in (("en", bool(i.get("scenes") or i.get("script_en"))), ("ko", bool(i.get("scenes_ko")))) if ok] or ["en"]
            lang = st.radio("언어", avail, index=len(avail) - 1 if avail == ["ko"] else 0, horizontal=True, key=f"l{iid}",
                            format_func=lambda x: {"en": "English", "ko": "한국어"}[x]) if len(avail) > 1 else avail[0]
            sf = "scenes_ko" if lang == "ko" else "scenes"
            kf = "kicker_ko" if lang == "ko" else "kicker"
            kick = st.text_input("상단 문구", i.get(kf, "") or i.get("kicker", ""), key=f"k{iid}{lang}")
            scenes = i.get(sf) or []
            narr = " ".join(s["text"] for s in scenes) if scenes else i.get("script_en", "")
            if lang == "ko":
                st.text_area("한국어 대본 (장면 JSON에서 고쳐요)", narr, height=150, key=f"n{iid}ko", disabled=True)
            else:
                new_narr = st.text_area("영어 대본 (고치면 장면 구성이 초기화돼요)", narr, height=150, key=f"n{iid}")
                if new_narr.strip() != narr.strip():
                    sm.update_idea(iid, script_en=new_narr.strip(), scenes=[])
                    scenes = []
            if kick != (i.get(kf, "") or i.get("kicker", "")):
                sm.update_idea(iid, **{kf: kick})
            st.caption(f"화면 구성: {len(scenes)}장면 " + ("(" + ", ".join(s.get('visual', {}).get('type', '?') for s in scenes) + ")" if scenes else "(없음: 문장별 기본 카드로 만들어요)"))
            if lang == "en" and st.button("🤖 Claude로 화면 자동 구성", key=f"a{iid}", use_container_width=True):
                try:
                    with st.spinner("장면 구성 중..."):
                        sm.auto_scenes(iid)
                    st.rerun()
                except Exception as e:
                    st.error(str(e))
            with st.expander("고급: 장면 JSON 직접 고치기"):
                js = st.text_area("scenes", json.dumps(scenes, ensure_ascii=False, indent=1), height=260, key=f"j{iid}{lang}")
                if st.button("JSON 저장", key=f"s{iid}{lang}"):
                    try:
                        sm.update_idea(iid, **{sf: json.loads(js)})
                        st.rerun()
                    except Exception as e:
                        st.error(f"JSON 오류: {e}")

            if st.button("🎬 영상 만들기", key=f"m{iid}{lang}", type="primary", use_container_width=True):
                with st.status("만드는 중... (1분 안팎)", expanded=True) as status:
                    try:
                        _, notes = sm.make_video(iid, lang, log=st.write)
                        status.update(label="완료", state="complete")
                        for n in notes:
                            st.warning(n)
                    except Exception as e:
                        status.update(label="실패", state="error")
                        st.error(str(e))

            fresh = sm.get_idea(iid)
            vp = fresh.get("videos", {}).get(lang)
            if vp and Path(vp).exists():
                st.video(vp)
                st.download_button("📥 영상 저장", Path(vp).read_bytes(), Path(vp).name, "video/mp4",
                                   key=f"d{iid}", use_container_width=True)
                txt = Path(vp).with_suffix(".txt")
                if txt.exists():
                    st.caption("업로드용 제목/설명 (오른쪽 위 복사 버튼)")
                    st.code(txt.read_text(encoding="utf-8"), language=None)
