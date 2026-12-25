"""Admin screen: the recent audit log (질문·검색·판정 기록).

Residents use the React screen in web/. This Streamlit page is kept only because the
React screen has no admin view yet (docs/decisions.md D-59).
"""

import os

import requests
import streamlit as st

API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")

st.set_page_config(page_title="Legal RAG 관리자", page_icon="⚖️")
st.title("한국 법령 검색 어시스턴트 — 관리자")
st.caption("최근 질문과 에이전트 처리 기록을 봅니다. 질문하기는 웹 화면(web/)에서 합니다.")

admin_key = st.text_input("관리자 API 키", type="password")
limit = st.slider("가져올 기록 수", min_value=10, max_value=500, value=50, step=10)
if st.button("최근 감사 로그 조회"):
    try:
        response = requests.get(
            f"{API_BASE_URL}/admin/audit",
            headers={"X-Admin-API-Key": admin_key},
            params={"limit": limit},
            timeout=30,
        )
        response.raise_for_status()
        st.dataframe(response.json()["events"], use_container_width=True)
    except requests.RequestException as error:
        st.error(f"감사 로그 조회 실패: {error}")
