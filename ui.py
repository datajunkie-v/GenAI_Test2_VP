"""Minimal Streamlit front end over the /query endpoint.

Run the API first, then:  streamlit run ui.py
Shows the answer, its citations (linked to the pinned docs) and why the graph ended.
"""

import httpx
import streamlit as st

API_URL = st.sidebar.text_input("API URL", "http://localhost:8000")
DOC_URLS = {}


@st.cache_data(ttl=60)
def load_documents(api_url: str) -> list[dict]:
    try:
        return httpx.get(f"{api_url}/documents", timeout=10).json()["documents"]
    except (httpx.HTTPError, KeyError, ValueError):
        return []


st.title("Python docs assistant")
docs = load_documents(API_URL)
if docs:
    st.sidebar.markdown("**Indexed documents**")
    for d in docs:
        DOC_URLS[d["name"]] = d["url"]
        st.sidebar.markdown(f"- [{d['name']}]({d['url']}) ({d['version']}, {d['chunk_count']} chunks)")
else:
    st.sidebar.warning("API not reachable")

question = st.text_area("Question", placeholder="e.g. What does Path.write_text do?")
if st.button("Ask", type="primary") and question.strip():
    with st.spinner("Retrieving, grading, generating, verifying..."):
        try:
            r = httpx.post(f"{API_URL}/query", json={"question": question}, timeout=180)
        except httpx.HTTPError as e:
            st.error(f"Could not reach the API: {e}")
            st.stop()
    body = r.json()
    if r.status_code not in (200, 504):
        st.error(f"{r.status_code}: {body.get('detail')}")
        st.stop()

    if body["refused"]:
        st.warning(body["answer"])
    else:
        st.success(body["answer"])

    cols = st.columns(4)
    cols[0].metric("Termination", body["termination"])
    cols[1].metric("Verified", str(body["verified"]))
    cols[2].metric("Retries", body["retries"])
    cols[3].metric("Latency", f"{body['latency_s']:.1f}s")

    if body["citations"]:
        st.subheader("Citations")
        for c in body["citations"]:
            section, _, anchor = c["location"].rpartition(" #")
            link = f"{DOC_URLS.get(c['doc'], '')}#{anchor}"
            st.markdown(f"- **{c['doc']}** [{section}]({link}) `{c['chunk_id']}`")

    with st.expander("Retrieved / retained chunks"):
        st.write({"retrieved": body["retrieved"], "retained": body["retained"]})
